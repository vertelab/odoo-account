from odoo import models, fields, api, _
from datetime import timedelta
import json
import logging

_logger = logging.getLogger(__name__)


class AccountMove(models.Model):
    _inherit = 'account.move'

    next_reminder_date = fields.Date('Next Reminder', compute='_compute_next_reminder', store=True)
    last_reminder_id = fields.Many2one('payment.reminder.line', 'Last Reminder Sent')
    reminder_count = fields.Integer('Reminders Sent', default=0)
    payment_plan_id = fields.Many2one('account.payment.plan', string='Payment Plan', copy=False)

    # Reminder charges (interest on arrears, late payment fee). The
    # snapshot fields make a second run of the cron a no-op: once a charge
    # is booked the invoice carries the computed base, and the flag for
    # that charge says it has been applied.
    reminder_interest_charged = fields.Boolean(
        string='Interest charged',
        default=False,
        readonly=True,
        copy=False,
        help="Set when interest on arrears has been added to this invoice by "
             "the reminder flow.",
    )
    reminder_fee_charged = fields.Boolean(
        string='Late payment fee charged',
        default=False,
        readonly=True,
        copy=False,
        help="Set when the late payment fee has been added to this invoice "
             "by the reminder flow.",
    )
    reminder_interest_snapshot = fields.Text(
        string='Interest snapshot',
        readonly=True,
        copy=False,
        help="The interest calculation as it was when charged: reference "
             "rates, margin, days and amounts. A later change of the "
             "reference rate never moves a charged interest.",
    )
    reminder_fee_snapshot = fields.Text(
        string='Fee snapshot',
        readonly=True,
        copy=False,
        help="The fee as it was when charged: amount and the legal basis.",
    )

    @api.depends('invoice_date_due', 'payment_state', 'invoice_payment_term_id', 'last_reminder_id')
    def _compute_next_reminder(self):
        today = fields.Date.today()
        for move in self:
            if move.payment_state in ('paid', 'in_payment') or not move.invoice_date_due:
                move.next_reminder_date = False
                continue

            # Get reminders from payment term
            reminders = move.invoice_payment_term_id.payment_reminder_line_ids.sorted('delay')
            if not reminders:
                move.next_reminder_date = False
                continue

            # Find next applicable reminder
            for reminder in reminders:
                reminder_date = move.invoice_date_due + timedelta(days=reminder.delay)
                if reminder_date > today and (
                        not move.last_reminder_id or reminder.delay > move.last_reminder_id.delay):
                    move.next_reminder_date = reminder_date
                    break
            else:
                move.next_reminder_date = False

    def _send_payment_reminder(self, reminder_line):
        self.ensure_one()

        charges = self._apply_reminder_charges(reminder_line)

        if reminder_line.send_email and reminder_line.mail_template_id:
            reminder_line.mail_template_id.with_context(
                **charges
            ).send_mail(self.id, force_send=True)

        if reminder_line.send_sms and reminder_line.sms_template_id:
            reminder_line.sms_template_id._send(self.ids)

        # Kivra is an optional channel: `send_reminder` exists only when
        # l10n_se_kivra is installed (no dependency in this direction).
        if reminder_line.send_kivra and hasattr(self, 'send_reminder'):
            self.send_reminder()

        if reminder_line.create_activity and reminder_line.activity_type_id:
            responsible = self._get_reminder_responsible(reminder_line)
            self.activity_schedule(
                activity_type_id=reminder_line.activity_type_id.id,
                summary=reminder_line.activity_summary or f"Payment reminder: {self.name}",
                note=reminder_line.activity_note,
                user_id=responsible.id
            )

        self.last_reminder_id = reminder_line
        self.reminder_count += 1
        self.message_post(body=f"Payment reminder sent: {reminder_line.name}")

    # ------------------------------------------------------------------
    # Reminder charges — interest on arrears and late payment fee
    # ------------------------------------------------------------------

    def _reminder_charge_account(self, kind):
        """Account for a reminder charge, or an empty record.

        ``kind`` is ``'interest'`` or ``'fee'``. Falls back to the BAS code
        in the chart when the company has not picked an account.
        """
        self.ensure_one()
        company = self.company_id
        account = (
            company.interest_account_id
            if kind == 'interest'
            else company.fee_account_id
        )
        if account:
            return account
        code = '8310' if kind == 'interest' else '3740'
        return self.env['account.account'].with_company(company).search(
            [('code', '=', code), ('deprecated', '=', False)], limit=1
        )

    def _reminder_is_business(self):
        """True when the invoice's customer is a business (näringsidkare).

        Lag (1981:739) 4 a § applies to debts between businesses. A private
        person (company_type == 'person' without an organisation number) is
        never charged the fee.
        """
        self.ensure_one()
        partner = self.partner_id
        if partner.is_company:
            return True
        if partner.company_registry:
            return True
        return bool(partner.vat)

    def _apply_reminder_charges(self, reminder_line):
        """Book interest and fee as separate invoice lines.

        Runs from the reminder flow, not from a compute: a compute must
        never create lines. Both charges are idempotent — the flags on the
        invoice stop a second run of the cron from booking them again.

        :return: dict of render context values for the reminder template.
        """
        self.ensure_one()
        charges = {
            'interest_amount': 0.0,
            'interest_rate': 0.0,
            'interest_days': 0,
            'fee_amount': 0.0,
            'new_total': self.amount_residual,
        }
        if self.state != 'posted' or self.move_type not in (
            'out_invoice', 'out_refund'
        ):
            return charges
        if self.payment_state in ('paid', 'in_payment'):
            return charges
        if not self.invoice_date_due:
            return charges

        company = self.company_id
        # Interest runs from the day after the due date to the reminder date.
        # A paid invoice is skipped above: interest is never charged on it.
        end_date = fields.Date.context_today(self)

        if reminder_line.charge_interest and not self.reminder_interest_charged:
            interest = self.env['l10n_se.due.reminder.interest'].compute(
                self.amount_residual, self.invoice_date_due, end_date, company
            )
            if interest.get('warning'):
                _logger.warning(
                    "Reminder interest on %s: %s", self.name,
                    interest['warning'],
                )
            amount = interest.get('amount', 0.0)
            if amount and amount >= (company.interest_minimum or 0.0):
                self._add_reminder_charge_line(
                    'interest', amount, interest.get('rate', 0.0),
                    interest.get('days', 0),
                )
                self.reminder_interest_snapshot = (
                    self.env['l10n_se.due.reminder.interest'].snapshot(interest)
                )
                self.reminder_interest_charged = True
                charges['interest_amount'] = amount
                charges['interest_rate'] = interest.get('rate', 0.0)
                charges['interest_days'] = interest.get('days', 0)

        if reminder_line.charge_fee and not self.reminder_fee_charged:
            if not self._reminder_is_business():
                _logger.warning(
                    "Late payment fee skipped on %s: %s is not a business "
                    "(Lag 1981:739 4 a §).",
                    self.name, self.partner_id.display_name,
                )
            else:
                fee_amount = company.fee_amount or 0.0
                if fee_amount:
                    self._add_reminder_charge_line('fee', fee_amount, 0.0, 0)
                    self.reminder_fee_snapshot = json.dumps({
                        'amount': fee_amount,
                        'basis': 'Lag (1981:739) 4 a §',
                    }, ensure_ascii=False)
                    self.reminder_fee_charged = True
                    charges['fee_amount'] = fee_amount

        if charges['interest_amount'] or charges['fee_amount']:
            charges['new_total'] = self.amount_residual
        return charges

    def _add_reminder_charge_line(self, kind, amount, rate, days):
        """Add one charge line to the invoice, VAT-free.

        Interest on arrears and the late payment fee are not VAT-liable
        turnover (ML 3 kap.), so the line carries no tax. The invoice's own
        product lines and their prices are left untouched.
        """
        self.ensure_one()
        account = self._reminder_charge_account(kind)
        if not account:
            _logger.warning(
                "No %s account for %s — the charge is not booked.",
                kind, self.company_id.name,
            )
            return self.env['account.move.line']
        if kind == 'interest':
            name = _('Interest on arrears')
        else:
            name = _('Late payment fee')
        # The invoice's own direction decides the sign: an out_invoice has
        # direction_sign -1, so its product lines carry a negative balance
        # (income on the credit side) and the charge must do the same. A
        # credit note turns it around. ``balance`` must be written
        # explicitly — on an invoice the computed balance is 0 until the
        # dynamic lines are synced, and the charge would then total nothing.
        balance = amount * self.direction_sign
        vals = {
            'move_id': self.id,
            'account_id': account.id,
            'name': name,
            'quantity': 1.0,
            'price_unit': amount,
            'display_type': 'product',
            'tax_ids': [(6, 0, [])],
            'balance': balance,
        }
        return self.env['account.move.line'].create(vals)

    def _get_reminder_responsible(self, reminder_line=None):
        self.ensure_one()

        # The mail template calls this without an argument, so the reminder
        # line is optional: without it, fall back to the invoice's own user
        # (activity default is 'salesperson' — the same answer).
        responsible_type = (
            reminder_line.activity_default_responsible_type
            if reminder_line else 'salesperson'
        )

        # Salesperson from invoice
        if responsible_type == 'salesperson' and self.invoice_user_id:
            return self.invoice_user_id

        # Account manager from partner
        if responsible_type == 'account_manager' and self.partner_id.user_id:
            return self.partner_id.user_id

        # Fallback to invoice user or current user
        return self.invoice_user_id or self.env.user

    def action_send_reminders(self):
        for move in self:
            if move.payment_state in ('paid', 'in_payment'):
                continue

            reminders = move.invoice_payment_term_id.payment_reminder_line_ids
            for reminder in reminders.sorted('delay'):
                reminder_date = move.invoice_date_due + timedelta(days=reminder.delay)
                if fields.Date.today() >= reminder_date:
                    if not move.last_reminder_id or reminder.delay > move.last_reminder_id.delay:
                        move._send_payment_reminder(reminder)
                        break

    @api.model
    def _cron_send_payment_reminders(self):
        today = fields.Date.today()

        # Find invoices that need reminders today
        invoices = self.search([
            ('move_type', 'in', ('out_invoice', 'out_refund')),
            ('state', '=', 'posted'),
            ('payment_state', 'in', ('not_paid', 'partial')),
            ('next_reminder_date', '=', today)
        ])

        for invoice in invoices:
            reminders = invoice.invoice_payment_term_id.payment_reminder_line_ids.filtered('auto_execute')
            for reminder in reminders.sorted('delay'):
                reminder_date = invoice.invoice_date_due + timedelta(days=reminder.delay)
                if reminder_date == today:
                    if not invoice.last_reminder_id or reminder.delay > invoice.last_reminder_id.delay:
                        try:
                            invoice._send_payment_reminder(reminder)
                        except Exception as e:
                            _logger.error(f"Failed to send reminder for {invoice.name}: {e}")
                        break

    def action_create_payment_plan(self):
        return {
            "type": "ir.actions.act_window",
            "res_model": "account.payment.plan",
            "context": {
                'default_account_move_id': self.id,
                'default_untaxed_amount': self.amount_untaxed,
            },
            "name": _("Payment Plan"),
            'view_mode': 'form',
            'view_id': self.env.ref('account_due_reminder.view_account_account_payment_plan_wizard_form').id,
            'target': 'new'
        }

    # def action_create_payment_plan(self):
    #     return {
    #         "type": "ir.actions.act_window",
    #         "res_model": "account.payment.plan",
    #         "domain": [('id', 'in', account_move_lines.move_id.ids)],
    #         "context": {"create": False, 'default_move_type': 'in_invoice'},
    #         "name": _("Vendor Bills"),
    #         'view_mode': 'list,form',
    #     }

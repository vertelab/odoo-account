# -*- coding: utf-8 -*-
# Copyright 2026 SFA / Vertel AB
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, fields, models
from odoo.tools import format_date


class AccountPaymentLine(models.Model):
    _inherit = "account.payment.line"

    # The line list shows the journal item as a clickable many2one. A click on
    # move_line_id opens the journal ITEM, which is not what the accountant
    # wants - this related field opens the journal ENTRY in one step.
    move_id = fields.Many2one(
        comodel_name="account.move",
        string="Journal Entry",
        related="move_line_id.move_id",
        store=False,
        readonly=True,
    )
    payment_state = fields.Selection(
        selection=[
            ("draft", "Draft"),
            ("confirmed", "Confirmed"),
            ("generated", "File Generated"),
            ("uploaded", "File Uploaded"),
            ("posted", "Booked - awaiting bank"),
            ("matched", "Matched with bank"),
            ("paid", "Paid"),
            ("cancelled", "Cancelled"),
        ],
        string="Status",
        compute="_compute_payment_state",
        store=False,
        help="Status of this specific payment line. 'Booked - awaiting bank' "
        "means the payment is posted but no bank transaction has been matched "
        "yet. 'Matched with bank' means the transaction is on the statement but "
        "the reconciliation is not finished. 'Paid' means every payment of the "
        "line is fully reconciled.",
    )
    actual_payment_date = fields.Date(
        string="Actual Payment Date",
        compute="_compute_actual_payment_date",
        store=False,
        help="The day the money actually left the bank account: the date of the "
        "matched bank transaction. As long as no bank transaction is matched, "
        "the journal date of the posted payment is shown, and before that the "
        "field is empty.",
    )

    date = fields.Date(
        string="Payment Date",
        help="The day the payment is executed by the bank. This date is sent as "
        "the requested execution date in the payment file. When the order is "
        "confirmed, the date is set from the order's 'Payment Date' option: an "
        "overdue bill gets today's date, so it is paid immediately, while a "
        "bill that is not yet due gets its due date.",
    )

    @api.depends(
        "state",
        "payment_ids",
        "payment_ids.state",
        "payment_ids.move_id.state",
        "payment_ids.is_matched",
        "payment_ids.is_reconciled",
    )
    def _compute_payment_state(self):
        for line in self:
            payments = line.payment_ids
            if not payments:
                # No payment yet: the order status is the line status.
                line.payment_state = (
                    line.state if line.state != "cancel" else "cancelled"
                )
                continue
            if any(pay.state in ("canceled", "rejected") for pay in payments):
                line.payment_state = "cancelled"
            elif all(pay.is_reconciled for pay in payments):
                # The money is reconciled against the bill.
                line.payment_state = "paid"
            elif all(pay.is_matched for pay in payments):
                # The bank transaction exists but the reconciliation is open.
                line.payment_state = "matched"
            elif any(pay.move_id.state == "posted" for pay in payments):
                # Posted but no bank transaction matched yet.
                line.payment_state = "posted"
            else:
                line.payment_state = "confirmed"

    @api.depends(
        "state",
        "payment_ids",
        "payment_ids.state",
        "payment_ids.is_matched",
        "payment_ids.move_id.state",
        "payment_ids.move_id.date",
    )
    def _compute_actual_payment_date(self):
        # The dependency goes through is_matched rather than through the
        # statement lines: reconciled_statement_line_ids is a non-searchable
        # compute, and Odoo refuses to recompute through it. is_matched flips
        # exactly when the bank transaction appears, which is the event that
        # matters here.
        for line in self:
            payments = line.payment_ids.filtered(
                lambda p: p.move_id.state == "posted"
            )
            statement_lines = payments.reconciled_statement_line_ids
            if statement_lines:
                # The real date: the day the transaction hit the bank account.
                line.actual_payment_date = max(statement_lines.mapped("date"))
            elif payments:
                # Booked but not matched against the bank statement yet.
                line.actual_payment_date = max(payments.mapped("move_id.date"))
            else:
                line.actual_payment_date = False

    def _search_actual_payment_date(self, operator, value):
        """Make the computed field searchable, as its dependency on the bank
        statement lines requires. Filtering on the field is done in Python over
        the candidate lines, which is fine for the size of a payment order."""
        if operator not in ("=", "!=", ">", ">=", "<", "<="):
            raise NotImplementedError(
                self.env._("Unsupported operator %(op)s on Actual Payment Date.", op=operator)
            )
        candidates = self.search([])
        matching = self.env["account.payment.line"]
        for line in candidates:
            date = line.actual_payment_date
            if date is False:
                continue
            if (
                (operator == "=" and date == value)
                or (operator == "!=" and date != value)
                or (operator == ">" and date > value)
                or (operator == ">=" and date >= value)
                or (operator == "<" and date < value)
                or (operator == "<=" and date <= value)
            ):
                matching |= line
        return [("id", "in", matching.ids)]

    def _get_payment_state_label(self):
        """Readable label, used in the tests and in list exports."""
        self.ensure_one()
        return dict(
            self._fields["payment_state"]._description_selection(self.env)
        ).get(self.payment_state, "")

    def format_actual_payment_date(self):
        """Localised date for the list, empty string when unknown."""
        self.ensure_one()
        if not self.actual_payment_date:
            return ""
        return format_date(self.env, self.actual_payment_date)

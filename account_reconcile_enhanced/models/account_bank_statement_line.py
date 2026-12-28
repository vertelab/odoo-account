# Copyright 2026 - Odoo Community Association (OCA)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging
from collections import Counter

from odoo import Command, models

_logger = logging.getLogger(__name__)


class AccountBankStatementLine(models.Model):
    _inherit = "account.bank.statement.line"

    def _get_epd_aml_values_list(self, line):
        """Return the ``aml_values`` consumed by the core early payment
        discount helper for a single counterpart line.

        The core helper ``_get_invoice_counterpart_amls_for_early_payment_discount``
        expects the *matched* amounts, i.e. the negated residual of the invoice
        line, exactly like the ``account_accountant`` widget does.
        """
        return [
            {
                "aml": line,
                "amount_currency": -line.amount_currency,
                "balance": -line.amount_residual,
            }
        ]

    def _get_epd_lines(self, line):
        """Build the early payment discount counterpart lines for ``line``.

        Returns a list of reconcile-data dicts (discount line + exchange
        difference line when relevant), or an empty list when the invoice is
        not eligible.
        """
        invoice = line.move_id
        transaction_currency = self.foreign_currency_id or self.currency_id
        if not invoice._is_eligible_for_early_payment_discount(
            transaction_currency, self.date
        ):
            return []

        aml_values_list = self._get_epd_aml_values_list(line)
        # The core helper subtracts every discount line it builds from
        # ``open_balance`` and books whatever is left on an exchange
        # difference line. To keep the entry balanced that remainder must be
        # zero, so ``open_balance`` has to be the discount amount itself --
        # not the invoice residual minus the discounted balance, which is the
        # paid amount and leaves a bogus exchange line behind.
        epd_values = self.env[
            "account.move"
        ]._get_invoice_counterpart_amls_for_early_payment_discount(
            aml_values_list,
            open_balance=0.0,
        )
        # Recompute the discount total from the produced lines and ask the
        # helper again with that exact amount, so no exchange difference is
        # generated.
        discount_balance = sum(
            vals.get("balance") or 0.0
            for key in ("base_lines", "tax_lines", "term_lines")
            for vals in epd_values[key]
        )
        if discount_balance:
            epd_values = self.env[
                "account.move"
            ]._get_invoice_counterpart_amls_for_early_payment_discount(
                aml_values_list,
                open_balance=discount_balance,
            )

        lines = []
        for values in epd_values.values():
            for vals in values:
                balance = vals.get("balance") or 0.0
                account = self.env["account.account"].browse(vals["account_id"])
                partner_id = vals.get("partner_id")
                lines.append(
                    {
                        "account_id": [account.id, account.display_name],
                        "name": vals.get("name"),
                        "partner_id": partner_id
                        and [
                            partner_id,
                            self.env["res.partner"].browse(partner_id).display_name,
                        ],
                        "currency_id": self.company_id.currency_id.id,
                        "line_currency_id": vals.get("currency_id"),
                        "currency_amount": vals.get("amount_currency"),
                        "balance": balance,
                        "debit": balance if balance > 0 else 0.0,
                        "credit": -balance if balance < 0 else 0.0,
                        "amount": balance,
                        "net_amount": balance,
                        "kind": "other",
                        "tax_ids": vals.get("tax_ids", []),
                        "tax_tag_ids": vals.get("tax_tag_ids", []),
                        "tax_repartition_line_id": vals.get("tax_repartition_line_id"),
                        "group_tax_id": vals.get("group_tax_id"),
                        "analytic_distribution": vals.get("analytic_distribution"),
                        # Tag the payload with its invoice so EPD lines from
                        # several invoice lines can be aggregated per invoice.
                        "epd_move_id": invoice.id,
                    }
                )
        return lines

    def _aggregate_epd_lines(self, epd_lines):
        """Aggregate EPD payload rows across invoice lines.

        ``_get_epd_lines`` runs once per matched invoice line, so an invoice
        with several EPD-eligible lines yields one discount row and one tax row
        *per line*. They must be combined into one row per (invoice, account,
        tax/repartition) so the reconciliation shows a single discount row and a
        single tax row for the whole invoice.
        """
        grouped = {}
        order = []

        def _hashable(value):
            # Odoo sometimes returns many2one values as [id, name] lists.
            if isinstance(value, (list, tuple)):
                return tuple(_hashable(v) for v in value)
            return value

        for line in epd_lines:
            key = (
                line.get("epd_move_id"),
                _hashable(line.get("account_id")),
                _hashable(line.get("tax_repartition_line_id")),
                _hashable(line.get("tax_ids")),
            )
            if key not in grouped:
                grouped[key] = dict(line)
                order.append(key)
                continue
            acc = grouped[key]
            for field in ("balance", "debit", "credit", "amount", "net_amount"):
                acc[field] = (acc.get(field) or 0.0) + (line.get(field) or 0.0)
        return [grouped[k] for k in order]

    def _get_reconcile_line(
        self,
        line,
        kind,
        is_counterpart=False,
        max_amount=False,
        from_unreconcile=False,
        move=False,
        is_reconciled=False,
        **kwargs,
    ):
        """Attach the early payment discount lines to the counterpart line.

        OCA's ``account_reconcile_model_oca`` already detects the early payment
        discount and uses the discounted amount to find a matching candidate,
        but that amount is lost afterwards: ``_get_reconcile_line`` always books
        the full residual, letting the discount and the exchange difference end
        up on separate manual entries instead of being part of the
        reconciliation.

        Mirror the ``account_accountant`` widget: keep the counterpart line at
        its full residual and let the core helper generate the discount lines
        that bring the entry back to balance.
        """
        epd_lines = []
        if is_counterpart and not from_unreconcile:
            # ``line`` may be an id or a recordset depending on the caller.
            line_record = (
                line
                if isinstance(line, models.BaseModel)
                else self.env["account.move.line"].browse(line)
            )
            if line_record.move_id:
                epd_lines = self._get_epd_lines(line_record)

        result = super()._get_reconcile_line(
            line,
            kind,
            is_counterpart=is_counterpart,
            # When an early payment discount applies, the counterpart must be
            # booked at its full residual: the discount line generated below
            # brings the entry back to balance. Capping the amount to the paid
            # one (max_amount) would leave the discount unbalanced.
            max_amount=False if epd_lines else max_amount,
            from_unreconcile=from_unreconcile,
            move=move,
            is_reconciled=is_reconciled,
            **kwargs,
        )
        if not epd_lines:
            return result

        # ``account_reconcile_oca`` wraps the result as
        # ``(reconcile_auxiliary_id, vals_list)`` while
        # ``account.reconcile.abstract`` returns a plain ``vals_list``.
        if isinstance(result, tuple):
            auxiliary_id, vals_list = result
        else:
            auxiliary_id, vals_list = None, result

        for vals in vals_list:
            if isinstance(vals, dict):
                vals["epd_lines"] = epd_lines

        return (auxiliary_id, vals_list) if auxiliary_id is not None else vals_list

    def _recompute_suspense_line(self, data, reconcile_auxiliary_id, manual_reference):
        """Expand the early payment discount payload into regular rows first.

        ``_get_reconcile_line`` keeps the discount under the ``epd_lines`` key
        of the counterpart row, and that row is booked at the invoice's full
        residual. ``_recompute_suspense_line`` only sums ``amount`` over the
        rows it receives, so the discount is invisible to it: the counterpart
        looks over-credited by the discount and the widget balances the entry
        with a bogus line on the journal's suspense account (usually a
        receivable/payable interim account).

        Turning the payload into ordinary ``other`` rows before the balance is
        computed makes the sum zero and leaves the discount on its own real
        accounts (gain/loss and the tax account).

        The payload rows may already be part of ``data`` as regular rows,
        depending on how the widget rebuilt it. Adding them again doubles the
        discount and leaves the entry unbalanced, so each payload row is only
        added when an equivalent row is not already present -- the same guard
        ``_reconcile_bank_line_edit`` uses.
        """
        present = Counter(
            (
                tuple(v.get("account_id") or ()),
                round(v.get("debit") or 0.0, 6),
                round(v.get("credit") or 0.0, 6),
            )
            for v in data
        )
        # Collect every EPD payload across the counterpart rows and aggregate
        # them per (invoice, account, tax/repartition) BEFORE expanding, so an
        # invoice with several EPD-eligible lines yields one discount row and
        # one tax row instead of one set per invoice line.
        all_epd = []
        base_rows = []
        for line_vals in data:
            if line_vals.get("kind") == "suspense":
                base_rows.append(line_vals)
                continue
            line_vals = dict(line_vals)
            all_epd.extend(line_vals.pop("epd_lines", None) or [])
            base_rows.append(line_vals)
        expanded = list(base_rows)
        for epd_line in self._aggregate_epd_lines(all_epd):
            key = (
                tuple(epd_line.get("account_id") or ()),
                round(epd_line.get("debit") or 0.0, 6),
                round(epd_line.get("credit") or 0.0, 6),
            )
            if present[key] > 0:
                # Already sent as a regular row; adding it would double it.
                present[key] -= 1
                continue
            epd_line = dict(epd_line)
            epd_line["kind"] = "other"
            epd_line["counterpart_line_ids"] = None
            expanded.append(epd_line)
        return super()._recompute_suspense_line(
            expanded, reconcile_auxiliary_id, manual_reference
        )

    def _reconcile_bank_line_edit(self, data):
        """Make sure the early payment discount lines are created once.

        ``_get_reconcile_line`` attaches the discount lines under the
        ``epd_lines`` key on the counterpart row, so the widget can display
        them. Depending on how the widget rebuilt ``data``, those lines reach
        this method either as regular rows of ``data`` *and* as the payload, or
        only as the payload.

        Injecting the payload unconditionally doubles the discount and leaves
        the entry unbalanced, while dropping it unconditionally loses the
        discount. Each payload row is therefore only added when an equivalent
        row is not already part of ``data``.
        """
        present = Counter(
            (
                tuple(v.get("account_id") or ()),
                round(v.get("debit") or 0.0, 6),
                round(v.get("credit") or 0.0, 6),
            )
            for v in data
        )
        prepared = []
        all_epd = []
        for line_vals in data:
            line_vals = dict(line_vals)
            all_epd.extend(line_vals.pop("epd_lines", None) or [])
            prepared.append(line_vals)
        for epd_line in self._aggregate_epd_lines(all_epd):
            key = (
                tuple(epd_line.get("account_id") or ()),
                round(epd_line.get("debit") or 0.0, 6),
                round(epd_line.get("credit") or 0.0, 6),
            )
            if present[key] > 0:
                # Already sent as a regular row; adding it would double it.
                present[key] -= 1
                continue
            prepared.append(epd_line)
        result = super()._reconcile_bank_line_edit(prepared)
        self._vat_settle_if_1630(prepared)
        return result

    def _reconcile_bank_line_keep(self, data):
        result = super()._reconcile_bank_line_keep(data)
        self._vat_settle_if_1630(data)
        return result

    def _vat_settle_if_1630(self, data):
        """Move the VAT debt 2650 -> 1630 when a bank line is reconciled
        against the tax account 1630 (Skattekonto).

        Swedish bookkeeping: the VAT debt sits on 2650 (Redovisningskonto för
        moms) until it is paid; 1630 must be reconciled against 1930 (bank).
        When the reconciliation hits account 1630 we create the 2650 -> 1630
        transfer (idempotent, linked to the VAT declaration) so the 1630 debt
        is offset by the bank payment.
        """
        if "account.vat.declaration" not in self.env:
            return
        account_ids = []
        for line_vals in data:
            account = line_vals.get("account_id")
            if account and isinstance(account, (list, tuple)) and account[0]:
                account_ids.append(account[0])
        if not account_ids:
            return
        tax_account = self.env["account.account"].search(
            [
                ("company_ids", "in", [self.company_id.id]),
                ("code", "=", "1630"),
            ],
            limit=1,
        )
        if not tax_account or tax_account.id not in account_ids:
            return
        declaration = self._vat_declaration_for_reconcile(data, tax_account)
        if not declaration:
            return
        if not declaration.skattekonto_move_id:
            declaration._create_tax_account_transfer()
        transfer = declaration.skattekonto_move_id
        if transfer:
            self._vat_reconcile_settlement(declaration, transfer)

    def _vat_declaration_for_reconcile(self, data, tax_account):
        """Find the VAT declaration whose 1630 transfer line was reconciled.

        Two flows exist:
        * new flow (after T/10931 follow-up): the transfer is created when the
          bank line is reconciled against 1630, so the declaration still has no
          ``skattekonto_move_id`` and is found by that (plus an outstanding
          VAT amount);
        * old flow: the transfer already existed at declaration time, so it is
          found via the reconciled counterpart line on 1630
          (``move_id.vat_declaration_id``).
        """
        counterpart_ids = []
        for line_vals in data:
            counterpart_ids += line_vals.get("counterpart_line_ids") or []
        if counterpart_ids:
            lines = self.env["account.move.line"].browse(counterpart_ids).exists()
            for line in lines.filtered(lambda l: l.account_id == tax_account):
                decl = line.move_id.vat_declaration_id
                if decl:
                    return decl
        declarations = self.env["account.vat.declaration"].search(
            [
                ("company_id", "=", self.company_id.id),
                ("skattekonto_move_id", "=", False),
                ("state", "in", ["confirmed", "done"]),
            ],
            order="date_stop desc",
        )
        # ``vat_momsbetala`` is a non-stored computed field, so filter in Python.
        declarations = declarations.filtered(lambda d: d.vat_momsbetala)
        if not declarations:
            return declarations
        # Match on the amount being reconciled. Taking the newest declaration
        # outright (``[:1]``) booked the transfer against whichever period was
        # last declared, e.g. a May payment against October's 211 611 instead
        # of May's 384 589 -- the 1630 debt and the payment then no longer
        # cancel out. ``_create_tax_account_transfer`` rounds to whole kronor,
        # so compare the rounded amounts.
        amount = 0.0
        for line_vals in data:
            account = line_vals.get("account_id")
            if account and isinstance(account, (list, tuple)) and account[0] == tax_account.id:
                amount += abs(line_vals.get("debit") or 0.0)
                amount += abs(line_vals.get("credit") or 0.0)
        if self.company_id.currency_id.is_zero(amount):
            return declarations[:1]
        rounded = round(amount)
        matched = declarations.filtered(
            lambda d: round(d.vat_momsbetala) == rounded
        )
        if matched:
            return matched[:1]
        # No declaration with that amount (e.g. the payment covers several
        # periods). Fall back to the newest one so the old behaviour is kept.
        _logger.warning(
            "No VAT declaration for the reconciled amount %s on account 1630; "
            "falling back to the newest declaration with VAT to pay (%s, %s).",
            amount,
            declarations[0].name,
            declarations[0].vat_momsbetala,
        )
        return declarations[:1]

    def _vat_reconcile_settlement(self, declaration, transfer):
        """Reconcile the two sides of the VAT settlement.

        The VAT payment settles on two accounts, so Odoo needs two
        reconciliations (one per account):

        * **1630 (Skattekonto)**: the bank payment's 1630 debit against the
          2650 -> 1630 transfer's 1630 credit.
        * **2650 (Redovisningskonto för moms)**: the transfer's 2650 debit
          against the declaration's 2650 credit. The rounding difference from
          rounding the VAT to whole kronor (the transfer is rounded, the
          declaration keeps the öre) is booked against 3740 (öresavrundning)
          and reconciled so 2650 closes at zero.
        """
        AML = self.env["account.move.line"]
        tax_account = self.env["account.account"].search(
            [
                ("company_ids", "in", [self.company_id.id]),
                ("code", "=", "1630"),
            ],
            limit=1,
        )
        moms_account = self.env["account.account"].search(
            [
                ("company_ids", "in", [self.company_id.id]),
                ("code", "=", "2650"),
            ],
            limit=1,
        )

        # 1630: bank payment (debit) <-> transfer (credit)
        if tax_account:
            bank_1630 = self.move_id.line_ids.filtered(
                lambda l: l.account_id == tax_account and not l.reconciled
            )
            transfer_1630 = transfer.line_ids.filtered(
                lambda l: l.account_id == tax_account and not l.reconciled
            )
            if bank_1630 and transfer_1630:
                (bank_1630 | transfer_1630).reconcile()

        # 2650: transfer (debit) <-> declaration (credit), + öresavrundning
        if moms_account:
            transfer_2650 = transfer.line_ids.filtered(
                lambda l: l.account_id == moms_account and not l.reconciled
            )
            declaration_2650 = self.env["account.move.line"].search(
                [
                    ("move_id", "=", declaration.move_id.id),
                    ("account_id", "=", moms_account.id),
                    ("reconciled", "=", False),
                ]
            )
            if transfer_2650 and declaration_2650:
                diff = sum(transfer_2650.mapped("balance")) + sum(
                    declaration_2650.mapped("balance")
                )
                rounding = []
                if not self.company_id.currency_id.is_zero(diff):
                    rounding_move = self._vat_create_rounding_move(
                        -diff, moms_account, declaration
                    )
                    rounding = rounding_move.line_ids.filtered(
                        lambda l: l.account_id == moms_account
                    )
                (transfer_2650 | declaration_2650 | rounding).reconcile()

    def _vat_create_rounding_move(self, amount, moms_account, declaration):
        """Book the öre difference of the rounded VAT transfer against 3740."""
        rounding_account = self.env["account.account"].search(
            [("company_ids", "in", [self.company_id.id]), ("code", "=", "3740")],
            limit=1,
        )
        momsskuld_journal = self.env["account.journal"].search(
            [
                ("company_id", "=", self.company_id.id),
                ("code", "=", "MOMS"),
                ("type", "=", "general"),
            ],
            limit=1,
        )
        if not rounding_account or not momsskuld_journal:
            return self.env["account.move"]
        skv_partner = self.env.ref(
            "l10n_se_tax_report.res_partner-SKV", raise_if_not_found=False
        )
        debit = amount if amount > 0 else 0.0
        credit = -amount if amount < 0 else 0.0
        move = self.env["account.move"].create(
            {
                "journal_id": momsskuld_journal.id,
                "date": declaration.date_stop or self.date,
                "ref": "Oresavrundning moms %s" % (declaration.name or ""),
                "partner_id": skv_partner.id if skv_partner else False,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Oresavrundning moms",
                            "account_id": rounding_account.id,
                            "partner_id": skv_partner.id if skv_partner else False,
                            "debit": credit,
                            "credit": debit,
                        },
                    ),
                    (
                        0,
                        0,
                        {
                            "name": "Oresavrundning moms",
                            "account_id": moms_account.id,
                            "partner_id": skv_partner.id if skv_partner else False,
                            "debit": debit,
                            "credit": credit,
                        },
                    ),
                ],
            }
        )
        move.action_post()
        return move

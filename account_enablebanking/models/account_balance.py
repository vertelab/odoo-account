"""Bank balance on the shared account.balance model.

The model comes from account_fiscal_year_mis and already carries the fiscal
year closing balances (account_id, debit, credit, balance, date). Reusing it
keeps ONE balance concept in the database, so a bank balance and a book
balance for the same period can be searched together.

A bank balance is not a debit/credit pair on an account — it is a snapshot of
what the bank said the account held. So the fields added here describe the
snapshot: which balance type the bank reported, the bank's own reference date,
and how it was obtained (bank, or our own backwards calculation).
"""

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class AccountBalance(models.Model):
    _inherit = "account.balance"

    # A bank balance has no accounting account and no fiscal-year closing —
    # it is a snapshot of what the bank said the journal held. The base model
    # requires both fields because the closing balances always have them, so
    # they are relaxed here and guarded by a constraint instead.
    account_id = fields.Many2one(required=False)
    fiscalyear_id = fields.Many2one(required=False)

    @api.constrains("account_id", "fiscalyear_id", "enable_banking_source")
    def _check_account_and_fiscalyear(self):
        for balance in self:
            if balance.enable_banking_source:
                continue
            if not balance.account_id or not balance.fiscalyear_id:
                raise ValidationError(
                    _(
                        "A closing balance needs both an account and a fiscal "
                        "year (%s).", balance.display_name,
                    )
                )

    @api.model_create_multi
    def create(self, vals_list):
        # @api.constrains only runs when one of its fields is in the written
        # values. A closing balance created without account_id/fiscalyear in
        # vals would slip past the check, so it is verified here too.
        records = super().create(vals_list)
        records._check_account_and_fiscalyear()
        return records

    # How this balance was obtained. 'bank' = the amount the bank reported,
    # 'computed' = our own backwards calculation of the opening balance.
    enable_banking_source = fields.Selection(
        selection=[
            ("bank", "Bank"),
            ("computed", "Computed"),
        ],
        string="Source",
        help="Where this balance came from. Bank = reported by Enable Banking. "
             "Computed = calculated backwards from a closing balance and the "
             "transactions of the period.",
    )
    # ISO20022 balance type as reported by the bank: CLBD (closing booked),
    # OPBD (opening booked), CLAV/ITAV (available), ITBD (interim booked), …
    enable_banking_balance_type = fields.Char(
        string="Bank Balance Type",
        help="ISO20022 balance type from Enable Banking: CLBD, OPBD, CLAV, "
             "ITAV, ITBD, PRCD, XPCD, VALU, FWAV, …",
    )
    enable_banking_reference_date = fields.Date(
        string="Bank Reference Date",
        help="The date the balance refers to, as reported by the bank. NOT "
             "the date the balance was fetched.",
    )
    enable_banking_last_committed_transaction = fields.Char(
        string="Last Committed Transaction",
        help="Entry reference of the last transaction that contributes to "
             "this balance. Used to detect a hole in the transaction history.",
    )
    enable_banking_journal_id = fields.Many2one(
        "account.journal",
        string="Bank Journal",
        ondelete="set null",
        index=True,
        help="The bank journal this balance belongs to.",
    )
    enable_banking_account_uuid = fields.Char(
        string="Enable Banking Account UUID",
        help="The session-scoped account uid the balance was read from.",
    )

    def _enable_banking_is_bank_balance(self):
        """True when this row is a bank balance rather than a closing balance."""
        self.ensure_one()
        return bool(self.enable_banking_source)

    def _enable_banking_compute_opening(self):
        """Derive the opening balance backwards from the closing balance.

        The bank cannot give a historical balance per requested date, so the
        opening balance is calculated: closing balance minus the transactions
        of the period. Returns a new account.balance row with
        source='computed' — it is our calculation, not a figure the bank gave.
        """
        self.ensure_one()
        if not self.enable_banking_source:
            raise UserError(
                _("Only a bank balance can be used to derive an opening balance.")
            )
        journal = self.enable_banking_journal_id
        if not journal:
            raise UserError(_("The balance has no bank journal."))
        closing = self.balance
        # Sum the statement lines in the same period: the transactions the
        # bank has reported for it.
        lines = self.env["account.bank.statement.line"].search(
            [
                ("journal_id", "=", journal.id),
                ("date", ">=", self._enable_banking_period_start()),
                ("date", "<=", self.enable_banking_reference_date),
            ]
        )
        movement = sum(lines.mapped("amount"))
        opening = closing - movement
        return self.create(
            {
                "enable_banking_source": "computed",
                "enable_banking_balance_type": "OPBD",
                "enable_banking_reference_date": self._enable_banking_period_start(),
                "enable_banking_journal_id": journal.id,
                "enable_banking_account_uuid": self.enable_banking_account_uuid,
                "debit": opening if opening >= 0 else 0.0,
                "credit": -opening if opening < 0 else 0.0,
                "currency_id": self.currency_id.id,
                "date": self._enable_banking_period_start(),
                "company_id": self.company_id.id,
            }
        )

    def _enable_banking_period_start(self):
        """First day of the month the balance's reference date belongs to."""
        self.ensure_one()
        reference = self.enable_banking_reference_date or self.date
        if not reference:
            return False
        return reference.replace(day=1)

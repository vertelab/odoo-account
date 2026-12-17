import logging

from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)




class ResPartnerBank(models.Model):
    _name = "res.partner.bank"
    _inherit = ["res.partner.bank", "enable.banking.api.mixin"]

    account_uuid = fields.Char(
        string="Account UUID",
        help="Enable Banking account identifier, filled in by Sync Accounts.",
    )
    enable_banking_api_partner_id = fields.Many2one(
        "res.partner",
        string="Enable Banking API Account",
        domain=[("is_enable_banking_api", "=", True)],
        help="Leave empty to inherit from the bank, then from the company.",
    )

    def _journal_code(self):
        """Build a unique, valid journal code from the account number.

        The old code used the first five characters of the account number,
        which collides between accounts sharing a prefix and can contain
        characters Odoo rejects for a journal code.
        """
        self.ensure_one()
        digits = "".join(ch for ch in (self.acc_number or "") if ch.isalnum()).upper()
        base = (digits[:5] or "BNK").ljust(5, "0")
        Journal = self.env["account.journal"].with_context(active_test=False)
        code, suffix = base, 1
        while Journal.search_count([("code", "=", code)]):
            suffix += 1
            code = f"{base[:4]}{suffix}"[:5]
            if suffix > 99:
                raise UserError(
                    _("Could not build a unique journal code for %s.", self.acc_number)
                )
        return code

    def _journal_code_for_batch(self, accounts):
        """Assign unique journal codes for several accounts at once.

        _journal_code() only looks at what is already in the database, so two
        accounts created in the same transaction get the same code. This
        variant reserves codes as it goes.
        """
        Journal = self.env["account.journal"].with_context(active_test=False)
        taken = set(Journal.search([]).mapped("code"))
        codes = {}
        for account in accounts:
            digits = "".join(
                ch for ch in (account.acc_number or "") if ch.isalnum()
            ).upper()
            base = (digits[:5] or "BNK").ljust(5, "0")
            code, suffix = base, 1
            while code in taken:
                suffix += 1
                code = f"{base[:4]}{suffix}"[:5]
            taken.add(code)
            codes[account.id] = code
        return codes

    def action_create_account_journal(self):
        self.ensure_one()
        Journal = self.env["account.journal"]
        journal = Journal.search([("bank_account_id", "=", self.id)], limit=1)
        if journal:
            return {
                "type": "ir.actions.act_window",
                "res_model": "account.journal",
                "res_id": journal.id,
                "view_mode": "form",
                "target": "current",
            }
        code = self._journal_code()
        journal = Journal.create(
            {
                "name": self.acc_number or code,
                "code": code,
                "type": "bank",
                "bank_account_id": self.id,
                "currency_id": self.currency_id.id or self.env.company.currency_id.id,
            }
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": "account.journal",
            "res_id": journal.id,
            "view_mode": "form",
            "target": "current",
        }

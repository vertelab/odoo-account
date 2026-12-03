import logging

from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)


# #if VERSION <= "19.0"
# res.bank togs bort i Odoo 20 — modellen finns inte i base. Allt som rör
# banknivån (Authorize Bank, api_contact_integration) gäller därför bara <= 19.0;
# på 20.0 sätts API-kontot direkt på res.partner.bank.
class ResBank(models.Model):
    _inherit = "res.bank"

    api_contact_integration = fields.Many2one(
        "res.partner",
        string="API Contact Integration",
        domain=[("is_enable_banking_api", "=", True)],
        help="Contact holding the Enable Banking credentials used for this bank.",
    )
    # Kept as an alias so the resolution mixin can look the field up by name
    # on both res.bank and res.partner.bank.
    enable_banking_api_partner_id = fields.Many2one(
        "res.partner",
        string="Enable Banking API Account",
        compute="_compute_enable_banking_api_partner_id",
        store=True,
        readonly=False,
        domain=[("is_enable_banking_api", "=", True)],
    )

    @api.depends("api_contact_integration")
    def _compute_enable_banking_api_partner_id(self):
        for bank in self:
            bank.enable_banking_api_partner_id = bank.api_contact_integration

    def _enable_banking_api_partner(self):
        """Resolve the API partner for a bank (bank field, else company)."""
        self.ensure_one()
        if self.api_contact_integration:
            return self.api_contact_integration
        return self.env["enable.banking.api.mixin"]._enable_banking_api_partner()

    def action_authorize_bank(self):
        self.ensure_one()
        if not self.country:
            raise ValidationError(_("Set a country for the bank"))
        partner_id = self._enable_banking_api_partner()
        auth_data = partner_id.action_sync_transactions_with_enable_banking(self)
        if auth_data.get("url"):
            return {
                "type": "ir.actions.act_url",
                "url": auth_data.get("url"),
                "target": "self",
            }
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": auth_data.get("error") or _("Enable Banking"),
                "message": auth_data.get("message") or _("Authorization failed."),
                "type": "warning",
                "sticky": False,
            },
        }


# #endif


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

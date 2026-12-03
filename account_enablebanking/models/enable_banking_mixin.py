# -*- coding: utf-8 -*-
# Copyright (C) 2026- Vertel Sverige AB
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging

from odoo import api, models, fields, _
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class EnableBankingApiMixin(models.AbstractModel):
    """Single source of truth for "which res.partner holds the API credentials".

    The credentials live on res.partner (is_enable_banking_api + url,
    application id, redirect url and private key). Everything that talks to
    Enable Banking — journal, transaction wizard, payment, bank record — must
    resolve the API partner the same way, otherwise the chain breaks silently.

    Resolution order, most specific first:

        1. res.partner.bank.enable_banking_api_partner_id  (explicit override)
        2. res.bank.enable_banking_api_partner_id          (bank level)
        3. the company partner, if it is flagged as an API partner
        4. the single flagged partner in the database
        5. the single flagged partner of the current company

    Step 3-5 exist because the original design required the user to set
    `api_contact_integration` on every res.bank before anything worked. That
    field is gone in Odoo 20 (res.bank was removed), so a fallback is needed
    for the module to be usable at all.
    """

    _name = "enable.banking.api.mixin"
    _description = "Enable Banking API Credentials Resolution"

    @api.model
    def _enable_banking_api_partner(self):
        """Return the res.partner holding the API credentials.

        Usable both as a record method (res.partner.bank, res.bank, …) and
        directly on the mixin as a fallback when there is no record to ask —
        hence @api.model and no ensure_one().

        :raises ValidationError: when no API partner can be determined.
        """
        Partner = self.env["res.partner"]

        # 1. explicit override on the bank account
        account = self.env["res.partner.bank"]
        if len(self) == 1:
            if self._name == "res.partner.bank":
                account = self
            elif "bank_account_id" in self._fields and self.bank_account_id:
                account = self.bank_account_id
        if account and account.enable_banking_api_partner_id:
            return account.enable_banking_api_partner_id

        # 2. bank level (res.bank exists up to 19.0 only)
        bank = False
        if len(self) == 1:
            if self._name == "res.bank":
                bank = self
            elif "bank_id" in self._fields:
                bank = self.bank_id
        if bank and "enable_banking_api_partner_id" in bank._fields:
            if bank.enable_banking_api_partner_id:
                return bank.enable_banking_api_partner_id

        # 3. the company partner, when flagged
        company = self.env.company
        if company.partner_id.is_enable_banking_api:
            return company.partner_id

        # 4. exactly one flagged partner in the database
        candidates = Partner.search([("is_enable_banking_api", "=", True)])
        if len(candidates) == 1:
            return candidates
        if len(candidates) > 1:
            own = candidates.filtered(lambda p: p == company.partner_id)
            if len(own) == 1:
                return own
            raise ValidationError(
                _(
                    "Several partners are flagged as Enable Banking API accounts "
                    "(%(names)s). Set 'API Contact Integration' on the bank, or "
                    "'Enable Banking API Account' on the bank account, to pick one.",
                    names=", ".join(candidates.mapped("display_name")),
                )
            )

        raise ValidationError(
            _(
                "No Enable Banking API account found. Open a contact, tick "
                "'Enable Enablebanking API' and fill in API URL, Application ID, "
                "Redirect URL and the private key (.pem)."
            )
        )

    def _enable_banking_essentials(self):
        """Return (api_url, private_key, application_id, headers)."""
        return self._enable_banking_api_partner().request_essentials()

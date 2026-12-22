# -*- coding: utf-8 -*-
# Copyright (C) 2026- Vertel Sverige AB
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging

from odoo import api, models, _
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class EnableBankingApiMixin(models.AbstractModel):
    """Single source of truth for "which company holds the API credentials".

    The credentials live on res.company (url, application id, redirect url
    and private key). Everything that talks to Enable Banking — journal,
    transaction wizard, payment, bank record — must resolve the company the
    same way, otherwise the chain breaks silently.

    Resolution order, most specific first:

        1. the record's own company, when it has credentials
        2. the current company, when it has credentials

    The partner-based lookup (a flagged contact, per-bank contact override) is
    gone: the credentials are a company setting, so the company that owns the
    record is the only answer that makes sense. Two companies in one database
    each have their own set.
    """

    _name = "enable.banking.api.mixin"
    _description = "Enable Banking API Credentials Resolution"

    @api.model
    def _enable_banking_company(self):
        """Return the res.company whose credentials should be used.

        Usable both as a record method (res.partner.bank, res.bank, …) and
        directly on the mixin as a fallback when there is no record to ask —
        hence @api.model and no ensure_one().

        :raises ValidationError: when no company with credentials is found.
        """
        companies = self.env["res.company"]
        if len(self) == 1:
            company = self.company_id if "company_id" in self._fields else False
            if company and company.enable_banking_application_id:
                return company
        current = self.env.company
        if current and current.enable_banking_application_id:
            return current
        raise ValidationError(
            _(
                "No Enable Banking API credentials found. Open the company "
                "settings, fill in API URL, Application ID, Redirect URL and "
                "the private key (.pem) on the Enable Banking tab."
            )
        )

    def _enable_banking_essentials(self):
        """Return (api_url, private_key, application_id, headers)."""
        return self._enable_banking_company().request_essentials()

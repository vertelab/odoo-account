"""Manual transaction fetch.

Lets an accountant pull transactions without waiting for the schedule. Two
ways to pick the period:

  * fiscal year periods (months) — tick the ones to fetch
  * a free date range (from/to)

Each selected period is fetched and committed on its own, so a failure in one
month does not roll back the others.
"""

import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class EnableBankingManualSync(models.TransientModel):
    _name = "enable.banking.manual.sync"
    _description = "Enable Banking Manual Sync"

    journal_id = fields.Many2one(
        "account.journal",
        string="Journal",
        required=True,
        domain=[("type", "=", "bank")],
    )
    mode = fields.Selection(
        selection=[
            ("periods", "Fiscal Year Periods"),
            ("range", "Date Range"),
        ],
        string="Fetch By",
        required=True,
        default="periods",
    )
    period_ids = fields.Many2many(
        "account.period",
        string="Periods",
        domain="[('company_id', '=', company_id), ('special', '=', False)]",
        help="Tick the fiscal year periods (months) to fetch.",
    )
    date_from = fields.Date(string="From")
    date_to = fields.Date(string="To")
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        related="journal_id.company_id",
    )

    @api.constrains("mode", "period_ids", "date_from", "date_to")
    def _check_selection(self):
        for wizard in self:
            if wizard.mode == "periods" and not wizard.period_ids:
                raise UserError(_("Tick at least one period to fetch."))
            if wizard.mode == "range":
                if not wizard.date_from or not wizard.date_to:
                    raise UserError(_("Set both a from and a to date."))
                if wizard.date_to < wizard.date_from:
                    raise UserError(
                        _("The end date is before the start date (%s - %s).",
                          wizard.date_from, wizard.date_to)
                    )

    def action_fetch(self):
        """Fetch the selected periods (or the date range)."""
        self.ensure_one()
        journal = self.journal_id
        if not journal.bank_account_id or not journal.bank_account_id.account_uuid:
            raise UserError(
                _(
                    "The journal %(journal)s has no Enable Banking account "
                    "linked. Run Sync Accounts on the bank first.",
                    journal=journal.display_name,
                )
            )
        Wizard = self.env["enable.banking.transaction.wizard"]
        if self.mode == "periods":
            windows = [
                (period.date_start, period.date_stop)
                for period in self.period_ids.sorted(lambda p: p.date_start)
            ]
        else:
            windows = [(self.date_from, self.date_to)]

        fetched = 0
        for date_from, date_to in windows:
            # One fetch per window: each is its own transaction, so a failure
            # in one month does not roll back the others.
            Wizard.create(
                {
                    "journal_id": journal.id,
                    "account_uuid": journal.bank_account_id.account_uuid,
                    "date_from": date_from,
                    "date_to": date_to,
                }
            ).action_sync_transactions()
            fetched += 1
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Enable Banking"),
                "message": _("%(count)s period(s) fetched.", count=fetched),
                "type": "success",
                "sticky": False,
            },
        }

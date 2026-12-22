"""Sync queue — one row per (journal, period) that has to be fetched.

The backfill walks the fiscal year month by month. Each month is one row here,
so the state of the backfill survives a restart: done months are done, and the
next run picks up the first pending one. A cron run touches exactly one row,
which means the commit happens naturally when the run ends — no cr.commit()
inside a loop (Odoo's transaction model does not allow that).
"""

import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class EnableBankingSync(models.Model):
    _name = "enable.banking.sync"
    _description = "Enable Banking Sync Queue"
    _order = "date_start, id"

    journal_id = fields.Many2one(
        "account.journal",
        string="Journal",
        required=True,
        ondelete="cascade",
        index=True,
    )
    period_id = fields.Many2one(
        "account.period",
        string="Period",
        ondelete="set null",
        index=True,
    )
    date_start = fields.Date(string="From", required=True)
    date_stop = fields.Date(string="To", required=True)
    state = fields.Selection(
        selection=[
            ("pending", "Pending"),
            ("done", "Done"),
            ("error", "Error"),
        ],
        string="Status",
        default="pending",
        required=True,
        index=True,
    )
    error_message = fields.Char(string="Error", readonly=True)
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        related="journal_id.company_id",
        store=True,
    )

    @api.constrains("date_start", "date_stop")
    def _check_dates(self):
        for sync in self:
            if sync.date_start and sync.date_stop and sync.date_stop < sync.date_start:
                raise UserError(
                    _(
                        "The sync period ends before it starts (%s - %s).",
                        sync.date_start, sync.date_stop,
                    )
                )

    def action_retry(self):
        """Put a failed row back in the queue."""
        self.write({"state": "pending", "error_message": False})

    def action_fetch(self):
        """Fetch this period's transactions and mark the row done.

        Raises when the bank answers with an error — the caller (the cron)
        turns that into state='error' so a failed month does not get skipped.
        """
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
        # account_uuid is session-scoped: read it from the bank account every
        # run, never store it in the queue.
        self.env["enable.banking.transaction.wizard"].create(
            {
                "journal_id": journal.id,
                "account_uuid": journal.bank_account_id.account_uuid,
                "date_from": self.date_start,
                "date_to": self.date_stop,
            }
        ).with_context({"_cron_task": True}).action_sync_transactions()
        self.write({"state": "done", "error_message": False})

    @api.model
    def _enable_banking_queue_periods(self, journal, date_from=None):
        """Queue one row per fiscal year period, from date_from to today.

        The periods come from account.period (the fiscal year months), not
        from rolling 30-day windows: the fiscal year can start in any month
        and the periods are already there. Opening/closing special periods are
        skipped — they are not months of transactions.
        """
        today = fields.Date.context_today(self)
        if date_from is None:
            date_from = journal._compute_starting_fiscal_year_date()
        periods = self.env["account.period"].search(
            [
                ("company_id", "=", journal.company_id.id),
                ("date_start", "<=", today),
                ("date_stop", ">=", date_from),
                ("special", "=", False),
            ],
            order="date_start",
        )
        existing = self.search([("journal_id", "=", journal.id)]).period_id
        rows = []
        for period in periods:
            if period in existing:
                continue
            rows.append(
                {
                    "journal_id": journal.id,
                    "period_id": period.id,
                    "date_start": period.date_start,
                    "date_stop": min(period.date_stop, today),
                }
            )
        return self.create(rows) if rows else self.browse()

    @api.model
    def _cron_fetch_next_period(self):
        """Fetch the first pending period, one per cron run.

        One row per run is what makes the commit happen: the run ends and
        Odoo commits the transaction. A loop over all months in one run would
        lose everything on an error, and cr.commit() mid-loop is not allowed.
        """
        sync = self.search([("state", "=", "pending")], order="date_start, id", limit=1)
        if not sync:
            # Nothing left to do — switch the backfill cron off.
            cron = self.env.ref(
                "account_enablebanking.enable_banking_backfill",
                raise_if_not_found=False,
            )
            if cron and cron.active:
                cron.active = False
                _logger.info("Enable Banking backfill done; cron switched off")
            return
        try:
            sync.action_fetch()
        except Exception as err:
            sync.write({"state": "error", "error_message": str(err)[:500]})
            _logger.exception(
                "Enable Banking backfill failed for %s (%s - %s)",
                sync.journal_id.display_name,
                sync.date_start,
                sync.date_stop,
            )

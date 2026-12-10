"""Period Close Wizard — with optional hash-locking and bypass-journal support."""

import logging

from odoo import _, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class AccountPeriodClose(models.TransientModel):
    _name = "account.period.close"
    _description = "Close Period"

    sure = fields.Boolean(string="I understand the consequences", default=False)
    force_all_journals = fields.Boolean(
        string="Close all journals anyway",
        help="Close the period even when a journal has a later closing date. "
             "That journal is then closed ahead of its schedule.",
    )

    def data_save(self):
        """Close the selected period(s)."""
        active_ids = self.env.context.get("active_ids", [])
        if not active_ids:
            raise UserError(_("No periods selected."))

        periods = self.env["account.period"].browse(active_ids)

        for period in periods:
            if period.state == "done":
                continue

            if period.fiscalyear_id and period.fiscalyear_id.state == "done":
                raise UserError(
                    _("Cannot close period '%(period)s': fiscal year '%(fy)s' is already closed.",
                      period=period.name, fy=period.fiscalyear_id.name)
                )

            # A journal with a later closing date is not due yet. Closing the
            # period would make that date meaningless, so refuse unless the
            # user explicitly forces it.
            today = fields.Date.context_today(self)
            later = period.account_period_journal_ids.filtered(
                lambda line: line.closing_date and line.closing_date > today
            )
            if later and not self.force_all_journals:
                raise UserError(
                    _("Cannot close period '%(period)s': journal(s) %(journals)s "
                      "close later (%(dates)s). Tick 'Close all journals anyway' "
                      "to close them ahead of schedule.",
                      period=period.name,
                      journals=", ".join(later.mapped("journal_id.name")),
                      dates=", ".join(str(d) for d in later.mapped("closing_date")))
                )
            if self.force_all_journals:
                later.write({"state": "done"})

            period.state = "done"
            period.fiscalyear_id._set_state()
            _logger.info("Period '%s' closed", period.name)

        return {"type": "ir.actions.act_window_close"}


class CloseAccountPeriodJournal(models.TransientModel):
    _name = "close.account.period.journal"
    _description = "Close Period Journal"

    sure = fields.Boolean(string="I understand the consequences", default=False)

    def data_save(self):
        """Close the selected period journal entries."""
        active_ids = self.env.context.get("active_ids", [])
        if active_ids:
            journals = self.env["account.period.journal"].browse(active_ids)
            for journal in journals:
                journal.state = "done"
                journal.period_id.fiscalyear_id._set_state()

        return {"type": "ir.actions.act_window_close"}

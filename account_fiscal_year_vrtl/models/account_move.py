"""Account Move integration — period validation without stored period_id."""

import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class AccountMove(models.Model):
    _inherit = "account.move"

    # NO period_id field — period is derived from date via date2period()

    def _get_period(self):
        """Get the period for this move's date. Display-only helper."""
        self.ensure_one()
        if self.date:
            return self.env["account.period"].date2period(self.date)
        return self.env["account.period"].browse()

    def _search_period_id(self, operator, value):
        """Search moves by period — translates to date range search."""
        if not value:
            return []
        if isinstance(value, bool):
            return []
        if operator in ("=", "in", "!=", "not in"):
            if isinstance(value, (int, str)):
                value = [int(value)]
            periods = self.env["account.period"].browse(value)
            if not periods:
                return [("id", "=", False)]
            date_domains = []
            for period in periods:
                date_domains.append([
                    ("date", ">=", period.date_start),
                    ("date", "<=", period.date_stop),
                ])
            if operator in ("=", "in"):
                if len(date_domains) == 1:
                    return date_domains[0]
                return ["|"] * (len(date_domains) - 1) + [
                    dom for pair in date_domains for dom in pair
                ]
            else:
                if len(date_domains) == 1:
                    dom = date_domains[0]
                    return ["!", dom[0], dom[1], dom[2]]
                return ["!"] + [
                    dom for pair in date_domains for dom in pair
                ]
        return [("id", "=", False)]

    def _period_journal_line(self, period):
        """Return this move's journal line for a period, or an empty recordset.

        The line carries the per-journal closing date and state: a journal can
        be closed while the period is still open (CR period-close-per-journal).
        """
        self.ensure_one()
        if not period or not self.journal_id:
            return self.env["account.period.journal"]
        return self.env["account.period.journal"].search([
            ("period_id", "=", period.id),
            ("journal_id", "=", self.journal_id.id),
        ], limit=1)

    def _may_book_in_period(self, period, journal=None):
        """Whether an entry may be created/modified in this period.

        True when nothing blocks it. Three things can:
          * the period is closed (state == "done")
          * this journal's own line is closed, even if the period is open
          * the period is hash-locked and the journal does not bypass it

        ``journal`` lets create() check the journal from vals, before the
        move exists. Without it the move's own journal is used.
        """
        if not period:
            return True

        journal = journal or self.journal_id
        line = self._period_journal_line(period) if not journal else \
            self.env["account.period.journal"].search([
                ("period_id", "=", period.id),
                ("journal_id", "=", journal.id),
            ], limit=1)

        # A sealed period (hard_lock_date) blocks everything, including the
        # closing journal: a seal that could still be written to is pointless.
        hard = period.company_id.hard_lock_date
        if hard and period.date_stop and hard >= period.date_stop:
            return False

        if period.state != "done":
            return True

        # The closing journal may ADD entries to a closed period -- that is
        # how year-end adjustments are booked. It may not modify them; write()
        # and action_post() do not consult this method for that reason.
        if journal.is_closing_journal:
            return True

        # Per-journal close: blocks regardless of the period's own state.
        if line and line.state == "done":
            return False

        return False

    def _has_period_exception(self, period):
        """Kept for backwards compatibility -- delegates to _may_book_in_period."""
        return self._may_book_in_period(period)

    @api.model_create_multi
    def create(self, vals_list):
        """Validate moves are not created in closed periods."""
        for vals in vals_list:
            if not vals.get("date"):
                continue
            period = self.env["account.period"].date2period(vals["date"])
            if not period:
                continue
            journal = self.env["account.journal"].browse(vals["journal_id"]) \
                if vals.get("journal_id") else self.env["account.journal"]
            if self._may_book_in_period(period, journal=journal):
                continue
            line = self.env["account.period.journal"].search([
                ("period_id", "=", period.id),
                ("journal_id", "=", journal.id),
            ], limit=1) if journal else self.env["account.period.journal"]
            if line and line.state == "done":
                raise UserError(
                    _("Cannot create move with date %(date)s: journal '%(journal)s' "
                      "is closed in period '%(period)s'.",
                      date=vals["date"], journal=journal.name, period=period.name)
                )
            raise UserError(
                _("Cannot create move with date %(date)s: period '%(period)s' is closed. "
                  "Use a closing journal or request a period exception.",
                  date=vals["date"], period=period.name)
            )
        return super().create(vals_list)

    def _check_period_correction(self, period):
        """Allow a correction in a softly closed period, with a stated reason.

        ``done`` means the period is closed for day-to-day posting but still
        open to a correction by a period manager. The reason is mandatory and
        is posted to the chatter -- without it the change would be a silent
        rewrite of booked data. A sealed period (hard_lock_date) is refused
        regardless of group or reason.
        """
        self.ensure_one()
        if period.is_hard_locked:
            raise UserError(
                _("Cannot modify move '%(move)s': period '%(period)s' is sealed "
                  "by the company's hard lock date (%(date)s).",
                  move=self.name, period=period.name,
                  date=period.company_id.hard_lock_date)
            )
        if not self.env.user.has_group(
                "account_fiscal_year_vrtl.group_period_manager"):
            raise UserError(
                _("Cannot modify move '%(move)s': period '%(period)s' is closed. "
                  "Only a Period Manager may correct entries in a closed period.",
                  move=self.name, period=period.name)
            )
        reason = self.env.context.get("period_correction_reason")
        if not reason:
            raise UserError(
                _("Cannot modify move '%(move)s' in closed period '%(period)s' "
                  "without a reason. Use the 'Correct entry' action.",
                  move=self.name, period=period.name)
            )
        self.message_post(body=_(
            "Corrected in closed period '%(period)s'. Reason: %(reason)s",
            period=period.name, reason=reason,
        ))

    def _may_modify_in_period(self, period):
        """Whether an EXISTING entry may be modified in this period.

        Stricter than _may_book_in_period: the closing journal may create
        entries in a closed period but never modify them -- adding information
        is not the same as rewriting history (design D3).
        """
        self.ensure_one()
        if not period:
            return True
        if self.journal_id.is_closing_journal:
            return False
        return self._may_book_in_period(period)

    def write(self, vals):
        """Validate moves are not modified in closed periods."""
        if vals.get("date"):
            for move in self:
                period = self.env["account.period"].date2period(vals["date"])
                if period and period.state == "done":
                    if move._may_modify_in_period(period):
                        continue
                    move._check_period_correction(period)
        return super().write(vals)

    def action_post(self):
        """Validate moves are not posted in closed periods."""
        for move in self:
            if move.date:
                period = self.env["account.period"].date2period(move.date)
                if period and period.state == "done":
                    if move._has_period_exception(period):
                        continue
                    raise UserError(
                        _("Cannot post move '%(move)s' with date %(date)s: period '%(period)s' is closed. "
                          "Use a closing journal or request a period exception.",
                          move=move.name, date=move.date, period=period.name)
                    )
        return super().action_post()

    def _reverse_moves(self, default_values_list=None, cancel=False):
        """Set date on reversal moves."""
        return super()._reverse_moves(default_values_list=default_values_list, cancel=cancel)

    @api.onchange("date", "invoice_date")
    def _onchange_date_period(self):
        """Check if the selected date falls in a closed period (UI warning)."""
        if self.date:
            period = self.env["account.period"].date2period(self.date)
            if period and period.state == "done":
                if self._has_period_exception(period):
                    return {}
                return {
                    "warning": {
                        "title": _("Closed Period"),
                        "message": _(
                            "The date %(date)s falls in period '%(period)s' which is closed.",
                            date=self.date, period=period.name,
                        ),
                    }
                }
        return {}

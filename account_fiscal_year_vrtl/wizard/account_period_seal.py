"""Seal a period: hash-lock its entries and set the company's hard lock date.

Sealing is the last step of a period's life. ``done`` closes it for day-to-day
posting but still allows a correction with a stated reason; sealing makes the
figures legally binding and irreversible.

The seal is expressed by ``res.company.hard_lock_date`` -- Odoo's own
irreversible lock, which allows no exception. A separate period state would
duplicate it (design D1/D7).
"""

import logging

from odoo import _, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class AccountPeriodSeal(models.TransientModel):
    _name = "account.period.seal"
    _description = "Seal Period"

    sure = fields.Boolean(string="I understand the consequences", default=False)

    def data_save(self):
        """Seal the selected period(s)."""
        if not self.sure:
            raise UserError(_("Tick the confirmation box to seal the period."))

        active_ids = self.env.context.get("active_ids", [])
        if not active_ids:
            raise UserError(_("No periods selected."))

        periods = self.env["account.period"].browse(active_ids)

        for period in periods:
            if period.state != "done":
                raise UserError(
                    _("Cannot seal period '%(period)s': close it first.",
                      period=period.name)
                )

            if period.is_hard_locked:
                raise UserError(
                    _("Period '%(period)s' is already sealed: the company's hard "
                      "lock date (%(date)s) already covers it.",
                      period=period.name,
                      date=period.company_id.hard_lock_date)
                )

            open_lines = period.account_period_journal_ids.filtered(
                lambda line: line.state != "done"
            )
            if open_lines:
                raise UserError(
                    _("Cannot seal period '%(period)s': journal(s) %(journals)s "
                      "are still open.",
                      period=period.name,
                      journals=", ".join(open_lines.mapped("journal_id.name")))
                )

            moves = self.env["account.move"].search([
                ("date", ">=", period.date_start),
                ("date", "<=", period.date_stop),
                ("state", "=", "posted"),
                ("company_id", "=", period.company_id.id),
            ])
            if moves:
                moves._hash_moves(force_hash=True)
                _logger.info(
                    "Sealed period '%s': hash-locked %d moves",
                    period.name, len(moves),
                )

            period.company_id.hard_lock_date = period.date_stop
            _logger.info(
                "Sealed period '%s': hard lock date set to %s",
                period.name, period.date_stop,
            )

        return {"type": "ir.actions.act_window_close"}

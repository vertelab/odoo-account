"""Correct an entry in a closed period, with a mandatory reason.

The reason travels in the context as ``period_correction_reason`` so
account.move.write() can post it to the chatter and refuse the change when it
is missing (design D4).
"""

from odoo import _, fields, models
from odoo.exceptions import UserError


class AccountMovePeriodCorrection(models.TransientModel):
    _name = "account.move.period_correction"
    _description = "Correct Entry in Closed Period"

    reason = fields.Text(string="Reason", required=True)

    def action_apply(self):
        """Re-run the original write with the reason in context."""
        move_id = self.env.context.get("active_id")
        if not move_id:
            raise UserError(_("No entry selected."))
        move = self.env["account.move"].browse(move_id)
        vals = self.env.context.get("period_correction_vals") or {}
        if not vals:
            raise UserError(_("Nothing to correct."))
        move.with_context(
            period_correction_reason=self.reason,
        ).write(vals)
        return {"type": "ir.actions.act_window_close"}

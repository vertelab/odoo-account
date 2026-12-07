# -*- coding: utf-8 -*-
##############################################################################
#
#    Odoo SA, Open Source Management Solution, third party addon
#    Copyright (C) 2026- Vertel Sverige AB (<https://vertel.se>).
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU Affero General Public License as
#    published by the Free Software Foundation, either version 3 of the
#    License, or (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU Affero General Public License for more details.
#
#    You should have received a copy of the GNU Affero General Public License
#    along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
##############################################################################

from odoo import _, fields, models
from odoo.exceptions import UserError


class OpenItemsReportWizardCurrency(models.TransientModel):
    """Valuation columns, help texts and the revaluation button (T/11521).

    The two dates mean quite different things in a currency statement:

    * **date_at** is the balance date. It decides which open items are
      listed *and* supplies the exchange rate the remaining amount is
      translated at.
    * **date_from** only limits which lines appear in the listing. It has no
      effect on the rate.
    """

    _inherit = "open.items.report.wizard"

    date_from = fields.Date(
        help="Show only lines dated after this date. It does NOT affect the "
             "exchange rate: the remaining amount and the currency "
             "difference are always translated at the 'Balance date' rate.",
    )
    date_at = fields.Date(
        help="Balance date. Open items up to this date are listed, and the "
             "remaining amount of a foreign-currency line is translated to "
             "the company currency at this date's exchange rate. The "
             "currency difference is calculated against this rate, so moving "
             "the date changes the difference.",
    )

    # ------------------------------------------------------------------
    # Revaluation
    # ------------------------------------------------------------------
    def action_create_currency_revaluation(self):
        """Book the unrealised currency difference for the balance date.

        Only the *unrealised* part is booked: the open items at ``date_at``,
        translated at that date's rate against what they were booked at.
        Realised differences were booked when the payment was made and are
        not touched here -- booking them again would double-count them.

        The calculation and the posting are owned by
        ``l10n_se_currency_revaluation``; this button only drives it, so the
        report and the ledger can never disagree about what the difference
        is. The module posts the entry and its reversal (the reversal date
        is controlled by ``currency_revaluation_reverse`` on the company).
        """
        self.ensure_one()
        if "l10n_se.currency.revaluation" not in self.env.registry:
            raise UserError(_(
                "The module l10n_se_currency_revaluation is not installed, "
                "so there is nothing to book with."
            ))
        company = self.company_id or self.env.company
        revaluation = self.env["l10n_se.currency.revaluation"]
        record = revaluation.create_for_date(company, self.date_at)
        record.action_create_move()
        return {
            "type": "ir.actions.act_window",
            "name": _("Currency revaluation"),
            "res_model": "l10n_se.currency.revaluation",
            "res_id": record.id,
            "view_mode": "form",
            "target": "current",
        }

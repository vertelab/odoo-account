# -*- coding: utf-8 -*-
##############################################################################
#
#    Odoo SA, Open Source Management Solution, third party addon
#    Copyright (C) 2025- Vertel Sverige AB (<https://vertel.se>).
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
#    along with this program. If not, see <http://www.gnu.org/licenses/>.
#
##############################################################################

from odoo import fields, models


class OpenItemsReportWizardCurrency(models.TransientModel):
    """Explain what the two dates do (T/11521).

    OCA ships both dates without help text, and in a currency statement they
    mean quite different things:

    * **To date** is the balance date. It decides which open items are
      listed *and* supplies the exchange rate the remaining amount is
      translated at. Moving it changes the currency difference.
    * **From date** only limits which lines appear in the listing. It has no
      effect on the rate.
    """

    _inherit = "open.items.report.wizard"

    date_from = fields.Date(
        help="Show only lines dated after this date. It does NOT affect the "
             "exchange rate: the remaining amount and the currency "
             "difference are always translated at the 'Date at' date's rate.",
    )
    date_at = fields.Date(
        help="Balance date. Open items up to this date are listed, and the "
             "remaining amount of a foreign-currency line is translated to "
             "the company currency at this date's exchange rate. The "
             "currency difference is calculated against this rate, so moving "
             "the date changes the difference.",
    )

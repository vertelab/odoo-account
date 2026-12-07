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

from odoo import fields, models


class StatementCommonWizardVrtl(models.AbstractModel):
    """Tell the user what the statement dates are used for (T/11521).

    OCA ships the dates without help text, and the two mean quite different
    things in the currency statement:

    * ``date_end`` is the *balance date*. It both cuts off which open items
      are listed and supplies the exchange rate the remaining amount is
      translated at. Changing it changes the currency difference.
    * ``date_start`` only exists on the activity statements. It sets where
      the transaction listing begins; earlier items are rolled into the
      forward balance. It has no effect on the rate -- that is always
      ``date_end``.

    Without this, a user who moves ``date_start`` expects the currency
    difference to follow, and a user who leaves ``date_end`` at today gets a
    statement that silently does not match the closing date.
    """

    _inherit = "statement.common.wizard"

    date_end = fields.Date(
        help="Balance date. Open items up to this date are listed, and the "
             "remaining amount of a foreign-currency item is translated to "
             "the company currency at this date's exchange rate. The "
             "currency difference is calculated against this rate, so moving "
             "the date changes the difference.",
    )

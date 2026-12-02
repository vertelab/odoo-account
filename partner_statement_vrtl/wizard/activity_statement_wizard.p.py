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


class ActivityStatementWizardVrtl(models.TransientModel):
    """Explain ``date_start``; it does not move the exchange rate."""

    _inherit = "activity.statement.wizard"

    date_start = fields.Date(
        help="First date of the transaction listing. Items dated before it "
             "are not listed line by line but are carried into the forward "
             "balance at the top of the statement. It does NOT affect the "
             "exchange rate: the remaining amount and the currency "
             "difference are always translated at the balance date "
             "(the 'To' date).",
    )

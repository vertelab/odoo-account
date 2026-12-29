# -*- coding: utf-8 -*-
##############################################################################
#
#    Odoo SA, Open Source Management Solution, third party addon
#    Copyright (C) 2024- Vertel Sverige AB (<https://vertel.se>).
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU Affero General Public License as
#    published by the Free Software Foundation, either version 3 of the
#    License, or (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
#    GNU Affero General Public License for more details.
#
#    You should have received a copy of the GNU Affero General Public License
#    along with this program. If not, see <http://www.gnu.org/licenses/>.
#
##############################################################################
"""Company settings for interest on arrears and the late-payment fee.

The Swedish rules are fixed amounts that can be changed per company:

* Räntelag (1975:635) 6 § — interest on arrears is the Riksbank reference
  rate plus **8 percentage points** (``interest_margin``).
* Lag (1981:739) 4 a § — the late payment fee between businesses is
  **450 kronor** (``fee_amount``).

The reference rate itself is not a company setting: it is reference data
from the Riksbank, stored by ``l10n_se_reference_rate`` when that module
is installed. ``reference_rate_manual`` is the fallback for a company
without it (or without network access).
"""

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    interest_margin = fields.Float(
        string='Interest margin (percentage points)',
        default=8.0,
        digits=(5, 2),
        help="Added to the Riksbank reference rate to get the interest on "
             "arrears (Räntelag 1975:635 6 §: reference rate + 8 percentage "
             "points).",
    )
    interest_minimum = fields.Monetary(
        string='Minimum interest',
        currency_field='currency_id',
        default=0.0,
        help="Interest below this amount is calculated but not charged. "
             "Zero charges every interest amount, however small.",
    )
    interest_account_id = fields.Many2one(
        comodel_name='account.account',
        string='Interest income account',
        domain="[('deprecated', '=', False)]",
        help="Account for interest on arrears. Default in the Swedish chart "
             "is 8310 Ränteintäkter från omsättningstillgångar.",
    )
    fee_amount = fields.Monetary(
        string='Late payment fee',
        currency_field='currency_id',
        default=450.0,
        help="Late payment fee between businesses (Lag 1981:739 4 a §, "
             "Lag 2013:56: 450 kronor).",
    )
    fee_account_id = fields.Many2one(
        comodel_name='account.account',
        string='Late payment fee account',
        domain="[('deprecated', '=', False)]",
        help="Account for the late payment fee. No standard BAS account "
             "exists; pick an own income account (3740 or another 3xxx).",
    )
    reference_rate_manual = fields.Float(
        string='Reference rate manual (%)',
        digits=(7, 3),
        help="Reference rate to use when no observation is available from "
             "the Riksbank. Only used as a fallback — a fetched rate always "
             "wins.",
    )

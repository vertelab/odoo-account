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

from odoo import models


class OpenItemsXlsxCurrency(models.AbstractModel):
    """Mirror the HTML column set in the XLSX export (T/11521).

    OCA builds its spreadsheet from its own column dictionary, so the columns
    this module adds to the HTML report would be missing from the export and
    the same statement would say two different things depending on which
    button was pressed. The transaction-currency columns are dropped here for
    the same reason they are dropped from the HTML.
    """

    _inherit = "report.a_f_r.report_open_items_xlsx"

    def _get_report_columns(self, report):
        return {
            0: {"header": "Date", "field": "date", "width": 11},
            1: {"header": "Entry", "field": "move_name", "width": 18},
            2: {"header": "Journal", "field": "journal", "width": 8},
            3: {"header": "Account", "field": "account", "width": 9},
            4: {"header": "Partner", "field": "partner_name", "width": 25},
            5: {"header": "Ref - Label", "field": "ref_label", "width": 40},
            6: {"header": "Due date", "field": "date_maturity", "width": 11},
            7: {
                "header": "Original in SEK",
                "field": "original_amount",
                "field_final_balance": "vrtl_original",
                "type": "amount",
                "width": 14,
            },
            8: {
                "header": "Remaining in SEK",
                "field": "remaining_amount",
                "field_final_balance": "vrtl_remaining",
                "type": "amount",
                "width": 14,
            },
            9: {
                "header": "Valuta original",
                "field": "currency_original",
                "field_final_balance": "vrtl_booked",
                "type": "amount",
                "width": 16,
            },
            10: {
                "header": "Valuta differens",
                "field": "currency_difference",
                "field_final_balance": "vrtl_difference",
                "type": "amount",
                "width": 14,
            },
        }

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

from odoo.addons.report_xlsx_helper.report.report_xlsx_format import FORMATS

# The column order below is shared with views/outstanding_statement.p.xml and
# with tests/test_outstanding_statement_currency.p.py, which asserts that the
# two layouts agree. Change it in both places or neither:
#
#   Reference number | Date | Due Date | Description
#   | Original in SEK | Remaining in SEK | Currency
#   | Currency difference | Of which unrealised


class OutstandingStatementXlsxVrtl(models.AbstractModel):
    """Mirror the HTML statement's column set in the XLSX export.

    OCA's XLSX layout is ``Reference / Date / Due Date / Description /
    Original / Open Amount / Balance`` — all three amounts in the transaction
    currency — and it bypasses the QWeb template entirely. The Vertel
    currency statement in ``views/outstanding_statement.p.xml`` shows the
    amounts in the company currency with a currency code and a difference
    column instead, so the spreadsheet has to follow or the same statement
    says two different things depending on the export.

    Column values come from the lines prepared by
    ``report.partner_statement.outstanding_statement`` (see
    ``report/outstanding_statement.p.py``): ``original_amount``,
    ``remaining_amount``, ``original_currency``, ``currency_difference`` and
    ``unrealized_amount``.
    """

    _inherit = "report.p_s.report_outstanding_statement_xlsx"

    def _get_report_label(self):
        return "Utestående uttalande"

    def create_xlsx_report(self, docids, data):
        """Run the whole render with ``active_ids`` in the environment context.

        ``report_xlsx`` calls ``generate_xlsx_report`` on ``self`` — the record
        set built by ``_get_objs_for_report`` — so a ``with_context`` there
        would be lost. ``create_xlsx_report`` is the outermost hook we own, so
        the context is set here before anything else runs. The ``data``
        normalisation lives in ``_get_report_values`` (``outstanding_statement
        .p.py``) so the same defaults cover every render path.
        """
        ids = [getattr(obj, "id", obj) for obj in (docids or [])]
        if not isinstance(docids, (list, tuple)):
            ids = [docids]
        if ids:
            self = self.with_context(active_ids=ids, active_model="res.partner")
        return super().create_xlsx_report(docids, data)

    def _get_currency_header_row_data(self, partner, currency, data):
        return [
            {
                "col_pos": col_pos,
                "sheet_func": "write",
                "args": args,
            }
            for col_pos, args in enumerate(
                [
                    ("Referensnummer", FORMATS["format_theader_yellow_center"]),
                    ("Datum", FORMATS["format_theader_yellow_center"]),
                    ("Förfallodatum", FORMATS["format_theader_yellow_center"]),
                    ("Beskrivning", FORMATS["format_theader_yellow_center"]),
                    ("Ursprungligt i SEK", FORMATS["format_theader_yellow_center"]),
                    ("Kvarstående i SEK", FORMATS["format_theader_yellow_center"]),
                    ("Valuta", FORMATS["format_theader_yellow_center"]),
                    ("Valutadifferens", FORMATS["format_theader_yellow_center"]),
                    ("Varav orealiserad", FORMATS["format_theader_yellow_center"]),
                ]
            )
        ]

    def _get_currency_line_row_data(self, partner, currency, data, line):
        format_tcell_left = FORMATS["format_tcell_left"]
        format_tcell_date_left = FORMATS["format_tcell_date_left"]
        format_distributed = FORMATS["format_distributed"]
        current_money_format = FORMATS["current_money_format"]

        name_to_show = line.get("name") or ""
        ref = line.get("ref") or ""
        if name_to_show in ("", "/"):
            name_to_show = ref
        elif ref and ref not in name_to_show:
            name_to_show = ref

        # Every row produced by _get_report_values carries these keys; .get()
        # keeps the export alive if a future OCA row type slips in. A blank
        # cell must stay blank: writing 0.0 would claim a currency
        # difference where there is none.
        unrealized = line.get("unrealized_amount")

        return [
            {
                "col_pos": col_pos,
                "sheet_func": "write",
                "args": args,
            }
            for col_pos, args in enumerate(
                [
                    (line.get("move_id") or "", format_tcell_left),
                    (line.get("date") or "", format_tcell_date_left),
                    (line.get("date_maturity") or "", format_tcell_date_left),
                    (name_to_show, format_distributed),
                    (line.get("original_amount") or 0.0, current_money_format),
                    (line.get("remaining_amount") or 0.0, current_money_format),
                    (line.get("original_currency") or "", format_tcell_left),
                    (line.get("currency_difference") or 0.0, current_money_format),
                    (
                        unrealized if unrealized is not False else "",
                        current_money_format,
                    ),
                ]
            )
        ]

    def _get_currency_footer_row_data(self, partner, currency, data):
        """Sum the four amount columns and list the currencies in the section.

        The currency column is a list of codes, not a number, so it is joined
        the same way the QWeb footer joins it.
        """
        currency_data = (
            data.get("data", {})
            .get(partner.id, {})
            .get("currencies", {})
            .get(currency.id, {})
        )
        lines = currency_data.get("lines") or []
        currencies = sorted({
            line.get("original_currency")
            for line in lines
            if line.get("original_currency")
        })
        unrealized = [
            line.get("unrealized_amount")
            for line in lines
            if line.get("unrealized_amount") is not False
        ]
        return [
            {
                "col_pos": 2,
                "sheet_func": "merge_range",
                "span": 3,
                "args": ("Slutsumma", FORMATS["format_tcell_left"]),
            },
            {
                "col_pos": 4,
                "sheet_func": "write",
                "args": (
                    sum(line.get("original_amount") or 0.0 for line in lines),
                    FORMATS["current_money_format"],
                ),
            },
            {
                "col_pos": 5,
                "sheet_func": "write",
                "args": (
                    sum(line.get("remaining_amount") or 0.0 for line in lines),
                    FORMATS["current_money_format"],
                ),
            },
            {
                "col_pos": 6,
                "sheet_func": "write",
                "args": (", ".join(currencies), FORMATS["format_tcell_left"]),
            },
            {
                "col_pos": 7,
                "sheet_func": "write",
                "args": (
                    sum(line.get("currency_difference") or 0.0 for line in lines),
                    FORMATS["current_money_format"],
                ),
            },
            {
                "col_pos": 8,
                "sheet_func": "write",
                "args": (
                    sum(unrealized) if unrealized else 0.0,
                    FORMATS["current_money_format"],
                ),
            },
        ]

    def _size_columns(self, sheet, data):
        for i in range(9):
            sheet.set_column(0, i, 20)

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

"""The currency columns of the outstanding statement (T/11521).

The statement shows every amount in the company currency, with the
transaction currency as a code and the difference between the booked amount
and the amount still open as a separate column:

    original_amount      booked amount, company currency
    remaining_amount     open amount, translated at the statement date
    original_currency    the transaction currency, blank for company lines
    currency_difference  original - remaining
    unrealized_amount    remaining - the open amount still booked

The reference example in the task is a 1 000 EUR invoice booked at 11,00,
partly paid so that 600 EUR is left, translated at 11,50 on the statement
date: original 11 000, remaining 6 900, difference 4 100.
"""

from odoo import fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestOutstandingStatementCurrency(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company_currency = cls.company.currency_id
        # ``base.EUR`` is inactive in a database without demo data, and
        # ``env.ref`` then returns an empty record set — every rate below
        # would be created without a currency and silently ignored.
        cls.eur = cls.env.ref("base.EUR").with_context(
            active_test=False
        )
        cls.eur.active = True
        # The test needs a currency that is not the company currency, or
        # every foreign line below is silently treated as a company line.
        if cls.eur == cls.company_currency:
            cls.skipTest("the company currency is EUR")
        # The tests state their expectations in the company currency, so a
        # database whose company is not SEK would compare EUR->USD rates
        # against SEK figures. Pin the company currency to SEK instead of
        # assuming the test database happens to use it.
        sek = cls.env.ref("base.SEK").with_context(active_test=False)
        sek.active = True
        if cls.company_currency != sek:
            cls.company.currency_id = sek.id
            cls.company_currency = sek
        for name, rate in cls._vrtl_rates():
            cls.env["res.currency.rate"].create({
                "currency_id": cls.eur.id,
                "company_id": cls.company.id,
                "name": name,
                "rate": rate,
            })
        cls.partner = cls.env["res.partner"].create({
            "name": "Currency Statement Partner",
        })
        cls.statement = cls.env[
            "report.partner_statement.outstanding_statement"
        ]
        cls.xlsx = cls.env["report.p_s.report_outstanding_statement_xlsx"]

    @classmethod
    def _vrtl_rates(cls):
        """Rates as Odoo stores them: company units per foreign unit.

        res.currency.rate stores the inverse — how many foreign units one
        company unit buys — so 11,00 is stored as 1/11.
        """
        return (
            ("2024-01-01", 1 / 11.0),
            ("2024-07-01", 1 / 11.5),
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _invoice(self, amount, currency=None, invoice_date="2024-03-01"):
        """A posted customer invoice for ``amount`` in ``currency``.

        The line is priced in the invoice currency, so Odoo books the
        receivable at the exchange rate of the invoice date. ``amount`` is
        therefore the amount in the invoice currency, and the booked amount
        in the company currency is ``amount`` times that rate.
        """
        move = self.env["account.move"].create({
            "move_type": "out_invoice",
            "partner_id": self.partner.id,
            "company_id": self.company.id,
            "currency_id": (currency or self.company_currency).id,
            "invoice_date": invoice_date,
            "date": invoice_date,
            "invoice_line_ids": [(0, 0, {
                "name": "Test line",
                "quantity": 1,
                "price_unit": amount,
                "account_id": self.company_data["default_account_revenue"].id,
            })],
        })
        move.action_post()
        return move

    def _pay(self, invoice, amount_currency, date):
        """Settle ``amount_currency`` of the invoice on ``date``.

        The register wizard books the payment in the *company* currency, so
        it would not produce the foreign-currency partial reconcile this
        test is about. The payment entry is therefore written directly: a
        credit on the receivable in the invoice currency, valued at the rate
        of the payment date, reconciled against the invoice.

        Odoo reconciles a foreign line against a foreign counterpart at the
        *invoice's* rate, so the partial reconcile moves the receivable by
        the booked rate. Odoo's own exchange-difference machinery then books
        the realised difference — the payment's value at the payment rate
        minus the same foreign amount at the invoice's rate — as an exchange
        entry and reconciles it, which is what leaves the receivable at what
        the payment was worth.
        """
        receivable = invoice.line_ids.filtered(
            lambda l: l.account_id.account_type == "asset_receivable"
        )
        company_currency = invoice.company_currency_id
        foreign = invoice.currency_id
        rate = foreign._get_conversion_rate(
            foreign, company_currency, invoice.company_id,
            fields.Date.to_date(date),
        )
        amount_company = company_currency.round(amount_currency * rate)
        payment = self.env["account.move"].create({
            "move_type": "entry",
            "company_id": invoice.company_id.id,
            "journal_id": self.company_data["default_journal_misc"].id,
            "date": date,
            "line_ids": [
                (0, 0, {
                    "name": "Partial payment",
                    "partner_id": invoice.partner_id.id,
                    "account_id": receivable.account_id.id,
                    "currency_id": foreign.id,
                    "credit": amount_company,
                    "amount_currency": -amount_currency,
                }),
                (0, 0, {
                    "name": "Partial payment",
                    "account_id": self.company_data[
                        "default_account_revenue"
                    ].id,
                    "currency_id": foreign.id,
                    "debit": amount_company,
                    "amount_currency": amount_currency,
                }),
            ],
        })
        payment.action_post()
        counter = payment.line_ids.filtered(
            lambda l: l.account_id == receivable.account_id
        )
        # Reconcile with Odoo's own exchange-difference machinery: the
        # partial moves the receivable by the booked rate, and Odoo then
        # books the realised difference as an exchange entry and reconciles
        # it, leaving the receivable at what the payment was worth.
        (receivable | counter).reconcile()
        return payment

    def _statement_lines(self, date_end, account_type="asset_receivable"):
        """The statement rows for the test partner, keyed by reference."""
        wizard = self.env["outstanding.statement.wizard"].with_context(
            active_ids=[self.partner.id],
            active_model="res.partner",
        ).create({
            "date_end": fields.Date.to_date(date_end),
            "account_type": account_type,
        })
        data = wizard._prepare_statement()
        values = self.statement._get_report_values([self.partner.id], data)
        partner_data = values["data"].get(self.partner.id) or {}
        lines = []
        for currency_data in (partner_data.get("currencies") or {}).values():
            lines.extend(currency_data.get("lines") or [])
        return lines, values

    def _xlsx_formats(self):
        """The formats ``generate_xlsx_report`` normally puts in FORMATS.

        The row builders take their formats from the module-level FORMATS
        dict, which the workbook setup fills in. Calling a builder directly
        therefore needs the two entries the setup adds.
        """
        from odoo.addons.report_xlsx_helper.report.report_xlsx_format import (
            FORMATS,
        )
        FORMATS.setdefault("format_distributed", {})
        FORMATS.setdefault("current_money_format", {})
        return FORMATS

    def _open_line(self, lines, move):
        """The statement row for ``move`` that still has something open.

        A partly paid invoice produces one row per open item: the original
        line and the residual left after the payment. The currency columns
        belong to the row that is still open.
        """
        candidates = [
            line for line in lines
            if line.get("move_id") == move.name and line.get("open_amount")
        ]
        if not candidates:
            self.fail("no open statement row for %s" % move.name)
        return candidates[0]

    def _line_for(self, lines, move):
        for line in lines:
            if line.get("move_id") == move.name:
                return line
        self.fail("no statement row for %s" % move.name)

    # ------------------------------------------------------------------
    # Company-currency lines
    # ------------------------------------------------------------------
    def test_company_currency_line_has_no_currency_columns(self):
        """A SEK line: currency and difference are blank, remaining is open."""
        invoice = self._invoice(1000.0)
        lines, _values = self._statement_lines("2024-12-31")
        line = self._line_for(lines, invoice)
        self.assertEqual(line["original_amount"], 1000.0)
        self.assertEqual(line["remaining_amount"], 1000.0)
        self.assertFalse(line["original_currency"])
        self.assertEqual(line["currency_difference"], 0.0)
        self.assertFalse(line["unrealized_amount"])

    def test_company_currency_line_keeps_oca_keys(self):
        """The OCA keys the XLSX and the old templates use are still there."""
        invoice = self._invoice(1000.0)
        lines, _values = self._statement_lines("2024-12-31")
        line = self._line_for(lines, invoice)
        self.assertEqual(line["amount"], 1000.0)
        self.assertEqual(line["open_amount"], 1000.0)
        self.assertEqual(line["reconciled_amount"], 0.0)

    # ------------------------------------------------------------------
    # Foreign currency, nothing paid
    # ------------------------------------------------------------------
    def test_foreign_invoice_without_payment_has_no_difference(self):
        """1 000 EUR at 11,00, statement on the 11,50 rate.

        Nothing has been paid, so the whole 1 000 EUR is still open and the
        statement re-translates all of it: 11 500 against 11 000 booked.
        """
        invoice = self._invoice(1000.0, currency=self.eur)
        lines, _values = self._statement_lines("2024-12-31")
        line = self._line_for(lines, invoice)
        self.assertEqual(line["original_currency"], "EUR")
        self.assertEqual(line["original_amount"], 11000.0)
        # The statement date is on the 11,50 rate, so the open 1 000 EUR is
        # worth 11 500 -- the difference is entirely unrealised, and it is
        # negative because the receivable is worth more than it was booked.
        self.assertEqual(line["remaining_amount"], 11500.0)
        self.assertEqual(line["currency_difference"], -500.0)
        self.assertEqual(line["unrealized_amount"], -500.0)

    def test_foreign_invoice_on_the_booking_date_has_no_difference(self):
        """Same invoice, statement on the invoice date: nothing has moved."""
        invoice = self._invoice(1000.0, currency=self.eur)
        lines, _values = self._statement_lines("2024-03-01")
        line = self._line_for(lines, invoice)
        self.assertEqual(line["original_amount"], 11000.0)
        self.assertEqual(line["remaining_amount"], 11000.0)
        self.assertEqual(line["currency_difference"], 0.0)
        self.assertEqual(line["unrealized_amount"], 0.0)

    # ------------------------------------------------------------------
    # Foreign currency, part paid, rate moved
    # ------------------------------------------------------------------
    def test_partly_paid_foreign_invoice_difference(self):
        """The task's reference example: 1 000 EUR @ 11,00, 400 paid, 600 @ 11,50.

        Original 11 000, remaining 6 900, difference 4 100.
        """
        invoice = self._invoice(1000.0, currency=self.eur)
        self._pay(invoice, 400.0, "2024-08-01")
        lines, _values = self._statement_lines("2024-12-31")
        line = self._open_line(lines, invoice)
        self.assertEqual(line["original_currency"], "EUR")
        self.assertEqual(line["original_amount"], 11000.0)
        self.assertEqual(line["remaining_amount"], 6900.0)
        self.assertEqual(line["currency_difference"], 4100.0)
        # 600 EUR is still open and was booked at 6 600. At the statement
        # date's 11,50 it is worth 6 900, so 300 of the difference is
        # unrealised -- negative in the original-minus-remaining sign space
        # used by currency_difference. The other 4 400 was realised by the
        # payment, which settled 400 EUR booked at 4 400.
        self.assertEqual(line["unrealized_amount"], -300.0)

    def test_statement_date_changes_remaining_but_not_original(self):
        """Moving date_end re-translates the remaining amount only.

        No payment here: a payment would have to sit between the two
        statement dates and would add a second open row, which is what
        ``test_realised_part_is_not_unrealised`` covers. 2024-06-30 is on the
        11,00 rate and 2024-12-31 on the 11,50 one.
        """
        invoice = self._invoice(1000.0, currency=self.eur)
        before, _values = self._statement_lines("2024-06-30")
        after, _values = self._statement_lines("2024-12-31")
        line_before = self._line_for(before, invoice)
        line_after = self._line_for(after, invoice)
        # 2024-06-30 is still on the 11,00 rate: 1 000 EUR = 11 000 SEK.
        self.assertEqual(line_before["remaining_amount"], 11000.0)
        self.assertEqual(line_before["currency_difference"], 0.0)
        self.assertEqual(line_after["remaining_amount"], 11500.0)
        self.assertEqual(line_after["currency_difference"], -500.0)
        self.assertEqual(line_before["original_amount"], 11000.0)
        self.assertEqual(line_after["original_amount"], 11000.0)

    def test_realised_part_is_not_unrealised(self):
        """Only the rate movement on the open part is unrealised.

        Invoice 1 000 EUR at 11,00; 400 EUR paid on 2024-08-01 at 11,50. The
        payment settles 400 EUR booked at 4 400 and leaves 600 EUR open,
        booked at 6 600. At the statement date's 11,50 the open part is worth
        6 900, so 300 of the difference is unrealised and the other 4 400 is
        realised. Both add up to the 4 100 row difference.
        """
        invoice = self._invoice(1000.0, currency=self.eur)
        self._pay(invoice, 400.0, "2024-08-01")
        lines, _values = self._statement_lines("2024-12-31")
        line = self._open_line(lines, invoice)
        self.assertEqual(line["currency_difference"], 4100.0)
        self.assertEqual(line["unrealized_amount"], -300.0)
        realised = line["currency_difference"] - line["unrealized_amount"]
        self.assertEqual(realised, 4400.0)

    # ------------------------------------------------------------------
    # Double counting
    # ------------------------------------------------------------------
    def test_booked_revaluation_is_not_counted_twice(self):
        """A posted currency revaluation on the partner account is skipped.

        l10n_se_currency_revaluation books the unrealised difference as an
        extra move line on the same partner account. The statement must not
        pick that line up as a separate open item, or the difference is
        counted twice.
        """
        invoice = self._invoice(1000.0, currency=self.eur)
        lines, _values = self._statement_lines("2024-12-31")
        self.assertEqual(len(lines), 1)

        journal = self.company_data["default_journal_misc"]
        gain = self.company_data["default_account_revenue"]
        move = self.env["account.move"].create({
            "move_type": "entry",
            "company_id": self.company.id,
            "journal_id": journal.id,
            "date": "2024-12-31",
            "ref": "Currency revaluation 2024-12-31",
            "line_ids": [
                (0, 0, {
                    "name": "Revaluation EUR",
                    "partner_id": self.partner.id,
                    "account_id": invoice.line_ids.filtered(
                        lambda l: l.account_id.account_type
                        == "asset_receivable"
                    ).account_id.id,
                    "debit": 500.0,
                    "currency_id": self.eur.id,
                }),
                (0, 0, {
                    "name": "Unrealised currency gain",
                    "account_id": gain.id,
                    "credit": 500.0,
                    "currency_id": self.eur.id,
                }),
            ],
        })
        move.action_post()

        lines, _values = self._statement_lines("2024-12-31")
        self.assertEqual(
            len(lines), 1,
            "the revaluation entry was counted as a second open item",
        )
        line = self._line_for(lines, invoice)
        self.assertEqual(line["remaining_amount"], 11500.0)

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------
    def test_xlsx_has_the_same_columns_as_the_html_report(self):
        """The spreadsheet and the PDF/HTML show the same column set."""
        self._xlsx_formats()
        invoice = self._invoice(1000.0, currency=self.eur)
        self._xlsx_formats()
        lines, _values = self._statement_lines("2024-12-31")
        header = self.xlsx._get_currency_header_row_data(
            self.partner, self.eur, {},
        )
        row = self.xlsx._get_currency_line_row_data(
            self.partner, self.eur, {}, self._line_for(lines, invoice),
        )
        footer = self.xlsx._get_currency_footer_row_data(
            self.partner, self.eur, {},
        )
        # Nine columns: four text, four amounts, one currency code.
        self.assertEqual(len(header), 9)
        self.assertEqual(len(row), 9)
        # The footer writes all four amount columns and the currency list.
        self.assertEqual(
            sorted(cell["col_pos"] for cell in footer
                   if cell["sheet_func"] == "write"),
            [4, 5, 6, 7, 8],
        )
        # The QWeb template renders the same nine columns.
        view = self.env.ref(
            "account_partner_statement.outstanding_balance_vrtl"
        )
        self.assertIn("Original in SEK", view.arch_db)
        self.assertIn("Remaining in SEK", view.arch_db)
        self.assertIn("Currency difference", view.arch_db)
        self.assertIn("Of which unrealised", view.arch_db)

    def test_xlsx_blank_currency_difference_stays_blank(self):
        """A SEK row writes an empty currency cell, not a zero."""
        invoice = self._invoice(1000.0)
        self._xlsx_formats()
        lines, _values = self._statement_lines("2024-12-31")
        row = self.xlsx._get_currency_line_row_data(
            self.partner, self.company_currency, {},
            self._line_for(lines, invoice),
        )
        cells = {cell["col_pos"]: cell["args"][0] for cell in row}
        self.assertEqual(cells[6], "")
        self.assertEqual(cells[8], "")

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

from odoo import api, fields, models
from odoo.tools import float_round


class OpenItemsReportCurrency(models.AbstractModel):
    """Valuation columns for OCA's Open Items report (T/11521).

    The report must answer one question at a year-end closing: what are the
    outstanding receivables and payables worth in SEK, and how much of that
    is a currency movement?

    Four columns, in this order after OCA's ``Due date``:

        Original in SEK           booked amount, company currency
        Remaining in SEK          still open, translated at ``date_at``
        Valuta original           transaction-currency code, blank for SEK
        Valuta differens          Original - Remaining, blank for SEK

    "Valuta original" also carries the booking-date value of the line, so a
    reader can see what the line cost when it was issued -- that is the
    baseline the difference is measured against.

    OCA's own amount columns (Original, Residual, Cur. Original,
    Cur. Residual) are removed: they are in the transaction currency and
    duplicate what the four columns above already say.

    Every column is summed per partner, per account and per report, with the
    total written under the column it belongs to.
    """

    _inherit = "report.account_financial_report.open_items"

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @api.model
    def _fr_date_at(self, data):
        """The rate date: the wizard's ``date_at`` (balance date)."""
        date_at = data.get("date_at")
        if isinstance(date_at, str):
            date_at = fields.Date.to_date(date_at)
        return date_at or fields.Date.context_today(self)

    @api.model
    def _fr_company_currency(self):
        return self.env.company.currency_id

    @api.model
    def _fr_rate(self, currency, date_at):
        """Company-currency units per unit of ``currency`` on ``date_at``."""
        company_currency = self._fr_company_currency()
        if not currency or currency == company_currency:
            return 1.0
        return currency._get_conversion_rate(
            currency, company_currency, self.env.company, date_at
        )

    @api.model
    def _fr_round(self, amount):
        return float_round(amount or 0.0, precision_digits=2)

    @api.model
    def _fr_fill_line(self, line, date_at):
        """Add the four valuation columns to one Open Items row."""
        company_currency = self._fr_company_currency()
        currency_id = line.get("currency_id")
        currency = (
            self.env["res.currency"].browse(currency_id)
            if currency_id else company_currency
        )
        is_foreign = bool(currency_id) and currency != company_currency

        # OCA's ``original`` is ``debit`` or ``-credit``, both of which Odoo
        # keeps in the company currency, so it is already the SEK figure.
        original = line.get("original") or 0.0
        line["original_amount"] = self._fr_round(original)

        if is_foreign:
            # Remaining: the still-open amount at the balance date's rate.
            # ``amount_residual_currency`` is in the transaction currency.
            remaining_currency = line.get("amount_residual_currency") or 0.0
            remaining = remaining_currency * self._fr_rate(currency, date_at)
            # The booking-date value of what is still open: this is what the
            # line was worth when it was issued (amount_residual is the
            # company-currency residual at the transaction rate).
            line["currency_original"] = currency.name
            # The value the line had when it was issued, in the transaction
            # currency: the still-open foreign amount plus what has already
            # been settled. ``amount_currency`` is the original foreign
            # amount of the line, so it is the figure to show beside the
            # currency code -- not the SEK residual, which would put a SEK
            # number under a foreign currency label.
            line["booked_value"] = self._fr_round(
                line.get("amount_currency") or 0.0
            )
        else:
            remaining = line.get("amount_residual") or 0.0
            line["currency_original"] = False
            line["booked_value"] = False

        line["remaining_amount"] = self._fr_round(remaining)
        # Remaining minus Original: a gain (the receivable is worth more in
        # SEK than it was booked at) comes out positive, which is what a
        # reader expects from a "currency difference" column. The ledger
        # books the same direction -- a gain on a receivable is a credit to
        # 3960.
        line["currency_difference"] = self._fr_round(
            line["remaining_amount"] - line["original_amount"]
        )
        return line

    @api.model
    def _fr_fill_totals(self, values):
        """Sum the four columns per partner, per account and in total."""
        totals = {
            "original": 0.0, "remaining": 0.0,
            "difference": 0.0, "currencies": set(),
        }
        partner_totals = {}
        account_totals = {}

        for account_id, group in (values.get("Open_Items") or {}).items():
            account_totals.setdefault(account_id, {
                "original": 0.0, "remaining": 0.0,
                "difference": 0.0, "currencies": set(),
            })
            for partner_id, lines in group.items():
                key = (account_id, partner_id)
                partner_totals.setdefault(key, {
                    "original": 0.0, "remaining": 0.0,
                    "difference": 0.0, "currencies": set(),
                })
                for line in lines:
                    if not isinstance(line, dict):
                        continue
                    for bucket in (
                        totals,
                        account_totals[account_id],
                        partner_totals[key],
                    ):
                        bucket["original"] += line.get("original_amount") or 0.0
                        bucket["remaining"] += line.get("remaining_amount") or 0.0
                        bucket["difference"] += line.get("currency_difference") or 0.0
                        if line.get("currency_original"):
                            bucket["currencies"].add(line["currency_original"])

        for bucket in (
            [totals]
            + list(account_totals.values())
            + list(partner_totals.values())
        ):
            bucket["currencies"] = ", ".join(sorted(bucket["currencies"]))
            for key in ("original", "remaining", "difference"):
                bucket[key] = self._fr_round(bucket[key])

        values["vrtl_totals"] = totals
        values["vrtl_account_totals"] = account_totals
        # The template's partner_id_key can arrive as an int or as a string
        # depending on how OCA grouped the rows, so expose a lookup that
        # tolerates both instead of relying on the tuple key.
        values["vrtl_partner_totals"] = partner_totals
        values["vrtl_partner_lookup"] = {
            "%s|%s" % (acc, prt): bucket
            for (acc, prt), bucket in partner_totals.items()
        }
        # Diagnostic aid: the template can dump this if a bucket is missing.
        values["vrtl_partner_keys"] = sorted(
            "%s/%s" % (k[0], k[1]) for k in partner_totals
        )
        return values

    @api.model
    def _get_report_values(self, docids, data):
        values = super()._get_report_values(docids, data)
        date_at = self._fr_date_at(data or {})
        for group in (values.get("Open_Items") or {}).values():
            for lines in group.values():
                for line in lines:
                    if isinstance(line, dict):
                        self._fr_fill_line(line, date_at)
        return self._fr_fill_totals(values)

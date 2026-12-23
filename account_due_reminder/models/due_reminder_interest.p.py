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
"""Interest on arrears (dröjsmålsränta) — Räntelag (1975:635).

The rate is the Riksbank reference rate plus 8 percentage points (6 §).
The same rate runs from the due date to the day of payment (7 §). The
reference rate is set half-yearly, so a period that crosses 1 January or
1 July is split in two, each part using the rate in force that half year.

    interest = amount × (reference_rate + margin) / 100
               × days / day_base

``day_base`` is 366 in a leap year, otherwise 365; the base follows the
year the days fall in, so a period crossing a year shift uses each year's
own base. The result is rounded to two decimals, half up.

No rate known is never guessed: an empty lookup gives zero interest and a
warning, so the invoice is not charged an invented amount.
"""

import json
import logging
from datetime import date, timedelta

from odoo import _, fields, models
from odoo.tools.float_utils import float_round

_logger = logging.getLogger(__name__)

#: Räntelag (1975:635) 6 § — the statutory margin, in percentage points.
STATUTORY_INTEREST_MARGIN = 8.0

#: Reference rate observations live in this model when the module is present.
REFERENCE_RATE_MODEL = "l10n_se.reference.rate"


class DueReminderInterest(models.AbstractModel):
    _name = "l10n_se.due.reminder.interest"
    _description = "Interest on arrears (Räntelag 1975:635)"

    # ------------------------------------------------------------------
    # Reference rate lookup
    # ------------------------------------------------------------------

    def _get_reference_rate(self, date, company):
        """Return (rate_percent, source) for a date, or (None, None).

        Uses the stored Riksbank observation when the reference-rate module
        is installed and has one. Falls back to the company's manual rate.
        Never invents a value: no rate known is (None, None).
        """
        if REFERENCE_RATE_MODEL in self.env:
            if self.env["ir.model"].sudo().search_count(
                [("model", "=", REFERENCE_RATE_MODEL)], limit=1
            ):
                rate = (
                    self.env[REFERENCE_RATE_MODEL]
                    .sudo()
                    .get_rate(date)
                )
                if rate:
                    return rate.value, "observation"
        if company and company.reference_rate_manual:
            return company.reference_rate_manual, "manual"
        return None, None

    # ------------------------------------------------------------------
    # Day counting
    # ------------------------------------------------------------------

    @staticmethod
    def _day_base(day):
        """366 in a leap year, otherwise 365 — per the year of ``day``."""
        return 366.0 if day.year % 4 == 0 and (
            day.year % 100 != 0 or day.year % 400 == 0
        ) else 365.0

    def _periods(self, due_date, end_date):
        """Split due_date+1 .. end_date into half-year windows.

        Returns a list of (start, stop, reference_date) where the reference
        date is the first day of the window — the date the rate in force is
        looked up on.
        """
        start = due_date + timedelta(days=1)
        if end_date < start:
            return []
        periods = []
        cursor = start
        while cursor <= end_date:
            # Half-year boundary after the cursor: 1 January or 1 July.
            if cursor.month <= 6:
                boundary = date(cursor.year, 7, 1)
            else:
                boundary = date(cursor.year + 1, 1, 1)
            stop = min(end_date, boundary - timedelta(days=1))
            periods.append((cursor, stop, cursor))
            cursor = stop + timedelta(days=1)
        return periods

    # ------------------------------------------------------------------
    # Compute
    # ------------------------------------------------------------------

    def compute(self, amount, due_date, end_date, company=None):
        """Compute interest on arrears.

        :param float amount: the outstanding principal (the invoice's
            residual amount).
        :param date due_date: the invoice's due date.
        :param date end_date: last day interest runs — the payment date,
            or the reminder date if the invoice is unpaid.
        :param res.company company: supplies the margin and the manual
            reference rate fallback.
        :return: dict with ``amount``, ``rate``, ``days``, ``lines``
            (one per half year) and ``warning`` (empty when the rate was
            found).
        """
        company = company or self.env.company
        result = {
            "amount": 0.0,
            "rate": 0.0,
            "days": 0,
            "lines": [],
            "warning": "",
            "amount_raw": 0.0,
        }
        if not amount or amount <= 0 or not due_date or not end_date:
            return result
        if end_date < due_date:
            return result

        margin = company.interest_margin or STATUTORY_INTEREST_MARGIN
        total = 0.0
        total_days = 0
        missing = []
        weighted_rate = 0.0

        for start, stop, reference_date in self._periods(due_date, end_date):
            days = (stop - start).days + 1
            ref_rate, source = self._get_reference_rate(
                reference_date, company
            )
            if ref_rate is None:
                missing.append(reference_date)
                continue
            period_rate = ref_rate + margin
            # Each day is divided by its own year's day base.
            part = 0.0
            day = start
            while day <= stop:
                part += amount * (period_rate / 100.0) / self._day_base(day)
                day += timedelta(days=1)
            part = float_round(part, precision_digits=2)
            total += part
            total_days += days
            weighted_rate += period_rate * days
            result["lines"].append({
                "date_from": fields.Date.to_string(start),
                "date_to": fields.Date.to_string(stop),
                "reference_rate": ref_rate,
                "margin": margin,
                "rate": period_rate,
                "days": days,
                "amount": part,
                "source": source,
            })

        if missing:
            result["warning"] = _(
                "No reference rate (referensränta) is known for %(dates)s. "
                "No interest is charged until one is available or set "
                "manually on the company.",
                dates=", ".join(
                    fields.Date.to_string(d) for d in missing
                ),
            )
            return result

        days = (end_date - due_date).days
        result.update({
            "amount": float_round(total, precision_digits=2),
            "amount_raw": total,
            "rate": round(weighted_rate / total_days, 3) if total_days else 0.0,
            "days": days,
        })
        return result

    # ------------------------------------------------------------------
    # Snapshot
    # ------------------------------------------------------------------

    @staticmethod
    def snapshot(result):
        """JSON text of a computed result, for storing on the invoice."""
        return json.dumps({
            "amount": result.get("amount", 0.0),
            "amount_raw": result.get("amount_raw", 0.0),
            "rate": result.get("rate", 0.0),
            "days": result.get("days", 0),
            "lines": result.get("lines", []),
            "warning": result.get("warning", ""),
        }, ensure_ascii=False)

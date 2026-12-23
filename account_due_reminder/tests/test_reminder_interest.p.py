# -*- coding: utf-8 -*-
# Copyright (C) 2026 Vertel Sverige AB
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Interest on arrears (dröjsmålsränta) — Räntelag (1975:635).

No network: the reference rate is written as a stored observation (when
the reference-rate module is installed) or set manually on the company.
"""

from datetime import date

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "account_due_reminder")
class TestReminderInterest(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.write({
            "interest_margin": 8.0,
            "interest_minimum": 0.0,
            "fee_amount": 450.0,
            "reference_rate_manual": 2.0,
        })
        cls.interest = cls.env["l10n_se.due.reminder.interest"]
        # ``cls.env[model]`` is an EMPTY recordset — falsy. Check against None,
        # not truthiness, or the module is reported "not installed" forever.
        cls.rate_model = (
            cls.env["l10n_se.reference.rate"]
            if "l10n_se.reference.rate" in cls.env
            else None
        )

    # ------------------------------------------------------------------
    # The calculation itself
    # ------------------------------------------------------------------

    def test_ten_days_on_ten_thousand(self):
        """10 000 kr, 10 days overdue, 10 % → 27.40 kr."""
        result = self.interest.compute(
            10000.0, date(2026, 3, 1), date(2026, 3, 11), self.company
        )
        self.assertEqual(result["amount"], 27.40)
        self.assertEqual(result["days"], 10)
        self.assertEqual(result["rate"], 10.0)

    def test_rate_is_reference_plus_margin(self):
        """Innehåller en delrad med referensräntan och marginalen."""
        result = self.interest.compute(
            10000.0, date(2026, 3, 1), date(2026, 3, 11), self.company
        )
        self.assertTrue(result["lines"])
        line = result["lines"][0]
        self.assertEqual(line["reference_rate"], 2.0)
        self.assertEqual(line["margin"], 8.0)
        self.assertEqual(line["rate"], 10.0)

    def test_interest_starts_the_day_after_due(self):
        """Dagen efter förfallodagen — inte förfallodagen själv."""
        result = self.interest.compute(
            10000.0, date(2026, 3, 1), date(2026, 3, 1), self.company
        )
        self.assertEqual(result["amount"], 0.0)
        self.assertEqual(result["days"], 0)

    def test_leap_year_uses_366(self):
        """Skottår: 2028 har 366 dagar i nämnaren."""
        result = self.interest.compute(
            10000.0, date(2028, 3, 1), date(2028, 3, 11), self.company
        )
        self.assertEqual(result["amount"], round(10000 * 0.10 * 10 / 366, 2))

    def test_normal_year_uses_365(self):
        result = self.interest.compute(
            10000.0, date(2026, 3, 1), date(2026, 3, 11), self.company
        )
        self.assertEqual(result["amount"], round(10000 * 0.10 * 10 / 365, 2))

    def test_half_year_split(self):
        """Ett halvårsskifte delar beräkningen i två fönster."""
        result = self.interest.compute(
            10000.0, date(2026, 6, 20), date(2026, 7, 10), self.company
        )
        self.assertEqual(len(result["lines"]), 2)
        self.assertEqual(result["lines"][0]["date_from"], "2026-06-21")
        self.assertEqual(result["lines"][0]["date_to"], "2026-06-30")
        self.assertEqual(result["lines"][1]["date_from"], "2026-07-01")
        self.assertEqual(result["lines"][1]["date_to"], "2026-07-10")
        self.assertEqual(result["days"], 20)

    def test_no_reference_rate_gives_zero_and_warning(self):
        """Saknad referensränta: noll ränta och en varning, aldrig en gissning."""
        self.company.reference_rate_manual = 0.0
        result = self.interest.compute(
            10000.0, date(2026, 3, 1), date(2026, 3, 11), self.company
        )
        self.assertEqual(result["amount"], 0.0)
        self.assertTrue(result["warning"])
        self.assertFalse(result["lines"])

    def test_manual_rate_is_the_fallback(self):
        """Utan API-värde används bolagets manuella referensränta."""
        self.company.reference_rate_manual = 3.5
        result = self.interest.compute(
            10000.0, date(2026, 3, 1), date(2026, 3, 11), self.company
        )
        self.assertEqual(result["rate"], 11.5)
        self.assertEqual(result["lines"][0]["source"], "manual")

    def test_observation_beats_manual(self):
        """En hämtad observation vinner över bolagets manuella värde."""
        if self.rate_model is None:
            self.skipTest("l10n_se_reference_rate is not installed")
        self.rate_model.create({
            "date_from": date(2026, 1, 1),
            "value": 4.0,
            "source": "manual",
        })
        self.company.reference_rate_manual = 2.0
        result = self.interest.compute(
            10000.0, date(2026, 3, 1), date(2026, 3, 11), self.company
        )
        self.assertEqual(result["lines"][0]["reference_rate"], 4.0)
        self.assertEqual(result["lines"][0]["source"], "observation")

    def test_margin_is_per_company(self):
        self.company.interest_margin = 12.0
        result = self.interest.compute(
            10000.0, date(2026, 3, 1), date(2026, 3, 11), self.company
        )
        self.assertEqual(result["rate"], 14.0)

    def test_snapshot_keeps_the_first_calculation(self):
        """Snapshoten ändrar sig inte när referensräntan ändras."""
        result = self.interest.compute(
            10000.0, date(2026, 3, 1), date(2026, 3, 11), self.company
        )
        snapshot = self.interest.snapshot(result)
        self.company.reference_rate_manual = 9.0
        self.assertIn('"amount": 27.4', snapshot)
        self.assertIn('"rate": 10.0', snapshot)

# Copyright 2026 Vertel Sverige AB (https://vertel.se)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from unittest.mock import patch

from odoo import fields
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("-at_install", "post_install")
class TestBackfillAndScheduling(AccountTestInvoicingCommon):
    """Backfill one month per cron run, per-journal interval, manual fetch."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.enable_banking_api_url = "https://api.enablebanking.com"
        cls.company.enable_banking_application_id = "test-app-id"
        cls.journal = cls.company_data["default_journal_sale"]
        cls.journal.sudo().write({"type": "bank", "code": "EBB1"})
        bank_account = cls.env["res.partner.bank"].sudo().create(
            {
                "acc_number": "SE0099999999999999999999",
                "partner_id": cls.company.partner_id.id,
                "account_uuid": "test-uuid",
            }
        )
        cls.journal.sudo().bank_account_id = bank_account
        # The date.range.type belongs to a company, so the test needs its
        # own: the shared one is scoped to another company.
        cls.period_type = (
            cls.env["date.range.type"]
            .sudo()
            .create(
                {
                    "name": "Test Month",
                    "company_id": cls.company.id,
                    "allow_overlap": True,
                }
            )
        )
        cls.fiscalyear = cls.env["account.fiscal.year"].sudo().create(
            {
                "name": "2026",
                "date_from": "2026-01-01",
                "date_to": "2026-12-31",
                "company_id": cls.company.id,
            }
        )
        cls.periods = cls.env["account.period"]
        for month in range(1, 13):
            date_start = fields.Date.to_date(f"2026-{month:02d}-01")
            date_stop = fields.Date.to_date(f"2026-{month:02d}-28")
            cls.periods |= cls.env["account.period"].sudo().create(
                {
                    "fiscalyear_id": cls.fiscalyear.id,
                    "type_id": cls.period_type.id if cls.period_type else False,
                    "date_start": date_start,
                    "date_end": date_stop,
                    "date_stop": date_stop,
                    "name": f"{month:02d}/2026",
                    "company_id": cls.company.id,
                }
            )

    def test_backfill_queues_one_row_per_period(self):
        Sync = self.env["enable.banking.sync"]
        rows = Sync._enable_banking_queue_periods(self.journal, date_from="2026-01-01")
        self.assertEqual(len(rows), 12, "one sync row per fiscal year month")
        self.assertEqual(len(rows.mapped("period_id")), 12)
        self.assertTrue(all(row.state == "pending" for row in rows))

    def test_cron_touches_one_month_per_run(self):
        """One cron run fetches ONE month — the rest wait in the queue."""
        Sync = self.env["enable.banking.sync"]
        Sync._enable_banking_queue_periods(self.journal, date_from="2026-01-01")
        calls = []

        def fake_fetch(self):
            calls.append((self.date_start, self.date_stop))
            self.write({"state": "done"})
            return True

        with patch.object(type(Sync), "action_fetch", fake_fetch):
            Sync._cron_fetch_next_period()
            self.assertEqual(len(calls), 1, "one month per run")
            self.assertEqual(len(Sync.search([("state", "=", "done")])), 1)
            self.assertEqual(
                len(Sync.search([("state", "=", "pending")])), 11, "the rest wait"
            )
            Sync._cron_fetch_next_period()
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0][0], fields.Date.to_date("2026-01-01"))
            self.assertEqual(calls[1][0], fields.Date.to_date("2026-02-01"))

    def test_backfill_resumes_after_interruption(self):
        """Committed months stay done; the next run continues from the
        first pending one — no restart from the fiscal year start."""
        Sync = self.env["enable.banking.sync"]
        rows = Sync._enable_banking_queue_periods(self.journal, date_from="2026-01-01")
        rows[0].write({"state": "done"})
        rows[1].write({"state": "done"})
        (rows - rows[0] - rows[1]).write({"state": "pending"})
        calls = []

        def fake_fetch(self):
            calls.append(self.date_start)
            self.write({"state": "done"})
            return True

        with patch.object(type(Sync), "action_fetch", fake_fetch):
            Sync._cron_fetch_next_period()
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            calls[0], fields.Date.to_date("2026-03-01"),
            "continues from the first pending month, not from January",
        )

    def test_backfill_switches_its_cron_off_when_done(self):
        Sync = self.env["enable.banking.sync"]
        cron = self.env.ref("account_enablebanking.enable_banking_backfill")
        cron.active = True
        Sync.search([]).unlink()
        with patch.object(type(Sync), "action_fetch", lambda self: True):
            Sync._cron_fetch_next_period()
        self.assertFalse(cron.active, "no pending rows -> cron switched off")

    def test_journal_interval_defaults_to_two_weeks(self):
        journal = self.env["account.journal"].sudo().create(
            {
                "name": "Test bank",
                "code": "EBB2",
                "type": "bank",
                "company_id": self.company.id,
            }
        )
        self.assertEqual(journal.enable_banking_sync_interval_number, 2)
        self.assertEqual(journal.enable_banking_sync_interval_type, "weeks")

    def test_two_journals_can_differ(self):
        other = self.env["account.journal"].sudo().create(
            {
                "name": "Test bank 2",
                "code": "EBB3",
                "type": "bank",
                "company_id": self.company.id,
            }
        )
        other.enable_banking_sync_interval_number = 1
        other.enable_banking_sync_interval_type = "months"
        self.assertNotEqual(
            self.journal._compute_interval(), other._compute_interval()
        )

    def test_manual_sync_rejects_reversed_range(self):
        Wizard = self.env["enable.banking.manual.sync"]
        with self.assertRaises(Exception):
            Wizard.create(
                {
                    "journal_id": self.journal.id,
                    "mode": "range",
                    "date_from": "2026-03-31",
                    "date_to": "2026-03-01",
                }
            )

    def test_manual_sync_requires_periods(self):
        Wizard = self.env["enable.banking.manual.sync"]
        with self.assertRaises(Exception):
            Wizard.create({"journal_id": self.journal.id, "mode": "periods"})

    def test_manual_sync_fetches_each_selected_period(self):
        Wizard = self.env["enable.banking.manual.sync"]
        calls = []

        def fake_sync(self):
            calls.append((self.date_from, self.date_to))
            return True

        with patch(
            "odoo.addons.account_enablebanking.models.account_journal."
            "EnableBankingTransactions.action_sync_transactions",
            fake_sync,
        ):
            wizard = Wizard.create(
                {
                    "journal_id": self.journal.id,
                    "mode": "periods",
                    "period_ids": [(6, 0, self.periods[:3].ids)],
                }
            )
            wizard.action_fetch()
        self.assertEqual(len(calls), 3, "one fetch per selected period")
        self.assertEqual(
            [call[0] for call in calls],
            [fields.Date.to_date("2026-01-01"), fields.Date.to_date("2026-02-01"),
             fields.Date.to_date("2026-03-01")],
            "fetched in date order",
        )

    def test_manual_sync_fetches_date_range(self):
        Wizard = self.env["enable.banking.manual.sync"]
        calls = []

        def fake_sync(self):
            calls.append((self.date_from, self.date_to))
            return True

        with patch(
            "odoo.addons.account_enablebanking.models.account_journal."
            "EnableBankingTransactions.action_sync_transactions",
            fake_sync,
        ):
            wizard = Wizard.create(
                {
                    "journal_id": self.journal.id,
                    "mode": "range",
                    "date_from": "2026-01-01",
                    "date_to": "2026-01-31",
                }
            )
            wizard.action_fetch()
        self.assertEqual(
            calls, [(fields.Date.to_date("2026-01-01"),
                     fields.Date.to_date("2026-01-31"))]
        )


@tagged("-at_install", "post_install")
class TestBankBalance(AccountTestInvoicingCommon):
    """Bank balances are stored on account.balance with the bank's own
    reference date, and the opening balance is derived backwards."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.journal = cls.company_data["default_journal_sale"]
        cls.journal.sudo().write({"type": "bank", "code": "EBB4"})

    def test_balance_stored_with_the_banks_reference_date(self):
        self.env["account.balance"].sudo().create(
            {
                "enable_banking_source": "bank",
                "enable_banking_balance_type": "CLBD",
                "enable_banking_reference_date": "2026-03-31",
                "enable_banking_journal_id": self.journal.id,
                "debit": 1000.0,
                "credit": 0.0,
                "date": "2026-03-31",
                "company_id": self.company.id,
            }
        )
        balance = self.env["account.balance"].search(
            [("enable_banking_journal_id", "=", self.journal.id)], limit=1
        )
        self.assertEqual(str(balance.enable_banking_reference_date), "2026-03-31")
        self.assertEqual(balance.enable_banking_balance_type, "CLBD")

    def test_opening_balance_is_derived_backwards(self):
        closing = self.env["account.balance"].sudo().create(
            {
                "enable_banking_source": "bank",
                "enable_banking_balance_type": "CLBD",
                "enable_banking_reference_date": "2026-03-31",
                "enable_banking_journal_id": self.journal.id,
                "debit": 1000.0,
                "credit": 0.0,
                "date": "2026-03-31",
                "company_id": self.company.id,
            }
        )
        Line = self.env["account.bank.statement.line"].sudo()
        Line.create(
            {"journal_id": self.journal.id, "date": "2026-03-15", "amount": 200.0,
             "payment_ref": "in"}
        )
        Line.create(
            {"journal_id": self.journal.id, "date": "2026-03-16", "amount": -50.0,
             "payment_ref": "out"}
        )
        opening = closing._enable_banking_compute_opening()
        self.assertEqual(opening.balance, 850.0, "1000 - (200 - 50)")
        self.assertEqual(opening.enable_banking_balance_type, "OPBD")
        self.assertEqual(opening.enable_banking_source, "computed")

    def test_derived_balance_differs_from_a_bank_balance(self):
        closing = self.env["account.balance"].sudo().create(
            {
                "enable_banking_source": "bank",
                "enable_banking_balance_type": "CLBD",
                "enable_banking_reference_date": "2026-03-31",
                "enable_banking_journal_id": self.journal.id,
                "debit": 500.0,
                "credit": 0.0,
                "date": "2026-03-31",
                "company_id": self.company.id,
            }
        )
        opening = closing._enable_banking_compute_opening()
        self.assertTrue(closing._enable_banking_is_bank_balance())
        self.assertTrue(opening._enable_banking_is_bank_balance())
        self.assertNotEqual(
            closing.enable_banking_source, opening.enable_banking_source,
            "a derived balance must be distinguishable from the bank's own figure",
        )

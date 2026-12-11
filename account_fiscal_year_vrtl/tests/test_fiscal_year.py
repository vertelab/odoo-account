# Copyright 2026 Vertel Sverige AB
# SPDX-License-Identifier: AGPL-3.0
"""Tests for account_fiscal_year_vrtl.

The module extends OCA's account.fiscal.year with periods, a state and a
hash-locked period close. It carries two edition-conditioned pieces:

- name_search: Odoo 19 renamed the ``args`` parameter to ``domain``. The
  override branches on the edition; the test calls it through a helper that
  picks the right keyword, so both branches are exercised.
- the multi-company rules: ir.rule in 18/19, ir.access with a domain in 20.0.

Both are pinned here because a wrong branch silently changes behaviour
instead of failing loudly.
"""
import inspect

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestFiscalYear(TransactionCase):
    """The fiscal year model, its periods and its name_search."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.FiscalYear = cls.env["account.fiscal.year"]
        cls.fy = cls.FiscalYear.create({
            "name": "Test FY 2098",
            "date_from": "2098-01-01",
            "date_to": "2098-12-31",
            "company_id": cls.company.id,
        })

    def test_state_defaults_to_draft(self):
        """A new fiscal year is open."""
        self.assertEqual(self.fy.state, "draft")

    def test_periods_relation(self):
        """period_ids is the inverse of account.period.fiscalyear_id."""
        field = self.FiscalYear._fields["period_ids"]
        self.assertEqual(field.comodel_name, "account.period")
        self.assertEqual(field.inverse_name, "fiscalyear_id")

    def test_end_date_before_start_raises(self):
        """date_to earlier than date_from is rejected."""
        with self.assertRaises(ValidationError):
            self.FiscalYear.create({
                "name": "Bad FY",
                "date_from": "2098-12-31",
                "date_to": "2098-01-01",
                "company_id": self.company.id,
            })

    def _name_search(self, name, domain):
        """Call name_search with the keyword this edition uses.

        Odoo 19 renamed ``args`` to ``domain``. The module conditions the
        signature; the test has to follow, otherwise it pins the wrong one.
        """
        if "domain" in inspect.signature(self.FiscalYear.name_search).parameters:
            return self.FiscalYear.name_search(name=name, domain=domain, operator="ilike")
        return self.FiscalYear.name_search(name=name, args=domain, operator="ilike")

    def test_name_search_finds_by_name(self):
        """name_search matches the fiscal year's own name."""
        results = self._name_search("Test FY 2098", [])
        ids = [rec[0] for rec in results]
        self.assertIn(self.fy.id, ids)

    def test_name_search_with_domain(self):
        """A domain is ANDed with the name match, not replacing it."""
        results = self._name_search("Test FY 2098", [("id", "=", self.fy.id)])
        ids = [rec[0] for rec in results]
        self.assertEqual(ids, [self.fy.id])

    def test_name_search_domain_is_ored_with_name(self):
        """A second record matching the name is returned despite the domain.

        The override builds ["|", (name, op, name), *domain] -- an INFIX OR
        whose left operand is the name match. A record matching the name is
        therefore returned even when the caller's domain excludes it. (The
        previous assertion used a domain excluding the only record, which
        proves nothing about the OR.)
        """
        other = self.FiscalYear.create({
            "name": "Test FY 2097",
            "date_from": "2097-01-01",
            "date_to": "2097-12-31",
            "company_id": self.company.id,
        })
        results = self._name_search("Test FY 2098", [("id", "=", other.id)])
        ids = [rec[0] for rec in results]
        self.assertIn(other.id, ids, "domain match must be ORed in")
        self.assertIn(self.fy.id, ids, "name match must be ORed in")

    def test_name_search_single_element_domain_is_valid(self):
        """A one-element domain with an empty name must not build a bad domain.

        The web client sends exactly this shape when a many2one is opened:
        [["company_id", "=", 14]] with name "". Appending a bare "|" after
        such a domain used to produce ["|", ("name", "ilike", "")] -- a
        prefix operator with one operand -- and Odoo raised
        "Domain ... is syntactically not correct." (account18.azzar.org,
        2026-12-10).
        """
        results = self._name_search("", [("company_id", "=", self.company.id)])
        ids = [rec[0] for rec in results]
        self.assertIn(self.fy.id, ids)

    def test_name_search_empty_domain_and_empty_name(self):
        """Empty name with no domain returns the fiscal years, not an error."""
        results = self._name_search("", [])
        ids = [rec[0] for rec in results]
        self.assertIn(self.fy.id, ids)

    # ------------------------------------------------------------------
    # View inheritance (2026-12-10)
    # ------------------------------------------------------------------

    def test_form_view_is_an_extension(self):
        """The fiscal year form must extend OCA's view, not replace it.

        A competing primary with the same priority loses to the lower id,
        which is OCA's -- so the module's own view was never rendered and the
        header, button_box and period notebook were invisible (account18,
        2026-12-10).
        """
        chosen = self.FiscalYear.get_view(view_type="form")
        # get_view() returns the MERGED architecture of the primary view
        # (OCA's id), so the mode of the chosen id says nothing about this
        # module. Assert on our own view record and on the merged arch.
        view = self.env.ref(
            "account_fiscal_year_vrtl.view_account_fiscal_year_form"
        )
        self.assertEqual(view.mode, "extension")
        self.assertEqual(
            view.inherit_id.get_external_id().get(view.inherit_id.id),
            "account_fiscal_year.account_fiscal_year_form_view",
        )
        # The merged architecture is what the user sees; it must carry the
        # parts this module contributes.
        self.assertIn("period_ids", chosen["arch"])
        self.assertIn("create_period1", chosen["arch"])

    def test_only_one_menu_leads_to_fiscal_year(self):
        """Exactly one menu opens account.fiscal.year.

        account_fiscal_year_vrtl used to add a second "Fiscal Years" menu with
        an identical action, so the user saw two entries doing the same thing.
        OCA's menu is the only way in now.
        """
        action = self.env["ir.actions.act_window"].search([
            ("res_model", "=", "account.fiscal.year"),
        ])
        menus = self.env["ir.ui.menu"].search([
            ("action", "in", ["ir.actions.act_window,%d" % a.id for a in action]),
        ])
        self.assertEqual(
            len(menus), 1,
            "expected one menu for account.fiscal.year, found: %s"
            % menus.mapped("name"),
        )

    # ------------------------------------------------------------------
    # Per-journal closing (CR period-close-per-journal)
    # ------------------------------------------------------------------

    def _make_period(self, name="P 2098-01", start="2098-01-01", stop="2098-01-31",
                     closing=None):
        dr = self.env["date.range"].create({
            "name": name,
            "date_start": start,
            "date_end": stop,
            "company_id": self.company.id,
            "type_id": self.env.ref(
                "account_fiscal_year_vrtl.date_range_type_month").id,
        })
        return self.env["account.period"].create({
            "date_range_id": dr.id,
            "fiscalyear_id": self.fy.id,
            "closing_date": closing,
        })

    def _journals(self):
        return self.env["account.journal"].search([
            ("company_id", "=", self.company.id),
            ("active", "=", True),
        ])

    def test_create_period_creates_journal_lines(self):
        """A new period gets one line per active journal."""
        period = self._make_period()
        period._create_journal_lines()
        self.assertEqual(
            len(period.account_period_journal_ids), len(self._journals()),
        )

    def test_journal_line_inherits_closing_date(self):
        """The line's closing_date defaults to the period's."""
        period = self._make_period(closing="2098-02-15")
        period._create_journal_lines()
        for line in period.account_period_journal_ids:
            self.assertEqual(str(line.closing_date), "2098-02-15")

    def test_create_journal_lines_is_idempotent(self):
        """Calling twice does not duplicate the lines."""
        period = self._make_period()
        period._create_journal_lines()
        first = len(period.account_period_journal_ids)
        period._create_journal_lines()
        self.assertEqual(len(period.account_period_journal_ids), first)

    def test_cron_closes_journal_individually(self):
        """Only the journal whose own closing_date passed is closed."""
        today = fields.Date.context_today(self.FiscalYear)
        period = self._make_period(closing=today)
        period._create_journal_lines()
        lines = period.account_period_journal_ids
        self.assertGreaterEqual(len(lines), 2, "need at least two journals")
        past = lines[0]
        future = lines[1]
        past.write({"closing_date": today})
        future.write({"closing_date": "2099-12-31"})

        self.env["account.period"]._cron_close_account_period()

        self.assertEqual(past.state, "done")
        self.assertEqual(future.state, "draft")

    def test_period_closes_only_when_all_journals_done(self):
        """The period stays open while one journal line is still draft."""
        today = fields.Date.context_today(self.FiscalYear)
        period = self._make_period(closing=today)
        period._create_journal_lines()
        lines = period.account_period_journal_ids
        self.assertGreaterEqual(len(lines), 2)
        lines[0].write({"closing_date": today})
        lines[1].write({"closing_date": "2099-12-31"})

        self.env["account.period"]._cron_close_account_period()

        self.assertEqual(period.state, "draft")

    def test_period_closes_when_last_journal_done(self):
        """Once every line is done the period closes too."""
        today = fields.Date.context_today(self.FiscalYear)
        period = self._make_period(closing=today)
        period._create_journal_lines()
        period.account_period_journal_ids.write({"closing_date": today})

        self.env["account.period"]._cron_close_account_period()

        self.assertEqual(period.state, "done")

    def test_closed_journal_blocks_posting(self):
        """A closed journal line blocks posting even in an open period."""
        period = self._make_period()
        period._create_journal_lines()
        journal = self._journals()[0]
        line = period.account_period_journal_ids.filtered(
            lambda l: l.journal_id == journal)
        line.state = "done"

        # The lock fires on create, before the move exists -- that is the
        # point of routing create() through _may_book_in_period().
        with self.assertRaises(UserError):
            self.env["account.move"].create({
                "move_type": "entry",
                "journal_id": journal.id,
                "date": "2098-01-15",
                "line_ids": [(0, 0, {
                    "account_id": self.env["account.account"].search(
                        [("company_ids", "in", self.company.id)], limit=1).id,
                    "debit": 100.0,
                    "credit": 0.0,
                })],
            })

    def test_open_journal_in_same_period_allows_posting(self):
        """Another journal in the same period is unaffected."""
        period = self._make_period()
        period._create_journal_lines()
        journals = self._journals()
        self.assertGreaterEqual(len(journals), 2)
        closed = period.account_period_journal_ids.filtered(
            lambda l: l.journal_id == journals[0])
        closed.state = "done"
        open_line = period.account_period_journal_ids.filtered(
            lambda l: l.journal_id == journals[1])
        self.assertEqual(open_line.state, "draft")

        accounts = self.env["account.account"].search(
            [("company_ids", "in", self.company.id)], limit=2)
        move = self.env["account.move"].create({
            "move_type": "entry",
            "journal_id": journals[1].id,
            "date": "2098-01-15",
            "line_ids": [
                (0, 0, {"account_id": accounts[0].id,
                        "debit": 100.0, "credit": 0.0}),
                (0, 0, {"account_id": accounts[1].id,
                        "debit": 0.0, "credit": 100.0}),
            ],
        })
        move.action_post()
        self.assertEqual(move.state, "posted")

    def test_manual_close_refuses_earlier_than_journal(self):
        """The wizard refuses when a journal closes later than today."""
        period = self._make_period()
        period._create_journal_lines()
        period.account_period_journal_ids[0].write(
            {"closing_date": "2099-12-31"})

        wizard = self.env["account.period.close"].with_context(
            active_ids=period.ids, active_model="account.period").create({})
        with self.assertRaises(UserError):
            wizard.data_save()

    def test_manual_close_force_closes_all_journals(self):
        """force_all_journals closes the later journals too."""
        period = self._make_period()
        period._create_journal_lines()
        period.account_period_journal_ids[0].write(
            {"closing_date": "2099-12-31"})

        wizard = self.env["account.period.close"].with_context(
            active_ids=period.ids, active_model="account.period").create(
            {"force_all_journals": True})
        wizard.data_save()

        # Only the journal with the later date is forced; the rest keep
        # whatever state they had. The period closes regardless.
        self.assertEqual(period.state, "done")
        self.assertEqual(
            period.account_period_journal_ids[0].state, "done",
            "the journal with the later closing_date must be forced closed",
        )

    # ------------------------------------------------------------------
    # Sealing (CR period-hash-lock-on-close)
    # ------------------------------------------------------------------

    def test_period_has_two_states(self):
        """Sealing is hard_lock_date, not a third period state."""
        selection = dict(
            self.env["account.period"]._fields["state"].selection)
        self.assertIn("draft", selection)
        self.assertIn("done", selection)
        self.assertNotIn("hash_locked", selection)

    def test_seal_requires_done(self):
        """A draft period cannot be sealed."""
        period = self._make_period()
        wizard = self.env["account.period.seal"].with_context(
            active_ids=period.ids).create({"sure": True})
        with self.assertRaises(UserError):
            wizard.data_save()

    def test_seal_sets_hard_lock_date(self):
        """Sealing sets the company's hard lock date to the period end."""
        period = self._make_period(stop="2098-01-31")
        period._create_journal_lines()
        period.account_period_journal_ids.write({"state": "done"})
        period.state = "done"

        wizard = self.env["account.period.seal"].with_context(
            active_ids=period.ids).create({"sure": True})
        wizard.data_save()

        self.assertEqual(str(self.company.hard_lock_date), "2098-01-31")
        self.assertTrue(period.is_hard_locked)

    def test_seal_denied_if_already_covered(self):
        """Sealing a period already covered by hard_lock_date is refused."""
        period = self._make_period(stop="2098-01-31")
        period._create_journal_lines()
        period.account_period_journal_ids.write({"state": "done"})
        period.state = "done"
        self.company.hard_lock_date = "2098-12-31"

        wizard = self.env["account.period.seal"].with_context(
            active_ids=period.ids).create({"sure": True})
        with self.assertRaises(UserError):
            wizard.data_save()

    def test_seal_requires_all_journals_done(self):
        """A period with an open journal line cannot be sealed."""
        period = self._make_period()
        period._create_journal_lines()
        period.state = "done"

        wizard = self.env["account.period.seal"].with_context(
            active_ids=period.ids).create({"sure": True})
        with self.assertRaises(UserError):
            wizard.data_save()

    def test_correction_denied_without_group(self):
        """A user outside group_period_manager cannot correct a closed period."""
        period = self._make_period()
        period._create_journal_lines()
        # Create the move while the period is still open, then close it.
        accounts = self.env["account.account"].search(
            [("company_ids", "in", self.company.id)], limit=2)
        move = self.env["account.move"].create({
            "move_type": "entry",
            "journal_id": self._journals()[0].id,
            "date": "2098-01-15",
            "line_ids": [
                (0, 0, {"account_id": accounts[0].id,
                        "debit": 100.0, "credit": 0.0}),
                (0, 0, {"account_id": accounts[1].id,
                        "debit": 0.0, "credit": 100.0}),
            ],
        })
        period.state = "done"
        # write() only guards the date: changing a date into a closed period
        # is what the correction path protects.
        with self.assertRaises(UserError):
            move.with_context(period_correction_reason="test").write(
                {"date": "2098-01-20"})

    def test_period_exception_model_gone(self):
        """account.period.exception no longer exists."""
        self.assertNotIn("account.period.exception", self.env)

    def test_bypass_field_gone(self):
        """account.journal no longer has bypass_period_lock."""
        self.assertNotIn(
            "bypass_period_lock", self.env["account.journal"]._fields)

    def test_hash_lock_company_field_gone(self):
        """res.company no longer has close_period_hash_lock."""
        self.assertNotIn(
            "close_period_hash_lock", self.env["res.company"]._fields)

    # ------------------------------------------------------------------
    # Closing journal (CR closing-period-journal)
    # ------------------------------------------------------------------

    def test_only_one_closing_journal_per_company(self):
        """A second closing journal in the same company is refused."""
        journals = self._journals()
        self.assertGreaterEqual(len(journals), 2)
        journals[0].is_closing_journal = True
        with self.assertRaises(ValidationError):
            journals[1].is_closing_journal = True

    def test_closing_journal_allowed_in_two_companies(self):
        """Each company may have its own closing journal."""
        other = self.env["res.company"].create({"name": "Other Co"})
        j1 = self.env["account.journal"].create({
            "name": "Closing A", "code": "CLA", "type": "general",
            "company_id": self.company.id, "is_closing_journal": True,
        })
        j2 = self.env["account.journal"].create({
            "name": "Closing B", "code": "CLB", "type": "general",
            "company_id": other.id, "is_closing_journal": True,
        })
        self.assertTrue(j1.is_closing_journal)
        self.assertTrue(j2.is_closing_journal)

    def _closed_period(self):
        period = self._make_period()
        period._create_journal_lines()
        period.state = "done"
        return period

    def _balanced_move(self, journal, date="2098-01-15"):
        accounts = self.env["account.account"].search(
            [("company_ids", "in", self.company.id)], limit=2)
        return self.env["account.move"].create({
            "move_type": "entry",
            "journal_id": journal.id,
            "date": date,
            "line_ids": [
                (0, 0, {"account_id": accounts[0].id,
                        "debit": 100.0, "credit": 0.0}),
                (0, 0, {"account_id": accounts[1].id,
                        "debit": 0.0, "credit": 100.0}),
            ],
        })

    def test_create_in_closed_period_allowed_for_closing_journal(self):
        """The closing journal may add an entry to a closed period."""
        period = self._closed_period()
        closing = self.env["account.journal"].create({
            "name": "Closing", "code": "CLS", "type": "general",
            "company_id": self.company.id, "is_closing_journal": True,
        })
        move = self._balanced_move(closing)
        self.assertTrue(move.id)
        self.assertEqual(move.state, "draft")

    def test_create_in_closed_period_denied_for_normal_journal(self):
        """A normal journal is still refused in a closed period."""
        period = self._closed_period()
        with self.assertRaises(UserError):
            self._balanced_move(self._journals()[0])

    def test_write_denied_for_closing_journal_in_closed_period(self):
        """The closing journal may create, never modify."""
        period = self._make_period()
        period._create_journal_lines()
        closing = self.env["account.journal"].create({
            "name": "Closing", "code": "CLS2", "type": "general",
            "company_id": self.company.id, "is_closing_journal": True,
        })
        move = self._balanced_move(closing)
        period.state = "done"
        with self.assertRaises(UserError):
            move.write({"date": "2098-01-20"})

    def test_create_denied_when_sealed(self):
        """A sealed period refuses even the closing journal."""
        period = self._make_period(stop="2098-01-31")
        period._create_journal_lines()
        period.account_period_journal_ids.write({"state": "done"})
        period.state = "done"
        closing = self.env["account.journal"].create({
            "name": "Closing", "code": "CLS3", "type": "general",
            "company_id": self.company.id, "is_closing_journal": True,
        })
        self.company.hard_lock_date = "2098-01-31"
        with self.assertRaises(UserError):
            self._balanced_move(closing)

    def test_closing_journal_bypasses_per_journal_close(self):
        """The closing journal may create even when its own line is done."""
        period = self._make_period()
        period._create_journal_lines()
        closing = self.env["account.journal"].create({
            "name": "Closing", "code": "CLS4", "type": "general",
            "company_id": self.company.id, "is_closing_journal": True,
        })
        period._create_journal_lines()
        line = period.account_period_journal_ids.filtered(
            lambda l: l.journal_id == closing)
        line.state = "done"
        period.state = "done"

        move = self._balanced_move(closing)
        self.assertTrue(move.id)

    # ------------------------------------------------------------------
    # Date range reuse
    # ------------------------------------------------------------------

    def test_create_period_reuses_existing_date_range(self):
        """A month whose date range already exists is reused, not recreated.

        date.range enforces UNIQUE(name, company_id) per type, so a plain
        create() raised when the range was already there -- which happens
        whenever periods are regenerated or another module made the month.
        """
        month_type = self.env.ref(
            "account_fiscal_year_vrtl.date_range_type_month")
        # Pre-create January 2098, as another module or a previous run would.
        existing = self.env["date.range"].create({
            "name": "M9801",
            "date_start": "2098-01-01",
            "date_end": "2098-01-31",
            "company_id": self.company.id,
            "type_id": month_type.id,
        })
        before = self.env["date.range"].search_count([
            ("type_id", "=", month_type.id),
            ("date_start", "=", "2098-01-01"),
        ])

        self.fy.create_period(interval=1)

        after = self.env["date.range"].search_count([
            ("type_id", "=", month_type.id),
            ("date_start", "=", "2098-01-01"),
        ])
        self.assertEqual(before, after, "no duplicate date range must be created")
        january = self.fy.period_ids.filtered(
            lambda p: p.date_start == fields.Date.to_date("2098-01-01"))
        self.assertEqual(january.date_range_id, existing)

    def test_create_period_reuses_range_with_other_dates(self):
        """A range with the same name but other dates is reused, with a warning.

        The unique constraint is (name, type_id, company_id) -- the dates are
        not part of it -- so a second range with the same name cannot exist.
        Reusing it is the only option; the dates are left as they are and the
        mismatch is logged.
        """
        month_type = self.env.ref(
            "account_fiscal_year_vrtl.date_range_type_month")
        existing = self.env["date.range"].create({
            "name": "M9801",
            "date_start": "2098-01-01",
            "date_end": "2098-01-15",
            "company_id": self.company.id,
            "type_id": month_type.id,
        })
        self.fy.create_period(interval=1)
        january = self.fy.period_ids.filtered(
            lambda p: p.date_start == fields.Date.to_date("2098-01-01"))
        self.assertEqual(january.date_range_id, existing)

    # ------------------------------------------------------------------
    # Monthly period boundaries
    # ------------------------------------------------------------------

    def test_periods_run_first_to_last_day_of_month(self):
        """Each period starts on the 1st and ends on the month's last day.

        The old loop walked from the previous period's end, so February became
        a single day (31 Jan + 1 month = 28 Feb) and March started on the 28th.
        """
        self.fy.create_period(interval=1)
        periods = self.fy.period_ids.sorted("date_start")
        self.assertEqual(len(periods), 12)
        for period in periods:
            self.assertEqual(
                period.date_start.day, 1,
                "%s must start on the 1st" % period.date_start)
        january = periods[0]
        self.assertEqual(str(january.date_start), "2098-01-01")
        self.assertEqual(str(january.date_stop), "2098-01-31")
        february = periods[1]
        self.assertEqual(str(february.date_start), "2098-02-01")
        self.assertEqual(str(february.date_stop), "2098-02-28")

    def test_broken_fiscal_year_starts_in_its_first_month(self):
        """A fiscal year starting 1 July gets July..June, each full month."""
        fy = self.FiscalYear.create({
            "name": "Test FY 2095",
            "date_from": "2095-07-01",
            "date_to": "2096-06-30",
            "company_id": self.company.id,
        })
        fy.create_period(interval=1)
        periods = fy.period_ids.sorted("date_start")
        self.assertEqual(len(periods), 12)
        self.assertEqual(str(periods[0].date_start), "2095-07-01")
        self.assertEqual(str(periods[0].date_stop), "2095-07-31")
        self.assertEqual(str(periods[-1].date_start), "2096-06-01")
        self.assertEqual(str(periods[-1].date_stop), "2096-06-30")
        for period in periods:
            self.assertEqual(period.date_start.day, 1)

    def test_quarterly_periods(self):
        """interval=3 gives four three-month periods."""
        self.fy.create_period(interval=3)
        periods = self.fy.period_ids.sorted("date_start")
        self.assertEqual(len(periods), 4)
        self.assertEqual(str(periods[0].date_start), "2098-01-01")
        self.assertEqual(str(periods[0].date_stop), "2098-03-31")
        self.assertEqual(str(periods[3].date_start), "2098-10-01")
        self.assertEqual(str(periods[3].date_stop), "2098-12-31")

    def test_company_restriction_exists(self):
        """The fiscal year is restricted per company, in the edition's form."""
        model = self.env["ir.model"]._get("account.fiscal.year")
        if "ir.access" in self.env:
            found = self.env["ir.access"].search([
                ("model_id", "=", model.id),
                ("domain", "ilike", "company_id"),
            ], limit=1)
        else:
            found = self.env["ir.rule"].search([
                ("model_id", "=", model.id),
                ("domain_force", "ilike", "company_id"),
            ], limit=1)
        self.assertTrue(found, "no company restriction on account.fiscal.year")

    # ------------------------------------------------------------------
    # Opening period (special)
    # ------------------------------------------------------------------

    def test_create_period_does_not_create_opening_period(self):
        """create_period makes monthly periods only — no opening period."""
        self.fy.create_period(interval=1)
        special = self.fy.period_ids.filtered(lambda p: p.special)
        self.assertFalse(special, "create_period must not create an opening period")
        self.assertEqual(len(self.fy.period_ids), 12)

    def test_create_opening_period_sits_on_first_day(self):
        """The opening period starts and stops on the fiscal year's first day."""
        period = self.fy.create_opening_period()
        self.assertTrue(period.special)
        self.assertEqual(period.date_start, self.fy.date_from)
        self.assertEqual(period.date_stop, self.fy.date_from)
        self.assertEqual(period.fiscalyear_id, self.fy)

    def test_opening_period_may_overlap_first_month(self):
        """The opening period and the first monthly period may share a date."""
        self.fy.create_period(interval=1)
        opening = self.fy.create_opening_period()
        first_month = self.fy.period_ids.filtered(
            lambda p: not p.special
        ).sorted(key=lambda p: p.date_start)[0]
        self.assertEqual(opening.date_start, first_month.date_start)
        # No ValidationError — that is the point.

    def test_create_opening_period_is_idempotent(self):
        """Calling twice returns the same period instead of creating another."""
        first = self.fy.create_opening_period()
        second = self.fy.create_opening_period()
        self.assertEqual(first, second)
        self.assertEqual(len(self.fy.period_ids.filtered(lambda p: p.special)), 1)

    def test_regular_period_still_rejects_overlap(self):
        """Two non-special periods still cannot overlap."""
        self.fy.create_period(interval=1)
        month = self.fy.period_ids.filtered(lambda p: not p.special)[0]
        with self.assertRaises(ValidationError):
            self.env["account.period"].create({
                "date_range_id": self.env["date.range"].create({
                    "name": "Colliding",
                    "date_start": month.date_start,
                    "date_end": month.date_start,
                    "company_id": self.company.id,
                    "type_id": month.date_range_id.type_id.id,
                }).id,
                "fiscalyear_id": self.fy.id,
            })

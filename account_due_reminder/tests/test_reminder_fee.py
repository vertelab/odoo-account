# -*- coding: utf-8 -*-
# Copyright (C) 2026 Vertel Sverige AB
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Late payment fee (förseningsersättning) and booking on the invoice.

Lag (1981:739) 4 a §: 450 kronor between businesses. No fee for a private
customer. Both charges land as their own VAT-free invoice lines, and the
invoice's own product lines are left untouched.
"""

from datetime import date, timedelta

from odoo import fields
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "account_due_reminder")
class TestReminderFee(TransactionCase):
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
        cls.journal = cls.env["account.journal"].search(
            [("type", "=", "sale"), ("company_id", "=", cls.company.id)], limit=1
        )
        cls.income_account = cls.env["account.account"].search(
            [("account_type", "like", "income"), ("company_ids", "in", cls.company.id)],
            limit=1,
        )
        cls.interest_account = cls.env["account.account"].search(
            [("code", "=", "8310"), ("company_ids", "in", cls.company.id)], limit=1
        ) or cls.income_account
        cls.fee_account = cls.env["account.account"].search(
            [("code", "=", "3740"), ("company_ids", "in", cls.company.id)], limit=1
        ) or cls.income_account
        cls.company.write({
            "interest_account_id": cls.interest_account.id,
            "fee_account_id": cls.fee_account.id,
        })
        cls.business = cls.env["res.partner"].create({
            "name": "Kundbolaget AB",
            "is_company": True,
            "company_registry": "5561234567",
        })
        cls.private = cls.env["res.partner"].create({
            "name": "Privatperson",
            "is_company": False,
        })
        cls.line_interest = cls.env["payment.reminder.line"].create({
            "name": "Ränta 10 dagar",
            "delay": 10,
            "charge_interest": True,
            "charge_fee": False,
            "company_id": cls.company.id,
        })
        cls.line_fee = cls.env["payment.reminder.line"].create({
            "name": "Avgift 10 dagar",
            "delay": 11,
            "charge_interest": False,
            "charge_fee": True,
            "company_id": cls.company.id,
        })
        cls.line_both = cls.env["payment.reminder.line"].create({
            "name": "Både ränta och avgift",
            "delay": 12,
            "charge_interest": True,
            "charge_fee": True,
            "company_id": cls.company.id,
        })

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _invoice(self, partner=None, amount=10000.0, due_days=30, post=True):
        partner = partner or self.business
        move = self.env["account.move"].with_company(self.company).create({
            "move_type": "out_invoice",
            "partner_id": partner.id,
            "journal_id": self.journal.id,
            "invoice_date": fields.Date.today() - timedelta(days=due_days + 10),
            "invoice_date_due": fields.Date.today() - timedelta(days=10),
            "invoice_line_ids": [(0, 0, {
                "name": "Tjänst",
                "quantity": 1.0,
                "price_unit": amount,
                "account_id": self.income_account.id,
                "tax_ids": [(6, 0, [])],
            })],
        })
        if post:
            move.action_post()
        return move

    # ------------------------------------------------------------------
    # 3.3 — interest and fee as their own lines
    # ------------------------------------------------------------------

    def test_interest_line_is_added(self):
        move = self._invoice()
        self.assertEqual(move.amount_total, 10000.0)
        move._apply_reminder_charges(self.line_interest)
        move.invalidate_recordset()
        self.assertTrue(move.reminder_interest_charged)
        self.assertEqual(move.amount_total, 10027.40)
        interest_lines = move.invoice_line_ids.filtered(
            lambda l: l.name == "Interest on arrears"
        )
        self.assertEqual(len(interest_lines), 1)
        self.assertEqual(interest_lines.price_unit, 27.40)

    def test_fee_line_is_added(self):
        move = self._invoice()
        move._apply_reminder_charges(self.line_fee)
        move.invalidate_recordset()
        self.assertTrue(move.reminder_fee_charged)
        self.assertEqual(move.amount_total, 10450.0)
        fee_lines = move.invoice_line_ids.filtered(
            lambda l: l.name == "Late payment fee"
        )
        self.assertEqual(len(fee_lines), 1)
        self.assertEqual(fee_lines.price_unit, 450.0)

    def test_both_charges_are_separate_lines(self):
        move = self._invoice()
        move._apply_reminder_charges(self.line_both)
        move.invalidate_recordset()
        names = move.invoice_line_ids.mapped("name")
        self.assertIn("Interest on arrears", names)
        self.assertIn("Late payment fee", names)
        self.assertEqual(move.amount_total, 10000.0 + 27.40 + 450.0)

    def test_charge_lines_are_vat_free(self):
        """Ränta och förseningsersättning är momsfri omsättning (ML 3 kap.)."""
        move = self._invoice()
        move._apply_reminder_charges(self.line_both)
        move.invalidate_recordset()
        charges = move.invoice_line_ids.filtered(
            lambda l: l.name in ("Interest on arrears", "Late payment fee")
        )
        self.assertEqual(len(charges), 2)
        for line in charges:
            self.assertFalse(line.tax_ids)
            self.assertEqual(line.price_subtotal, line.price_unit)
        self.assertEqual(move.amount_tax, 0.0)

    def test_product_lines_are_untouched(self):
        move = self._invoice()
        before = [
            (l.name, l.price_unit, l.quantity, l.discount)
            for l in move.invoice_line_ids
        ]
        move._apply_reminder_charges(self.line_both)
        move.invalidate_recordset()
        after = [
            (l.name, l.price_unit, l.quantity, l.discount)
            for l in move.invoice_line_ids
            if l.name not in ("Interest on arrears", "Late payment fee")
        ]
        self.assertEqual(before, after)

    # ------------------------------------------------------------------
    # 3.4 — private customer, paid invoice
    # ------------------------------------------------------------------

    def test_private_customer_gets_no_fee(self):
        move = self._invoice(partner=self.private)
        move._apply_reminder_charges(self.line_fee)
        move.invalidate_recordset()
        self.assertFalse(move.reminder_fee_charged)
        self.assertEqual(move.amount_total, 10000.0)

    def test_private_customer_still_gets_interest(self):
        move = self._invoice(partner=self.private)
        move._apply_reminder_charges(self.line_interest)
        move.invalidate_recordset()
        self.assertTrue(move.reminder_interest_charged)

    def test_paid_invoice_gets_nothing(self):
        move = self._invoice()
        # Register a full payment through the wizard: the invoice ends up
        # in the 'paid' state, exactly as in production.
        bank_journal = self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", self.company.id)], limit=1
        ) or self.journal
        wizard = self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=move.ids
        ).create({
            "journal_id": bank_journal.id,
            "payment_method_line_id": bank_journal.inbound_payment_method_line_ids[:1].id,
        })
        wizard._create_payments()
        move.invalidate_recordset()
        self.assertEqual(move.payment_state, "paid")
        move._apply_reminder_charges(self.line_both)
        self.assertFalse(move.reminder_interest_charged)
        self.assertFalse(move.reminder_fee_charged)

    # ------------------------------------------------------------------
    # 3.2 — idempotency
    # ------------------------------------------------------------------

    def test_second_run_does_not_duplicate(self):
        move = self._invoice()
        move._apply_reminder_charges(self.line_both)
        move.invalidate_recordset()
        total_after_first = move.amount_total
        move._apply_reminder_charges(self.line_both)
        move.invalidate_recordset()
        self.assertEqual(move.amount_total, total_after_first)
        self.assertEqual(
            len(move.invoice_line_ids.filtered(
                lambda l: l.name in ("Interest on arrears", "Late payment fee")
            )),
            2,
        )

    # ------------------------------------------------------------------
    # 2.1 — company setting changes the fee
    # ------------------------------------------------------------------

    def test_fee_amount_comes_from_the_company(self):
        self.company.fee_amount = 500.0
        move = self._invoice()
        move._apply_reminder_charges(self.line_fee)
        move.invalidate_recordset()
        self.assertEqual(move.amount_total, 10500.0)

    # ------------------------------------------------------------------
    # 2.4 — the snapshot
    # ------------------------------------------------------------------

    def test_interest_snapshot_is_stored(self):
        move = self._invoice()
        move._apply_reminder_charges(self.line_interest)
        move.invalidate_recordset()
        self.assertIn('"rate": 10.0', move.reminder_interest_snapshot)
        self.assertIn('"days": 10', move.reminder_interest_snapshot)

    # ------------------------------------------------------------------
    # Context values for the template
    # ------------------------------------------------------------------

    def test_charges_return_template_context(self):
        move = self._invoice()
        charges = move._apply_reminder_charges(self.line_both)
        self.assertEqual(charges["interest_amount"], 27.40)
        self.assertEqual(charges["interest_rate"], 10.0)
        self.assertEqual(charges["interest_days"], 10)
        self.assertEqual(charges["fee_amount"], 450.0)
        self.assertGreater(charges["new_total"], 10000.0)

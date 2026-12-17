# -*- coding: utf-8 -*-
# Copyright 2026 SFA / Vertel AB
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestPaymentLineUi(TransactionCase):
    """Status and actual payment date of a payment order line."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.partner = cls.env["res.partner"].create(
            {
                "name": "SFA Test Vendor",
                "supplier_rank": 1,
                "bank_ids": [
                    (0, 0, {"acc_number": "1234567890", "acc_type": "bank"})
                ],
            }
        )
        cls.bank_journal = cls.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", cls.company.id)], limit=1
        )
        cls.purchase_journal = cls.env["account.journal"].search(
            [("type", "=", "purchase"), ("company_id", "=", cls.company.id)], limit=1
        )
        cls.payment_mode = cls.env["account.payment.mode"].create(
            {
                "name": "SFA Test Payment Mode",
                "payment_method_id": cls.env.ref(
                    "account.account_payment_method_manual_out"
                ).id,
                "payment_type": "outbound",
                "bank_account_link": "fixed",
                "fixed_journal_id": cls.bank_journal.id,
                "payment_order_ok": True,
            }
        )

    def _create_bill(self, due_date, amount=100.0, ref="SFA-TEST-001"):
        return self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": self.partner.id,
                "journal_id": self.purchase_journal.id,
                "ref": ref,
                "invoice_date": fields.Date.subtract(fields.Date.today(), days=10),
                "date": fields.Date.subtract(fields.Date.today(), days=10),
                "invoice_date_due": due_date,
                "payment_mode_id": self.payment_mode.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Test line",
                            "quantity": 1.0,
                            "price_unit": amount,
                            "tax_ids": [(5, 0, 0)],
                        },
                    )
                ],
            }
        )

    def _payable_lines(self, bill):
        bill.action_post()
        return bill.line_ids.filtered(
            lambda line: line.account_id.account_type == "liability_payable"
        )

    def _create_order(self, payable_lines):
        order = self.env["account.payment.order"].create(
            {
                "payment_mode_id": self.payment_mode.id,
                "journal_id": self.bank_journal.id,
                "payment_type": "outbound",
                "date_prefered": "due",
            }
        )
        payable_lines.create_payment_line_from_move_line(order)
        return order

    def _posted_bill_order(self, due_date=None):
        """A bill, a payment order with one line, confirmed, payment posted."""
        bill = self._create_bill(due_date or fields.Date.today())
        order = self._create_order(self._payable_lines(bill))
        order.draft2open()
        line = order.payment_line_ids
        line.payment_ids.action_post()
        return bill, order, line

    def test_01_payment_state_follows_the_order(self):
        """A line without payment reports the order status."""
        bill = self._create_bill(fields.Date.today())
        order = self._create_order(self._payable_lines(bill))
        line = order.payment_line_ids
        self.assertEqual(line.payment_state, "draft")
        order.draft2open()
        # Payments exist but are not posted yet.
        self.assertEqual(line.payment_state, "confirmed")
        self.assertEqual(len(line.payment_ids), 1)

    def test_02_actual_payment_date_empty_until_posted(self):
        """No money has left the account before the payment is posted."""
        bill = self._create_bill(fields.Date.today())
        order = self._create_order(self._payable_lines(bill))
        line = order.payment_line_ids
        self.assertFalse(line.actual_payment_date)
        order.draft2open()
        self.assertFalse(line.actual_payment_date)

    def test_03_actual_payment_date_from_posted_payment(self):
        """A posted payment gives the journal date as the actual payment date."""
        _bill, _order, line = self._posted_bill_order()
        payment = line.payment_ids
        self.assertEqual(line.actual_payment_date, payment.move_id.date)
        self.assertEqual(line.payment_state, "posted")

    def test_04_due_date_is_used_for_a_bill_not_yet_due(self):
        """A bill not yet due keeps its due date as the execution date."""
        due_date = fields.Date.add(fields.Date.today(), days=20)
        bill = self._create_bill(due_date)
        order = self._create_order(self._payable_lines(bill))
        order.draft2open()
        self.assertEqual(order.payment_line_ids.date, due_date)

    def test_05_overdue_bill_is_paid_immediately(self):
        """An overdue bill is executed today, so it is paid at once."""
        overdue = fields.Date.subtract(fields.Date.today(), days=15)
        bill = self._create_bill(overdue)
        order = self._create_order(self._payable_lines(bill))
        order.draft2open()
        self.assertEqual(order.payment_line_ids.date, fields.Date.today())

    def test_06_payment_date_is_editable_in_draft_only(self):
        """The payment date can be corrected while the order is a draft."""
        bill = self._create_bill(fields.Date.today())
        payable = self._payable_lines(bill)
        order = self._create_order(payable)
        line = order.payment_line_ids
        new_date = fields.Date.add(fields.Date.today(), days=5)
        line.date = new_date
        self.assertEqual(line.date, new_date)

    def test_07_journal_entry_is_reachable_from_the_line(self):
        """The related move_id points at the journal entry, not the item."""
        bill = self._create_bill(fields.Date.today())
        payable = self._payable_lines(bill)
        order = self._create_order(payable)
        line = order.payment_line_ids
        self.assertEqual(line.move_id, bill)
        self.assertEqual(line.move_id, line.move_line_id.move_id)

    def test_08_matched_with_bank_before_reconciliation(self):
        """A bank transaction that is matched but not reconciled is reported,
        and its date becomes the actual payment date."""
        _bill, _order, line = self._posted_bill_order()
        payment = line.payment_ids
        liquidity_lines, _counterpart, _writeoff = payment._seek_for_lines()
        self.assertTrue(liquidity_lines, "the posted payment must have liquidity")
        bank_date = fields.Date.subtract(fields.Date.today(), days=2)
        statement_line = self.env["account.bank.statement.line"].create(
            {
                "payment_ref": "SFA-TEST-BANK",
                "journal_id": self.bank_journal.id,
                "amount": -payment.amount,
                "date": bank_date,
            }
        )
        _st_liquidity, st_suspense, _st_other = statement_line.with_context(
            skip_account_move_synchronization=True
        )._seek_for_lines()
        st_suspense.account_id = liquidity_lines.account_id
        (st_suspense + liquidity_lines).reconcile()
        self.assertTrue(payment.is_matched)
        self.assertFalse(payment.is_reconciled)
        self.assertEqual(line.payment_state, "matched")
        # The real payment date is the day the money hit the bank account.
        self.assertEqual(line.actual_payment_date, bank_date)

    def test_09_cancelled_order_reports_cancelled(self):
        """A cancelled order reports Cancelled, not Draft."""
        bill = self._create_bill(fields.Date.today())
        order = self._create_order(self._payable_lines(bill))
        order.action_cancel()
        self.assertEqual(order.payment_line_ids.payment_state, "cancelled")

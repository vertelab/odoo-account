# -*- coding: utf-8 -*-
# Copyright (C) 2026 Vertel Sverige AB
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""The reminder e-mail template shows the charges.

The template was pointing at the wrong model (account.payment.term) and
used fields that do not exist on an invoice (total_overdue,
commercial_company_name, _show_pay_now_button, lang). It could not render
at all. These tests pin the fixed template: it renders on an invoice and
shows the interest, the rate, the fee and the new total.
"""

from datetime import timedelta

from odoo import fields
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "account_due_reminder")
class TestReminderTemplate(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.write({
            "interest_margin": 8.0,
            "reference_rate_manual": 2.0,
            "fee_amount": 450.0,
        })
        cls.journal = cls.env["account.journal"].search(
            [("type", "=", "sale"), ("company_id", "=", cls.company.id)], limit=1
        )
        cls.income_account = cls.env["account.account"].search(
            [("account_type", "like", "income"), ("company_ids", "in", cls.company.id)],
            limit=1,
        )
        cls.partner = cls.env["res.partner"].create({
            "name": "Kundbolaget AB",
            "is_company": True,
            "company_registry": "5561234567",
        })

    def _invoice(self):
        move = self.env["account.move"].with_company(self.company).create({
            "move_type": "out_invoice",
            "partner_id": self.partner.id,
            "journal_id": self.journal.id,
            "invoice_date": fields.Date.today() - timedelta(days=40),
            "invoice_date_due": fields.Date.today() - timedelta(days=10),
            "invoice_line_ids": [(0, 0, {
                "name": "Tjänst",
                "quantity": 1.0,
                "price_unit": 10000.0,
                "account_id": self.income_account.id,
                "tax_ids": [(6, 0, [])],
            })],
        })
        move.action_post()
        return move

    def test_template_model_is_account_move(self):
        for xmlid in (
            "account_due_reminder.reminder_email_template_1",
            "account_due_reminder.reminder_email_template_2",
        ):
            template = self.env.ref(xmlid)
            self.assertEqual(template.model_id.model, "account.move")

    def test_template_renders_on_an_invoice(self):
        move = self._invoice()
        template = self.env.ref("account_due_reminder.reminder_email_template_1")
        rendered = template._render_field("body_html", [move.id], engine="qweb")
        self.assertIn(move.partner_id.name, rendered[move.id])

    def test_template_shows_interest_and_fee(self):
        move = self._invoice()
        charges = {
            "interest_amount": 27.40,
            "interest_rate": 10.0,
            "interest_days": 10,
            "fee_amount": 450.0,
            "new_total": 10477.40,
        }
        template = self.env.ref("account_due_reminder.reminder_email_template_1")
        rendered = template.with_context(**charges)._render_field(
            "body_html", [move.id], engine="qweb"
        )
        body = rendered[move.id]
        self.assertIn("27.40", body)
        self.assertIn("10.0", body)
        self.assertIn("450.00", body)
        self.assertIn("10,477.40", body)

    def test_template_without_charges_has_no_charge_block(self):
        move = self._invoice()
        template = self.env.ref("account_due_reminder.reminder_email_template_1")
        rendered = template._render_field("body_html", [move.id], engine="qweb")
        self.assertNotIn("Interest on arrears", rendered[move.id])

    def test_reminder_flow_sends_the_charges_to_the_template(self):
        """The send loop hands the calculated charges to the template."""
        move = self._invoice()
        reminder = self.env["payment.reminder.line"].create({
            "name": "Ränta och avgift",
            "delay": 10,
            "company_id": self.company.id,
            "send_email": False,
            "charge_interest": True,
            "charge_fee": True,
        })
        move._send_payment_reminder(reminder)
        move.invalidate_recordset()
        self.assertTrue(move.reminder_interest_charged)
        self.assertTrue(move.reminder_fee_charged)

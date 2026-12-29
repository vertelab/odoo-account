# -*- coding: utf-8 -*-
# Copyright (C) 2026 Vertel Sverige AB
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""The Kivra channel on a reminder line (due-reminder-kivra-channel).

Kivra is an optional channel: `send_kivra` on `payment.reminder.line` makes
`_send_payment_reminder` call `send_reminder()` — but only when
`l10n_se_kivra` is installed (`hasattr`). Without it the field is hidden
and the branch never runs.
"""

from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged


# #if VERSION < "19.0"
@tagged("post_install", "-at_install", "account_due_reminder")
class TestReminderKivra(TransactionCase):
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
        cls.line = cls.env["payment.reminder.line"].create({
            "name": "Kivra-påminnelse",
            "delay": 21,
            "send_email": False,
            "send_sms": False,
            "send_kivra": True,
            "company_id": cls.company.id,
        })

    # ── the field ─────────────────────────────────────────────────────

    def test_01_send_kivra_field_exists(self):
        self.assertIn("send_kivra", self.env["payment.reminder.line"]._fields)
        self.assertTrue(self.line.send_kivra)

    def test_02_kivra_available_follows_the_module(self):
        installed = self.env["ir.module.module"].sudo().search_count([
            ("name", "=", "l10n_se_kivra"), ("state", "=", "installed")])
        self.line.invalidate_recordset()
        self.assertEqual(self.line.kivra_available, bool(installed))

    # ── the branch ────────────────────────────────────────────────────

    def test_03_send_reminder_is_called_when_the_channel_is_on(self):
        move = self.env["account.move"].create({
            "move_type": "out_invoice",
            "partner_id": self.company.partner_id.id,
            "journal_id": self.env["account.journal"].search([
                ("type", "=", "sale"),
                ("company_id", "=", self.company.id)], limit=1).id,
            "invoice_line_ids": [(0, 0, {"name": "T", "quantity": 1,
                                         "price_unit": 100.0})],
        })
        move.action_post()
        with patch.object(type(move), "send_reminder") as mocked:
            move._send_payment_reminder(self.line)
        self.assertEqual(mocked.call_count, 1)

    def test_04_no_call_when_the_channel_is_off(self):
        self.line.send_kivra = False
        move = self.env["account.move"].create({
            "move_type": "out_invoice",
            "partner_id": self.company.partner_id.id,
            "journal_id": self.env["account.journal"].search([
                ("type", "=", "sale"),
                ("company_id", "=", self.company.id)], limit=1).id,
            "invoice_line_ids": [(0, 0, {"name": "T", "quantity": 1,
                                         "price_unit": 100.0})],
        })
        move.action_post()
        with patch.object(type(move), "send_reminder") as mocked:
            move._send_payment_reminder(self.line)
        self.assertEqual(mocked.call_count, 0)

    def test_05_no_dependency_on_l10n_se_kivra(self):
        """The channel is optional: account_due_reminder must not depend on
        l10n_se_kivra (that would point the wrong way)."""
        module = self.env["ir.module.module"].sudo().search(
            [("name", "=", "account_due_reminder")])
        self.assertNotIn("l10n_se_kivra",
                         module.dependencies_id.mapped("name"))
# #endif

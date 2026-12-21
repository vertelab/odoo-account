# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)
"""T/12753 - legacy pre-2.1 views must not block an upgrade.

The 2.1 rewrite deleted two view files and the ``rec_type`` fields, but on a
database upgraded before the rewrite the rows survived. One of them
(``view_asset_profile_extended``) inherits ``account_asset_view_form`` and
still carries ``domain="[('rec_type', '=', 'asset')]"`` on ``profile_id``,
which makes the combined architecture invalid and fails the upgrade of any
module that touches that form.

The legacy row is inserted with SQL on purpose: creating it through the ORM
would validate the architecture and raise on the very error this cleanup
exists to prevent.
"""

import json

from odoo.tests import tagged
from odoo.tests.common import TransactionCase

LEGACY_NAME = "view_asset_profile_extended"
LEGACY_MODULE = "account_deferred_revenue_expenses"

_LEGACY_ARCH = """
<field name="profile_id" position="replace">
    <field name="profile_id" domain="[('rec_type', '=', 'asset')]"/>
</field>
"""


@tagged("post_install", "-at_install")
class TestLegacyViewCleanup(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.parent = cls.env["ir.ui.view"].search(
            [("name", "=", "account.asset.form")], limit=1
        )
        cls.parent_id = cls.parent.id if cls.parent else None

    def _insert_legacy_view(self):
        """Insert the pre-2.1 view row the way a pre-2.1 upgrade left it."""
        cr = self.env.cr
        cr.execute(
            """
            INSERT INTO ir_ui_view
                (name, model, type, mode, priority, active, inherit_id,
                 arch_db, create_date, write_date)
            VALUES (%s, 'account.asset', 'form', 'extension', 16, true, %s,
                    %s::jsonb, now(), now())
            RETURNING id
            """,
            (LEGACY_NAME, self.parent_id, json.dumps({"en_US": _LEGACY_ARCH})),
        )
        view_id = cr.fetchone()[0]
        cr.execute(
            """
            INSERT INTO ir_model_data (module, name, model, res_id, noupdate)
            VALUES (%s, %s, 'ir.ui.view', %s, false)
            """,
            (LEGACY_MODULE, LEGACY_NAME, view_id),
        )
        return view_id

    def _make_legacy_action(self, view_id):
        """A legacy deferred action pointing its search view at the row."""
        cr = self.env.cr
        cr.execute(
            """
            INSERT INTO ir_act_window
                (name, res_model, search_view_id, create_date, write_date)
            VALUES (%s, 'account.asset', %s, now(), now())
            RETURNING id
            """,
            (json.dumps({"en_US": "T12753 legacy deferred"}), view_id),
        )
        return cr.fetchone()[0]

    def test_01_cleanup_removes_the_legacy_view(self):
        from odoo.addons.account_deferred_revenue_expenses.hooks import (
            _remove_legacy_views,
        )

        view_id = self._insert_legacy_view()
        action_id = self._make_legacy_action(view_id)

        _remove_legacy_views(self.env.cr)

        cr = self.env.cr
        cr.execute("SELECT 1 FROM ir_ui_view WHERE id = %s", (view_id,))
        self.assertFalse(
            cr.fetchone(), "the legacy view must be removed by the cleanup"
        )
        cr.execute(
            "SELECT 1 FROM ir_model_data "
            "WHERE module = %s AND name = %s",
            (LEGACY_MODULE, LEGACY_NAME),
        )
        self.assertFalse(cr.fetchone(), "the xmlid must go with the view")
        cr.execute(
            "SELECT search_view_id FROM ir_act_window WHERE id = %s",
            (action_id,),
        )
        self.assertFalse(
            cr.fetchone()[0], "the legacy action must lose its dead pointer"
        )

    def test_02_cleanup_is_idempotent(self):
        from odoo.addons.account_deferred_revenue_expenses.hooks import (
            _remove_legacy_views,
        )

        view_id = self._insert_legacy_view()
        _remove_legacy_views(self.env.cr)
        # Second run must be a silent no-op, not an error.
        _remove_legacy_views(self.env.cr)

        self.env.cr.execute(
            "SELECT 1 FROM ir_ui_view WHERE id = %s", (view_id,)
        )
        self.assertFalse(self.env.cr.fetchone())

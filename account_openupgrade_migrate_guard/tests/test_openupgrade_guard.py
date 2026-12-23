# Copyright 2026 Vertel Sverige AB
# SPDX-License-Identifier: AGPL-3
from odoo.tests import TransactionCase, tagged

from ..openupgrade_guard import _GONE_XMLID


@tagged("post_install", "-at_install")
class TestOpenupgradeGuard(TransactionCase):
    """The guard makes the two OCA 18.0 pre-migration scripts re-runnable."""

    def test_gone_xmlid_returns_none(self):
        self.assertIsNone(self.env.ref(_GONE_XMLID))

    def test_other_xmlid_still_raises(self):
        with self.assertRaises(ValueError):
            self.env.ref("account_openupgrade_migrate_guard.no_such_record")

    def test_rename_columns_is_idempotent(self):
        from openupgradelib import openupgrade

        cr = self.env.cr
        table = "account_openupgrade_migrate_guard_probe"
        legacy = openupgrade.get_legacy_name("src_col")

        def _attr(column):
            cr.execute(
                "SELECT 1 FROM pg_attribute a "
                "JOIN pg_class c ON a.attrelid = c.oid "
                "WHERE c.relname = %s AND a.attname = %s AND a.attnum > 0 "
                "AND NOT a.attisdropped",
                (table, column),
            )
            return bool(cr.fetchone())

        cr.execute("CREATE TABLE IF NOT EXISTS %s (id serial)" % table)
        cr.execute("ALTER TABLE %s ADD COLUMN IF NOT EXISTS src_col int" % table)
        cr.execute("ALTER TABLE %s DROP COLUMN IF EXISTS %s" % (table, legacy))

        # First call: the rename happens (legacy column created).
        openupgrade.rename_columns(cr, {table: [("src_col", None)]})
        self.assertTrue(_attr(legacy))
        self.assertFalse(_attr("src_col"))

        # A retry with both columns present: skipped, no DuplicateColumn.
        cr.execute("ALTER TABLE %s ADD COLUMN src_col int" % table)
        openupgrade.rename_columns(cr, {table: [("src_col", None)]})
        self.assertTrue(_attr(legacy))

        # A call with no source column at all: skipped, no UndefinedColumn.
        cr.execute("ALTER TABLE %s DROP COLUMN src_col" % table)
        openupgrade.rename_columns(cr, {table: [("src_col", None)]})

        cr.execute("DROP TABLE %s" % table)

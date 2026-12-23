# Copyright 2026 Vertel Sverige AB
# SPDX-License-Identifier: AGPL-3
"""Make the OCA 18.0 openupgrade migration scripts safe to re-run.

Loaded at dependency depth 1 (``depends: ['base']``), before
``product_harmonized_system`` (depth 6) and ``account_invoice_import``
(depth 11), so the patches are in place when their pre-migration scripts
run in the same pass.

Two failure modes are closed:

1. ``openupgrade.rename_columns`` is not idempotent. Both OCA scripts call it
   as
       rename_columns(cr, {"res_partner": [("invoice_import_single_line", None)]})
       rename_columns(cr, {"hs_code": [("company_id", None)]})
   If an upgrade is interrupted after the rename, a retry finds both the
   source and the ``openupgrade_legacy_18_0_*`` target (the ORM re-creates
   the old column when the 18.0.1.x code is loaded again) and raises
   ``DuplicateColumn``, aborting the whole upgrade. The upstream guard
   (commit 55255d30) only tests the *source* column, which does not help
   here. The patched ``rename_columns`` skips an entry when its target
   already exists and skips a missing source instead of raising
   ``UndefinedColumn``.

2. ``product_harmonized_system`` 18.0.2.0.0 pre-migration ends with
       rule = env.ref("product_harmonized_system.hs_code_company_rule")
       if rule:
           rule.unlink()
   That XML id is gone in 18.0 (``company_id`` left ``hs.code``, and the
   security XML is no longer in the manifest data list). On a re-run the
   lookup raises ``ValueError``. ``Environment.ref`` is wrapped narrowly:
   only that one xml id returns ``None``; every other lookup behaves as
   before.
"""
import logging

from odoo.api import Environment

_logger = logging.getLogger(__name__)

# The one XML id that must resolve to None instead of raising. It was
# deleted together with the company_id field on hs.code in 18.0.
_GONE_XMLID = "product_harmonized_system.hs_code_company_rule"

_original_ref = Environment.ref
_original_rename_columns = None

try:
    from openupgradelib import openupgrade

    _original_rename_columns = openupgrade.rename_columns
except ImportError:  # pragma: no cover - openupgradelib is a dependency
    _logger.warning(
        "account_openupgrade_migrate_guard: openupgradelib not installed; "
        "the rename_columns patch is not applied"
    )


def _guarded_ref(self, xml_id, raise_if_not_found=True):
    """Return None for the deleted 18.0 rule, keep the normal behaviour else."""
    if xml_id == _GONE_XMLID:
        try:
            return _original_ref(self, xml_id, raise_if_not_found=True)
        except ValueError:
            _logger.info(
                "account_openupgrade_migrate_guard: %s is gone (as in 18.0), "
                "returning None",
                xml_id,
            )
            return None
    return _original_ref(self, xml_id, raise_if_not_found=raise_if_not_found)


def _guarded_rename_columns(cr, column_spec):
    """Rename each (old -> target) pair only when that is actually possible."""
    for table, pairs in column_spec.items():
        for old, new in pairs:
            target = new or openupgrade.get_legacy_name(old)
            if not openupgrade.column_exists(cr, table, old):
                _logger.info(
                    "rename_columns: %s.%s does not exist, skipping", table, old
                )
                continue
            if openupgrade.column_exists(cr, table, target):
                _logger.warning(
                    "rename_columns: %s.%s already exists, leaving %s in place "
                    "(older attempt already renamed it)",
                    table,
                    target,
                    old,
                )
                continue
            _original_rename_columns(cr, {table: [(old, new)]})


def apply_patches():
    """Idempotent: installing, upgrading and plain loading all call this."""
    if _original_rename_columns is not None and (
        openupgrade.rename_columns is not _guarded_rename_columns
    ):
        openupgrade.rename_columns = _guarded_rename_columns
        _logger.info("account_openupgrade_migrate_guard: rename_columns patched")
    if Environment.ref is not _guarded_ref:
        Environment.ref = _guarded_ref
        _logger.info("account_openupgrade_migrate_guard: Environment.ref patched")


apply_patches()

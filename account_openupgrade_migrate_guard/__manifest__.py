# Copyright 2026 Vertel Sverige AB
# SPDX-License-Identifier: AGPL-3
{
    'name': 'Account: Openupgrade Migration Guard',
    'version': '1.0',
    'category': 'Accounting',
    'summary': 'Makes the OCA 18.0 openupgrade migration scripts idempotent',
    'description': '''
Openupgrade Migration Guard
===========================

Makes the two OCA 18.0 pre-migration scripts that rename a column safe to
re-run, and survives the missing XML id in the product_harmonized_system
script.

Why
---

``account_invoice_import`` 18.0.2.0.0 renames
``res_partner.invoice_import_single_line`` to
``openupgrade_legacy_18_0_invoice_import_single_line``. The guard upstream
(commit 55255d30) tests only the *source* column, so a retried upgrade --
where the legacy column already exists from the aborted first attempt --
raises ``DuplicateColumn`` and aborts the entire upgrade.

``product_harmonized_system`` 18.0.2.0.0 renames
``hs_code.company_id`` with no guard at all, and then calls
``env.ref("product_harmonized_system.hs_code_company_rule")`` for a record
that was deleted in 18.0 (company_id left hs.code). That lookup raises
``ValueError``.

This module has ``depends: ['base']`` so it is loaded at dependency depth 1
-- before the depth 6 (product_harmonized_system) and depth 11
(account_invoice_import) migration scripts -- and patches
``openupgrade.rename_columns`` (idempotent) and ``Environment.ref`` (the
deleted XML id returns None).
    ''',
    'author': 'Vertel Sverige AB',
    'website': 'https://vertel.se/apps/odoo-account/account_openupgrade_migrate_guard',
    'license': 'AGPL-3',
    'depends': ['base'],
    'installable': True,
    'application': False,
    'auto_install': False,
}

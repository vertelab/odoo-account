# -*- coding: utf-8 -*-
"""Re-apply the accounting root name AND place the optional menus.

Two things regress when other modules upgrade, and neither is caught by
this module's data files (they are only loaded when THIS module upgrades):

1. The root name. Core's `account` reloads its data files and sv.po on every
   `account` upgrade and wins the jsonb write, so account.menu_finance goes
   back to "Invoicing"/"Fakturering". Measured: it reverted after
   `checkmodule -m account` (and did so again on 2026-12-17 when `account`
   was upgraded at 11:09).

2. The menu placement. The optional menus (Credit Control, Enable Banking
   Payments) and the payment-menu sequence order are repaired by
   `hooks.reparent_optional_menus`, which is called here.

A migration script is the only place in Odoo 18 that runs on every upgrade
of this module — `post_init_hook` only runs on a fresh install, and
`post_load_hook` does not exist (removed after Odoo 15).

Version note: Odoo runs a `migrations/<version>/` script when
`installed_version < version <= new_version`. The earlier 18.0.1.0.11 folder
was created AFTER the module had already been bumped to 1.0.11, so
`11 < 11` was false and its script never ran. This one is a step above the
installed version (1.0.11 -> 1.0.12) so it actually executes.
"""

import logging

_logger = logging.getLogger(__name__)

ACCOUNTING_ROOT = 'account.menu_finance'
LEGACY_ROOT = 'account_accountant_ce.menu_accounting'

ROOT_NAME = {
    'en_US': 'Accounting',
    'en_GB': 'Accounting',
    'sv_SE': 'Bokföring',
}
ROOT_NAME_DEFAULT = 'Accounting'

# Core gives the root an icon; hide it and the app has no icon at all once the
# legacy root is gone. So the rename must leave the icon alone -- but do set it
# when it is missing, so a database where an earlier version cleared it heals.
ROOT_ICON = 'account,static/description/icon.png'


def _apply_accounting_root(env):
    """Rename account.menu_finance in place, one write per active language."""
    menu = env.ref(ACCOUNTING_ROOT, raise_if_not_found=False)
    if not menu:
        _logger.warning(
            "account_accountant_ce: %s not found, nothing to rename",
            ACCOUNTING_ROOT)
        return

    langs = env['res.lang'].search([('active', '=', True)]).mapped('code')
    for lang in langs:
        label = ROOT_NAME.get(lang, ROOT_NAME_DEFAULT)
        menu.with_context(lang=lang).write({'name': label})

    if 'en_US' not in langs:
        menu.with_context(lang='en_US').write({'name': ROOT_NAME['en_US']})

    if not menu.web_icon:
        menu.write({'web_icon': ROOT_ICON})
    _logger.info(
        "account_accountant_ce: renamed %s per language: %s",
        ACCOUNTING_ROOT,
        ', '.join('%s=%s' % (l, ROOT_NAME.get(l, ROOT_NAME_DEFAULT))
                  for l in langs))


def _migrate_legacy_root(env):
    legacy = env.ref(LEGACY_ROOT, raise_if_not_found=False)
    if not legacy:
        return
    target = env.ref(ACCOUNTING_ROOT, raise_if_not_found=False)
    if not target:
        _logger.warning(
            "account_accountant_ce: %s missing, cannot migrate %s",
            ACCOUNTING_ROOT, LEGACY_ROOT)
        return
    children = legacy.child_id
    if children:
        children.write({'parent_id': target.id})
    if not legacy.child_id:
        legacy.unlink()


def migrate(cr, version):
    if not version:
        return
    from odoo import api, SUPERUSER_ID
    from odoo.addons.account_accountant_ce.hooks import (
        reparent_optional_menus,
        check_hidden_root_menus,
        load_contract_settings_view,
    )
    env = api.Environment(cr, SUPERUSER_ID, {})
    _migrate_legacy_root(env)
    _apply_accounting_root(env)
    moved = reparent_optional_menus(cr)
    if moved:
        _logger.info(
            "account_accountant_ce: reparented optional menus: %s",
            ", ".join(moved))
    check_hidden_root_menus(env)
    load_contract_settings_view(env)

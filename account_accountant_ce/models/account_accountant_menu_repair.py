# -*- coding: utf-8 -*-
# Copyright (C) 2026- Vertel Sverige AB
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

"""Reparera rotmenynamnet och menyplaceringen med jämna mellanrum.

VARFÖR EN CRON

`account.menu_finance.name` är ett översatt jsonb-fält och den sista
skrivaren vinner. Core:s `account`-modul laddar om sina datafiler och sin
sv.po vid varje uppgradering av `account` och skriver då tillbaka
"Invoicing"/"Fakturering" — mätt 2026-12-17 (11:09) när `account`
uppgraderades och namnet gick tillbaka från "Accounting"/"Bokföring".

En migrationsskript i den här modulen reparerar namnet, men Odoo kör bara
`migrations/<version>/` när modulens version ändras (och bara när
`installed < version <= new`). Att bumpa versionen varje gång `account`
uppgraderas är inte hållbart.

Därför den här crön: den körs periodiskt, tittar på det faktiska namnet och
skriver bara om det har fallit tillbaka. Idempotent — inget skrivs när allt
är rätt.

Menyplaceringen lagas i samma körning: `reparent_optional_menus` i hooks.py
sätter tillbaka de två valfria menyerna och sequence-ordningen under Vendors
när en uppgradering av `account_payment_order` eller `hr_expense` har rört
dem.
"""

import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

ACCOUNTING_ROOT = 'account.menu_finance'

# Samma tabell som migrations/18.0.1.0.2/post-migrate.py. Core skriver
# "Invoicing" (en_US/en_GB) och sv.po skriver "Fakturering" (sv_SE); den här
# modulen vill ha Enterprise-namnet "Accounting" och den svenska termen
# "Bokföring".
ROOT_NAME = {
    'en_US': 'Accounting',
    'en_GB': 'Accounting',
    'sv_SE': 'Bokföring',
}
ROOT_NAME_DEFAULT = 'Accounting'

ROOT_ICON = 'account,static/description/icon.png'


class AccountAccountantMenuRepair(models.AbstractModel):
    _name = 'account.accountant.menu.repair'
    _description = 'Repair the accounting root name and menu placement'

    @api.model
    def _repair_root_name(self):
        """Sätt tillbaka rotnamnet om core har skrivit över det."""
        menu = self.env.ref(ACCOUNTING_ROOT, raise_if_not_found=False)
        if not menu:
            return False

        changed = False
        langs = self.env['res.lang'].search([('active', '=', True)]).mapped('code')
        for lang in langs:
            label = ROOT_NAME.get(lang, ROOT_NAME_DEFAULT)
            current = menu.with_context(lang=lang).name
            if current != label:
                menu.with_context(lang=lang).write({'name': label})
                changed = True
        if 'en_US' not in langs:
            if menu.with_context(lang='en_US').name != ROOT_NAME['en_US']:
                menu.with_context(lang='en_US').write(
                    {'name': ROOT_NAME['en_US']})
                changed = True

        if not menu.web_icon:
            menu.write({'web_icon': ROOT_ICON})
            changed = True

        if changed:
            _logger.info(
                "account_accountant_ce: repaired the accounting root name "
                "(core's account upgrade had overwritten it)")
        return changed

    @api.model
    def _repair_parent_paths(self):
        """Laga ir.ui.menu.parent_path om den inte följer parent_id.

        ir.ui.menu har `_parent_store`; `child_of` matchar mot parent_path.
        En rå UPDATE av parent_id (som reparent_optional_menus gör, och som
        den manuella DB-reparationen 2026-12-17 gjorde för 176 menyer) lämnar
        den gamla sökvägen kvar. Då hittar menyträdet inte menyn, appen får
        children: [] och actionID: False, och klick gör inget.

        Kontrollen är en LIKE-fråga per meny i trädet — billig — och vi
        räknar bara om när något faktiskt avviker.
        """
        self.env.cr.execute(
            "SELECT id, parent_id, parent_path FROM ir_ui_menu "
            "WHERE parent_id IS NOT NULL"
        )
        rows = self.env.cr.fetchall()
        bad = []
        for menu_id, parent_id, parent_path in rows:
            # parent_path ska sluta på '<parent_id>/<menu_id>/'
            parts = (parent_path or "").rstrip("/").split("/")
            if len(parts) < 2 or parts[-1] != str(menu_id) \
                    or parts[-2] != str(parent_id):
                bad.append(menu_id)
        if not bad:
            return 0

        _logger.warning(
            "account_accountant_ce: %d ir.ui.menu rows have a stale "
            "parent_path (e.g. %s) — recomputing",
            len(bad), ", ".join(str(i) for i in bad[:10]))
        self.env["ir.ui.menu"]._parent_store_compute()
        return len(bad)

    @api.model
    def _cron_repair_menu_tree(self):
        """Cron: laga rotnamnet och de valfria menyernas placering."""
        from odoo.addons.account_accountant_ce.hooks import (
            reparent_optional_menus,
        )
        self._repair_root_name()
        moved = reparent_optional_menus(self.env.cr)
        if moved:
            _logger.info(
                "account_accountant_ce: cron reparented optional menus: %s",
                ", ".join(moved))
        fixed = self._repair_parent_paths()
        if fixed:
            _logger.info(
                "account_accountant_ce: cron repaired parent_path on %d menus",
                fixed)

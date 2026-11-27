# -*- coding: utf-8 -*-
# Copyright (C) 2026- Vertel Sverige AB
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

"""Inställningsfält för moduler som inte är hårdvaruberoenden.

Varför ett `module_`-fält och inte en hård beroende-deklaration:

    `res.config.settings.execute()` letar upp varje fält som heter
    `module_<namn>`, slår upp modulen i `ir.module.module` och
    installerar/avinstallerar den när användaren sparar. Fältet är alltså
    en *knapp*, inte en beroende-deklaration.

    Kärnan gör exakt detta själv: `account` deklarerar
    `module_account_extract` (account/models/res_config_settings.py:104)
    utan att bero på `account_extract`. Mönstret är sanktionerat.

⚠ FÄLLAN — läs innan du lägger till ett fält:

    Fältet `module_<namn>` kräver att modulen finns i `ir.module_module`
    (tabellen `ir_module_module`). Finns den inte blir fältet ett fält som
    pekar på ingenting, och hela Settings-sidan kraschar i onWillStart med

        "res.config.settings"."module_X" field is undefined.

    Det hände l10n_se_extended (commit e166e14): en settings-vy pekade på
    41 module_*-fält varav flera var pensionerade (account_period_vrtl,
    installable=False) och aldrig kunde lösas. Vyn fick tas bort.

    Kontrollera därför ALLTID innan ett nytt fält läggs till:

        SELECT name, state FROM ir_module_module WHERE name = '<modul>';

    Ger frågan noll rader är fältet förbjudet i den här modulen. Alla
    moduler nedan är verifierade i luke18 2026-11-27.
"""

from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # ── Digitalisering ────────────────────────────────────────────────
    module_account_invoice_ai = fields.Boolean(
        string='AI Invoice Processing',
        help='Digitize PDF and scanned supplier invoices with AI. '
             'Installs account_invoice_ai (requires ai_agent, '
             'account_invoice_import and purchase).',
    )

    # ── Leverantörsbetalningar ────────────────────────────────────────
    module_l10n_se_account_payment_order = fields.Boolean(
        string='Swedish Payment Orders',
        help='Payment orders for Bankgiro, Plusgiro and SEPA. '
             'Installs l10n_se_account_payment_order (requires '
             'account_payment_order).',
    )
    module_l10n_se_credit_transfer = fields.Boolean(
        string='SEPA Credit Transfer (ISO 20022)',
        help='Generate ISO 20022 XML payment files for Swedish domestic '
             'credit transfers. Installs l10n_se_credit_transfer.',
    )

    # ── Intrastat ─────────────────────────────────────────────────────
    module_l10n_se_intrastat_product = fields.Boolean(
        string='Swedish Intrastat (SCB)',
        help='Intrastat product declaration to SCB as EDAS XML. '
             'Installs l10n_se_intrastat_product (requires '
             'intrastat_product and l10n_se_tax_report).',
    )

    # ── Automatiska växelkurser ───────────────────────────────────────
    module_currency_rate_update = fields.Boolean(
        string='Automatic Currency Rates',
        help='Update exchange rates automatically from a provider. '
             'Installs currency_rate_update (OCA), which provides the '
             'European Central Bank provider.',
    )
    module_l10n_se_currency_riksbank = fields.Boolean(
        string='Sveriges Riksbank',
        help='Add Sveriges Riksbank as a currency rate provider (daily SEK '
             'rates via REST). Installs l10n_se_currency_riksbank '
             '(requires currency_rate_update).',
    )

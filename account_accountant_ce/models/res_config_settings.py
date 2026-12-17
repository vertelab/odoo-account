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

import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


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
    #
    # THREE fields, one visible checkbox and one radio choice:
    #
    #   module_currency_rate_update       the expander. Installs OCA's
    #                                     currency_rate_update, which is what
    #                                     adds the ECB provider.
    #   currency_rate_provider            the choice. 'ecb' needs only the
    #                                     module above; 'riksbank' needs
    #                                     l10n_se_currency_riksbank too.
    #   module_l10n_se_currency_riksbank  driven by the choice, never a
    #                                     checkbox of its own — it is a
    #                                     SELECTION, not an install decision.
    #
    # WHY A RADIO AND NOT TWO CHECKBOXES:
    #   res.currency.rate.provider is unique per (service, company), so two
    #   active providers are legal in the schema. But ECB and Riksbank both
    #   publish EUR/SEK, so two active providers write the same rate from
    #   two sources and fight over res.currency.rate. The rule is ONE
    #   provider at a time, enforced in set_values() below.
    module_currency_rate_update = fields.Boolean(
        string='Automatic Currency Rates',
        help='Update exchange rates automatically from a provider. '
             'Installs currency_rate_update (OCA).',
    )
    currency_rate_provider = fields.Selection(
        [('ecb', 'European Central Bank'),
         ('riksbank', 'Sveriges Riksbank')],
        string='Rate Provider',
        default='ecb',
        help='Which source the exchange rates are fetched from. Only one '
             'provider can be active at a time — they publish the same '
             'rates and would overwrite each other.',
    )
    module_l10n_se_currency_riksbank = fields.Boolean(
        string='Sveriges Riksbank',
        help='Add Sveriges Riksbank as a currency rate provider (daily SEK '
             'rates via REST). Installs l10n_se_currency_riksbank '
             '(requires currency_rate_update). Drives the provider choice.',
    )

    # ── Avtal (fyller OCA contract:s tomma block) ──────────────────────
    # OCA:s contract-vy monterar ett tomt <block name="contract"> som
    # contract_line_successor fyller. Utan den modulen är blocket en rubrik
    # utan innehåll — se commit 972a58ba i OCA/contract, som flyttade fältet
    # hit men lämnade blocket kvar.
    #
    # ⚠ Fältet kräver att contract_line_successor finns i ir_module_module.
    # Modulen ligger i OCA/contract (klonad), men registreras först efter
    # repo_apply eller Apps -> Update Apps List.
    module_contract_line_successor = fields.Boolean(
        string='New Line on Renewal',
        help='Create a new contract line on renewal and link it to the '
             'original as successor, instead of extending the end date. '
             'Installs contract_line_successor (requires contract).',
    )


    # ── Automatiska växelkurser: en provider i taget ──────────────────
    #
    # `currency_rate_provider` is stored in ir.config_parameter (it is not a
    # company field — the provider model already carries company_id).
    #
    # set_values() does three things the checkbox alone cannot:
    #   1. mirrors the choice onto module_l10n_se_currency_riksbank, so the
    #      module is installed/removed by the radio rather than by a second
    #      checkbox;
    #   2. deactivates every OTHER provider of the company, which is the
    #      "one provider at a time" rule;
    #   3. leaves the provider records themselves alone — creating them is
    #      the user's job on the Currency Rates Provider screen, because a
    #      provider needs a currency list that this form cannot guess.
    @api.onchange('currency_rate_provider')
    def _onchange_currency_rate_provider(self):
        self.module_l10n_se_currency_riksbank = (
            self.currency_rate_provider == 'riksbank')

    @api.onchange('module_currency_rate_update')
    def _onchange_module_currency_rate_update(self):
        if not self.module_currency_rate_update:
            self.currency_rate_provider = 'ecb'

    def get_values(self):
        res = super().get_values()
        param = self.env['ir.config_parameter'].sudo()
        res['currency_rate_provider'] = (
            param.get_param('account_accountant_ce.currency_rate_provider')
            or 'ecb')
        return res

    def set_values(self):
        super().set_values()
        param = self.env['ir.config_parameter'].sudo()
        param.set_param('account_accountant_ce.currency_rate_provider',
                        self.currency_rate_provider or 'ecb')
        self._enforce_single_rate_provider()

    def _enforce_single_rate_provider(self):
        """Keep exactly one active currency rate provider per company.

        ECB and Riksbank both publish EUR/SEK. Two active providers write the
        same res.currency.rate from two sources, and the last cron run wins —
        silently. So when a choice is made, every other provider is
        deactivated rather than deleted: deactivating is reversible and keeps
        the provider's currency list for the user.
        """
        if not self.module_currency_rate_update:
            return
        Provider = self.env['res.currency.rate.provider'].sudo()
        if 'service' not in Provider._fields:
            # currency_rate_update is being installed in this same transaction.
            return
        wanted = 'ECB' if self.currency_rate_provider == 'ecb' else 'RIKSBANK'
        company = self.env.company
        others = Provider.search([
            ('company_id', '=', company.id),
            ('service', '!=', wanted),
            ('active', '=', True),
        ])
        if others:
            others.write({'active': False})
            _logger.info(
                "account_accountant_ce: deactivated currency rate provider(s) "
                "%s — only one may be active per company",
                ', '.join(others.mapped('name')))
        wanted_provider = Provider.search([
            ('company_id', '=', company.id),
            ('service', '=', wanted),
        ], limit=1)
        if wanted_provider and not wanted_provider.active:
            wanted_provider.write({'active': True})

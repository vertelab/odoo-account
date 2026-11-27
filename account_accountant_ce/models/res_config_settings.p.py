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

Varför det är säkert HÄR men inte i l10n_se_extended:

    Fältet `module_<namn>` kräver att modulen finns i `ir.module.module`
    — annars blir det ett fält som pekar på ingenting. I luke18 är
    `account_invoice_ai` registrerad (state=uninstalled), så uppslaget
    `IrModule._get('account_invoice_ai')` returnerar en post och
    installationen går igenom.

    Historiken i l10n_se_extended (commit e166e14) visade vad som händer
    när vyn refererar ett `module_*`-fält som inte kan lösas: hela
    Settings-sidan kraschar i onWillStart med
    `"res.config.settings"."module_X" field is undefined.` Skillnaden är
    att den vyn pekade på 41 moduler varav flera var pensionerade
    (account_period_vrtl, installable=False) — de kunde aldrig lösas på
    någon installation. Här pekar fältet på en modul som finns.

    Kontrollera därför ALLTID innan ett nytt fält läggs till:

        SELECT name, state FROM ir_module_module
         WHERE name = 'account_invoice_ai';

    Ger frågan noll rader är fältet förbjudet i den här modulen.
"""

from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    module_account_invoice_ai = fields.Boolean(
        string='AI Invoice Processing',
        help='Digitize PDF and scanned supplier invoices with AI. '
             'Installs account_invoice_ai (requires ai_agent, '
             'account_invoice_import and purchase).',
    )

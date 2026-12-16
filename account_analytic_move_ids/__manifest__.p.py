# -*- coding: utf-8 -*-
##############################################################################
#
#    Odoo SA, Open Source Management Solution, third party addon
#    Copyright (C) 2021- Vertel Sverige AB (<https://vertel.se>).
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU Affero General Public License as
#    published by the Free Software Foundation, either version 3 of the
#    License, or (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU Affero General Public License for more details.
#
#    You should have received a copy of the GNU Affero General Public License
#    along with this program. If not, see <http://www.gnu.org/licenses/>.
#
##############################################################################

{
    'name': 'Account: Analytic Move Ids',
    'version': '1.0',
    # Version ledger: 14.0 = Odoo version. 1 = Major. Non regressionable code. 2 = Minor. New features that are regressionable. 3 = Bug fixes
    'summary': 'Account Analytic Move Ids.',
    'category': 'Accounting',
    'description': '',
    #'sequence': '1'
    'author': 'Vertel Sverige AB',
    'website': 'https://vertel.se/apps/odoo-account/account_analytic_move_ids',
    'images': ['static/description/banner.png'], # 560x280 px
    'license': 'AGPL-3',
    'contributor': '',
    'maintainer': 'Vertel Sverige AB',
    'repository': 'https://github.com/vertelab/odoo-account',
    'description': """
Account Analytic Move Ids
========================================================
    """,
    'depends': ['analytic', 'account'],
    'data': [
        # ~ 'views/account_move_views.xml'
    ],
    'demo': [],
    'qweb': [],
    # INTE PORTBAR till Odoo 18+: modulen är skriven för Odoo 14 och vilar på
    # saker som inte finns i CE längre:
    #   - _inherit 'account.analytic.default' (Enterprise-modell, finns inte i
    #     OCB 18/19/20) -> TypeError: Model 'account.analytic.default' does not
    #     exist in registry, vid registry-load
    #   - analytic_account_id på account.move.line (borttaget, ersatt av
    #     analytic_distribution)
    #   - _prepare_analytic_line (heter _prepare_analytic_lines i 18+)
    #   - _get_analytic_tag_ids (borttaget)
    # Kräver omskrivning mot analytic_distribution, inte en enradare.
    'installable': False,
    'application': False,
    'auto_install': False,
}
# vim:expandtab:smartindent:tabstop=4:softtabstop=4:shiftwidth=4:

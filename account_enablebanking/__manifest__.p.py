# -*- coding: utf-8 -*-
##############################################################################
#
#    Odoo SA, Open Source Management Solution, third party addon
#    Copyright (C) 2024- Vertel Sverige AB (<https://vertel.se>).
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
    'name': 'Account: Enable Banking API',
    'version': '1.2.9',
    'summary': 'Imports bank transactions through the Enable Banking API.',
    'category': 'Accounting',
    'description': '''
Enable Banking API
==================

    Imports bank transactions through the Enable Banking API.

    Features:

        - Web integration: Exposes HTTP endpoints for external systems.
        - Automation: Scheduled jobs: Sync Enable Banking Transactions, Check Enable Banking Payment Status.
        - UI Integration: Extends 6 view(s) in the Odoo interface.
        - Extends Odoo: Builds on account.journal, account.payment.order, code, enable.banking.payment.
    ''',
    'sequence': '20',
    'author': 'Vertel Sverige AB',
    'website': 'https://vertel.se/apps/odoo-account/account_enablebanking',
    'images': ['/static/description/banner.png'],  # 560x280 px.
    'license': 'AGPL-3',
    'contributor': '',
    'maintainer': 'Vertel Sverige AB',
    'repository': 'https://github.com/vertelab/odoo-account',
    'depends': ['account', 'contacts', 'base', 'product', 'mail',
                'account_payment_order',
                'account_fiscal_year_vrtl',
                'account_fiscal_year_closing',
                'account_fiscal_year_mis'],
    'data': [
        # #if VERSION >= "20.0"
        'security/ir.access.csv',
        # #else
        'security/ir.model.access.csv',
        # #endif
        'data/ir_config_parameter.xml',
        'data/ir_cron.xml',
        'views/account_journal_view.xml',
        'views/enable_banking_wizard_view.xml',
        'views/enable_banking_manual_sync_view.xml',
        'views/res_bank_view.xml',
        'views/res_company_view.xml',
        'views/account_balance_view.xml',
        'views/enable_banking_payment_views.xml',
    ],
    'demo': ['demo/demo_kundfaktura.xml'],
    'qweb': [],
    'installable': True,
}

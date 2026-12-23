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
    'name': 'Account: Invoice Payment Reminder',
    'version': '1.2.0',
    'summary': 'Sends automatic payment reminders for overdue invoices.',
    'category': 'Accounting',
    'description': '''
Invoice Payment Reminder
========================

    Sends automatic payment reminders for overdue invoices.

    Features:

        - Automation: Scheduled jobs: Account Report Followup; Execute followup.
        - UI Integration: Extends 4 view(s) in the Odoo interface.
        - Extends Odoo: Builds on account.move, account.payment.plan, account.payment.term, mail.activity.type.
    ''',
    'author': 'Vertel Sverige AB',
    'website': 'https://vertel.se/apps/odoo-account/account_due_reminder',
    'license': 'AGPL-3',
    'maintainer': 'Vertel Sverige AB',
    'repository': 'https://github.com/vertelab/odoo-account',
    # 'sms' is required: payment.reminder.line.sms_template_id points at
    # sms.template, and without the module that model does not exist, so the
    # view domain fails to validate on install.
    'depends': ['account', 'contract_invoicingplan', 'sms'],
    'data': [
        # #if VERSION >= "20.0"
        'security/ir.access.csv',
        # #else
        'security/ir.model.access.csv',
        # #endif
        'views/payment_reminder_line_views.xml',
        'views/account_payment_terms_views.xml',
        'views/account_move_views.xml',
        'views/account_payment_plan_views.xml',
        'views/res_config_settings_views.xml',
        'data/account_followup_data.xml',
        'data/cron.xml',
    ],
    'installable': 'True',
}

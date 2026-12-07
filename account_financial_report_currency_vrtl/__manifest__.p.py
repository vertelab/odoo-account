# -*- coding: utf-8 -*-
##############################################################################
#
#    Odoo SA, Open Source Management Solution, third party addon
#    Copyright (C) 2025- Vertel Sverige AB (<https://vertel.se>).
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

    'name': 'Open Items — currency valuation (Vertel)',
    # ⚠️ No edition prefix in a p-file (odoo-pfiles, Fällan 6). The old
    # '18.0.1.1.0' made check_version() reject the module on 19.0/20.0, and
    # it was LOWER than the 18.0.2.2.0 that production has installed — so
    # the production code could never be re-deployed from source.
    # 2.3.0 is above 2.2.0: the open-items row replacement must run after
    # account_partner_statement's cell removal (T/11521, 2026-12-07).
    'version': '2.3.0',
    'summary': 'Show open items in the company currency with the currency '
               'difference per line',
    'category': 'Accounting/Accounting',
    'description': """
Open Items with currency valuation
==================================

OCA's Open Items report lists every open item for every partner, but the
amount columns are in the transaction currency: a EUR invoice shows the EUR
figure twice and never the SEK value the balance sheet carries. At a year-end
closing that is the one number you need.

This module adds the company-currency view on top of OCA's report:

* **Original in SEK** — the line as it was booked, in the company currency.
* **Remaining in SEK** — what is still open. A foreign-currency line is
  translated at the exchange rate of the report's *To* date, not at the
  transaction rate.
* **Currency original** — the transaction currency, blank for a SEK line.
* **Currency difference** — Original in SEK minus Remaining in SEK, blank
  for a SEK line. This is the amount the closing revaluation is about.

OCA's own *Cur. Original* and *Cur. Residual* columns are kept, so the
transaction-currency figures stay visible next to the company-currency ones.

The report is a calculation basis, not a posting: nothing is written to the
ledger. l10n_se_currency_revaluation books the difference per partner on
3960/7960.

Background: T/11521.
    """,
    'author': 'Vertel Sverige AB',
    'website': 'https://vertel.se/apps/odoo-account/account_financial_report_currency_vrtl',
    'license': 'AGPL-3',
    'maintainer': 'Vertel Sverige AB',
    'depends': [
        'account_financial_report',
        'report_xlsx_helper',
    ],
    'data': [
        'wizard/open_items_wizard.xml',
        'report/templates/open_items.xml',
    ],
    'installable': True,
    'auto_install': False,
    'application': False,
}

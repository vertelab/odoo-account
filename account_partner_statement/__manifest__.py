# -*- coding: utf-8 -*-
##############################################################################
#
#    Odoo SA, Open Source Management Solution, third party addon
#    Copyright (C) 2026- Vertel Sverige AB (<https://vertel.se>).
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
#    along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
##############################################################################

{
    'name': 'Partner Statement (Vertel)',
    # 1.4: views/open_items_report.xml must be applied BEFORE
    # account_financial_report_currency_vrtl, which replaces the same rows.
    # The old shared priority 99 was sorted by id, so on a fresh install the
    # other module ran first and this one's xpath found nothing (T/11521,
    # 2026-12-07).
    #
    # 1.4 and not 1.3: production carried 18.0.1.4, and a version below what
    # a database has installed makes an upgrade a silent downgrade.
    'version': '1.4',
    'summary': 'Currency statement for partners: amounts in SEK with the '
               'currency difference',
    'category': 'Accounting/Accounting',
    'description': """
Extends OCA partner_statement with a consistent sign convention and a
statement of the open items in the company currency.

Features:

* Amounts owed by the customer are positive, credit balances (credit
  notes, unapplied prepayments) are negative.
* Every amount is shown in the company currency: the booked amount, and
  the amount still open translated at the statement date.
* The transaction currency is shown as a code, and the difference between
  the two amounts as its own column, split into the realised and the
  unrealised part.
* The same column set in the XLSX export (OCA's spreadsheet layout is in
  the transaction currency, so HTML/PDF and Excel disagreed).

Background (T/11336): prepayments that have been reconciled against
invoices disappear from the OCA open-items reports, and the remaining
prepayment amount is not visible.
Background (T/11521): the statement is the calculation basis for the
currency revaluation — see the README for the column definitions.

Module name: account_partner_statement. It was partner_statement_vrtl until
2026-12-07; the module was renamed so that the module name says what it
extends (account) instead of repeating the OCA name. Odoo identifies a module
by its DIRECTORY name, so the directory, the website URL and every xmlid
reference move together.
    """,
    'author': 'Vertel Sverige AB',
    'website': 'https://vertel.se/apps/odoo-account/account_partner_statement',
    'license': 'AGPL-3',
    'maintainer': 'Vertel Sverige AB',
    'depends': [
        'partner_statement',
        'report_xlsx_helper',
        # views/open_items_report.xml inherits three templates from it. It was
        # missing from depends, so the module could not be installed on a
        # database where account_financial_report was not already present:
        # the xpath target did not exist and the load failed with a
        # ParseError before the module was ever marked installed.
        'account_financial_report',
    ],
    'data': [
        'views/outstanding_statement.xml',
        'views/open_items_report.xml',
    ],
    'installable': True,
    'auto_install': False,
    'application': False,
}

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
    'version': '1.2',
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
    """,
    'author': 'Vertel Sverige AB',
    'website': 'https://vertel.se/apps/odoo-account/partner_statement_vrtl',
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

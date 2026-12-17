# -*- coding: utf-8 -*-
# Copyright 2026 SFA / Vertel AB
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    'name': 'Account: Payment Order Line UI',
    'version': '1.0',
    'category': 'Accounting',
    'summary': 'Workable payment order lines: inline editing, status and actual payment date',
    'description': """
        The Transactions tab of a payment order is where the accountant actually
        works, but the OCA list is read-only, shows every technical field and
        hides the information the accountant needs: whether the money has left the account.

        This module changes only the payment order line views and adds two
        computed fields - no business logic of the payment flow is touched.

        * The line list is editable in place (``editable="bottom"``) while the
          order is still in draft, so payment date, communication and amount can
          be corrected without opening an overlay form. ``open_form_view`` adds
          the standard open-form arrow for the cases where the full form is
          wanted.
        * "Add a line" is removed - lines are created from Select Move Lines.
        * The payment date is editable in draft and locked afterwards, and its
          help text explains that it is the execution date sent to the bank and
          that an overdue bill is clamped to today (paid immediately).
        * The journal item is reachable in one click through a related
          ``move_id`` field, which opens the journal entry itself.
        * ``payment_state`` gives each line its own status (draft, confirmed,
          file generated, file uploaded, matched, paid, cancelled) instead of
          repeating the order status.
        * ``actual_payment_date`` shows when the money actually left the
          account: the bank statement line date once the payment is matched,
          otherwise the journal entry date of a posted payment, otherwise empty.
        * Payment transactions are read-only, and the ISO 20022 fields
          (priority, local instrument, category purpose, purpose) are hidden by
          default since they are rarely used in practice.
    """,
    'author': 'Vertel Sverige AB',
    'website': 'https://vertel.se/apps/odoo-account/account_payment_order_ui',
    'license': 'AGPL-3',
    'contributor': '',
    'maintainer': 'Vertel Sverige AB',
    'repository': 'https://github.com/vertelab/odoo-account',
    'depends': [
        'account_payment_order',
        'account_banking_pain_base',
    ],
    'data': [
        'views/account_payment_line_views.xml',
        'views/account_payment_order_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}

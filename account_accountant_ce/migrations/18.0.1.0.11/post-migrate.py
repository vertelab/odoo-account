# -*- coding: utf-8 -*-
"""Place the optional menus and fix the payment-menu sequence order.

`hooks.post_load_hook` — the mechanism that was supposed to run this on every
registry load — does not exist in Odoo 18. post_load_hook was removed after
Odoo 15; `odoo/modules/loading.py` only calls `pre_init_hook`,
`post_init_hook` and `uninstall_hook`. The manifest entry silently did nothing
and the reparenting only ever ran on a fresh install (via post_init_hook).

So the reparenting runs here instead: on every upgrade of THIS module.

What it fixes:

1. `account_credit_control.base_credit_control_menu` -> Customers
   `account_enablebanking.menu_enable_banking_payment` -> Vendors
   Both modules declare their menu under `account.menu_finance`, which would
   make it a top-level entry alongside Dashboard and Customers. (The OCA
   source is third-party and stays as it is; this moves the result.)

2. The payment-menu sequence order under Vendors:
       Payments (20) -> Payment Orders (21) -> Enable Banking Payments (22)
       -> Employee Expenses (23)
   `account_payment_order` declares Payment Orders with 21 and `hr_expense`
   declares Employee Expenses with 22, so Enable Banking Payments cannot sit
   at either number without colliding. Employee Expenses is pushed to 23 by
   a <record> in data/account_accountant_data.xml (hr_expense is core, so the
   xmlid always resolves); the Enable Banking menu is moved to 22 here.

The two optional modules can only be reached here (raw SQL on ir_model_data),
because a `<record id="other_module.xmlid">` runs _test_xml_id() and fails on
an uninstalled module — they are both optional:

    AssertionError: The ID "account_credit_control.base_credit_control_menu"
    refers to an uninstalled module

Caveat: this runs when account_accountant_ce is upgraded. Upgrading
hr_expense or account_payment_order on their own re-declares their own
sequences; the next upgrade of this module repairs the ordering again.
"""

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    from odoo.addons.account_accountant_ce.hooks import reparent_optional_menus
    moved = reparent_optional_menus(cr)
    if moved:
        _logger.info(
            "account_accountant_ce: reparented optional menus: %s",
            ", ".join(moved))

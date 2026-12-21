# Account: Accounting UI (CE)

Community accounting UI adjustments: the app reads as "Accounting" instead of
"Invoicing", and Community-only fields are exposed where Enterprise shows them.

## Menu ownership — where a menu may hang

This module renames core's accounting root `account.menu_finance` in place
(from "Invoicing" to "Accounting"). Every child — present and future — follows
automatically, so there is no list to maintain and no second root.

The rename is applied by `migrations/18.0.1.0.2/post-migrate.py`, not by a data
file: `name` is a translated jsonb field, and core's own data files are re-loaded
on every `account` upgrade and would win the write. A migration script runs
after every module's data files and translations have loaded.

**All account menus hang under one of the five core parents:**

| Function | Parent |
|---|---|
| Reports, statements, MIS | `account.menu_finance_reports` |
| Customer invoices, payments, follow-up | `account.menu_finance_receivables` |
| Vendor bills, payments | `account.menu_finance_payables` |
| Journal entries, periods | `account.menu_finance_entries` |
| Settings, chart of accounts, journals | `account.menu_finance_configuration` |

A menu parented directly to the root becomes a top-level entry alongside
Dashboard and Customers. That is only correct for the five parents above.

### Detection

`hooks.py`'s `check_hidden_root_menus` logs a warning for every menu hanging
directly under the root that is not one of the expected parents. It is called
from `post_init_hook` (fresh install) and from
`migrations/18.0.1.0.11/post-migrate.py` (every upgrade of this module):

> **Note:** `post_load_hook` is not an Odoo 18 hook. It was removed after
> Odoo 15; `odoo/modules/loading.py` only calls `pre_init_hook`,
> `post_init_hook` and `uninstall_hook`. A manifest entry naming it silently
> does nothing. That is why this module repairs the menu tree in a migration,
> not on registry load.

```
account_accountant_ce: menu account_dynamic_reports.menu_x ('X') hangs directly
under account.menu_finance and becomes a top-level entry alongside Dashboard
and Customers. Parent it under account.menu_finance_reports (reports) or
account.menu_finance_receivables (customer follow-up) instead.
```

The check warns rather than fails: a placement mistake should not make a
third-party module uninstallable.

### Menus from optional modules

`account_credit_control` and `account_enablebanking` may or may not be
installed, so their menus cannot be named in `data/account_accountant_data.xml`
(a `<record id="other_module.xmlid">` asserts the module is installed). They are
reparented in `hooks.py` (`OPTIONAL_MENUS`) instead, and each has its **own
parent inside the tree** — never the root. A menu directly under
`account.menu_finance` becomes a top-level entry alongside Dashboard and
Customers:

| Menu | Parent | Sequence |
|---|---|---|
| `account_credit_control.base_credit_control_menu` | `account.menu_finance_receivables` (Customers) | 4 |
| `account_enablebanking.menu_enable_banking_payment` | `account.menu_finance_payables` (Vendors) | 22 |
| `hr_expense.menu_hr_expense_account_employee_expenses` | `account.menu_finance_payables` (Vendors) | 23 |

The sequence numbers under Vendors keep a stable payment order:

```
Payments (20) -> Payment Orders (21) -> Enable Banking Payments (22)
             -> Employee Expenses (23)
```

`account_payment_order` declares Payment Orders with sequence 21 and
`hr_expense` declares Employee Expenses with 22, so Enable Banking Payments
cannot take either without colliding. Employee Expenses is moved to 23 by a
`<record>` in `data/account_accountant_data.xml`; the Enable Banking menu is
moved by the hook.

> **Caveat:** the reparenting runs when *this* module is upgraded. Upgrading
> `hr_expense` or `account_payment_order` on their own re-declares their own
> sequences; the next upgrade of `account_accountant_ce` repairs the order.

## What this module does

- Renames the accounting app category from "Invoicing" to "Accounting".
- Renames the top-level menu from "Invoicing" to "Accounting" by renaming
  core's root in place, so every current and future sub-menu follows.
- Renames the settings app title from "Invoicing" to "Accounting".
- Shows "Allow Reconciliation" (`reconcile`) on the account form.
- Shows the inalterability hash (`inalterable_hash`) on journal entries for
  developers (`base.group_no_one`).
- Restricts the partner accounting entries group to
  `account.group_account_basic`.

## What this module does NOT do

- It owns no models and adds no business logic; it is a pure UI module. Fiscal
  year management lives in `account_fiscal_year_vrtl`.
- It does not redefine any `account` group. Community's group architecture
  (`account/security/account_security.xml`) is left untouched.

## Dependencies

- `account_asset_management`
  (https://github.com/OCA/account-financial-tools)

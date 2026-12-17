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

`hooks.py` runs `check_hidden_root_menus` on every registry load (`post_load`)
and logs a warning for every menu hanging directly under the root that is not
one of the five expected parents:

```
account_accountant_ce: menu account_dynamic_reports.menu_x ('X') hangs under
account.menu_finance and becomes a top-level entry. Parent it under
account.menu_finance_reports (reports) or account.menu_finance_receivables
(customer follow-up) instead.
```

The check warns rather than fails: a placement mistake should not make a
third-party module uninstallable.

### Menus from optional modules

`account_credit_control` and `account_enablebanking` may or may not be
installed, so their menus cannot be named in `data/account_accountant_data.xml`
(a `<record id="other_module.xmlid">` asserts the module is installed). They are
reparented in `hooks.py` (`OPTIONAL_MENUS`) instead, and each has its **own
parent inside the tree** — never the root. A menu directly under `menu_accounting`
becomes a top-level entry alongside Dashboard and Customers:

| Menu | Parent |
|---|---|
| `account_credit_control.base_credit_control_menu` | `account.menu_finance_receivables` (Customers) |
| `account_enablebanking.menu_enable_banking_payment` | `account.menu_finance_payables` (Vendors) |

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

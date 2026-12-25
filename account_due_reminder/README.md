# Account: Invoice Payment Reminder

Follow-up reminders for overdue customer invoices: payment plans with stepped
actions (print, e-mail) and the reminder lines generated from them.

## Where the menus live

| Menu | Model | Parent |
|---|---|---|
| Payment Reminder | `account.payment.plan` | Accounting → Customers |
| Follow-up Reminder | `payment.reminder.line` | Accounting → Customers |

Both are restricted to `account.group_account_manager`.

The menus used to hang under `account.account_invoicing_menu`
(Configuration → Invoicing), which is a settings menu — a poor home for the
day-to-day work of chasing unpaid invoices. They now sit under
`account.menu_finance_receivables`, next to the customer invoices they concern.

⚠ If you add a menu to this module, parent it under
`account.menu_finance_receivables`. `account_accountant_ce` hides
`account.menu_finance`, and anything parented there disappears from the UI.

## Version 18.0.1.1.0 — menu xmlid fix

Up to 18.0.1.0.0, `views/account_payment_plan_views.xml` and
`views/payment_reminder_line_views.xml` both declared
`id="account_payment_reminder_menu"`. The second file silently overwrote the
first, so only one menu existed.

From 18.0.1.1.0 the xmlids are `menu_account_payment_plan` and
`menu_payment_reminder_line`. `migrations/18.0.1.1.0/pre-migrate.py` removes
the leftover menu and its `ir.model.data` row, but only when the menu's action
is one of the two known ones — a reused xmlid is left alone.

## Features

- Automation: scheduled jobs `Account Report Followup` and `Execute followup`.
- Extends 4 views in the Odoo interface.
- Builds on `account.move`, `account.payment.plan`, `account.payment.term` and
  `mail.activity.type`.

## Version 18.0.1.2.0 — interest on arrears and late payment fee

A reminder line can now carry two charges, both off by default:

| Field on `payment.reminder.line` | Rule |
|---|---|
| `charge_interest` | Räntelag (1975:635) 6 § — reference rate + 8 pp |
| `charge_fee` | Lag (1981:739) 4 a § — 450 kr, businesses only |

Both land on the invoice as their own VAT-free lines (ML 3 kap.): interest on
`interest_account_id` (default BAS 8310) and the fee on `fee_account_id`
(default 3740). The invoice's own product lines and prices are untouched.

### Company settings (Ekonomi → Konfigurering)

| Field | Default | Meaning |
|---|---|---|
| `interest_margin` | 8.0 pp | added to the reference rate |
| `interest_minimum` | 0 | interest below this is calculated but not charged |
| `interest_account_id` | 8310 | interest income account |
| `fee_amount` | 450.0 kr | the fee (4 a §) |
| `fee_account_id` | 3740 | fee account |
| `reference_rate_manual` | 0 | fallback rate when no observation exists |

### Reference rate

The rate is Riksbank's `SECBREFEFF`, stored as dated observations by the
module `l10n_se_reference_rate` (in `odoo-l10n_se`) — optional. Without it,
or before an observation exists, the company's `reference_rate_manual` is
used. With neither, **no interest is charged** and a warning is logged:
the amount is never guessed.

A period that crosses 1 January or 1 July is split, each part using the rate
in force that half year. The day base is 366 in a leap year, otherwise 365,
and the result is rounded to two decimals, half up.

### Idempotency

`reminder_interest_charged` / `reminder_fee_charged` on `account.move` stop a
second cron run from booking the same charge twice. `reminder_interest_snapshot`
keeps the calculation (rates, margin, days, amounts) as it was when charged —
a later change of the reference rate never moves a booked interest.

### E-mail template placeholders

The reminder template can use `interest_amount`, `interest_rate`,
`interest_days`, `fee_amount` and `new_total` from the context. The shipped
templates show them when a charge was added.

⚠ The templates used to point at `account.payment.term`, a model with no
`commercial_partner_id`, and referenced fields that do not exist on an invoice
(`total_overdue`, `commercial_company_name`, `_show_pay_now_button`, `lang`).
They are now on `account.move` and render. `_get_reminder_responsible()` takes
its reminder line as optional, because the template calls it without one.

## Version 18.0.1.2.1 — Kivra as a reminder channel

`send_kivra` on `payment.reminder.line` sends the reminder through Kivra
(type `invoice.reminder`) instead of — or in addition to — e-mail and SMS.
It needs no template: Kivra builds the content from the invoice PDF and the
invoice's OCR number.

The channel is **optional and one-way**. `account_due_reminder` does not
depend on `l10n_se_kivra`; `_send_payment_reminder` checks
`hasattr(self, 'send_reminder')` and calls it only when the module that
defines it is installed.

| Field | Meaning |
|---|---|
| `send_kivra` | Send this step via Kivra |
| `kivra_available` | Computed: true when `l10n_se_kivra` is installed — hides the checkbox otherwise |

No cron of its own: the reminder is sent from `_send_payment_reminder`, the
same place as the e-mail, SMS and activity.

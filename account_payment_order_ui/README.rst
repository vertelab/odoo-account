=================================
SFA - Payment Order Line UI
=================================

Working surface for the Transactions tab of a payment order.

The OCA module ``account_payment_order`` ships a read-only line list that shows
every technical field and gives no direct answer to the two questions an
accountant asks about a payment line: *what is the status of this payment* and
*when did the money actually leave the account*.

This module only changes the payment order line views and adds two computed
fields. The payment flow itself is untouched.

Editable in place
=================

The line list is ``editable="bottom"`` while the payment order is still in
draft, so the payment date, the communication and the amount can be corrected
directly on the row - no overlay form needed. ``open_form_view`` adds the
standard open-form arrow for the full form.

"Add a line" is removed (``create="0"``): lines are created from *Select Move
Lines* in the order header, which is the only supported way to get a line that
is tied to a journal item.

Payment date
============

``date`` is editable in draft, locked afterwards, and documented in its help
text: it is the execution date sent to the bank in the payment file. On
confirmation it is derived from the order's *Payment Date* option, and an
overdue bill is clamped to today - it is paid immediately - while a bill that
is not yet due keeps its due date.

Journal entry, one click away
=============================

``move_line_id`` opens the journal ITEM. A related ``move_id`` field is added
so a click opens the journal ENTRY directly, without passing through the item.
The old "View" button is hidden.

Status per line
===============

``payment_state`` reports the status of this specific line instead of repeating
the order status:

- **Draft** - the order is not confirmed yet
- **Confirmed** - the order is confirmed, no payment file generated
- **File Generated** / **File Uploaded** - the payment file state
- **Matched** - the bank transaction exists, reconciliation not finished
- **Paid** - every payment of the line is fully reconciled
- **Cancelled** - the order was cancelled

Actual payment date
===================

``actual_payment_date`` is the day the money actually left the bank account: the
date of the matched bank transaction. Until a bank transaction is matched, the
journal date of the posted payment is shown, and before that the field is
empty. It is deliberately empty rather than guessed - a real payment date only
exists once the transaction is on the bank statement.

Hidden by default
=================

Payment transactions are read-only and cannot be created from the line. The ISO
20022 fields (priority, local instrument, category purpose, purpose) and the
technical fields are hidden by default, since Swedish banks do not require
them. Currency and the company-currency amount are hidden as well: SFA pays in
SEK.

Credits
=======

* SFA / Vertel AB

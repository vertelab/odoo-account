=================================
Account: Payment Order Line UI
=================================

Working surface for the Transactions tab of a payment order.

The OCA module ``account_payment_order`` ships a read-only line list that shows
every technical field and gives no direct answer to the two questions an
accountant asks about a payment line: *what is the status of this payment* and
*when did the money actually left the account*.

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
A "Form" button is also available.

Status per line
===============

``payment_state`` reports the status of this specific line instead of repeating
the order status:

- **Draft** - the order is not confirmed yet
- **Confirmed** - the order is confirmed, no payment file generated
- **File Generated** / **File Uploaded** - the payment file state
- **Booked - awaiting bank** - payment posted, no bank transaction matched
- **Matched with bank** - bank transaction exists, reconciliation not finished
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
technical fields are hidden by default but can be selected via the column
chooser. Currency and the company-currency amount are hidden as well.

Field order on the line
=======================

The columns are shown in this logical order:

1. Partner
2. Communication
3. Partner bank account
4. Bank account type (hidden)
5. Journal item (hidden)
6. Due date (ml_maturity_date)
7. Payment date (date)
8. Amount (amount_currency)
9. Payment reference (name, hidden)
10. Journal entry (move_id)
11. Status (payment_state)
12. Actual payment date (actual_payment_date)
13. Priority (hidden)
14. Local instrument (hidden)
15. Category purpose (hidden)
16. Purpose (hidden)

Swedbank MIG pain.001.001.03 field mapping
==========================================

The following table maps the payment order fields to the corresponding
elements in Swedbank's Message Implementation Guide for ISO 20022
pain.001.001.03 (Customer Credit Transfer Initiation). Swedbank uses this
format for all domestic and international supplier payments.

Group Header (GrpHdr)
---------------------

+-----------------------------------+-----------------------------+------------------+
| Odoo field (source)               | Swedbank MIG element        | Type             |
+===================================+=============================+==================+
| name (P00001)                     | MsgId                       | Max35Text        |
| create_date                       | CreDtTm                     | ISODateTime      |
| company_id (company name)         | InitgPty/Nm                 | Max140Text       |
| payment_count                     | NbOfTxs                     | Max15NumericText |
| total_company_currency            | CtrlSum                     | DecimalNumber    |
+-----------------------------------+-----------------------------+------------------+

Payment Information (PmtInf)
---------------------------

+-----------------------------------+-----------------------------+------------------+
| Odoo field (source)               | Swedbank MIG element        | Type             |
+===================================+=============================+==================+
| name (P00001)                     | PmtInfId                    | Max35Text        |
| payment_type (outbound)           | PmtMtd                      | TRF              |
| payment_count                     | NbOfTxs                     | Max15NumericText |
| total_company_currency            | CtrlSum                     | DecimalNumber    |
| date_prefered (determines date)   | ReqdExctnDt                 | ISODate          |
| payment_mode (priority)           | PmtTpInf/InstrPrty          | NORM / HIGH      |
| payment_mode (local instrument)   | PmtTpInf/LclInstrm          | Cd / Prtry       |
| payment_mode (category purpose)   | PmtTpInf/CtgyPurp           | Cd               |
| company_id (company name)         | Dbtr/Nm                     | Max140Text       |
| company_partner_bank_id           | DbtrAcct/Id                 | IBAN / BBAN      |
| journal_id                        | DbtrAgt                     | BIC / FI-id      |
| (default)                         | ChrgBr                      | SLEV / SHAR      |
+-----------------------------------+-----------------------------+------------------+

Credit Transfer Transaction (CdtTrfTxInf)
----------------------------------------

+-----------------------------------+-----------------------------+------------------+
| Odoo field (source)               | Swedbank MIG element        | Type             |
+===================================+=============================+==================+
| name (P00002)                     | PmtId/EndToEndId            | Max35Text        |
| priority                          | PmtTpInf/InstrPrty          | NORM / HIGH      |
| local_instrument                  | PmtTpInf/LclInstrm          | Cd / Prtry       |
| category_purpose                  | PmtTpInf/CtgyPurp           | Cd               |
| amount_currency                   | Amt/InstdAmt                | Currency+Amount  |
| currency_id                       | Amt/InstdAmt/@Ccy           | CurrencyCode     |
| partner_id (name)                 | Cdtr/Nm                     | Max140Text       |
| partner_id (address)              | Cdtr/PstlAdr                | PostalAddress6   |
| partner_bank_id                   | CdtrAcct/Id                 | IBAN / BBAN      |
| partner_bank_id (type)            | CdtrAcct/Tp                 | CashAccountType2 |
| purpose                           | Purp/Cd or Purp/Prtry        | Purpose2Choice   |
| communication                     | RmtInf/Ustrd                | Max140Text       |
| communication (structured)        | RmtInf/Strd/CdtrRefInf/Ref  | Max35Text        |
| communication_type                | RmtInf (Ustrd vs Strd)      | RemittanceInfo5  |
+-----------------------------------+-----------------------------+------------------+

OCA model mapping (draft2open)
------------------------------

The OCA module ``account_payment_order`` maps the fields as follows when
confirming an order (``draft2open``):

+-----------------------------------+-------------------------------+------------------+
| account.payment.line              | account.payment               | pain.001 XML     |
+===================================+===============================+==================+
| date (Betaldatum)                 | date                          | ReqdExctnDt      |
| amount_currency (Belopp)          | amount                        | InstdAmt         |
| currency_id                       | currency_id                   | InstdAmt/@Ccy    |
| partner_id (Partner)              | partner_id                    | Cdtr/Nm          |
| partner_bank_id (Partners bankkonto)| partner_bank_id             | CdtrAcct/Id      |
| communication (Kommunikation)     | payment_reference             | RmtInf/Ustrd     |
| communication_type                | (affects grouping)            | RmtInf (type)    |
| move_line_id (Verifikationsrad)   | destination_account_id        | (internal)       |
| priority                          | (on payment line)             | InstrPrty        |
| local_instrument                  | (on payment line)             | LclInstrm        |
| category_purpose                  | (on payment line)             | CtgyPurp         |
| purpose                           | (on payment line)             | Purp             |
+-----------------------------------+-------------------------------+------------------+

Fields NOT sent to the bank (internal Odoo fields)
--------------------------------------------------

+-----------------------------------+----------------------------------------------+
| Odoo field                        | Why internal                                 |
+===================================+==============================================+
| move_id (Journal entry)           | Odoo-internal reference to journal entry      |
| ml_maturity_date (Due date)       | Used only to set payment date on confirm      |
| actual_payment_date               | Set after bank matching, not in file          |
| payment_state (Status)            | Odoo-internal status                         |
| payment_ids (Payment transactions)| Odoo-internal payment records                 |
| partner_bank_acc_type             | Derived from partner_bank_id                 |
| name (Payment reference P00002)   | Internal sequence, but mapped to EndToEndId   |
| order_id                          | Internal reference to order                   |
| company_id                        | Internal                                     |
| state                             | Internal order status                        |
| amount_company_currency            | Computed field (currency conversion)          |
+-----------------------------------+----------------------------------------------+

MIG elements NOT implemented in Odoo
-------------------------------------

The following pain.001.001.03 elements are not supported by the OCA module
and are rarely needed for Swedish supplier payments:

+---------------------+----------------------------------------------+
| MIG element         | Description                                  |
+=====================+==============================================+
| InstrId             | Instruction ID (bank's reference)             |
| XchgRateInf         | Exchange rate information (not relevant, SEK) |
| ChrgBr              | Charge bearer (hardcoded in OCA)              |
| UltmtDbtr/UltmtCdtr | Ultimate debtor/creditor                     |
| InstrForCdtrAgt     | Instructions to creditor's agent             |
| InstrForDbtrAgt     | Instructions to debtor's agent               |
| RgltryRptg         | Regulatory reporting                         |
| Tax                 | Tax information                              |
| RltdRmtInf         | Related remittance information               |
| ChqInstr            | Cheque instructions (not relevant)           |
| IntrmyAgt           | Intermediary agent                           |
| PoolgAdjstmntDt     | Pooling adjustment date                      |
| BtchBookg           | Batch booking                                |
| Authstn             | Authorisation                                |
| FwdgAgt             | Forwarding agent                             |
+---------------------+----------------------------------------------+

These fields are rarely relevant for Swedish supplier payments. If needed for
specific scenarios (e.g. regulatory reporting for large amounts), they can be
added in a future module.

Important notes from Swedbank MIG
---------------------------------

1. **Execution date**: "The actual execution date will always be the earliest
   possible date. The requested execution date may be backdated up to maximum
   15 days. Requested execution date older than 15 days will result in the
   rejection of the payment order." This confirms that ReqdExctnDt
   (Betaldatum) is the field the bank uses, and that backdating is limited
   to 15 days - exactly the behaviour T/12650 implements (overdue bill ->
   today's date).

2. **Non-banking days**: "Payment with a requested execution date on a
   non-banking day will be automatically moved to the next possible banking
   day."

3. **Manual confirmation**: "For payment that requires manual confirmation
   before execution, any payment that has not been confirmed by the requested
   execution date will be automatically moved to the next possible date."

4. **Category purpose**: "A payment without a category purpose code will be
   treated as SUPP" (supplier payment). This is the default for Swedish
   supplier payments.

5. **Remittance information**: Can be provided as structured data (when
   following a standardized reference format) or as unstructured text,
   depending on the requirements in the payment instruction.

Credits
=======

* Vertel Sverige AB

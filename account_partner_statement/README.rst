==========================
Partner Statement (Vertel)
==========================

Extends OCA ``partner_statement`` so that the outstanding statement can be
used as the calculation basis for the currency revaluation of open customer
receivables and supplier payables.

The statement shows every amount in the **company currency** and puts the
transaction currency next to it. OCA's report shows the amounts in the
transaction currency, which means a partner with both SEK and EUR open items
gets the same figure twice in two currencies with no label saying which is
which — and no way to see what the open items would be worth at the
statement date.

Columns
=======

The outstanding statement (PDF, HTML and XLSX — the three exports share one
column set) shows:

=========================  ==================================================
Column                     Definition
=========================  ==================================================
Reference number           The journal entry's number.
Date                       Entry date.
Due Date                   Maturity date, or the entry date when there is none.
Description                The line's label, with the entry's reference.
Original in SEK            The line as it was booked, in the company currency.
                           For a SEK line that is the whole amount; for a
                           foreign line it is the booked amount translated
                           at the rate of the line's own date, i.e. the rate
                           the entry was booked at.
Remaining in SEK           What is still open. For a SEK line the open amount
                           as booked. For a foreign line the open amount in
                           the transaction currency translated at the rate in
                           force on the statement's *date_end* — not at the
                           transaction rate.
Currency                   The transaction currency's code (``EUR``, ``USD``).
                           Blank for a line in the company currency.
Currency difference        ``Original in SEK`` − ``Remaining in SEK``. Blank for
                           a line in the company currency.
Of which unrealised        The open amount as booked minus ``Remaining in SEK``.
                           That is the part of the currency difference that no
                           payment or reconciliation has realised yet, and the
                           amount the revaluation books. It carries the same
                           sign as ``Currency difference``, so
                           ``Currency difference`` − ``Of which unrealised``
                           is the realised part. Blank for a line in the
                           company currency.
=========================  ==================================================

The footer sums the four amount columns and lists the currencies that occur
in the section (``EUR, USD``), rather than summing currency codes.

Worked example
--------------

A customer invoice for 1 000 EUR booked at 11,00, part paid so that 600 EUR
is left, with 11,50 as the rate on the statement date:

=========================  =======
Original in SEK            11 000
Remaining in SEK            6 900
Currency                    EUR
Currency difference         4 100
Of which unrealised          -300
=========================  =======

The open 600 EUR was booked at 6 600 and is worth 6 900 on the statement
date, so 300 of the difference is unrealised. The payment settled 400 EUR
that was booked at 4 400, which realises the other 4 400. The two add up to
the 4 100 row difference.

Note that ``Of which unrealised`` is negative here: the receivable is worth
more than it was booked, so the gain is a credit against the original value.
The sign follows ``Currency difference`` (original minus remaining) rather
than being flipped to a positive gain.

Sign convention
===============

Amounts owed by the customer are positive; credit balances (credit notes,
unapplied prepayments) are negative. A payable (vendor) statement mirrors
this, so "we are owed" is positive there too.

Booking the difference
======================

This module **does not book anything**. The statement is a calculation
basis, not a reconciliation of the general ledger. The difference is booked
per partner on 3960 (gains) and 7960 (losses) by
``l10n_se_currency_revaluation``, with the counter entry as a lump sum
without a partner.

If a revaluation has already been posted, its entry carries an extra line on
the same partner account and the statement would count the difference twice.
The statement therefore skips every line that belongs to a move whose
reference starts with ``Currency revaluation`` or ``Reversal of currency
revaluation`` — the reference is the only link
``l10n_se_currency_revaluation`` writes between the move and the revaluation.
The lookup is a plain search, so the module does not depend on
``l10n_se_currency_revaluation`` being installed (it then finds nothing).

The Open Items report is unchanged apart from the removal of its redundant
``Cur.`` column.

Usage
=====

#. Select one or more partners in *Contacts* or *Invoicing → Customers*.
#. Choose *Print → Partner Outstanding Statement*.
#. Pick the statement date and whether to show receivables or payables, then
   *View*, *Export PDF* or *Export XLSX*.

Bug Tracker
===========

Bugs are tracked on the Vertel issue tracker.

Credits
=======

Authors
-------

* Vertel Sverige AB

Maintainers
-----------

This module is maintained by Vertel Sverige AB.

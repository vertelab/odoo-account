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

from odoo import api, fields, models
from odoo.tools import float_is_zero

# Sign convention (T/11336):
#   Customer owes us money  -> POSITIVE
#   Customer has credit     -> NEGATIVE
#
# OCA's outstanding_statement exposes `debit` and `credit` as two positive
# columns and `amount = debit - credit`. For a receivable account that is
# already the correct sign, but for a payable account (vendor) it is
# inverted. We normalise on account_type so that the same rule holds for
# customers and vendors alike.
#
# Currency columns (T/11521):
#   original_amount      the line as it was booked, in the company currency
#   remaining_amount     what is still open, translated at the statement date
#   original_currency    the transaction currency, blank for company-currency
#                        lines
#   currency_difference  original_amount - remaining_amount
#   unrealized_amount    remaining_amount - the open amount still booked in
#                        the company currency, i.e. the part of
#                        currency_difference that has not been realised by a
#                        payment or a reconciliation
#
# The statement is a calculation basis, not a reconciliation of the general
# ledger: the difference is booked per partner on 3960/7960 by
# l10n_se_currency_revaluation, and this report must not duplicate that
# booking (see _vrtl_revaluation_line_ids).


class OutstandingStatementVrtl(models.AbstractModel):
    _inherit = "report.partner_statement.outstanding_statement"

    def _vrtl_date_end(self):
        """The statement date the currency columns are translated at.

        OCA's row builders do not receive the statement date, so it is read
        from the environment context. ``_get_report_values`` puts it there
        before the rows are built; without it the columns fall back to
        today, which is only correct when no date was given at all.
        """
        return fields.Date.to_date(
            self.env.context.get("vrtl_date_end")
        ) or fields.Date.context_today(self)

    def _vrtl_sign(self, account_type):
        """Return +1 for receivable, -1 for payable.

        Receivable lines: debit increases what the customer owes (positive).
        Payable lines: credit increases what we owe the vendor, which is the
        mirror image — so we flip the sign to keep "we are owed" positive.
        """
        return -1.0 if account_type == "liability_payable" else 1.0

    def _vrtl_company(self):
        """The company whose currency the amount columns are expressed in."""
        return self.env.company

    def _vrtl_round(self, amount):
        return self._vrtl_company().currency_id.round(amount or 0.0)

    # ------------------------------------------------------------------
    # Double counting: lines already revalued by l10n_se_currency_revaluation
    # ------------------------------------------------------------------
    def _vrtl_revaluation_line_ids(self):
        """Move lines that belong to a posted currency revaluation.

        ``l10n_se_currency_revaluation`` books the unrealised difference as
        an extra move line on the *same* partner account (3960/7960 for the
        counter entry, which lives on another account and is filtered out by
        the account type). Left in, the statement would count the difference
        twice: once from the rate translation and once from the booking.

        The link is ``account.move.ref`` — the module writes
        ``"Currency revaluation <date>"`` and
        ``"Reversal of currency revaluation <date>"`` there and nothing else
        ties the move to the ``l10n_se.currency.revaluation`` record. We
        therefore look for posted moves carrying that reference prefix and
        take their lines on the statement accounts. The lookup is a plain
        search, so it also works when the module is not installed (it then
        finds nothing) and it does not add a dependency on it.
        """
        moves = self.env["account.move"].search([
            ("state", "=", "posted"),
            ("ref", "=like", "Currency revaluation %"),
        ])
        moves |= self.env["account.move"].search([
            ("state", "=", "posted"),
            ("ref", "=like", "Reversal of currency revaluation %"),
        ])
        return set(moves.line_ids.ids)

    # ------------------------------------------------------------------
    # Currency columns
    # ------------------------------------------------------------------
    def _vrtl_conversion_rate(self, currency, date_end):
        """Company-currency units per unit of ``currency`` on ``date_end``."""
        if not currency or currency == self._vrtl_company().currency_id:
            return 1.0
        return currency._get_conversion_rate(
            currency, self._vrtl_company().currency_id,
            self._vrtl_company(), date_end,
        )

    def _vrtl_fill_currency_amounts(self, line, account_type):
        """Add the four currency columns to one statement row.

        OCA's row carries everything we need:

            amount               original, in the transaction currency
            amount_company       original, in the company currency as booked
            open_amount          open, in the transaction currency
            open_amount_company  open, in the company currency as it was booked
            currency_id          the transaction currency

        ``amount_company`` and ``open_amount_company`` are not part of OCA's
        SQL; they are added by the Q2/Q3 overrides below. The first is the
        booked amount, the second is what is still open in company currency,
        and their difference is the part of the currency difference that no
        payment has realised yet.
        """
        sign = self._vrtl_sign(account_type)
        company_currency = self._vrtl_company().currency_id
        currency_id = line.get("currency_id")
        currency = (
            self.env["res.currency"].browse(currency_id)
            if currency_id else company_currency
        )
        is_foreign = bool(currency_id) and currency != company_currency
        date_end = self._vrtl_date_end()

        amount = line.get("amount") or 0.0
        open_amount = line.get("open_amount") or 0.0
        open_amount_company = line.get("open_amount_company")
        if open_amount_company is None:
            open_amount_company = open_amount

        # OCA's `amount` is in the transaction currency for a foreign line
        # and the row's `date` has already been reformatted for the
        # partner's language by the time it reaches us, so the booking rate
        # cannot be looked up per line here. The booked amount is therefore
        # read from `amount_company` -- OCA's Q1 `l.balance`, carried through
        # the Q2/Q3 overrides below -- which is the company-currency figure
        # for foreign and company lines alike.
        original = line.get("amount_company")
        if original is None:
            original = amount

        if is_foreign:
            # Remaining: still open, translated at the statement date.
            # ``open_amount`` is in the transaction currency for a foreign
            # line (OCA's Q2), so the rate multiplies it directly.
            remaining = (
                open_amount * self._vrtl_conversion_rate(currency, date_end)
            )
            # Unrealised = what the rate moved since the booking, on the
            # part that is still open, expressed in the same sign space as
            # ``currency_difference`` (original minus remaining).
            # ``open_amount_company`` is the open amount as booked, so
            # ``booked - remaining`` carries the opposite sign of
            # ``A - B`` and therefore adds up: the difference is the
            # realised part (on the rows already settled) plus this one.
            unrealized = open_amount_company - remaining
            line["original_currency"] = currency.name
        else:
            remaining = open_amount
            unrealized = 0.0
            line["original_currency"] = False

        original *= sign
        remaining *= sign
        unrealized *= sign
        line["original_amount"] = self._vrtl_round(original)
        line["remaining_amount"] = self._vrtl_round(remaining)
        line["currency_difference"] = self._vrtl_round(
            line["original_amount"] - line["remaining_amount"]
        )
        line["unrealized_amount"] = (
            self._vrtl_round(unrealized) if is_foreign else False
        )
        return line

    # ------------------------------------------------------------------
    # Row building
    # ------------------------------------------------------------------
    def _display_outstanding_lines_sql_q2(self, sub):
        """OCA's Q2, plus the amounts in the company currency.

        ``open_amount`` is the open amount in the *transaction* currency when
        the line has one (see OCA's Q2). The currency columns also need two
        company-currency figures that OCA drops here: the open amount as it
        was booked (``open_amount_company``, the baseline the unrealised
        difference is measured against) and the booked amount itself
        (``amount_company``, Q1's ``l.balance``). Both are carried through
        instead of being replaced.
        """
        return str(
            self._cr.mogrify(
                f"""
                SELECT {sub}.partner_id, {sub}.currency_id, {sub}.move_id,
                    {sub}.date, {sub}.date_maturity, {sub}.debit, {sub}.credit,
                    {sub}.name, {sub}.ref, {sub}.company_id,
                    CASE WHEN {sub}.currency_id is not null
                        THEN {sub}.open_amount_currency
                        ELSE {sub}.open_amount
                    END as open_amount, {sub}.open_amount_company,
                    {sub}.balance_company AS amount_company, {sub}.id
                FROM {sub}
                """,
                locals(),
            ),
            "utf-8",
        )

    def _display_outstanding_lines_sql_q1(self, partners, date_end, account_type):
        """OCA's Q1, plus the open amount in the company currency.

        Only the extra column differs; the rest is OCA's query verbatim.
        """
        partners = tuple(partners)
        excluded_accounts_ids = tuple(
            self.env.context.get("excluded_accounts_ids", [])
        ) or (-1,)
        show_only_overdue = self.env.context.get("show_only_overdue", False)
        return str(
            self._cr.mogrify(
                """
            SELECT l.id, m.name AS move_id, l.partner_id, l.date, l.name,
                l.currency_id, l.company_id,
            CASE WHEN l.ref IS NOT NULL
                THEN l.ref
                ELSE m.ref
            END as ref,
            CASE WHEN (l.currency_id is not null AND l.amount_currency > 0.0)
                THEN avg(l.amount_currency)
                ELSE avg(l.debit)
            END as debit,
            CASE WHEN (l.currency_id is not null AND l.amount_currency < 0.0)
                THEN avg(l.amount_currency * (-1))
                ELSE avg(l.credit)
            END as credit,
            CASE WHEN l.balance > 0.0
                THEN l.balance - sum(coalesce(pd.amount, 0.0))
                ELSE l.balance + sum(coalesce(pc.amount, 0.0))
            END AS open_amount,
            CASE WHEN l.balance > 0.0
                THEN l.balance - sum(coalesce(pd.amount, 0.0))
                ELSE l.balance + sum(coalesce(pc.amount, 0.0))
            END AS open_amount_company,
            l.balance AS balance_company,
            CASE WHEN l.balance > 0.0
                THEN l.amount_currency - sum(coalesce(pd.debit_amount_currency, 0.0))
                ELSE l.amount_currency + sum(coalesce(pc.credit_amount_currency, 0.0))
            END AS open_amount_currency,
            CASE WHEN l.date_maturity is null
                THEN l.date
                ELSE l.date_maturity
            END as date_maturity
            FROM account_move_line l
            JOIN account_account aa ON (aa.id = l.account_id)
            JOIN account_move m ON (l.move_id = m.id)
            LEFT JOIN (SELECT pr.*
                FROM account_partial_reconcile pr
                INNER JOIN account_move_line l2
                ON pr.credit_move_id = l2.id
                WHERE l2.date <= %(date_end)s
            ) as pd ON pd.debit_move_id = l.id
            LEFT JOIN (SELECT pr.*
                FROM account_partial_reconcile pr
                INNER JOIN account_move_line l2
                ON pr.debit_move_id = l2.id
                WHERE l2.date <= %(date_end)s
            ) as pc ON pc.credit_move_id = l.id
            WHERE l.partner_id IN %(partners)s
                AND aa.id not in %(excluded_accounts_ids)s
                AND (
                    (pd.id IS NOT NULL AND
                        pd.max_date <= %(date_end)s) OR
                    (pc.id IS NOT NULL AND
                        pc.max_date <= %(date_end)s) OR
                    (pd.id IS NULL AND pc.id IS NULL)
                ) AND l.date <= %(date_end)s AND m.state IN ('posted')
                AND aa.account_type = %(account_type)s
                AND CASE
                    WHEN %(show_only_overdue)s
                    THEN COALESCE(l.date_maturity, l.date) <= %(date_end)s
                    ELSE TRUE
                END
            GROUP BY l.id, l.partner_id, m.name, l.date, l.date_maturity, l.name,
                CASE WHEN l.ref IS NOT NULL
                    THEN l.ref
                    ELSE m.ref
                END,
                l.currency_id, l.balance, l.amount_currency, l.company_id
            """,
                locals(),
            ),
            "utf-8",
        )

    def _display_outstanding_lines_sql_q3(self, sub, company_id):
        """OCA's Q3, plus the two company-currency amounts.

        Q3 is where OCA turns ``debit``/``credit`` into ``amount``, which is
        in the transaction currency for a foreign line. The company-currency
        figures are carried alongside so the currency columns never have to
        guess which currency ``amount`` is in.
        """
        return str(
            self._cr.mogrify(
                f"""
            SELECT {sub}.partner_id, {sub}.move_id, {sub}.date,
                {sub}.date_maturity, {sub}.name, {sub}.ref, {sub}.debit,
                {sub}.credit, {sub}.debit-{sub}.credit AS amount,
                {sub}.amount_company, {sub}.open_amount_company,
                COALESCE({sub}.currency_id, c.currency_id) AS currency_id,
                {sub}.open_amount, {sub}.id
            FROM {sub}
            JOIN res_company c ON (c.id = {sub}.company_id)
            WHERE c.id = %(company_id)s AND {sub}.open_amount != 0.0
            """,
                locals(),
            ),
            "utf-8",
        )

    def _get_account_display_lines(
        self, company_id, partner_ids, date_start, date_end, account_type
    ):
        """OCA's row query, carrying the company-currency amounts through.

        OCA's ``_get_account_display_lines`` builds the query inline, so the
        only way to add a column is to repeat it. Everything except the two
        extra columns is OCA's SQL verbatim. ``amount_company`` and
        ``open_amount_company`` are the booked and the still-open amount in
        the company currency; OCA's Q2/Q3 replace ``open_amount`` with the
        transaction-currency figure for foreign lines, which is right for
        its own report but not for this one.
        """
        res = dict(map(lambda x: (x, []), partner_ids))
        partners = tuple(partner_ids)
        # pylint: disable=E8103
        self.env.cr.execute(
            """
        WITH Q1 as ({}),
             Q2 AS ({}),
             Q3 AS ({})
        SELECT partner_id, currency_id, move_id, date, date_maturity, debit,
            credit, amount, open_amount, amount_company, open_amount_company,
            COALESCE(name, '') as name,
            COALESCE(ref, '') as ref, id
        FROM Q3
        ORDER BY date, date_maturity, move_id""".format(
                self._display_outstanding_lines_sql_q1(
                    partners, date_end, account_type
                ),
                self._display_outstanding_lines_sql_q2("Q1"),
                self._display_outstanding_lines_sql_q3("Q2", company_id),
            )
        )
        for row in self.env.cr.dictfetchall():
            res[row.pop("partner_id")].append(row)
        sign = self._vrtl_sign(account_type)
        revaluation_line_ids = self._vrtl_revaluation_line_ids()
        for lines in res.values():
            lines[:] = [
                line for line in lines
                if line.get("id") not in revaluation_line_ids
            ]
            for line in lines:
                debit = line.get("debit") or 0.0
                credit = line.get("credit") or 0.0
                open_amount = line.get("open_amount") or 0.0

                # OCA keeps debit/credit as two positive columns. Rebuild a
                # single signed amount and apply the account-type sign.
                line["amount"] = (debit - credit) * sign
                line["open_amount"] = open_amount * sign

                # "Reconciled" = how much of the original transaction has
                # already been settled. Original minus remaining.
                line["reconciled_amount"] = line["amount"] - line["open_amount"]

                # Keep the raw columns for backwards compatibility, but make
                # them signed so nothing downstream shows a stray positive
                # credit note.
                line["debit"] = debit * sign
                line["credit"] = -credit * sign

                self._vrtl_fill_currency_amounts(line, account_type)
        return res

    def _add_currency_line(self, line, currency):
        """Same filter as OCA, but on the normalised open_amount."""
        if float_is_zero(
            line["open_amount"], precision_rounding=currency.rounding
        ):
            return []
        return [line]

    @api.model
    def _get_report_values(self, docids, data=None):
        """Guarantee the derived columns on every rendered row.

        OCA's template ``partner_statement.outstanding_balance`` is inherited
        by this module and renders ``line['reconciled_amount']`` and the
        currency columns. ``_get_account_display_lines`` only reaches rows
        that carry an ``id``; the prior/ending/reconciled rows of the
        statement (and any other row list that ends up in
        ``currency[line_type]``) never pass through it, which raised
        ``KeyError: 'reconciled_amount'`` for those partners.

        OCA's standard ``outstanding_statement.py`` also ships a *native*
        ``reconciled_amount`` column in Q3 (``debit - credit - open_amount``).
        When it is present we reuse it verbatim; only when a row lacks it do
        we derive it, so the value always matches the underlying SQL.
        """
        # ``active_ids`` must be present in the context: OCA's
        # ``_get_report_values`` instantiates the statement wizard with
        # ``wiz.create({})`` and the ``number_partner_ids`` default is
        # ``len(self._context.get("active_ids", []))``. ``.get()`` returns
        # ``None`` (not the default) when the key *exists* but is ``None``,
        # so an ``active_ids=None`` context left by the report wizard made
        # the XLSX renderer crash with ``TypeError: object of type
        # 'NoneType' has no len()``.
        ctx = self._vrtl_statement_context(docids)
        if data is None:
            data = {}
        # OCA only builds the wizard when ``company_id`` is missing, and the
        # wizard's ``number_partner_ids`` default does ``len(active_ids)``.
        # Passing ``partner_ids`` in ``data`` makes the guard fire before the
        # wizard is ever created, which is exactly what the XLSX path needs.
        if not data.get("company_id"):
            data["company_id"] = self.env.company.id
        if not data.get("partner_ids"):
            data["partner_ids"] = list(ctx.get("active_ids") or [])
        # The XLSX path passes ``generate_xlsx_report`` data straight through,
        # and ``report_statement_common`` reads ``data["date_end"]`` without a
        # fallback (the HTML path always gets it from the wizard).
        if not data.get("date_end"):
            date_end = data.get("date_to") or fields.Date.context_today(self)
            data["date_end"] = (
                fields.Date.to_date(date_end)
                if isinstance(date_end, str)
                else date_end
            )
        # ``report_statement_common._get_report_values`` indexes every one of
        # these keys without a fallback, so the XLSX renderer (which bypasses
        # the wizard) must get explicit defaults or fail with KeyError.
        defaults = {
            "account_type": "asset_receivable",
            "aging_type": "days",
            "excluded_accounts_ids": [],
            "show_aging_buckets": False,
            "show_only_overdue": False,
            "filter_non_due_partners": True,
            "filter_negative_balances": False,
        }
        for key, value in defaults.items():
            if data.get(key) is None:
                data[key] = value
        # The currency columns are translated at the statement date, and
        # OCA's row builders never see it — carry it in the context.
        ctx["vrtl_date_end"] = fields.Date.to_date(data["date_end"])
        statement = self.with_context(**ctx)
        values = super(
            OutstandingStatementVrtl, statement
        )._get_report_values(docids, data=data)
        account_type = values.get("account_type")
        for partner_data in (values.get("data") or {}).values():
            for line_currency in (partner_data.get("currencies") or {}).values():
                for key in (
                    "lines",
                    "prior_lines",
                    "ending_lines",
                    "reconciled_lines",
                ):
                    for line in line_currency.get(key) or []:
                        # Must run on ``statement``: the currency columns read
                        # ``vrtl_date_end`` from the context, and ``self`` does
                        # not carry it. Falling back to ``self`` silently
                        # translated every row at today's rate instead of the
                        # statement date's.
                        statement._vrtl_fill_reconciled_amount(
                            line, account_type
                        )
                        statement._vrtl_fill_currency_amounts(
                            line, account_type
                        )
        return values

    def _vrtl_statement_context(self, docids):
        """Return a context dict with the statement partners in active_ids."""
        partners = None
        if docids:
            partners = docids
        elif self.env.context.get("active_ids"):
            partners = self.env.context["active_ids"]
        ctx = {}
        if partners:
            partners = [int(pid) for pid in partners]
            ctx.update(
                active_ids=partners,
                active_model="res.partner",
                active_id=partners[0],
            )
        else:
            # Never leave a None behind: OCA calls len() on the value.
            ctx["active_ids"] = []
        return ctx

    def _vrtl_fill_reconciled_amount(self, line, account_type):
        """Add ``reconciled_amount`` only if it is missing (signed)."""
        if "reconciled_amount" in line:
            return line
        sign = self._vrtl_sign(account_type)
        amount = line.get("amount")
        open_amount = line.get("open_amount")
        if amount is None or open_amount is None:
            debit = line.get("debit") or 0.0
            credit = line.get("credit") or 0.0
            amount = (debit - credit) * sign
            open_amount = (line.get("open_amount") or 0.0) * sign
        line["reconciled_amount"] = amount - open_amount
        return line

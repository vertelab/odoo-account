import logging
import re

import requests
from dateutil.relativedelta import relativedelta, MO, SU

from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

from datetime import datetime, date

_logger = logging.getLogger(__name__)


class AccountJournal(models.Model):
    _inherit = "account.journal"

    notify_user_id = fields.Many2one(
        "res.users",
        string="User to Notify",
        help="User to notify when transaction sync fails",
    )
    enable_banking_sync_interval_number = fields.Integer(
        string="Sync Interval",
        default=2,
        help="How often this journal's transactions are fetched automatically. "
             "Default: every two weeks.",
    )
    enable_banking_sync_interval_type = fields.Selection(
        selection=[
            ("days", "Days"),
            ("weeks", "Weeks"),
            ("months", "Months"),
        ],
        string="Sync Interval Unit",
        default="weeks",
        help="Unit for the sync interval. Default: weeks (two weeks).",
    )
    enable_banking_last_sync = fields.Datetime(
        string="Last Enable Banking Sync",
        readonly=True,
        help="When this journal's transactions were last fetched "
             "automatically. The interval is counted from here.",
    )

    def _enable_banking_company(self):
        """Resolve the company holding the Enable Banking credentials."""
        self.ensure_one()
        company = self.company_id
        if company and company.enable_banking_application_id:
            return company
        return self.env["enable.banking.api.mixin"]._enable_banking_company()

    def action_sync_transactions_with_enable_banking(self):
        self.ensure_one()
        if not self.bank_account_id or not self.bank_account_id.account_uuid:
            raise UserError(
                _(
                    "The journal %(journal)s has no bank account linked to Enable "
                    "Banking. Run Sync Accounts on the bank first, then link the "
                    "account to the journal.",
                    journal=self.display_name,
                )
            )
        return {
            "name": _("Enable Banking Transaction"),
            "res_model": "enable.banking.transaction.wizard",
            "view_mode": "form",
            "context": {
                "default_journal_id": self.id,
                "default_account_uuid": self.bank_account_id.account_uuid,
            },
            "target": "new",
            "type": "ir.actions.act_window",
        }

    def action_sync_balances_with_enable_banking(self):
        self.ensure_one()
        if not self.bank_account_id or not self.bank_account_id.account_uuid:
            raise UserError(_("No Enable Banking account linked to %s.", self.display_name))
        api_url, private_key, application_id, base_headers = (
            self._enable_banking_company().request_essentials()
        )
        account_uid = self.bank_account_id.account_uuid
        response = requests.get(
            f"{api_url}/accounts/{account_uid}/balances",
            headers=base_headers,
            timeout=30,
        )
        if response.status_code == 200:
            saved = self._enable_banking_store_balances(response.json())
            _logger.info("Enable Banking balances %s", response.json())
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Enable Banking"),
                    "message": _(
                        "Balances fetched: %(count)s saved.", count=len(saved)
                    ),
                    "type": "success",
                    "sticky": False,
                },
            }
        _logger.error("Error response %s: %s", response.status_code, response.text)
        raise UserError(
            _(
                "Could not fetch balances: %(status)s %(body)s",
                status=response.status_code,
                body=response.text[:500],
            )
        )

    def _enable_banking_store_balances(self, payload):
        """Store the balances the bank reported as account.balance rows.

        One row per balance the bank returned — each with the bank's own
        reference_date (NOT today) and balance_type (CLBD, OPBD, CLAV, …).
        A new fetch adds a new row: the balance is a snapshot in time, so an
        older row is never overwritten.
        """
        self.ensure_one()
        Balance = self.env["account.balance"]
        created = Balance.browse()
        for entry in payload.get("balances") or []:
            amount = entry.get("balance_amount") or {}
            currency_code = amount.get("currency")
            currency = self.env["res.currency"]
            if currency_code:
                currency = self.env["res.currency"].with_context(
                    active_test=False
                ).search([("name", "=", currency_code)], limit=1)
            reference_date = entry.get("reference_date")
            value = float(amount.get("amount") or 0.0)
            # The balance is the closing figure the bank reports. debit/credit
            # is the pair account.balance computes `balance` from.
            created |= Balance.create(
                {
                    "enable_banking_source": "bank",
                    "enable_banking_balance_type": entry.get("balance_type"),
                    "enable_banking_reference_date": reference_date,
                    "enable_banking_last_committed_transaction": entry.get(
                        "last_committed_transaction"
                    ),
                    "enable_banking_journal_id": self.id,
                    "enable_banking_account_uuid": self.bank_account_id.account_uuid,
                    "debit": value if value >= 0 else 0.0,
                    "credit": -value if value < 0 else 0.0,
                    "currency_id": currency.id or self.company_id.currency_id.id,
                    "date": reference_date or fields.Date.context_today(self),
                    "company_id": self.company_id.id,
                }
            )
        return created

    def _valid_journals(self):
        journal_ids = self.env['account.journal'].search([
            ('type', '=', 'bank'),
            ('bank_account_id', '!=', False),
            ('bank_account_id.account_uuid', '!=', False)
        ])
        return journal_ids

    def _compute_interval(self):
        """Return (date_from, date_to) for this journal's automatic fetch.

        The interval lives on the journal (enable_banking_sync_interval_number
        / _type), default two weeks — the old global setting in
        res.config.settings is gone, so two journals can differ.
        """
        self.ensure_one()
        interval_type = self.enable_banking_sync_interval_type or "weeks"
        interval_number = self.enable_banking_sync_interval_number or 2

        current_date = date.today()
        if interval_type == "days":
            date_from = current_date - relativedelta(days=interval_number)
            date_to = current_date
        elif interval_type == "months":
            date_from = current_date - relativedelta(months=interval_number)
            date_to = current_date
        else:  # weeks
            date_from = current_date - relativedelta(weeks=interval_number)
            date_to = current_date
        return date_from, date_to

    def _enable_banking_due(self):
        """True when this journal's interval has elapsed since the last sync."""
        self.ensure_one()
        if not self.enable_banking_last_sync:
            return True
        date_from, _date_to = self._compute_interval()
        return self.enable_banking_last_sync.date() <= date_from

    def _cron_sync_transactions(self):
        for journal in self._valid_journals():
            try:
                if not journal._enable_banking_due():
                    continue
                has_statement = bool(
                    self.env["account.bank.statement"].search_count(
                        [("journal_id", "=", journal.id)]
                    )
                )
                date_from, date_to = journal._compute_interval()
                if not has_statement:
                    date_from = journal._compute_starting_fiscal_year_date()
                    date_to = date.today() - relativedelta(days=1)

                self.env["enable.banking.transaction.wizard"].create(
                    {
                        "journal_id": journal.id,
                        "account_uuid": journal.bank_account_id.account_uuid,
                        "date_from": date_from,
                        "date_to": date_to,
                    }
                ).with_context({"_cron_task": True}).action_sync_transactions()
                journal.enable_banking_last_sync = fields.Datetime.now()
            except Exception as err:  # one journal must not stop the rest
                _logger.exception(
                    "Enable Banking sync failed for journal %s", journal.display_name
                )
                self.env["enable.banking.transaction.wizard"]._notify_journal(
                    journal, str(err)
                )

    def _compute_starting_fiscal_year_date(self):
        company = self.env.company
        fiscalyear_last_month = company.fiscalyear_last_month
        fiscalyear_last_day = company.fiscalyear_last_day
        previous_year = datetime.today().year - 1
        return date(
            previous_year, int(fiscalyear_last_month), int(fiscalyear_last_day)
        ) + relativedelta(days=1)


    def action_open_enable_banking_manual_sync(self):
        """Open the manual fetch wizard for this journal."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Fetch Transactions"),
            "res_model": "enable.banking.manual.sync",
            "view_mode": "form",
            "target": "new",
            "context": {"default_journal_id": self.id},
        }

    def action_open_enable_banking_payments(self):
        """Open the list of Enable Banking payments for this journal."""
        return {
            'name': _('Enable Banking Payments'),
            'type': 'ir.actions.act_window',
            'res_model': 'enable.banking.payment',
            'view_mode': 'list,form',
            'domain': [('journal_id', '=', self.id)],
            'context': {'default_journal_id': self.id},
        }

    def action_create_enable_banking_payment(self):
        """Create a new Enable Banking payment for this journal."""
        return {
            'name': _('New Payment'),
            'type': 'ir.actions.act_window',
            'res_model': 'enable.banking.payment',
            'view_mode': 'form',
            'target': 'current',
            'context': {
                'default_journal_id': self.id,
                'default_currency_id': self.currency_id.id,
            },
        }


class EnableBankingTransactions(models.TransientModel):
    _name = "enable.banking.transaction.wizard"
    _description = "Enable Banking Transaction Wizard"

    journal_id = fields.Many2one('account.journal', string="Journal", required=True)
    account_uuid = fields.Char(string="Account UUID")
    date_from = fields.Date(string="From", default=fields.Date.today)
    date_to = fields.Date(string="To", default=fields.Date.today)

    def _fetch_transactions(self):
        company = self.journal_id._enable_banking_company()
        api_url, private_key, application_id, base_headers = company.request_essentials()
        query = {"date_from": self.date_from, "date_to": self.date_to}

        continuation_key = None
        transactions = []
        while True:
            if continuation_key:
                query["continuation_key"] = continuation_key
            response = requests.get(
                f"{api_url}/accounts/{self.account_uuid}/transactions",
                params=query,
                headers=base_headers,
                timeout=60,
            )
            try:
                resp_data = response.json()
            except ValueError:
                err_message = _(
                    "Enable Banking returned a non-JSON answer (%(status)s): %(body)s",
                    status=response.status_code,
                    body=response.text[:500],
                )
                self._schedule_activity(err_message)
                if self.env.context.get("_cron_task"):
                    break
                raise ValidationError(err_message)

            if response.status_code == 200:
                transactions.extend(resp_data.get("transactions", []))
                continuation_key = resp_data.get("continuation_key")
                if not continuation_key:
                    _logger.info("No continuation key. All transactions were fetched")
                    break
                _logger.info(
                    "Going to fetch more transactions with continuation key %s",
                    continuation_key,
                )
            else:
                err_message = _(
                    "There is a problem fetching account transactions. "
                    "Error response %(code)s: %(message)s",
                    code=resp_data.get("code"),
                    message=resp_data.get("message"),
                )
                _logger.error(err_message)
                self._schedule_activity(err_message)
                if self.env.context.get("_cron_task"):
                    break
                raise ValidationError(err_message)

        return transactions

    def _schedule_activity(self, err_message):
        self._notify_journal(self.journal_id, err_message)

    @api.model
    def _notify_journal(self, journal, err_message):
        if not journal or not journal.notify_user_id:
            return
        self.env["mail.activity"].create(
            {
                "activity_type_id": self.env.ref("mail.mail_activity_data_todo").id,
                "summary": _("Enable Banking Failed"),
                "user_id": journal.notify_user_id.id,
                "note": err_message,
                "res_model_id": self.env["ir.model"]._get_id("account.journal"),
                "res_id": journal.id,
            }
        )

    def _sieve_out_existing_transactions(self, transactions):
        """Drop transactions already imported into this journal.

        The dedup key is entry_reference, which action_sync_transactions
        stores in `ref`. The old code looked it up in `payment_ref` (the
        remittance text) and wrote the reference to `narration`, which is an
        Html field in Odoo 18 — so the comparison never matched and every
        re-run created duplicates.
        """
        Line = self.env["account.bank.statement.line"]
        references = [t.get("entry_reference") for t in transactions if t.get("entry_reference")]
        if not references:
            return list(transactions)
        seen = set(
            Line.search(
                [
                    ("journal_id", "=", self.journal_id.id),
                    ("ref", "in", references),
                ]
            ).mapped("ref")
        )
        return [t for t in transactions if t.get("entry_reference") not in seen]

    def _statement_name(self, date_name):
        """Return the next statement name for this journal and period.

        The old code matched the period with a regex against the statement name
        and then parsed the suffix with int(); a name that did not match the
        expected shape raised ValueError and aborted the whole sync.
        """
        prefix = f"{date_name}/"
        existing = self.env["account.bank.statement"].search(
            [("journal_id", "=", self.journal_id.id), ("name", "like", prefix)]
        )
        numbers = []
        for name in existing.mapped("name"):
            tail = name.rsplit("/", 1)[-1]
            if tail.isdigit():
                numbers.append(int(tail))
        return f"{prefix}{(max(numbers) + 1 if numbers else 1):02d}"

    def action_sync_transactions(self):
        date_name = f"{self.date_from} - {self.date_to}"
        transactions = self._sieve_out_existing_transactions(
            self.with_context(self.env.context)._fetch_transactions()
        )

        statement = self.env["account.bank.statement"]
        if transactions:
            # account.bank.statement.journal_id is a stored compute derived
            # from line_ids.journal_id in Odoo 18 — writing it on create is
            # silently dropped. Create the statement empty and attach the
            # lines afterwards; the journal then follows from the lines.
            statement = statement.create({"name": self._statement_name(date_name)})

        for transaction in transactions:
            partner_id = False

            if transaction.get("creditor"):
                partner_id = self._sync_partner(transaction["creditor"]["name"]).id

            if transaction.get("credit_debit_indicator") == "CRDT":
                amount = float(transaction["transaction_amount"]["amount"])
            else:
                amount = -float(transaction["transaction_amount"]["amount"])

            # Compare currency NAMES, not recordsets: an inactive currency is
            # not returned by search(), and an empty recordset compares equal
            # to another empty recordset — which silently accepted EUR into a
            # SEK journal.
            trans_currency_name = transaction["transaction_amount"]["currency"]
            journal_currency = (
                self.journal_id.currency_id
                or self.journal_id.company_id.currency_id
            )
            if (
                journal_currency
                and trans_currency_name
                and trans_currency_name != journal_currency.name
            ):
                err_message = _(
                    "The bank account %(account)s has a transaction in %(trans_cur)s "
                    "but the journal is in %(journal_cur)s. They need to be the same.",
                    account=self.journal_id.bank_account_id.acc_number,
                    trans_cur=trans_currency_name,
                    journal_cur=journal_currency.name,
                )
                self._schedule_activity(err_message)
                raise UserError(err_message)

            remittance = transaction.get("remittance_information", [])
            raw = remittance[-1] if remittance else None
            remittance = (
                re.sub("<.*?>", "", raw, flags=re.DOTALL).strip() if raw else False
            )

            self.env["account.bank.statement.line"].create(
                {
                    "date": transaction.get("transaction_date")
                    or transaction.get("booking_date"),
                    "invoice_date": transaction.get("booking_date"),
                    "amount": amount,
                    "narration": transaction.get("reference_number") or False,
                    "transaction_type": transaction.get("credit_debit_indicator"),
                    "ref": transaction.get("entry_reference"),
                    "partner_id": partner_id,
                    "payment_ref": remittance,
                    "journal_id": self.journal_id.id,
                    "statement_id": statement.id,
                }
            )

    def _sync_partner(self, partner_name):
        partner_name = re.sub(r"\s+", " ", partner_name or "").strip()
        if not partner_name:
            return self.env["res.partner"]
        partner = self.env["res.partner"].search([("name", "=", partner_name)], limit=1)
        if not partner:
            partner = self.env["res.partner"].create({"name": partner_name})
        return partner


class EnableBanking(models.TransientModel):
    _name = "enable.banking.wizard"
    _description = "Enable Banking Wizard"
    _rec_name = 'code'

    # #if VERSION <= "19.0"
    bank_id = fields.Many2one("res.bank", string="Bank")
    # #else
    # res.bank togs bort i Odoo 20 — wizardens bankfält pekar i stället
    # på partnerbanken, som är den modell som finns kvar.
    bank_id = fields.Many2one("res.partner.bank", string="Bank")
    # #endif
    code = fields.Char(string="Code")
    session_id = fields.Char(string="Session ID")
    date_from = fields.Date(string="From", default=fields.Date.today)
    date_to = fields.Date(string="To", default=fields.Date.today)

    def sync_accounts(self):
        if not self.bank_id:
            raise ValidationError(_("Select a Bank!"))
        return self._create_session()

    def _create_session(self):
        company = self.bank_id._enable_banking_company()
        api_url, private_key, application_id, base_headers = company.request_essentials()
        response = requests.post(
            f"{api_url}/sessions",
            json={"code": self.code},
            headers=base_headers,
            timeout=30,
        )
        try:
            session_resp = response.json()
        except ValueError:
            raise ValidationError(
                _(
                    "Enable Banking returned a non-JSON answer (%(status)s): %(body)s",
                    status=response.status_code,
                    body=response.text[:500],
                )
            )
        if response.status_code == 200:
            self._sync_bank_accounts(session_resp.get("accounts") or [])
            return {
                "name": _("Return To Bank Account"),
                "res_model": "res.partner.bank",
                "view_mode": "list,form",
                "target": "current",
                "type": "ir.actions.act_window",
            }
        _logger.error(
            "Error response %s: %s", session_resp.get("code"), session_resp.get("message")
        )
        raise ValidationError(
            _(
                "There is a problem creating session: %(code)s %(message)s",
                code=session_resp.get("code"),
                message=session_resp.get("message"),
            )
        )

    def _enable_banking_currency(self, account):
        """Return the res.currency for an Enable Banking account payload.

        Revolut (and other banks with a shared IBAN) hands out the SAME iban for
        every currency account and tells the accounts apart by currency: the
        session response carries `currency` per account. The currency is
        therefore part of the account identity, not a decoration — without it
        three accounts collapse into one res.partner.bank and their
        transactions land in the same journal.
        """
        self.ensure_one()
        code = account.get("currency")
        if not code:
            return self.env["res.currency"]
        return self.env["res.currency"].with_context(active_test=False).search(
            [("name", "=", code)], limit=1
        )

    def _enable_banking_adoptable_bank(self, iban, currency):
        """Return a currency-less bank account that may take this currency.

        A row synced before currency became part of the account identity has
        currency_id = False. It can only be adopted when the journal it already
        sits in books the same currency (or it has no journal yet) — a journal
        has one currency, and moving the row into another one would split the
        books.
        """
        self.ensure_one()
        Bank = self.env["res.partner.bank"]
        Journal = self.env["account.journal"]
        candidates = Bank.search([("acc_number", "=", iban), ("currency_id", "=", False)])
        for candidate in candidates:
            journal = Journal.search([("bank_account_id", "=", candidate.id)], limit=1)
            if not journal:
                return candidate
            journal_currency = journal.currency_id or journal.company_id.currency_id
            if journal_currency == currency:
                return candidate
        return Bank

    def _sync_bank_accounts(self, accounts):
        synced = self.env["res.partner.bank"]
        valid_bank_accounts = [
            account for account in accounts if account.get("account_id", {}).get("iban")
        ]
        for account in valid_bank_accounts:
            iban = account["account_id"]["iban"]
            currency = self._enable_banking_currency(account)
            # Search on iban + currency: several bank accounts can share one
            # iban (Revolut gives the same iban to every currency account).
            domain = [("acc_number", "=", iban), ("currency_id", "=", currency.id)]
            partner_bank = self.env["res.partner.bank"].search(domain, limit=1)
            if not partner_bank and currency:
                # Rows synced before currency was part of the identity carry no
                # currency at all. Adopt one of them instead of creating a
                # second row for the same iban — but only when the journal it
                # already has books the same currency. Otherwise the row would
                # be moved into a journal of another currency, which is the
                # very error this change removes.
                partner_bank = self._enable_banking_adoptable_bank(iban, currency)
            values = {
                "acc_number": iban,
                "bank_id": self.bank_id.id,
                "account_uuid": account.get("uid"),
            }
            if currency:
                values["currency_id"] = currency.id
            if partner_bank:
                partner_bank.write(values)
            else:
                # The account belongs to the API partner (the company), not to
                # the company record itself — res.company is not a res.partner.
                values["partner_id"] = self.env.company.partner_id.id
                partner_bank = self.env["res.partner.bank"].create(values)
            synced |= partner_bank
        self._sync_account_journals(synced)
        self._enable_banking_start_backfill(synced)

    def _sync_account_journals(self, accounts):
        """Give every synced account a bank journal, with unique codes."""
        codes = accounts._journal_code_for_batch(accounts)
        Journal = self.env["account.journal"]
        company_currency = self.env.company.currency_id
        for account in accounts:
            if Journal.search_count([("bank_account_id", "=", account.id)]):
                continue
            currency = account.currency_id or company_currency
            # Several accounts can share one iban (Revolut). The journal name
            # has to tell them apart, so the currency is appended whenever it
            # is not the company currency.
            name = account.acc_number or codes[account.id]
            if currency and currency != company_currency:
                name = f"{name} ({currency.name})"
            Journal.create(
                {
                    "name": name,
                    "code": codes[account.id],
                    "type": "bank",
                    "bank_account_id": account.id,
                    "currency_id": currency.id,
                }
            )

    def _enable_banking_start_backfill(self, accounts):
        """Queue the backfill months and wake its cron.

        Runs when the bank has been authorised for the first time: the journals
        exist and the fiscal year's periods can be queued. The cron fetches
        ONE month per run, so the commit happens when that run ends.
        """
        Sync = self.env["enable.banking.sync"]
        Journal = self.env["account.journal"]
        if not accounts:
            return
        journals = Journal.search([("bank_account_id", "in", accounts.ids)])
        queued = Sync.browse()
        for journal in journals:
            queued |= Sync._enable_banking_queue_periods(journal)
        if not queued:
            return
        cron = self.env.ref(
            "account_enablebanking.enable_banking_backfill",
            raise_if_not_found=False,
        )
        if cron and not cron.active:
            cron.active = True
        _logger.info(
            "Enable Banking backfill queued: %s period(s) for %s journal(s)",
            len(queued), len(journals),
        )

    def _sync_account_journal(self, account):
        """Create a journal for a synced bank account, if there is none."""
        journal = self.env["account.journal"].search(
            [("bank_account_id", "=", account.id)], limit=1
        )
        if not journal:
            return account.action_create_account_journal()
        return False

    def _sync_partner(self, partner_name):
        return self.env["enable.banking.transaction.wizard"]._sync_partner(partner_name)

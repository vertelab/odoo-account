# Copyright 2026 Vertel Sverige AB (https://vertel.se)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("-at_install", "post_install")
class TestMultiCurrencyBankAccount(AccountTestInvoicingCommon):
    """Revolut hands out the SAME iban to every currency account and tells
    them apart by currency only. The Enable Banking session response carries
    `currency` per account, so the account identity has to be
    (iban, currency) — not iban alone.

    Without that, three currency accounts collapse onto one res.partner.bank
    and their transactions land in the same journal, which is wrong in the
    books: one journal can only have one currency.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.iban = "GB29REVO0000000000000001"
        # Three currencies that are all different from each other; the company
        # currency is whichever the test company happens to have.
        currencies = cls.env["res.currency"].with_context(active_test=False).search(
            [("name", "in", ["EUR", "USD", "SEK"])]
        )
        currencies.write({"active": True})
        cls.currencies = currencies
        cls.bank = cls.env["res.bank"].create({"name": "Revolut"})
        # The sync resolves the API partner through the company; the real flow
        # has a contact flagged as the Enable Banking API account.
        cls.company.partner_id.is_enable_banking_api = True
        cls.company.partner_id.enable_banking_api_url = "https://api.enablebanking.com"
        cls.company.partner_id.enable_banking_application_id = "test-app-id"

    def _sync(self, accounts):
        """Run the account sync with a session payload shaped like Enable
        Banking's /sessions answer.

        Runs as superuser: the sync is a scheduled/manual sync owned by the
        company, and the test user (accountman) has no create right on
        res.partner.bank.
        """
        Bank = self.env["res.partner.bank"].sudo()
        wizard = (
            self.env["enable.banking.wizard"].sudo().create({"bank_id": self.bank.id})
        )
        wizard._sync_bank_accounts(accounts)
        return Bank.search([("acc_number", "=", self.iban)])

    def _accounts(self, uids=("u-eur", "u-usd", "u-sek")):
        """Three accounts in three currencies — all on the same iban."""
        eur, usd, sek = self.currencies
        return [
            {"uid": uids[0], "currency": eur.name, "account_id": {"iban": self.iban}},
            {"uid": uids[1], "currency": usd.name, "account_id": {"iban": self.iban}},
            {"uid": uids[2], "currency": sek.name, "account_id": {"iban": self.iban}},
        ]

    def test_three_currencies_same_iban_give_three_bank_accounts(self):
        banks = self._sync(self._accounts())
        self.assertEqual(len(banks), 3, "one res.partner.bank per (iban, currency)")
        self.assertEqual(banks.mapped("currency_id"), self.currencies)

    def test_each_bank_account_gets_its_own_journal_in_its_currency(self):
        banks = self._sync(self._accounts())
        journals = self.env["account.journal"].search(
            [("bank_account_id", "in", banks.ids)]
        )
        self.assertEqual(len(journals), 3, "a journal per currency, never shared")
        for bank in banks:
            journal = journals.filtered(lambda j, b=bank: j.bank_account_id == b)
            self.assertEqual(len(journal), 1)
            self.assertEqual(journal.currency_id, bank.currency_id)
        # Distinct codes — account.journal enforces unique codes per company.
        self.assertEqual(len(set(journals.mapped("code"))), 3)

    def test_only_non_company_currency_is_named_in_the_journal(self):
        """The currency goes in the journal name so the three journals can be
        told apart on the dashboard — but only when it is not the company
        currency, where the suffix would just be noise."""
        banks = self._sync(self._accounts())
        company_currency = self.env.company.currency_id
        foreign = banks.filtered(lambda b: b.currency_id != company_currency)
        own = banks - foreign
        self.assertTrue(foreign, "the test needs at least one foreign currency")
        for bank in foreign:
            journal = self.env["account.journal"].search(
                [("bank_account_id", "=", bank.id)], limit=1
            )
            self.assertIn(f"({bank.currency_id.name})", journal.name)
        for bank in own:
            journal = self.env["account.journal"].search(
                [("bank_account_id", "=", bank.id)], limit=1
            )
            self.assertNotIn(f"({bank.currency_id.name})", journal.name)

    def test_each_account_keeps_its_own_uuid(self):
        """The transactions are fetched per journal.bank_account_id.account_uuid.
        A shared uuid would silently feed the wrong journal."""
        banks = self._sync(self._accounts())
        self.assertEqual(banks.mapped("account_uuid"), ["u-eur", "u-usd", "u-sek"])

    def test_resync_with_new_session_does_not_duplicate(self):
        """uid is session-scoped: a new consent gives every account a new uid.
        Re-syncing must update in place, not create a second row."""
        self._sync(self._accounts())
        banks = self._sync(self._accounts(("v-eur", "v-usd", "v-sek")))
        self.assertEqual(len(banks), 3, "still three accounts after a new session")
        self.assertEqual(banks.mapped("account_uuid"), ["v-eur", "v-usd", "v-sek"])

    def test_duplicate_iban_and_currency_is_still_refused(self):
        """Relaxing the constraint must not allow real duplicates."""
        banks = self._sync(self._accounts())
        bank = banks[0]
        with self.assertRaises(Exception):
            self.env["res.partner.bank"].sudo().create(
                {
                    "acc_number": self.iban,
                    "currency_id": bank.currency_id.id,
                    "partner_id": self.company.partner_id.id,
                }
            )

    def test_empty_currency_still_cannot_be_duplicated(self):
        """A row without a currency must keep the old strictness
        (NULLS NOT DISTINCT) — otherwise a second currency-less row for the
        same iban would slip through."""
        Bank = self.env["res.partner.bank"].sudo()
        Bank.create(
            {"acc_number": self.iban, "partner_id": self.company.partner_id.id}
        )
        with self.assertRaises(Exception):
            Bank.create(
                {"acc_number": self.iban, "partner_id": self.company.partner_id.id}
            )

    def test_legacy_row_without_currency_is_adopted(self):
        """A row synced before currency became part of the identity carries
        currency_id = False. It must be adopted (not duplicated) when the
        journal it sits in books the same currency."""
        Bank = self.env["res.partner.bank"].sudo()
        Journal = self.env["account.journal"].sudo()
        eur = self.currencies[0]
        legacy = Bank.create(
            {"acc_number": self.iban, "partner_id": self.company.partner_id.id}
        )
        journal = Journal.create(
            {
                "name": "Legacy bank",
                "code": "ELEG1",
                "type": "bank",
                "bank_account_id": legacy.id,
                "currency_id": eur.id,
            }
        )
        self.assertEqual(legacy.journal_id, journal)
        banks = self._sync(
            [{"uid": "u-eur", "currency": eur.name, "account_id": {"iban": self.iban}}]
        )
        self.assertEqual(len(banks), 1, "the legacy row is adopted, not duplicated")
        self.assertEqual(banks.currency_id, eur)
        self.assertEqual(banks.id, legacy.id)

    def test_legacy_row_in_another_currency_is_not_adopted(self):
        """Adopting a row whose journal books another currency would put a EUR
        account in a SEK journal — the very error this change removes. The row
        must be left alone and a new account created instead."""
        Bank = self.env["res.partner.bank"].sudo()
        Journal = self.env["account.journal"].sudo()
        company_currency = self.env.company.currency_id
        foreign = (self.currencies - company_currency)[0]
        legacy = Bank.create(
            {"acc_number": self.iban, "partner_id": self.company.partner_id.id}
        )
        Journal.create(
            {
                "name": "Legacy bank",
                "code": "ELEG2",
                "type": "bank",
                "bank_account_id": legacy.id,
                "currency_id": company_currency.id,
            }
        )
        banks = self._sync(
            [{"uid": "u-f", "currency": foreign.name, "account_id": {"iban": self.iban}}]
        )
        self.assertEqual(len(banks), 2, "a new row, the legacy one untouched")
        new_bank = banks - legacy
        self.assertEqual(new_bank.currency_id, foreign)
        self.assertFalse(legacy.currency_id, "the legacy row keeps no currency")

    def test_journal_name_helper(self):
        company_currency = self.env.company.currency_id
        foreign_currency = self.currencies - company_currency
        self.assertTrue(foreign_currency)
        foreign_currency = foreign_currency[0]

        bank = self.env["res.partner.bank"].sudo().create(
            {
                "acc_number": self.iban,
                "currency_id": foreign_currency.id,
                "partner_id": self.company.partner_id.id,
            }
        )
        self.assertEqual(
            bank._journal_name("GB29X"), f"{self.iban} ({foreign_currency.name})"
        )

        bank_own = self.env["res.partner.bank"].sudo().create(
            {
                "acc_number": "GB29REVO0000000000000002",
                "currency_id": company_currency.id,
                "partner_id": self.company.partner_id.id,
            }
        )
        self.assertEqual(
            bank_own._journal_name("GB29Y"), "GB29REVO0000000000000002"
        )

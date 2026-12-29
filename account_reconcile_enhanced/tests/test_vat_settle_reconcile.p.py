from unittest.mock import patch

from odoo import Command
from odoo.tests import common, tagged


# #if VERSION < "19.0"
@tagged('-at_install', 'post_install')
class TestVatSettleReconcile(common.TransactionCase):
    """When a bank line is reconciled against account 1630 (Skattekonto), the
    VAT debt must be moved from 2650 to 1630 (idempotent, linked to the VAT
    declaration). Reconciling against any other account must not trigger it.

    The declaration is matched on the AMOUNT being reconciled: taking the
    newest declaration outright booked the transfer against the wrong period
    (the 1630 debt and the payment then no longer cancel out).
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.journal = cls.env['account.journal'].search([
            ('company_id', '=', cls.company.id),
            ('name', '=', 'Momsjournal'),
            ('type', '=', 'general'),
            ('code', '=', 'MOMS'),
        ], limit=1)
        if not cls.journal:
            raise common.SkipTest('MOMS journal is not configured')
        cls.bank_journal = cls.env['account.journal'].search([
            ('company_id', '=', cls.company.id),
            ('type', '=', 'bank'),
        ], limit=1)
        if not cls.bank_journal:
            raise common.SkipTest('no bank journal is configured')
        cls.tax_account = cls.env['account.account'].search([
            ('company_ids', 'in', [cls.company.id]),
            ('code', '=', '1630'),
        ], limit=1)
        if not cls.tax_account:
            raise common.SkipTest('1630 is not configured')
        cls.moms_account = cls.env['account.account'].search([
            ('company_ids', 'in', [cls.company.id]),
            ('code', '=', '2650'),
        ], limit=1)
        if not cls.moms_account:
            raise common.SkipTest('2650 is not configured')

    # ------------------------------------------------------------------ helpers

    def _declaration(self, vat_amount, date_stop='2099-01-31'):
        return self._declarations([(vat_amount, date_stop)])[0]

    def _declarations(self, specs):
        """Create several declarations and patch ``_vat`` ONCE: patching the
        same method twice makes mock pick an already-mocked object as its
        spec (InvalidSpecError)."""
        amounts = {}
        declarations = self.env['account.vat.declaration']
        for vat_amount, date_stop in specs:
            rec = self.env['account.vat.declaration'].create({
                'name': 'T10931 vat-settle test %s' % date_stop,
                'company_id': self.company.id,
                'date_start': '2099-01-01',
                'date_stop': date_stop,
                'date': '2099-02-12',
                'state': 'confirmed',
            })
            declarations |= rec
            amounts[rec.id] = vat_amount

        def _fake_vat(records):
            for rec in records:
                rec.vat_momsbetala = amounts.get(rec.id, 0)

        patcher = patch.object(
            type(declarations), '_vat', autospec=True, side_effect=_fake_vat)
        patcher.start()
        self.addCleanup(patcher.stop)
        declarations.invalidate_recordset()
        return declarations

    def _statement_line(self, amount):
        """A bank line paying the VAT: the widget then books the 1630 line
        inside the bank move, which is what the counterpart is reconciled
        against."""
        line = self.env['account.bank.statement.line'].create({
            'journal_id': self.bank_journal.id,
            'amount': -abs(amount),
            'payment_ref': 'VAT payment test',
        })
        # Replace the suspense line with the 1630 line the reconciliation
        # widget creates from the data payload.
        liquidity_account = self.bank_journal.default_account_id
        move = line.move_id
        if not liquidity_account:
            raise common.SkipTest('bank journal has no default account')
        suspense = move.line_ids.filtered(
            lambda l: l.account_id != liquidity_account)
        if not suspense:
            raise common.SkipTest('no suspense line on the statement move')
        move.with_context(
            skip_account_move_synchronization=True,
            force_delete=True,
            skip_invoice_sync=True,
            skip_readonly_check=True,
        ).write({
            'line_ids': [Command.delete(s.id) for s in suspense] + [
                Command.create({
                    'name': 'VAT payment test',
                    'account_id': self.tax_account.id,
                    'debit': abs(amount),
                    'credit': 0.0,
                }),
            ],
        })
        return line

    def _data(self, account, amount):
        return [{
            'account_id': [account.id, account.display_name],
            'debit': 0.0,
            'credit': abs(amount),
            'kind': 'other',
        }]

    # -------------------------------------------------------------------- tests

    def test_reconcile_against_1630_triggers_transfer(self):
        """2.1: reconciling against 1630 moves the VAT debt 2650 -> 1630."""
        declaration = self._declaration(10000)
        line = self._statement_line(10000)
        line._vat_settle_if_1630(self._data(self.tax_account, 10000))
        self.assertTrue(declaration.skattekonto_move_id,
                        'The 2650 -> 1630 transfer must be created')

    def test_reconcile_against_other_account_does_nothing(self):
        """2.2: reconciling against another account does not trigger it."""
        declaration = self._declaration(10000)
        line = self._statement_line(10000)
        other = self.env['account.account'].search([
            ('company_ids', 'in', [self.company.id]),
            ('code', '!=', '1630'),
        ], limit=1)
        line._vat_settle_if_1630(self._data(other, 10000))
        self.assertFalse(declaration.skattekonto_move_id)

    def test_double_reconcile_is_idempotent(self):
        """2.3: a second reconcile does not create a second transfer."""
        declaration = self._declaration(10000)
        line = self._statement_line(10000)
        data = self._data(self.tax_account, 10000)
        line._vat_settle_if_1630(data)
        first = declaration.skattekonto_move_id
        line._vat_settle_if_1630(data)
        self.assertEqual(declaration.skattekonto_move_id, first)

    def test_transfer_linked_to_declaration(self):
        """2.4: the transfer is linked to the VAT declaration."""
        declaration = self._declaration(10000)
        line = self._statement_line(10000)
        line._vat_settle_if_1630(self._data(self.tax_account, 10000))
        self.assertEqual(declaration.skattekonto_move_id.vat_declaration_id,
                         declaration)

    def test_declaration_matched_on_amount(self):
        """The declaration is picked by the amount being reconciled, not by
        being the newest one. Paying May's 384 589 must not hit October's
        211 611."""
        newest, older = self._declarations([
            (211611, '2099-10-31'),
            (384589, '2099-05-31'),
        ])
        line = self._statement_line(384589)
        line._vat_settle_if_1630(self._data(self.tax_account, 384589))
        self.assertTrue(older.skattekonto_move_id,
                        'the declaration with the matching amount must get the '
                        'transfer')
        self.assertFalse(newest.skattekonto_move_id,
                         'the newest declaration must not be picked when the '
                         'amount does not match')
        self.assertEqual(older.skattekonto_move_id.vat_declaration_id, older)

    def test_settlement_reconciles_2650_and_rounding(self):
        """The settlement reconciles 2650 (the transfer against the
        declaration) and books the öre rounding difference to 3740."""
        declaration = self._declaration(10000)
        skv = self.env.ref('l10n_se_tax_report.res_partner-SKV',
                           raise_if_not_found=False)
        balanced_account = self.env['account.account'].search([
            ('company_ids', 'in', [self.company.id]),
            ('code', '=', '2641'),
        ], limit=1)
        if not balanced_account:
            raise common.SkipTest('2641 is not configured')
        # The declaration keeps öre (9999.69) while the transfer is rounded to
        # whole kronor (10000) -> 0.31 booked against 3740.
        decl_move = self.env['account.move'].create({
            'journal_id': self.journal.id,
            'date': '2099-01-31',
            'ref': 'T10931 decl test',
            'line_ids': [
                Command.create({
                    'name': 'moms',
                    'account_id': self.moms_account.id,
                    'partner_id': skv.id if skv else False,
                    'debit': 0.0,
                    'credit': 9999.69,
                }),
                Command.create({
                    'name': 'moms',
                    'account_id': balanced_account.id,
                    'partner_id': skv.id if skv else False,
                    'debit': 9999.69,
                    'credit': 0.0,
                }),
            ],
        })
        decl_move.action_post()
        declaration.move_id = decl_move.id
        line = self._statement_line(10000)
        line._vat_settle_if_1630(self._data(self.tax_account, 10000))
        transfer = declaration.skattekonto_move_id
        self.assertTrue(transfer, 'the transfer must be created')
        transfer_2650 = transfer.line_ids.filtered(
            lambda l: l.account_id == self.moms_account)
        declaration_2650 = decl_move.line_ids.filtered(
            lambda l: l.account_id == self.moms_account)
        self.assertTrue(transfer_2650.reconciled,
                        'transfer 2650 must be reconciled against the declaration')
        self.assertTrue(declaration_2650.reconciled,
                        'declaration 2650 must be reconciled')
# #endif

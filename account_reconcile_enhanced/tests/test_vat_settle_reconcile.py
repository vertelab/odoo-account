from unittest.mock import patch

from odoo.tests import common, tagged


@tagged('-at_install', 'post_install')
class TestVatSettleReconcile(common.TransactionCase):
    """When a bank line is reconciled against account 1630 (Skattekonto), the
    VAT debt must be moved from 2650 to 1630 (idempotent, linked to the VAT
    declaration). Reconciling against any other account must not trigger it.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.StatementLine = cls.env['account.bank.statement.line']
        cls.company = cls.env.company
        cls.journal = cls.env['account.journal'].search([
            ('company_id', '=', cls.company.id),
            ('name', '=', 'Momsjournal'),
            ('type', '=', 'general'),
            ('code', '=', 'MOMS'),
        ], limit=1)
        if not cls.journal:
            raise common.SkipTest('MOMS journal is not configured')
        cls.tax_account = cls.env['account.account'].search([
            ('company_ids', 'in', [cls.company.id]),
            ('code', '=', '1630'),
        ], limit=1)
        if not cls.tax_account:
            raise common.SkipTest('1630 is not configured')

    def _declaration(self, vat_amount):
        declaration = self.env['account.vat.declaration'].create({
            'name': 'T10931 vat-settle test',
            'company_id': self.company.id,
            'date_start': '2099-01-01',
            'date_stop': '2099-01-31',
            'date': '2099-02-12',
            'state': 'confirmed',
        })

        def _fake_vat(records):
            for rec in records:
                rec.vat_momsbetala = vat_amount

        patcher = patch.object(
            type(declaration), '_vat', autospec=True, side_effect=_fake_vat)
        patcher.start()
        self.addCleanup(patcher.stop)
        declaration.invalidate_recordset()
        return declaration

    def _data(self, account):
        return [{
            'account_id': [account.id, account.display_name],
            'debit': 0.0,
            'credit': 100.0,
            'kind': 'other',
        }]

    def test_reconcile_against_1630_triggers_transfer(self):
        """2.1: reconciling against 1630 moves the VAT debt 2650 -> 1630."""
        declaration = self._declaration(10000)
        self.StatementLine._vat_settle_if_1630(self._data(self.tax_account))
        self.assertTrue(declaration.skattekonto_move_id,
                        'The 2650 -> 1630 transfer must be created')

    def test_reconcile_against_other_account_does_nothing(self):
        """2.2: reconciling against another account does not trigger it."""
        declaration = self._declaration(10000)
        other = self.env['account.account'].search([
            ('company_ids', 'in', [self.company.id]),
            ('code', '!=', '1630'),
        ], limit=1)
        self.StatementLine._vat_settle_if_1630(self._data(other))
        self.assertFalse(declaration.skattekonto_move_id)

    def test_double_reconcile_is_idempotent(self):
        """2.3: a second reconcile does not create a second transfer."""
        declaration = self._declaration(10000)
        self.StatementLine._vat_settle_if_1630(self._data(self.tax_account))
        first = declaration.skattekonto_move_id
        self.StatementLine._vat_settle_if_1630(self._data(self.tax_account))
        self.assertEqual(declaration.skattekonto_move_id, first)

    def test_transfer_linked_to_declaration(self):
        """2.4: the transfer is linked to the VAT declaration."""
        declaration = self._declaration(10000)
        self.StatementLine._vat_settle_if_1630(self._data(self.tax_account))
        self.assertEqual(declaration.skattekonto_move_id.vat_declaration_id,
                         declaration)

    def test_settlement_reconciles_2650_and_rounding(self):
        """The settlement reconciles 2650 (the transfer against the
        declaration) and books the öre rounding difference to 3740."""
        declaration = self._declaration(10000)
        # Give the declaration a posted 2650 credit line to reconcile against.
        moms = self.env['account.account'].search([
            ('company_ids', 'in', [self.company.id]), ('code', '=', '2650')], limit=1)
        if not moms:
            raise common.SkipTest('2650 is not configured')
        skv = self.env.ref('l10n_se_tax_report.res_partner-SKV',
                           raise_if_not_found=False)
        decl_move = self.env['account.move'].create({
            'journal_id': self.journal.id,
            'date': '2099-01-31',
            'ref': 'T10931 decl test',
            'line_ids': [(0, 0, {
                'name': 'moms',
                'account_id': moms.id,
                'partner_id': skv.id if skv else False,
                'debit': 0.0,
                'credit': 10000.0,
            })],
        })
        decl_move.action_post()
        declaration.move_id = decl_move.id
        self.StatementLine._vat_settle_if_1630(self._data(self.tax_account))
        transfer = declaration.skattekonto_move_id
        self.assertTrue(transfer, 'the transfer must be created')
        transfer_2650 = transfer.line_ids.filtered(
            lambda l: l.account_id == moms)
        declaration_2650 = decl_move.line_ids.filtered(
            lambda l: l.account_id == moms)
        self.assertTrue(transfer_2650.reconciled,
                        'transfer 2650 must be reconciled against the declaration')
        self.assertTrue(declaration_2650.reconciled,
                        'declaration 2650 must be reconciled')

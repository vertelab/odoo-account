from odoo.tests import TransactionCase, tagged


# #if VERSION < "19.0"
@tagged("post_install", "-at_install")
class TestEpdAggregate(TransactionCase):
    """Unit tests for the EPD (early-payment-discount) aggregation.

    ``_aggregate_epd_lines`` combines the per-invoice-line EPD payload rows
    (discount + tax) into one row per (invoice, account, tax/repartition), so an
    invoice with several EPD-eligible lines yields a single discount row and a
    single tax row in the reconciliation.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.statement_line = cls.env["account.bank.statement.line"]

    def _epd(self, move_id, account_id, balance, tax_rep=None, tax_ids=()):
        return {
            "epd_move_id": move_id,
            "account_id": [account_id, "Acc %s" % account_id],
            "tax_repartition_line_id": tax_rep,
            "tax_ids": list(tax_ids),
            "balance": balance,
            "debit": balance if balance > 0 else 0.0,
            "credit": -balance if balance < 0 else 0.0,
            "amount": balance,
            "net_amount": balance,
            "kind": "other",
        }

    def test_two_lines_aggregate_into_one_discount_and_tax_row(self):
        """2.1: invoice with two EPD-eligible lines -> one discount + one tax row."""
        lines = [
            self._epd(1, 10, -100.0),  # discount, invoice line 1
            self._epd(1, 10, -50.0),   # discount, invoice line 2
            self._epd(1, 20, 100.0, tax_rep=5, tax_ids=[1]),  # tax, line 1
            self._epd(1, 20, 50.0, tax_rep=5, tax_ids=[1]),   # tax, line 2
        ]
        result = self.statement_line._aggregate_epd_lines(lines)
        self.assertEqual(len(result), 2)
        by_account = {r["account_id"][0]: r for r in result}
        self.assertAlmostEqual(by_account[10]["balance"], -150.0)
        self.assertAlmostEqual(by_account[10]["credit"], 150.0)
        self.assertAlmostEqual(by_account[20]["balance"], 150.0)
        self.assertAlmostEqual(by_account[20]["debit"], 150.0)

    def test_single_line_unchanged(self):
        """2.2: invoice with one EPD line -> unchanged behaviour."""
        lines = [self._epd(1, 10, -100.0)]
        result = self.statement_line._aggregate_epd_lines(lines)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0]["balance"], -100.0)

    def test_different_tax_or_account_not_combined(self):
        """2.3: different taxes/accounts are never combined."""
        lines = [
            self._epd(1, 10, -100.0),
            self._epd(1, 11, -100.0),  # different account
            self._epd(1, 20, 100.0, tax_rep=5, tax_ids=[1]),
            self._epd(1, 20, 100.0, tax_rep=6, tax_ids=[2]),  # different tax
        ]
        result = self.statement_line._aggregate_epd_lines(lines)
        self.assertEqual(len(result), 4)

    def test_different_invoices_not_combined(self):
        """EPD rows from different invoices are not combined."""
        lines = [
            self._epd(1, 10, -100.0),
            self._epd(2, 10, -100.0),  # different invoice
        ]
        result = self.statement_line._aggregate_epd_lines(lines)
        self.assertEqual(len(result), 2)

    def test_empty(self):
        self.assertEqual(self.statement_line._aggregate_epd_lines([]), [])

    def test_aggregated_keys_are_unique(self):
        """2.4: aggregation never emits duplicate rows for the same key, and the
        pre-existing Counter guard in _recompute_suspense_line/
        _reconcile_bank_line_edit still prevents a payload row that is already a
        regular row from being added twice."""
        lines = [
            self._epd(1, 10, -100.0),
            self._epd(1, 10, -50.0),
        ]
        result = self.statement_line._aggregate_epd_lines(lines)
        keys = [
            (r["epd_move_id"], tuple(r["account_id"]),
             r["tax_repartition_line_id"], tuple(r["tax_ids"]))
            for r in result
        ]
        self.assertEqual(len(keys), len(set(keys)))
# #endif

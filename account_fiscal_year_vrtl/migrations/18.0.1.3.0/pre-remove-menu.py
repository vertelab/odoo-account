"""Remove the orphaned Fiscal Years menu row.

account_fiscal_year_vrtl used to define its own menu and action for
account.fiscal.year, duplicating OCA's. Both are gone in 1.3.0; OCA's menu
is the only way in.

When the xmlid disappears Odoo cleans ir_model_data but not the ir_ui_menu
row, which would leave a childless menu entry with no action. pre- (not
post-) because the row must be gone before the new data is loaded.
"""


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        DELETE FROM ir_ui_menu
        WHERE id IN (
            SELECT res_id FROM ir_model_data
            WHERE module = 'account_fiscal_year_vrtl'
              AND model = 'ir.ui.menu'
              AND name = 'menu_account_fiscal_year'
        )
        """
    )

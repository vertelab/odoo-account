"""Remove the orphaned Period Exceptions menu and table.

account.period.exception is gone in 1.5.0: the group
account.group_period_manager replaces it (design D3). Odoo cleans
ir_model_data but not ir_ui_menu, and it leaves the table behind on
upgrade -- only an uninstall drops it.
"""


def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        DELETE FROM ir_ui_menu
        WHERE id IN (
            SELECT res_id FROM ir_model_data
            WHERE module = 'account_fiscal_year_vrtl'
              AND model = 'ir.ui.menu'
              AND name = 'menu_account_period_exception'
        )
    """)
    cr.execute("DROP TABLE IF EXISTS account_period_exception CASCADE")

    # The journal view that carried bypass_period_lock. The field is gone, so
    # the stored architecture no longer validates -- and Odoo validates every
    # view on upgrade, before our emptied XML replaces it. Drop the view row
    # (and its xmlid) here so the new, empty file can recreate it cleanly.
    # The view is an extension, so its dependents must go first (none here),
    # then the row itself by the stored name -- the xmlid lookup is unreliable
    # at pre-migration time because ir_model_data may already be pruned.
    cr.execute("""
        DELETE FROM ir_ui_view
        WHERE model = 'account.journal'
          AND name = 'account.journal.form.inherit.period.lock'
    """)
    cr.execute("""
        DELETE FROM ir_model_data
        WHERE module = 'account_fiscal_year_vrtl'
          AND model = 'ir.ui.view'
          AND name = 'view_account_journal_form_inherit_period'
    """)

# Copyright 2026 Vertel Sverige AB (https://vertel.se)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # Global default for pending_until_reconciliation on new payment methods
    pending_until_reconciliation_default = fields.Boolean(
        string="Pending Until Reconciliation (default)",
        help="When enabled: all NEW payment methods get "
        "'Pending Until Reconciliation' by default.\n"
        "Existing payment methods are not affected — change per method "
        "under Accounting > Configuration > Payment Methods.",
        config_parameter='account_payment_order_pending.default_enabled',
        default=True,
    )

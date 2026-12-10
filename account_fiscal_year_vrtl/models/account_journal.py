"""Account Journal extension — bypass period lock flag."""

from odoo import fields, models


class AccountJournal(models.Model):
    _inherit = "account.journal"


"""Account Journal extension -- the closing journal flag.

A closing journal may create entries with a date in a closed period: that is
how year-end adjustments, accruals and auditor corrections get booked after
the month is closed. It may NOT modify existing entries -- the difference
between adding information and rewriting history (design D3).
"""

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class AccountJournal(models.Model):
    _inherit = "account.journal"

    is_closing_journal = fields.Boolean(
        string="Closing Journal",
        help="Entries in this journal may be created with a date in a closed "
             "period. Existing entries cannot be modified. Used for year-end "
             "adjustments, accruals and auditor corrections.",
    )

    @api.constrains("is_closing_journal", "company_id")
    def _check_single_closing_journal(self):
        """One closing journal per company.

        Two closing series would make the reconciliation against the general
        ledger ambiguous: the auditor would not know which one is
        authoritative.
        """
        for journal in self:
            if not journal.is_closing_journal:
                continue
            others = self.search([
                ("id", "!=", journal.id),
                ("company_id", "=", journal.company_id.id),
                ("is_closing_journal", "=", True),
            ])
            if others:
                raise ValidationError(
                    _("Company '%(company)s' already has a closing journal: "
                      "'%(other)s'. Only one is allowed.",
                      company=journal.company_id.name,
                      other=others[0].name)
                )

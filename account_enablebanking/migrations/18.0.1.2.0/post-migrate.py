"""Move the Enable Banking credentials from res.partner to res.company.

The credentials used to live on res.partner behind the checkbox
``is_enable_banking_api``. They are now a company setting. This script copies
the values from the flagged partner to the company that owns it.

post-migrate, not pre-migrate: the new res.company columns are created when
the module loads, so they do not exist yet in a pre- script. The old
res.partner columns are still in the database after the field is removed from
the model — Odoo does not drop them — so they can be read here.

Writes raw SQL on purpose: the model no longer has the res.partner fields, so
the ORM cannot see them.

The private key is a ``fields.Binary(attachment=True)`` field, so it has no
column — it lives in ir_attachment with res_model='res.partner' and
res_field='enable_banking_private_key'. Those rows are re-pointed to the
company instead.
"""

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return

    # Which partner was flagged, and which company owns it?
    cr.execute(
        """
        SELECT p.id, c.id
          FROM res_partner p
          JOIN res_company c ON c.partner_id = p.id
         WHERE p.is_enable_banking_api IS TRUE
        """
    )
    rows = cr.fetchall()
    if not rows:
        # Nothing to move: either no partner was flagged, or the flag column
        # never existed. Leave the company fields empty for the user to fill.
        _logger.info(
            "account_enablebanking: no flagged res.partner to migrate Enable "
            "Banking credentials from"
        )
        return

    for partner_id, company_id in rows:
        cr.execute(
            """
            SELECT enable_banking_api_url,
                   enable_banking_application_id,
                   enable_banking_redirect_url,
                   enable_banking_private_key_filename
              FROM res_partner
             WHERE id = %s
            """,
            (partner_id,),
        )
        api_url, app_id, redirect_url, key_filename = cr.fetchone()
        # Only fill what the company does not already have — a company that
        # filled them in by hand must not be overwritten.
        cr.execute(
            """
            UPDATE res_company
               SET enable_banking_api_url = COALESCE(enable_banking_api_url, %s),
                   enable_banking_application_id = COALESCE(
                       enable_banking_application_id, %s),
                   enable_banking_redirect_url = COALESCE(
                       enable_banking_redirect_url, %s),
                   enable_banking_private_key_filename = COALESCE(
                       enable_banking_private_key_filename, %s)
             WHERE id = %s
            """,
            (api_url, app_id, redirect_url, key_filename, company_id),
        )

        # The private key file: re-point the attachment to the company.
        cr.execute(
            """
            UPDATE ir_attachment
               SET res_model = 'res.company', res_id = %s
             WHERE res_model = 'res.partner'
               AND res_id = %s
               AND res_field = 'enable_banking_private_key'
            """,
            (company_id, partner_id),
        )
        _logger.info(
            "account_enablebanking: moved Enable Banking credentials from "
            "res.partner %s to res.company %s", partner_id, company_id
        )

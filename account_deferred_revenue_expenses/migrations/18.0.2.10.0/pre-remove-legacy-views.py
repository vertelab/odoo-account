# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

"""Remove the views left behind by the pre-2.1 module versions.

The 2.1 rewrite moved periodisation off ``account.asset`` (and its ``rec_type``
discriminator) onto the dedicated ``account.deferred`` models, and deleted the
two view files. On a database that had been upgraded *before* the rewrite the
seven view rows nevertheless stayed: Odoo only sweeps orphaned xmlids for the
modules in the current upgrade (``ir.model.data._process_end``), so nothing
removed them until this module itself was upgraded.

``view_asset_profile_extended`` inherits ``account_asset_view_form`` and still
carries ``domain="[('rec_type', '=', 'asset')]"`` on ``profile_id``. Its
combined architecture is therefore invalid on every view inheriting that form,
and upgrading an unrelated module fails::

    Okänt fält "account.asset.profile.rec_type" i domain of
    <field name="profile_id">

A pre-migration runs before this module's own data and before the modules that
sort after it, so removing the rows here heals the upgrade that needs it.
Idempotent: on a database without the views it matches nothing.
"""

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    # Imported here (not at module level) like the core migrations do: at
    # pre-migration time the addon package may not be importable yet.
    from odoo.addons.account_deferred_revenue_expenses.hooks import (
        _remove_legacy_views,
    )

    _remove_legacy_views(cr)

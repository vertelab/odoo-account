# -*- coding: utf-8 -*-
# Copyright (C) 2026 Vertel Sverige AB
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""The Kivra channel on a reminder line (due-reminder-kivra-channel).

Kivra is an optional channel: `send_kivra` on `payment.reminder.line` makes
`_send_payment_reminder` call `send_reminder()` — but only when
`l10n_se_kivra` is installed (`hasattr`). Without it the field is hidden
and the branch never runs.
"""

from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged



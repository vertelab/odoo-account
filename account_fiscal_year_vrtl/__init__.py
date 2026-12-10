from . import models
from . import wizard
from .hooks import (
    _generate_fiscal_year_ranges,
    _migrate_from_account_period_vrtl,
    _post_init,
    _pre_init_adopt_types,
)

# No `from . import tests` here. Odoo imports the test package itself when
# --test-enable is on; importing it from the module root pulls odoo.tests into
# every production registry load, which logs
#   ERROR odoo.tests.common: Importing test framework, avoid importing from
#   business modules and when not running in test mode
# on every start. (Added by e1e3b16b, 2026-11-14.)

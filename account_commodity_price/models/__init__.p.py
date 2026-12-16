from . import product_commodity
from . import product_commodity_quality
from . import product_commodity_price
from . import product_template
from . import account_journal
# #if VERSION <= "18.0"
# stock.valuation.layer is a CE model up to 18.0. Odoo 19 replaced the
# valuation history with product.value, so the model this file extends does
# not exist there -- importing it fails the whole module at registry load.
from . import stock_valuation_layer
# #endif
from . import account_move

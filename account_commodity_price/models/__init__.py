from . import product_commodity
from . import product_commodity_quality
from . import product_commodity_price
from . import product_template
from . import account_journal
# stock.valuation.layer is a CE model up to 18.0. Odoo 19 replaced the
# valuation history with product.value, so the model this file extends does
# not exist there -- importing it fails the whole module at registry load.
from . import stock_valuation_layer
from . import account_move

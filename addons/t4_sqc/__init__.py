from . import models
from . import controllers


def post_init_hook(env):
    """Cài mới module: sinh SKU cho sản phẩm/variant đã có sẵn."""
    env['product.template']._t4_backfill_sku()

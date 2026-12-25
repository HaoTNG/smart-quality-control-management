import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Nâng cấp module: sinh SKU cho toàn bộ sản phẩm/variant hiện có."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['product.template']._t4_backfill_sku()
    _logger.info('[t4_sqc] Đã sinh SKU cho sản phẩm và variant hiện có')

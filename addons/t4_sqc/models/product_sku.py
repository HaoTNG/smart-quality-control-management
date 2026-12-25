import re
import unicodedata

from odoo import api, fields, models


def _ascii_upper(text):
    """'Đen' -> 'DEN', 'Xanh dương' -> 'XANH DUONG'."""
    text = (text or '').replace('Đ', 'D').replace('đ', 'd')
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r'[^A-Za-z0-9 ]+', ' ', text).upper().strip()


def _value_code(name):
    """Rút gọn tên giá trị thuộc tính thành mã ngắn dùng cho SKU variant.

    - 1 từ:  'S' -> 'S', 'XL' -> 'XL', 'Đen' -> 'DEN', 'Trắng' -> 'TRA'
      (từ ngắn <= 3 ký tự giữ nguyên, từ dài lấy 3 ký tự đầu)
    - nhiều từ: lấy chữ cái đầu mỗi từ, 'Xanh dương' -> 'XD'
    """
    words = _ascii_upper(name).split()
    if not words:
        return 'X'
    if len(words) == 1:
        return words[0][:3]
    return ''.join(word[0] for word in words)[:4]


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    sku = fields.Char(
        string='SKU',
        copy=False,
        index=True,
        readonly=True,
        help='Mã SKU tự động tạo cho sản phẩm. Mỗi variant có SKU riêng '
             'dạng <SKU sản phẩm>-<mã thuộc tính>.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        templates = super().create(vals_list)
        templates._t4_assign_sku()
        return templates

    def _t4_assign_sku(self):
        """Gán SKU cho các template chưa có (dùng sequence, không trùng)."""
        sequence = self.env['ir.sequence'].sudo()
        for template in self.sudo().filtered(lambda t: not t.sku):
            template.sku = sequence.next_by_code('t4.sqc.product.sku') or False
        # Variant được tạo TRƯỚC khi template có SKU (trong super().create)
        # nên phải bù lại ở đây.
        self.sudo().mapped('product_variant_ids')._t4_assign_sku()

    @api.model
    def _t4_backfill_sku(self):
        """Sinh SKU cho toàn bộ sản phẩm/variant cũ (kể cả đã archive)."""
        templates = self.sudo().with_context(active_test=False).search([
            ('sku', '=', False),
        ], order='id')
        templates._t4_assign_sku()
        variants = self.env['product.product'].sudo().with_context(
            active_test=False,
        ).search([('sku', '=', False)], order='id')
        variants._t4_assign_sku()
        return True


class ProductProduct(models.Model):
    _inherit = 'product.product'

    sku = fields.Char(
        string='SKU',
        copy=False,
        index=True,
        readonly=True,
        help='Mã SKU tự động tạo cho variant.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        products = super().create(vals_list)
        products._t4_assign_sku()
        return products

    def _t4_assign_sku(self):
        for product in self.sudo().filtered(lambda p: not p.sku):
            template = product.product_tmpl_id
            if not template.sku:
                template.sku = self.env['ir.sequence'].sudo().next_by_code(
                    't4.sqc.product.sku'
                ) or False
            product.sku = product._t4_build_variant_sku(template.sku)

    def _t4_build_variant_sku(self, template_sku):
        """SKU variant = SKU template + mã các giá trị thuộc tính.

        Sản phẩm không có thuộc tính -> dùng luôn SKU của template.
        Nếu bị trùng (2 giá trị rút gọn giống nhau) thì thêm hậu tố -2, -3...
        """
        self.ensure_one()
        template_sku = template_sku or ''
        values = self.product_template_attribute_value_ids.sorted(
            lambda v: (v.attribute_id.sequence, v.attribute_id.id, v.id)
        )
        parts = [_value_code(v.name) for v in values]
        base = '-'.join([template_sku] + parts) if parts else template_sku
        if not base:
            return False

        Product = self.env['product.product'].sudo().with_context(active_test=False)
        candidate, counter = base, 1
        while Product.search_count([
            ('sku', '=', candidate),
            ('id', '!=', self.id),
        ]):
            counter += 1
            candidate = '%s-%s' % (base, counter)
        return candidate

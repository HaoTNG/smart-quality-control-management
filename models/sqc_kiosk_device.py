import uuid

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class SqcKioskDevice(models.Model):
    _name = 't4.sqc.kiosk.device'
    _description = 'KCS Kiosk Device'
    _order = 'name, id'

    name = fields.Char(string='Tên kiosk', required=True)
    device_uid = fields.Char(
        string='UUID',
        required=True,
        copy=False,
        index=True,
        default=lambda self: str(uuid.uuid4()),
        help='UUID định danh duy nhất của kiosk.',
    )
    backend_url = fields.Char(
        string='URL Backend',
        default=lambda self: self.env['ir.config_parameter'].sudo().get_param('web.base.url'),
    )
    auth_code = fields.Char(
        string='Mã xác thực',
        copy=False,
        help='Mã xác thực dùng khi setup kiosk với Backend.',
    )
    location = fields.Char(string='Vị trí')
    setup_state = fields.Selection(
        [('pending', 'Chưa kết nối'), ('connected', 'Connected'), ('failed', 'Failed')],
        string='Trạng thái setup',
        default='pending',
        required=True,
    )
    kiosk_url = fields.Char(
        string='Kiosk URL',
        compute='_compute_kiosk_url',
        help='URL public để mở workspace KCS Kiosk trên tablet hoặc browser.',
    )
    factory_id = fields.Many2one(
        'mrp.workcenter',
        string='Nhà xưởng',
        required=True,
        ondelete='restrict',
        help='Trạm làm việc đại diện cho Nhà xưởng, dùng để khớp với KCS Plan.',
    )
    line_id = fields.Many2one(
        'mrp.workcenter',
        string='Chuyền may',
        required=True,
        ondelete='restrict',
        help='Trạm làm việc đại diện cho Chuyền may, dùng để khớp với KCS Plan.',
    )
    product_tmpl_id = fields.Many2one(
        'product.template',
        string='Loại sản phẩm',
        required=True,
        ondelete='restrict',
    )
    product_id = fields.Many2one(
        'product.product',
        string='Biến thể sản phẩm',
        ondelete='restrict',
        domain="[('product_tmpl_id', '=', product_tmpl_id)]",
        help='Để trống nếu kiosk dùng chung cho mọi biến thể của loại sản phẩm.',
    )
    active = fields.Boolean(string='Đang hoạt động', default=True)

    @api.depends('device_uid')
    def _compute_kiosk_url(self):
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url')
        for record in self:
            record.kiosk_url = (
                f'{base_url}/kcs-kiosk/{record.device_uid}'
                if base_url and record.device_uid
                else False
            )

    _sql_constraints = [
        (
            'device_uid_uniq',
            'unique(device_uid)',
            'UUID kiosk phải là duy nhất.',
        ),
    ]

    @api.constrains('product_tmpl_id', 'product_id')
    def _check_product_matches_template(self):
        for record in self:
            if (
                record.product_id
                and record.product_id.product_tmpl_id != record.product_tmpl_id
            ):
                raise ValidationError(
                    'Biến thể sản phẩm phải thuộc loại sản phẩm đã chọn.'
                )

    @api.onchange('product_tmpl_id')
    def _onchange_product_tmpl_id(self):
        for record in self:
            if (
                record.product_id
                and record.product_id.product_tmpl_id != record.product_tmpl_id
            ):
                record.product_id = False

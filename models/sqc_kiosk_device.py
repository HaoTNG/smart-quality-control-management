from odoo import api, fields, models
from odoo.exceptions import ValidationError


class SqcKioskDevice(models.Model):
    _name = 't4.sqc.kiosk.device'
    _description = 'KCS Kiosk Device'
    _order = 'name, id'

    name = fields.Char(string='Tên kiosk', required=True)
    device_uid = fields.Char(
        string='Device UID',
        required=True,
        copy=False,
        index=True,
        help='Mã định danh ổn định của tablet hoặc browser kiosk.',
    )
    display_id = fields.Many2one(
        'screen.builder.display',
        string='Screen Builder Display',
        required=True,
        ondelete='restrict',
        domain=[('state', '=', 'public')],
        help='Display public dùng làm shell và session cho kiosk này.',
    )
    kiosk_url = fields.Char(
        string='Kiosk URL',
        compute='_compute_kiosk_url',
        help='URL public để mở workspace KCS Kiosk trên tablet hoặc browser.',
    )
    factory_id = fields.Selection(
        selection=[
            ('factory_01', 'Nhà xưởng 01'),
            ('factory_02', 'Nhà xưởng 02'),
            ('factory_03', 'Nhà xưởng 03'),
        ],
        string='Nhà xưởng',
        required=True,
    )
    line_id = fields.Selection(
        selection=[
            ('line_01', 'Chuyền 01'),
            ('line_02', 'Chuyền 02'),
            ('line_03', 'Chuyền 03'),
            ('line_04', 'Chuyền 04'),
        ],
        string='Chuyền may',
        required=True,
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

    @api.depends('display_id', 'display_id.slug')
    def _compute_kiosk_url(self):
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url')
        for record in self:
            record.kiosk_url = (
                f'{base_url}/kcs-kiosk/{record.display_id.slug}'
                if base_url and record.display_id and record.display_id.slug
                else False
            )

    _sql_constraints = [
        (
            'device_uid_uniq',
            'unique(device_uid)',
            'Device UID phải là duy nhất.',
        ),
        (
            'display_uniq',
            'unique(display_id)',
            'Mỗi Screen Builder Display chỉ được gắn với một kiosk.',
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

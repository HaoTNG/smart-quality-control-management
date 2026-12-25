from odoo import api, fields, models
from odoo.exceptions import UserError


class SqcKioskEnrollmentBatch(models.Model):
    _name = 't4.sqc.kiosk.enrollment.batch'
    _description = 'Đợt mã đăng ký Kiosk'
    _order = 'create_date desc, id desc'

    name = fields.Char(default=lambda self: self.env['ir.sequence'].next_by_code(
        't4.sqc.kiosk.enrollment.batch',
    ) or 'New', copy=False, readonly=True)
    category_id = fields.Many2one(
        't4.sqc.kiosk.device.category', string='Danh mục', required=True, ondelete='restrict',
    )
    quantity = fields.Integer(string='Số lượng', required=True, default=1)
    used_count = fields.Integer(string='Đã dùng', compute='_compute_counts', store=True)
    remaining_count = fields.Integer(string='Còn lại', compute='_compute_counts', store=True)
    expires_at = fields.Datetime(string='Hết hạn lúc', required=True)
    state = fields.Selection(
        [
            ('draft', 'Nháp'),
            ('active', 'Đang hoạt động'),
            ('completed', 'Đã dùng hết'),
            ('expired', 'Hết hạn'),
            ('cancelled', 'Đã hủy'),
        ],
        default='draft', required=True, copy=False,
    )
    created_by = fields.Many2one('res.users', default=lambda self: self.env.user, readonly=True)
    created_at = fields.Datetime(default=fields.Datetime.now, readonly=True)
    code_ids = fields.One2many('t4.sqc.kiosk.enrollment.code', 'batch_id', string='Mã đăng ký')

    @api.depends('code_ids.state')
    def _compute_counts(self):
        for record in self:
            record.used_count = len(record.code_ids.filtered(lambda c: c.state == 'used'))
            record.remaining_count = len(record.code_ids.filtered(lambda c: c.state == 'available'))

    def action_generate_codes(self):
        """Sinh `quantity` mã cho đợt này. Chỉ hash được lưu trong DB, nên trả về
        danh sách plaintext để caller hiển thị/copy ngay - không thể lấy lại sau."""
        self.ensure_one()
        if self.code_ids:
            raise UserError('Đợt mã đăng ký này đã sinh mã, không thể sinh lại.')
        if self.quantity <= 0:
            raise UserError('Số lượng phải lớn hơn 0.')
        Code = self.env['t4.sqc.kiosk.enrollment.code']
        codes = [
            Code.create_code(self.category_id, batch=self, expires_at=self.expires_at)[1]
            for _i in range(self.quantity)
        ]
        self.state = 'active'
        return codes

    def action_generate_codes_and_show(self):
        codes = self.action_generate_codes()
        show_wizard = self.env['t4.sqc.kiosk.enrollment.batch.show.codes'].create({
            'batch_id': self.id,
            'codes_text': '\n'.join(codes),
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 't4.sqc.kiosk.enrollment.batch.show.codes',
            'res_id': show_wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_cancel(self):
        for record in self:
            record.code_ids.filtered(lambda c: c.state == 'available').write({'state': 'revoked'})
            record.state = 'cancelled'

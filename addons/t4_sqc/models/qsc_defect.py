from odoo import api, fields, models


class SqcDefectType(models.Model):
    _name = 'sqc.defect.type'
    _description = 'Lỗi SQC'
    _order = 'sequence, code, name'

    name = fields.Char(string='Tên lỗi', required=True)
    code = fields.Char(string='Mã lỗi', required=True, copy=False, default='New')
    category_id = fields.Many2one(
        'sqc.defect.category',
        string='Category lỗi',
        required=True,
        ondelete='restrict',
        index=True,
    )
    severity_id = fields.Many2one(
        'sqc.defect.severity',
        string='Mức độ lỗi',
        required=True,
        ondelete='restrict',
        index=True,
    )
    description = fields.Text(string='Mô tả')
    sequence = fields.Integer(string='Thứ tự', default=10)
    active = fields.Boolean(string='Đang sử dụng', default=True)

    _sql_constraints = [
        ('code_uniq', 'unique(code)', 'Mã lỗi đã tồn tại.'),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('code') or vals['code'] == 'New':
                vals['code'] = self.env['ir.sequence'].next_by_code(
                    'sqc.defect.type'
                ) or 'New'
        return super().create(vals_list)

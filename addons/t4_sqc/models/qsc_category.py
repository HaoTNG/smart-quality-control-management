from odoo import api, fields, models
from odoo.exceptions import ValidationError


class SqcDefectCategory(models.Model):
    _name = 'sqc.defect.category'
    _description = 'Category lỗi SQC'
    _order = 'sequence, name'

    name = fields.Char(string='Tên Category', required=True)
    code = fields.Char(string='Mã Category', required=True, copy=False, default='New')
    description = fields.Text(string='Mô tả')
    sequence = fields.Integer(string='Thứ tự', default=10)
    active = fields.Boolean(string='Đang sử dụng', default=True)

    parent_id = fields.Many2one(
        'sqc.defect.category',
        string='Category cha',
        ondelete='restrict',
        index=True,
    )
    child_ids = fields.One2many(
        'sqc.defect.category',
        'parent_id',
        string='Category con',
    )

    defect_type_ids = fields.One2many(
        'sqc.defect.type',
        'category_id',
        string='Lỗi',
    )

    _sql_constraints = [
        ('code_uniq', 'unique(code)', 'Mã Category đã tồn tại.'),
    ]

    @api.constrains('parent_id')
    def _check_parent_recursion(self):
        if not self._check_recursion():
            raise ValidationError('Không thể chọn Category cha tạo thành vòng lặp.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('code') or vals['code'] == 'New':
                vals['code'] = self.env['ir.sequence'].next_by_code(
                    'sqc.defect.category'
                ) or 'New'
        return super().create(vals_list)

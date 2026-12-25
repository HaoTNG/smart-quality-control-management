from odoo import fields, models


class SqcDefectSeverity(models.Model):
    _name = 'sqc.defect.severity'
    _description = 'Mức độ lỗi SQC'
    _order = 'sequence, name'

    name = fields.Char(string='Tên mức độ', required=True)
    code = fields.Char(string='Mã', required=True)
    description = fields.Text(string='Mô tả')
    sequence = fields.Integer(string='Thứ tự', default=10)
    color = fields.Integer(string='Màu')
    active = fields.Boolean(string='Đang sử dụng', default=True)

    defect_type_ids = fields.One2many(
        'sqc.defect.type',
        'severity_id',
        string='Lỗi',
    )

    _sql_constraints = [
        ('code_uniq', 'unique(code)', 'Mã mức độ lỗi đã tồn tại.'),
    ]

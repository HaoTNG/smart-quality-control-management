from odoo import api, fields, models


def get_defects_of_categories(env, categories):
    """Danh sách lỗi đang sử dụng thuộc các Category (gồm cả Category con)."""
    if not categories:
        return env['sqc.defect.type']
    return env['sqc.defect.type'].search(
        [
            ('active', '=', True),
            ('category_id', 'child_of', categories.ids),
        ],
        order='category_id, sequence, code, id',
    )


# ============================================================
# PHASE - MODEL KỸ THUẬT NỘI BỘ
# ------------------------------------------------------------
# Công đoạn KCS không còn là chức năng người dùng: không có menu, không cấu
# hình trong Tài liệu KCS. Mỗi lượt KCS chỉ có MỘT công đoạn kỹ thuật
# "KCS-TONG" (xem t4.sqc.inspection._prepare_phases) để kiểm tra toàn bộ lỗi
# đang sử dụng trong hệ thống. Model được giữ lại vì workflow
# checking -> repair -> recheck của t4.sqc.inspection.phase vẫn dùng nó.
# ============================================================

class T4SqcPhase(models.Model):
    _name = 't4.sqc.phase'
    _description = 'Công đoạn KCS'
    _order = 'sequence, id'

    name = fields.Char(string='Tên công đoạn', required=True)
    code = fields.Char(
        string='Mã công đoạn',
        required=True,
        copy=False,
        default='New',
    )
    description = fields.Text(string='Mô tả')
    sequence = fields.Integer(string='Thứ tự', default=10)
    active = fields.Boolean(string='Đang sử dụng', default=True)

    _code_uniq = models.Constraint(
        'unique(code)',
        'Mã công đoạn đã tồn tại.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('code') or vals['code'] == 'New':
                vals['code'] = self.env['ir.sequence'].next_by_code(
                    't4.sqc.phase'
                ) or 'New'
        return super().create(vals_list)

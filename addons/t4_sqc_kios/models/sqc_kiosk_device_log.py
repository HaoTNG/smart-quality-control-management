from odoo import api, fields, models

LOG_EVENTS = [
    ('registered', 'Đăng ký thiết bị'),
    ('ready', 'Xác nhận đã cấu hình'),
    ('unconfigured', 'Đưa về chờ cấu hình'),
    ('in_use', 'Đưa vào sử dụng'),
    ('in_stock', 'Trả về tồn kho'),
    ('maintenance', 'Chuyển sang bảo trì'),
    ('broken', 'Đánh dấu hỏng'),
    ('retired', 'Ngừng hoạt động'),
    ('credential_revoked', 'Thu hồi quyền terminal'),
    ('repaired', 'Cấp lại terminal'),
    ('disabled', 'Vô hiệu hóa'),
    ('enabled', 'Kích hoạt lại'),
    ('archived', 'Lưu trữ'),
    ('unarchived', 'Bỏ lưu trữ'),
    ('location', 'Đổi Xưởng / Chuyền'),
    ('force_logout', 'Buộc đăng xuất'),
]


class SqcKioskDeviceLog(models.Model):
    """Nhật ký sự kiện của thiết bị kiosk (chỉ ghi thêm, không sửa).

    Ghi tự động từ t4.sqc.kiosk.device (create / write / action), nên mọi
    thay đổi trạng thái, cấu hình và vị trí đều để lại dấu vết.
    """
    _name = 't4.sqc.kiosk.device.log'
    _description = 'Lịch sử thiết bị Kiosk'
    _order = 'date desc, id desc'

    date = fields.Datetime(string='Thời gian', required=True, default=fields.Datetime.now, readonly=True, index=True)
    device_id = fields.Many2one(
        't4.sqc.kiosk.device', string='Thiết bị', index=True, readonly=True,
        ondelete='set null', context={'active_test': False},
    )
    # Chụp lại lúc ghi: xóa thiết bị vẫn còn lịch sử đọc được.
    device_name = fields.Char(string='Tên thiết bị', readonly=True)
    category_id = fields.Many2one('t4.sqc.kiosk.device.category', string='Loại', readonly=True, ondelete='set null')
    event = fields.Selection(LOG_EVENTS, string='Sự kiện', required=True, readonly=True, index=True)
    note = fields.Char(string='Chi tiết', readonly=True)
    user_id = fields.Many2one('res.users', string='Người thao tác', readonly=True, ondelete='set null')
    employee_id = fields.Many2one('t4.sqc.kiosk.employee', string='Nhân viên KCS', readonly=True, ondelete='set null')

    @api.model
    def _log(self, devices, event, note=False, employee=None):
        if not devices:
            return self
        user = self.env.user
        # Thao tác do chính kiosk (user public) gây ra: không ghi người dùng Odoo.
        user_id = False if user._is_public() else user.id
        return self.sudo().create([{
            'device_id': device.id,
            'device_name': device.name,
            'category_id': device.category_id.id,
            'event': event,
            'note': note or False,
            'user_id': user_id,
            'employee_id': employee.id if employee else False,
        } for device in devices])

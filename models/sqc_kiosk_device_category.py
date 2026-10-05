from odoo import api, fields, models
from odoo.exceptions import ValidationError


class SqcKioskCapacityError(ValidationError):
    """Danh mục thiết bị đã đủ số máy tối đa."""


class SqcKioskDeviceCategory(models.Model):
    _name = 't4.sqc.kiosk.device.category'
    _description = 'Danh mục thiết bị Kiosk'
    _order = 'sequence, id'

    name = fields.Char(string='Tên danh mục', required=True)
    code = fields.Char(string='Mã', required=True, help='Dùng làm prefix cho enrollment code, ví dụ KCS, SC.')
    description = fields.Text(string='Mô tả')
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    max_devices = fields.Integer(
        string='Số lượng máy tối đa', required=True, default=0,
        help='Số thiết bị tối đa của danh mục. Mọi thiết bị chưa lưu trữ đều chiếm '
             'một suất (kể cả Bảo trì, Hỏng, Ngừng hoạt động, Vô hiệu hóa); '
             'lưu trữ thiết bị để trả suất. Mã đăng ký không chiếm suất.',
    )
    terminal_type = fields.Selection(
        [('kcs', 'KCS'), ('repair', 'Sửa chữa')],
        string='Loại màn hình', required=True, default='kcs',
        help='Màn hình kiosk của thiết bị thuộc danh mục này và nhân viên được đăng nhập: '
             'KCS (Nhân viên KCS) hoặc Sửa chữa (Nhân viên Sửa chữa).',
    )
    # Chỉ để khai báo dependency cho device_count (tạo/lưu trữ máy thì tính lại).
    device_ids = fields.One2many('t4.sqc.kiosk.device', 'category_id', string='Thiết bị')
    device_count = fields.Integer(string='Số máy đang có', compute='_compute_device_count')
    remaining_devices = fields.Integer(string='Số máy còn lại', compute='_compute_device_count')
    # Danh mục không có menu riêng: lọc theo danh mục ở thanh trái của Tất cả thiết bị.

    _code_uniq = models.Constraint(
        'unique(code)',
        'Mã danh mục phải là duy nhất.',
    )

    def _active_device_counts(self):
        """{category_id: số thiết bị active=True} — nguồn duy nhất để tính capacity."""
        if not self.ids:
            return {}
        groups = self.env['t4.sqc.kiosk.device'].sudo().with_context(active_test=False)._read_group(
            [('category_id', 'in', self.ids), ('active', '=', True)], ['category_id'], ['__count'],
        )
        return {category.id: count for category, count in groups}

    @api.depends('max_devices', 'device_ids.active')
    def _compute_device_count(self):
        counts = self._active_device_counts()
        for record in self:
            record.device_count = counts.get(record.id, 0)
            record.remaining_devices = record.max_devices - record.device_count

    @api.constrains('max_devices')
    def _check_max_devices(self):
        counts = self._active_device_counts()
        for record in self:
            if record.max_devices < 0:
                raise ValidationError('Số lượng máy tối đa không được âm.')
            current = counts.get(record.id, 0)
            if record.max_devices < current:
                raise ValidationError(
                    'Danh mục "%s" đang có %s máy, không thể đặt số lượng tối đa %s. '
                    'Hãy lưu trữ bớt thiết bị trước.' % (record.name, current, record.max_devices)
                )

    def _reserve_capacity(self, adding):
        """Kiểm tra còn đủ suất để thêm `adding` = {category_id: số máy} thiết bị.

        Ghi giả (UPDATE) lên dòng danh mục để khóa nó tới hết transaction: hai
        request đăng ký đồng thời cùng danh mục thì request sau phải chờ, và vì
        Odoo chạy REPEATABLE READ nên nó nhận SerializationFailure rồi được Odoo
        chạy lại với dữ liệu mới -> không thể cùng lọt qua bước đếm. Chỉ khóa
        (SELECT FOR UPDATE) là không đủ: snapshot cũ không thấy máy vừa tạo.
        """
        adding = {category_id: count for category_id, count in adding.items() if category_id and count > 0}
        if not adding:
            return
        self.env.cr.execute(
            'UPDATE t4_sqc_kiosk_device_category SET write_date = write_date WHERE id IN %s',
            (tuple(sorted(adding)),),
        )
        categories = self.sudo().browse(sorted(adding))
        counts = categories._active_device_counts()
        for category in categories:
            current = counts.get(category.id, 0)
            if current + adding[category.id] > category.max_devices:
                raise SqcKioskCapacityError(
                    'Danh mục "%s" đã đủ số máy tối đa (%s/%s). Hãy tăng "Số lượng máy tối đa" '
                    'của danh mục hoặc lưu trữ thiết bị không dùng nữa.'
                    % (category.name, current, category.max_devices)
                )

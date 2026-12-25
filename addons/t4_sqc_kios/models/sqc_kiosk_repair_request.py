import hashlib
import secrets

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

REQUEST_MINUTES = 30


class SqcKioskRepairRequestError(UserError):
    """Không tạo được yêu cầu (không tìm thấy máy / máy không cấp lại được)."""


class SqcKioskRepairRequest(models.Model):
    """Yêu cầu cấp lại terminal do chính máy kiosk MẤT COOKIE gửi lên."""
    _name = 't4.sqc.kiosk.repair.request'
    _description = 'Yêu cầu cấp lại terminal'
    _order = 'create_date desc, id desc'

    device_id = fields.Many2one(
        't4.sqc.kiosk.device', string='Thiết bị', required=True, readonly=True,
        ondelete='cascade', index=True, context={'active_test': False},
    )
    line_id = fields.Many2one(related='device_id.line_id', string='Chuyền')
    category_id = fields.Many2one(related='device_id.category_id', string='Danh mục')
    token_last_used_at = fields.Datetime(
        related='device_id.token_last_used_at', string='Cookie cũ dùng lần cuối',
    )
    state = fields.Selection(
        [
            ('pending', 'Chờ duyệt'),
            ('approved', 'Đã duyệt'),
            ('done', 'Đã cấp lại'),
            ('rejected', 'Từ chối'),
            ('cancelled', 'Đã hủy'),
        ],
        string='Trạng thái', default='pending', required=True, readonly=True, copy=False, index=True,
    )
    verify_code = fields.Char(
        string='Mã xác nhận', readonly=True, copy=False,
        help='6 số hiện trên màn hình kiosk: so khớp trước khi Duyệt.',
    )
    secret_hash = fields.Char(readonly=True, copy=False, index=True)
    expires_at = fields.Datetime(string='Hết hạn lúc', required=True, readonly=True, copy=False)
    is_open = fields.Boolean(
        string='Còn hiệu lực', compute='_compute_is_open', search='_search_is_open',
        help='Chờ duyệt và chưa hết hạn.',
    )
    browser_info = fields.Text(string='Thông tin browser', readonly=True, copy=False)
    approved_by = fields.Many2one('res.users', string='Người duyệt', readonly=True, copy=False)
    approved_at = fields.Datetime(string='Duyệt lúc', readonly=True, copy=False)
    done_at = fields.Datetime(string='Cấp lại lúc', readonly=True, copy=False)

    @staticmethod
    def hash_secret(value):
        return hashlib.sha256((value or '').encode('utf-8')).hexdigest()

    @api.depends('state', 'expires_at')
    def _compute_is_open(self):
        now = fields.Datetime.now()
        for record in self:
            record.is_open = record.state == 'pending' and record.expires_at >= now

    def _search_is_open(self, operator, value):
        if operator not in ('in', 'not in'):
            return NotImplemented
        domain = Domain('state', '=', 'pending') & Domain('expires_at', '>=', fields.Datetime.now())
        return domain if (operator == 'in') == (True in value) else ~domain

    @api.depends('device_id', 'verify_code', 'create_date')
    def _compute_display_name(self):
        for record in self:
            label = ' · '.join(filter(None, [record.device_id.name, record.line_id.name]))
            sent = fields.Datetime.context_timestamp(record, record.create_date).strftime('%H:%M %d/%m') \
                if record.create_date else ''
            code = record.verify_code or ''
            record.display_name = '%s — gửi lúc %s · mã %s %s' % (label, sent, code[:3], code[3:])

    # ------------------------------------------------------------
    # PHÍA KIOSK (gọi qua controller public, sudo)
    # ------------------------------------------------------------

    @api.model
    def _find_device(self, device_name, device_uid=None):
        Device = self.env['t4.sqc.kiosk.device'].sudo()
        if device_uid:
            device = Device.search([('device_uid', '=', device_uid)], limit=1)
            if device and device.name.strip().lower() == (device_name or '').strip().lower():
                return device
        name = (device_name or '').strip()
        if not name:
            raise SqcKioskRepairRequestError('Nhập tên máy (ghi trên tem dán máy).')
        escaped = name.replace('\\', '\\\\').replace('%', r'\%').replace('_', r'\_')
        devices = Device.search([('name', '=ilike', escaped)], limit=2)
        if len(devices) > 1:
            raise SqcKioskRepairRequestError(
                'Có nhiều máy trùng tên "%s". Vui lòng liên hệ quản trị viên.' % name
            )
        return devices

    @api.model
    def create_from_kiosk(self, device_name, device_uid=None, browser_info=''):
        """Trả về (yêu cầu, bí mật). Máy đã lưu trữ / Ngừng hoạt động (thanh lý)
        không cấp lại được. Yêu cầu mới thay yêu cầu còn mở trước đó của máy."""
        device = self._find_device(device_name, device_uid)
        if not device or not device.active or device.status == 'retired':
            raise SqcKioskRepairRequestError(
                'Không tìm thấy máy "%s" hoặc máy không thể cấp lại. '
                'Kiểm tra tên trên tem dán máy hoặc liên hệ quản trị viên.' % (device_name or '').strip()
            )
        self.sudo().search([
            ('device_id', '=', device.id), ('state', 'in', ('pending', 'approved')),
        ]).write({'state': 'cancelled'})
        secret = secrets.token_urlsafe(32)
        request = self.sudo().create({
            'device_id': device.id,
            'verify_code': '%06d' % secrets.randbelow(10 ** 6),
            'secret_hash': self.hash_secret(secret),
            'expires_at': fields.Datetime.add(fields.Datetime.now(), minutes=REQUEST_MINUTES),
            'browser_info': (browser_info or '')[:2000],
        })
        return request, secret

    @api.model
    def _from_secret(self, secret):
        if not secret:
            return self.browse()
        return self.sudo().search([('secret_hash', '=', self.hash_secret(secret))], limit=1)

    def _claim(self):
        """Kiosk nhận token mới cho yêu cầu đã duyệt (đúng một lần)."""
        self.ensure_one()
        self.env.cr.execute(
            "SELECT id FROM t4_sqc_kiosk_repair_request WHERE id = %s AND state = 'approved' "
            "AND expires_at >= (now() AT TIME ZONE 'UTC') FOR UPDATE",
            (self.id,),
        )
        if not self.env.cr.fetchone():
            return None
        device = self.device_id.sudo()
        if not device.active or device.status == 'retired':
            # Máy bị lưu trữ / thanh lý sau khi duyệt: hủy, không cấp token.
            self.sudo().write({'state': 'cancelled'})
            return None
        from ..services.terminal_service import SqcKioskTerminalService
        token = SqcKioskTerminalService.reissue_token(
            self.device_id.sudo(), self.browser_info,
            note='Yêu cầu #%s, mã %s, duyệt bởi %s' % (self.id, self.verify_code, self.approved_by.name or ''),
        )
        self.sudo().write({'state': 'done', 'done_at': fields.Datetime.now(), 'secret_hash': False})
        return token

    def action_cancel_from_kiosk(self):
        self.filtered(lambda r: r.state in ('pending', 'approved')).sudo().write({'state': 'cancelled'})

    # ------------------------------------------------------------
    # PHÍA QUẢN LÝ
    # ------------------------------------------------------------

    def action_approve(self):
        for record in self:
            if not record.is_open:
                raise UserError('Yêu cầu đã hết hạn hoặc không còn chờ duyệt.')
            device = record.device_id
            if not device.active or device.status == 'retired':
                raise UserError('Máy đã lưu trữ hoặc Ngừng hoạt động / thanh lý: không thể cấp lại.')
        self.write({
            'state': 'approved',
            'approved_by': self.env.user.id,
            'approved_at': fields.Datetime.now(),
        })
        return True

    def action_reject(self):
        self.filtered(lambda r: r.state == 'pending').write({'state': 'rejected'})
        return True

from datetime import timedelta

from psycopg2 import IntegrityError

from odoo import api, fields, models
from odoo.exceptions import UserError

TIMEOUT_PARAM = 't4_sqc_kios.session_timeout_minutes'
DEFAULT_TIMEOUT_MINUTES = 30
# Chỉ ghi last_activity_at tối đa 1 lần / khoảng này để không ghi DB ở mọi request.
TOUCH_INTERVAL_SECONDS = 60


class SqcKioskSessionConflict(UserError):
    """Nhân viên đang có phiên còn hạn ở một thiết bị khác."""


class SqcKioskDeviceSession(models.Model):
    _name = 't4.sqc.kiosk.device.session'
    _description = 'Lịch sử đăng nhập nhân viên trên Kiosk Device'
    _order = 'login_at desc, id desc'

    device_id = fields.Many2one('t4.sqc.kiosk.device', string='Thiết bị', required=True, index=True, ondelete='cascade')
    kcs_employee_id = fields.Many2one('t4.sqc.kiosk.employee', string='Nhân viên', required=True, index=True, ondelete='cascade')
    login_at = fields.Datetime(string='Đăng nhập lúc', required=True, default=fields.Datetime.now)
    logout_at = fields.Datetime(string='Kết thúc lúc')
    active = fields.Boolean(string='Đang mở', default=True, help='True = phiên đang mở (chưa logout).')
    last_activity_at = fields.Datetime(string='Hoạt động cuối')
    close_reason = fields.Selection(
        [
            ('logout', 'Đăng xuất'),
            ('timeout', 'Hết hạn (không hoạt động)'),
            ('replaced', 'Bị thay bởi phiên mới trên thiết bị'),
            ('forced', 'Quản lý buộc đăng xuất'),
            ('device_disabled', 'Thiết bị bị vô hiệu hóa'),
            ('device_unavailable', 'Thiết bị rời chuyền (kho/bảo trì/hỏng/ngừng)'),
            ('terminal_repaired', 'Thiết bị được cấp lại terminal'),
        ],
        string='Lý do kết thúc',
        readonly=True,
    )
    duration_minutes = fields.Integer(string='Thời lượng (phút)', compute='_compute_duration_minutes')

    def init(self):
        # Chốt chặn cuối ở tầng DB: mỗi nhân viên / mỗi thiết bị chỉ có tối đa
        # 1 phiên đang mở, kể cả khi 2 request đăng nhập chạy đồng thời.
        self.env.cr.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS t4_sqc_kiosk_device_session_kcs_employee_active_uniq
                ON t4_sqc_kiosk_device_session (kcs_employee_id) WHERE active;
            CREATE UNIQUE INDEX IF NOT EXISTS t4_sqc_kiosk_device_session_device_active_uniq
                ON t4_sqc_kiosk_device_session (device_id) WHERE active;
            """
        )

    @api.depends('login_at', 'logout_at', 'last_activity_at')
    def _compute_duration_minutes(self):
        for record in self:
            end = record.logout_at or record.last_activity_at or fields.Datetime.now()
            if record.login_at and end:
                record.duration_minutes = max(0, int((end - record.login_at).total_seconds() // 60))
            else:
                record.duration_minutes = 0

    # ------------------------------------------------------------
    # TIMEOUT
    # ------------------------------------------------------------

    @api.model
    def _get_timeout_minutes(self):
        value = self.env['ir.config_parameter'].sudo().get_param(TIMEOUT_PARAM)
        try:
            minutes = int(value)
        except (TypeError, ValueError):
            return DEFAULT_TIMEOUT_MINUTES
        return minutes if minutes > 0 else DEFAULT_TIMEOUT_MINUTES

    @api.model
    def _expiry_threshold(self):
        return fields.Datetime.now() - timedelta(minutes=self._get_timeout_minutes())

    def _is_expired(self, threshold=None):
        self.ensure_one()
        threshold = threshold or self._expiry_threshold()
        return (self.last_activity_at or self.login_at) < threshold

    # ------------------------------------------------------------
    # LIFECYCLE
    # ------------------------------------------------------------

    def action_close(self, reason='logout'):
        self.filtered('active').sudo().write({
            'active': False,
            'logout_at': fields.Datetime.now(),
            'close_reason': reason,
        })
        return True

    def action_force_logout(self):
        for session in self.filtered('active'):
            self.env['t4.sqc.kiosk.device.log']._log(
                session.device_id, 'force_logout', employee=session.kcs_employee_id,
            )
        return self.action_close('forced')

    def touch(self):
        self.ensure_one()
        now = fields.Datetime.now()
        last = self.last_activity_at or self.login_at
        if not last or (now - last).total_seconds() >= TOUCH_INTERVAL_SECONDS:
            self.sudo().write({'last_activity_at': now})

    @api.model
    def open_session(self, device, employee):
        """Mở phiên đăng nhập cho `employee` (t4.sqc.kiosk.employee) trên `device`.

        - Phiên còn hạn của nhân viên này ở thiết bị khác -> chặn.
        - Phiên cũ của chính nhân viên này hoặc của người khác trên thiết bị
          này -> đóng (replaced); người đang đứng trước máy là người dùng thật.
        """
        sessions = self.sudo().with_context(active_test=False)
        # Khóa các phiên đang mở liên quan để 2 lần đăng nhập đồng thời
        # không cùng lọt qua bước kiểm tra.
        self.env.cr.execute(
            """
            SELECT id FROM t4_sqc_kiosk_device_session
            WHERE active AND (kcs_employee_id = %s OR device_id = %s)
            FOR UPDATE
            """,
            (employee.id, device.id),
        )
        open_sessions = sessions.browse([row[0] for row in self.env.cr.fetchall()])

        threshold = self._expiry_threshold()
        for session in open_sessions.filtered(
            lambda s: s.kcs_employee_id == employee and s.device_id != device
        ):
            if session._is_expired(threshold):
                session.action_close('timeout')
            else:
                raise self._conflict_error(session)

        open_sessions.filtered('active').action_close('replaced')

        now = fields.Datetime.now()
        try:
            with self.env.cr.savepoint():
                return sessions.create({
                    'device_id': device.id,
                    'kcs_employee_id': employee.id,
                    'login_at': now,
                    'last_activity_at': now,
                })
        except IntegrityError:
            # Một request đăng nhập khác vừa tạo phiên trước (race condition).
            other = sessions.search([('active', '=', True), ('kcs_employee_id', '=', employee.id)], limit=1)
            if other:
                raise self._conflict_error(other)
            raise UserError('Thiết bị đang được đăng nhập bởi phiên khác. Vui lòng thử lại.')

    @api.model
    def _conflict_error(self, session):
        last = session.last_activity_at or session.login_at
        minutes = max(0, int((fields.Datetime.now() - last).total_seconds() // 60))
        return SqcKioskSessionConflict(
            'Nhân viên đang đăng nhập ở thiết bị «%s» (hoạt động %s phút trước). '
            'Vui lòng đăng xuất ở máy đó hoặc nhờ quản lý buộc đăng xuất.'
            % (session.device_id.display_name, minutes)
        )

    @api.model
    def _cron_close_expired(self):
        threshold = self._expiry_threshold()
        expired = self.sudo().search([
            ('active', '=', True),
            '|',
            ('last_activity_at', '<', threshold),
            '&', ('last_activity_at', '=', False), ('login_at', '<', threshold),
        ])
        expired.action_close('timeout')
        return True

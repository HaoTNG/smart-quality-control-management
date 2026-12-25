import hashlib
import hmac
import secrets
import uuid

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.http import request

TOUCH_INTERVAL_SECONDS = 60


class SqcKioskTerminalService:
    COOKIE_NAME = 'sqc_terminal_token'
    # Chrome/Edge cắt Max-Age/Expires về tối đa 400 ngày; cookie được gia hạn
    # trượt ở mỗi lần mở trang / heartbeat (renew_cookie) nên máy còn dùng thì
    # không bao giờ hết hạn.
    TOKEN_MAX_AGE = 60 * 60 * 24 * 400

    @staticmethod
    def hash_secret(value):
        return hashlib.sha256((value or '').encode('utf-8')).hexdigest()

    @classmethod
    def get_terminal(cls, env, token):
        if not token:
            return env['t4.sqc.kiosk.device']
        token_hash = cls.hash_secret(token)
        terminal = env['t4.sqc.kiosk.device'].sudo().search([
            ('active', '=', True),
            ('terminal_token_hash', '=', token_hash),
        ], limit=1)
        if terminal and not hmac.compare_digest(terminal.terminal_token_hash, token_hash):
            return env['t4.sqc.kiosk.device']
        return terminal

    @classmethod
    def register_from_enrollment(cls, env, enrollment_code, browser_info):
        enrollment_code = (enrollment_code or '').strip()
        device_model = env['t4.sqc.kiosk.device'].sudo()
        device_uid = str(uuid.uuid4())
        token = secrets.token_urlsafe(32)
        now = fields.Datetime.now()
        # Tiêu mã + tạo thiết bị là một khối: danh mục hết suất (hoặc lỗi bất
        # kỳ) thì rollback cả hai, mã vẫn "Khả dụng" để dùng lại trong hạn.
        with env.cr.savepoint():
            code_record = env['t4.sqc.kiosk.enrollment.code'].sudo().consume_code(enrollment_code)
            terminal = device_model.with_context(
                sqc_kiosk_log_note='Mã đăng ký %s' % code_record.code_display,
            ).create({
                'name': f'Terminal {device_uid}',
                'device_uid': device_uid,
                'category_id': code_record.category_id.id,
                'terminal_token_hash': cls.hash_secret(token),
                'pairing_state': 'unconfigured',
                'status': 'in_stock',
                'paired_at': now,
                'token_last_used_at': now,
                'browser_info': (browser_info or '')[:2000],
            })
            code_record.write({'used_device_id': terminal.id})
        return terminal, token

    @classmethod
    def reissue_token(cls, terminal, browser_info, note):
        """Cấp token mới cho máy CŨ (yêu cầu cấp lại đã duyệt): token cũ mất
        hiệu lực ngay; giữ UUID / Xưởng / Chuyền / trạng thái / lịch sử và
        không chiếm thêm suất của danh mục. Trả về token (plaintext) để set cookie."""
        terminal.ensure_one()
        if not terminal.active or terminal.status == 'retired':
            raise ValidationError('Máy đã lưu trữ hoặc Ngừng hoạt động / thanh lý: không thể cấp lại.')
        token = secrets.token_urlsafe(32)
        terminal._open_sessions().action_close('terminal_repaired')
        terminal.sudo().write({
            'terminal_token_hash': cls.hash_secret(token),
            'token_last_used_at': fields.Datetime.now(),
            'browser_info': (browser_info or '')[:2000],
        })
        terminal.env['t4.sqc.kiosk.device.log']._log(terminal, 'repaired', note=note)
        return token

    @classmethod
    def set_token_cookie(cls, response, token):
        response.set_cookie(
            cls.COOKIE_NAME,
            token,
            max_age=cls.TOKEN_MAX_AGE,
            httponly=True,
            secure=request.httprequest.environ.get('wsgi.url_scheme') == 'https',
            samesite='Lax',
            path='/',
        )
        return response

    @classmethod
    def renew_cookie(cls, response, terminal):
        """Gia hạn trượt: đặt lại cookie (cùng token) với hạn mới và ghi lần
        cuối terminal dùng cookie hợp lệ (≤1 lần/60s)."""
        token = request.httprequest.cookies.get(cls.COOKIE_NAME)
        if not terminal or not token:
            return response
        cls.set_token_cookie(response, token)
        now = fields.Datetime.now()
        last = terminal.token_last_used_at
        if not last or (now - last).total_seconds() >= TOUCH_INTERVAL_SECONDS:
            terminal.sudo().write({'token_last_used_at': now})
        return response

    @classmethod
    def clear_stale_cookie(cls, response):
        """Xóa cookie terminal không còn thuộc máy nào (máy thanh lý / lưu trữ /
        đã cấp lại cho trình duyệt khác). Cookie còn hợp lệ thì giữ nguyên."""
        token = request.httprequest.cookies.get(cls.COOKIE_NAME)
        if token and not cls.get_terminal(request.env, token):
            response.delete_cookie(cls.COOKIE_NAME, path='/')
        return response

    @classmethod
    def touch(cls, terminal):
        """Ghi nhận hoạt động của terminal sau khi đã xác thực nhân viên."""
        now = fields.Datetime.now()
        last = terminal.last_seen
        if not last or (now - last).total_seconds() >= TOUCH_INTERVAL_SECONDS:
            terminal.sudo().write({'last_seen': now})

    @classmethod
    def resolve_current_device(cls, env):
        """Nguồn duy nhất để mọi API kiosk xác định 'device hiện tại': đọc
        cookie terminal, không bao giờ tin URL/body. Không raise - trả về
        recordset rỗng nếu không resolve được, để caller tự quyết định 401
        hay redirect."""
        token = request.httprequest.cookies.get(cls.COOKIE_NAME)
        device = cls.get_terminal(env, token)
        return device

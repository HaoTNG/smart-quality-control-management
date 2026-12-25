from odoo import fields, http
from odoo.http import request
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

from ..models.sqc_kiosk_device_category import SqcKioskCapacityError
from ..models.sqc_kiosk_repair_request import (
    REQUEST_MINUTES as REPAIR_REQUEST_MINUTES,
    SqcKioskRepairRequestError,
)
from ..services.terminal_service import SqcKioskTerminalService


class SqcKioskTerminalController(http.Controller):
    def _get_terminal(self):
        token = request.httprequest.cookies.get(SqcKioskTerminalService.COOKIE_NAME)
        return SqcKioskTerminalService.get_terminal(request.env, token)

    def _render_connect(self):
        response = request.render(
            't4_sqc_kios.kiosk_terminal_page',
            {'terminal': False, 'mode': 'enroll'},
        )
        response.headers['Cache-Control'] = 'no-store'
        return SqcKioskTerminalService.clear_stale_cookie(response)

    def _terminal_response(self, terminal, token):
        response = request.make_json_response({
            'redirect_url': '/sqc-kiosk',
            'device_uid': terminal.device_uid,
        })
        return SqcKioskTerminalService.set_token_cookie(response, token)

    @http.route(
        ['/sqc-kiosk/connect', '/kiosk/connect'],
        type='http',
        auth='public',
        website=False,
        sitemap=False,
    )
    def connect_page(self, **kwargs):
        if self._get_terminal():
            return request.redirect('/sqc-kiosk')
        return self._render_connect()

    @http.route(
        ['/api/sqc-kiosk/enroll', '/api/kiosk/enroll'],
        type='http',
        auth='public',
        methods=['POST'],
        csrf=False,
    )
    def enroll(self, **kwargs):
        payload = request.httprequest.get_json(silent=True) or {}
        try:
            terminal, token = SqcKioskTerminalService.register_from_enrollment(
                request.env,
                payload.get('enrollment_code', ''),
                payload.get('browser_info', ''),
            )
        except PG_CONCURRENCY_EXCEPTIONS_TO_RETRY:
            # Hai máy đăng ký cùng danh mục một lúc: để Odoo chạy lại request
            # với dữ liệu mới thay vì trả lỗi (xem _reserve_capacity).
            raise
        except SqcKioskCapacityError as exc:
            return request.make_json_response(
                {'error': str(exc), 'code': 'capacity_full'}, status=409
            )
        except Exception:
            return request.make_json_response(
                {'error': 'Mã xác thực không hợp lệ hoặc đã hết hạn.'}, status=400
            )
        return self._terminal_response(terminal, token)

    # ------------------------------------------------------------
    # Cấp lại terminal: máy cũ mất cookie gửi yêu cầu, quản lý Duyệt
    # (xem t4.sqc.kiosk.repair.request).
    # ------------------------------------------------------------

    REPAIR_COOKIE = 'sqc_repair_request'

    def _repair_request(self):
        return request.env['t4.sqc.kiosk.repair.request'].sudo()._from_secret(
            request.httprequest.cookies.get(self.REPAIR_COOKIE)
        )

    def _clear_repair_cookie(self, response):
        response.delete_cookie(self.REPAIR_COOKIE, path='/')
        return response

    @staticmethod
    def _repair_payload(repair):
        state = repair.state
        if state in ('pending', 'approved') and repair.expires_at < fields.Datetime.now():
            state = 'expired'
        return {
            'state': state,
            'device_name': repair.device_id.name,
            'verify_code': repair.verify_code,
            'expires_at': repair.expires_at and repair.expires_at.isoformat() + 'Z',
        }

    @http.route('/api/sqc-kiosk/repair-request', type='http', auth='public', methods=['POST'], csrf=False)
    def repair_request(self, **kwargs):
        # Trình duyệt còn cookie terminal hợp lệ thì không cần cấp lại.
        if self._get_terminal():
            return request.make_json_response({'redirect_url': '/sqc-kiosk'})
        payload = request.httprequest.get_json(silent=True) or {}
        RepairRequest = request.env['t4.sqc.kiosk.repair.request'].sudo()
        try:
            repair, secret = RepairRequest.create_from_kiosk(
                payload.get('device_name', ''),
                payload.get('device_uid') or None,
                payload.get('browser_info', ''),
            )
        except SqcKioskRepairRequestError as exc:
            return request.make_json_response({'error': str(exc)}, status=400)
        response = request.make_json_response(self._repair_payload(repair))
        response.set_cookie(
            self.REPAIR_COOKIE, secret,
            max_age=REPAIR_REQUEST_MINUTES * 60, httponly=True,
            secure=request.httprequest.environ.get('wsgi.url_scheme') == 'https',
            samesite='Lax', path='/',
        )
        return response

    @http.route('/api/sqc-kiosk/repair-request/status', type='http', auth='public', methods=['POST'], csrf=False)
    def repair_request_status(self, **kwargs):
        """Kiosk hỏi 3 giây/lần. Đã duyệt -> nhận cookie terminal mới (một lần)."""
        repair = self._repair_request()
        if not repair:
            return self._clear_repair_cookie(request.make_json_response({'state': 'none'}))
        if repair.state == 'approved':
            token = repair._claim()
            if token:
                response = self._terminal_response(repair.device_id, token)
                return self._clear_repair_cookie(response)
        result = self._repair_payload(repair)
        response = request.make_json_response(result)
        if result['state'] != 'pending':
            self._clear_repair_cookie(response)
        return response

    @http.route('/api/sqc-kiosk/repair-request/cancel', type='http', auth='public', methods=['POST'], csrf=False)
    def repair_request_cancel(self, **kwargs):
        self._repair_request().action_cancel_from_kiosk()
        return self._clear_repair_cookie(request.make_json_response({'state': 'cancelled'}))

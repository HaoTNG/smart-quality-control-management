from odoo import http
from odoo.http import request
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

from ..models.sqc_kiosk_device_category import SqcKioskCapacityError
from ..services.terminal_service import SqcKioskTerminalService


class SqcKioskTerminalController(http.Controller):
    def _get_terminal(self):
        token = request.httprequest.cookies.get(SqcKioskTerminalService.COOKIE_NAME)
        return SqcKioskTerminalService.get_terminal(request.env, token)

    def _render_connect(self):
        return request.render(
            't4_sqc_kios.kiosk_terminal_page',
            {'terminal': False, 'mode': 'enroll'},
        )

    def _terminal_response(self, terminal, token):
        response = request.make_json_response({
            'redirect_url': '/sqc-kiosk',
            'device_uid': terminal.device_uid,
        })
        response.set_cookie(
            SqcKioskTerminalService.COOKIE_NAME,
            token,
            max_age=SqcKioskTerminalService.TOKEN_MAX_AGE,
            httponly=True,
            secure=request.httprequest.environ.get('wsgi.url_scheme') == 'https',
            samesite='Lax',
            path='/',
        )
        return response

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

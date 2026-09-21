from odoo import http
from odoo.http import request

from ..services.sqc_kiosk_context import SqcKioskContextService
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
        return response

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
        except Exception:
            return request.make_json_response(
                {'error': 'Mã xác thực không hợp lệ hoặc đã hết hạn.'}, status=400
            )
        return self._terminal_response(terminal, token)

    @http.route(
        '/sqc-kiosk',
        type='http',
        auth='public',
        website=False,
        sitemap=False,
    )
    def kiosk_page(self, **kwargs):
        terminal = self._get_terminal()
        if terminal and terminal.pairing_state == 'disabled':
            response = request.render(
                't4_sqc_kios.kiosk_terminal_page',
                {'terminal': False, 'mode': 'disabled'},
            )
            response.delete_cookie(
                SqcKioskTerminalService.COOKIE_NAME,
                path='/',
            )
            return response
        if not terminal:
            return request.redirect('/sqc-kiosk/connect')
        SqcKioskTerminalService.touch(terminal)
        return request.redirect('/kcs-kiosk/%s' % terminal.device_uid)

    @http.route(
        '/api/sqc-kiosk/context',
        type='http',
        auth='public',
        methods=['GET'],
        csrf=False,
    )
    def kiosk_context(self, **kwargs):
        terminal = self._get_terminal()
        if not terminal or terminal.pairing_state != 'ready':
            return request.make_json_response(
                {'error': 'Terminal chưa sẵn sàng.'}, status=401
            )
        SqcKioskTerminalService.touch(terminal)
        return request.make_json_response(
            SqcKioskContextService.build(request.env, terminal, request.env.user)
        )

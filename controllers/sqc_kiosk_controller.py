from odoo import http
from odoo.http import request

from odoo.addons.screen_builder.services.session_service import SessionService

from ..services.sqc_kiosk_context import SqcKioskContextService


class SqcKioskController(http.Controller):
    def _get_display_session(self, display):
        cookie_name = f'display_session_{display.slug}'
        token = request.httprequest.cookies.get(cookie_name)
        token = token or request.httprequest.cookies.get('display_session')
        return SessionService.get_valid_session(request.env, display, token)

    def _get_kiosk(self, slug):
        return SqcKioskContextService.get_kiosk(request.env, slug)

    @http.route(
        '/kcs-kiosk/<string:slug>',
        type='http',
        auth='public',
        website=True,
        sitemap=False,
    )
    def render_kiosk(self, slug, **kwargs):
        kiosk = self._get_kiosk(slug)
        if not kiosk:
            return request.render('website.404')

        if not self._get_display_session(kiosk.display_id):
            return request.redirect(f'/display/auth/login?slug={slug}')

        return request.render(
            't4_sqc_kios.kcs_kiosk_page',
            {
                'kiosk': kiosk,
                'display': kiosk.display_id,
            },
        )

    @http.route(
        '/api/kcs-kiosk/context/<string:slug>',
        type='http',
        auth='public',
        methods=['GET'],
        csrf=False,
    )
    def get_kiosk_context(self, slug, **kwargs):
        kiosk = self._get_kiosk(slug)
        if not kiosk:
            return request.make_json_response(
                {'error': 'Kiosk không tồn tại hoặc đã bị tắt.'}, status=404
            )
        if not self._get_display_session(kiosk.display_id):
            return request.make_json_response(
                {'error': 'Display session không hợp lệ.'}, status=401
            )

        payload = SqcKioskContextService.build(request.env, kiosk, request.env.user)
        return request.make_json_response(payload)

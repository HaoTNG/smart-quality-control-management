from odoo import http
from odoo.http import request

from .sqc_base_controller import SqcApiMixin, sqc_api


class SqcConfigController(SqcApiMixin, http.Controller):

    @http.route('/api/sqc/config', type='jsonrpc', auth='user', methods=['POST'])
    @sqc_api
    def get_config(self, **kwargs):
        """System Parameter ``t4_sqc.*`` đã chuẩn hóa để frontend áp dụng."""
        return {'config': request.env['t4.sqc.config'].get_all()}

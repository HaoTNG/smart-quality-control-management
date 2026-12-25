from odoo import http

from .sqc_base_controller import SqcApiMixin, sqc_api


class SqcCheckController(SqcApiMixin, http.Controller):

    @http.route('/api/sqc/check/<int:check_id>/answer', type='jsonrpc',
                auth='user', methods=['POST'])
    @sqc_api
    def answer(self, check_id, result=None, quantity=None, location=None,
               note=None, image=None, **kwargs):
        """
        KCS xác nhận từng lỗi.

        Body:
          {"result": "pass"}
          {"result": "fail", "quantity": 2, "location": "...",
           "note": "...", "image": "<base64 hoặc data URL>"}
        """
        check = self._get_check(check_id)
        check.action_answer(
            (result or '').lower(),
            quantity=quantity,
            location=location,
            note=note,
            image=self._clean_image(image),
        )
        phase = check.phase_line_id
        return {
            'check': check._to_dict(),
            'phase': phase._to_dict(with_checks=False),
        }

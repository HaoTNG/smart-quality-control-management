from odoo import http
from odoo.http import request

from .sqc_base_controller import SqcApiMixin, sqc_api


class SqcInspectionController(SqcApiMixin, http.Controller):

    @http.route('/api/sqc/inspection/scan', type='jsonrpc', auth='user',
                methods=['POST'])
    @sqc_api
    def scan(self, serial_number=None, lot_id=None, plan_id=None, **kwargs):
        """
        KCS chọn/scan Product.

        Body: {"serial_number": "...", "lot_id": 0, "plan_id": 0}
        (chỉ cần serial_number hoặc lot_id; plan_id chỉ cần khi Product
        thuộc nhiều Kế hoạch KCS đang chạy).

        Hệ thống tạo (hoặc mở lại) lượt kiểm tra, lấy các Phase đã cấu hình,
        mở Phase hiện tại cùng danh sách lỗi của Category tương ứng.
        """
        inspection = request.env['t4.sqc.inspection'].scan_product(
            serial_number=serial_number,
            lot_id=lot_id,
            plan_id=plan_id,
        )
        return {'inspection': inspection._to_dict()}

    @http.route('/api/sqc/inspection/<int:inspection_id>', type='jsonrpc',
                auth='user', methods=['POST'])
    @sqc_api
    def get_inspection(self, inspection_id, **kwargs):
        """Trạng thái đầy đủ của lượt kiểm tra (các Phase + lỗi Phase hiện tại)."""
        inspection = self._get_inspection(inspection_id)
        return {'inspection': inspection._to_dict()}

    @http.route('/api/sqc/inspection/<int:inspection_id>/cancel',
                type='jsonrpc', auth='user', methods=['POST'])
    @sqc_api
    def cancel_inspection(self, inspection_id, **kwargs):
        inspection = self._get_inspection(inspection_id)
        inspection.action_cancel()
        return {'inspection': inspection._to_dict()}

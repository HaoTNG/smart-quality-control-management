from odoo import http
from odoo.http import request
from odoo.exceptions import AccessDenied

from ..services.sqc_kiosk_context import SqcKioskContextService


class SqcKioskController(http.Controller):

    def _get_kiosk(self, device_uid):
        return SqcKioskContextService.get_kiosk(request.env, device_uid)

    def _employee(self):
        uid = request.session.get('sqc_kiosk_employee_id')
        if not uid:
            return request.env['res.users']
        return request.env['res.users'].sudo().browse(uid).exists()

    def _require_kiosk(self, device_uid):
        kiosk = self._get_kiosk(device_uid)
        if not kiosk:
            return None, request.make_json_response(
                {'error': 'Kiosk không tồn tại hoặc đã bị tắt.'}, status=404
            )
        return kiosk, None

    @http.route('/kcs-kiosk/<string:device_uid>', type='http', auth='public',
                website=True, sitemap=False)
    def render_kiosk(self, device_uid, **kwargs):
        kiosk = self._get_kiosk(device_uid)
        if not kiosk:
            return request.render('website.404')
        return request.render('t4_sqc_kios.kcs_kiosk_page', {
            'kiosk': kiosk,
        })

    @http.route('/api/kcs-kiosk/context/<string:device_uid>', type='http',
                auth='public', methods=['GET'], csrf=False)
    def get_kiosk_context(self, device_uid, **kwargs):
        kiosk, error = self._require_kiosk(device_uid)
        if error:
            return error
        payload = SqcKioskContextService.build(
            request.env, kiosk, self._employee()
        )
        return request.make_json_response(payload)

    @http.route('/api/kcs-kiosk/setup/<string:device_uid>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def setup(self, device_uid, **kwargs):
        kiosk = self._get_kiosk(device_uid)
        if not kiosk:
            return request.make_json_response({'error': 'Kiosk không tồn tại.'}, status=404)
        backend_url = (kwargs.get('backend_url') or '').strip().rstrip('/')
        auth_code = (kwargs.get('auth_code') or '').strip()
        if not backend_url or not auth_code:
            return request.make_json_response(
                {'error': 'URL Backend và Mã xác thực là bắt buộc.'}, status=400
            )
        kiosk.sudo().write({
            'backend_url': backend_url,
            'auth_code': auth_code,
            'setup_state': 'connected',
        })
        return request.make_json_response({
            'ok': True,
            'uuid': kiosk.device_uid,
            'status': 'Connected',
            'backend_url': backend_url,
        })

    @http.route('/api/kcs-kiosk/login/<string:device_uid>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def employee_login(self, device_uid, **kwargs):
        kiosk, error = self._require_kiosk(device_uid)
        if error:
            return error
        login = (kwargs.get('employee_code') or '').strip()
        password = kwargs.get('password') or ''
        if not login or not password:
            return request.make_json_response(
                {'error': 'Vui lòng nhập mã nhân viên và mật khẩu.'}, status=400
            )

        users = request.env['res.users'].sudo().search([
            '|', ('login', '=', login), ('employee_ids.barcode', '=', login)
        ], limit=1)
        if not users:
            return request.make_json_response({'error': 'Không tìm thấy nhân viên.'}, status=401)

        user = users[0]
        try:
            credential = {
                'type': 'password',
                'password': password,
            }
            user.with_user(user)._check_credentials(
                credential,
                {'interactive': True},
            )
        except AccessDenied:
            return request.make_json_response(
                {'error': 'Mã nhân viên hoặc mật khẩu không đúng.'},
                status=401
            )

        if not user.has_group('t4_sqc_kios.group_t4_sqc_kcs_employee'):
            return request.make_json_response(
                {'error': 'Nhân viên không có quyền KCS.'}, status=403
            )

        request.session['sqc_kiosk_employee_id'] = user.id
        request.session['sqc_kiosk_device_uid'] = kiosk.device_uid
        return request.make_json_response({
            'ok': True,
            'employee': {'id': user.id, 'name': user.name},
        })

    @http.route('/api/kcs-kiosk/login-card/<string:device_uid>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def employee_card_login(self, device_uid, **kwargs):
        kiosk, error = self._require_kiosk(device_uid)
        if error:
            return error
        card_code = (kwargs.get('card_code') or '').strip()
        employee = request.env['hr.employee'].sudo().search(
            [('barcode', '=', card_code)], limit=1
        )
        if not employee or not employee.user_id:
            return request.make_json_response(
                {'error': 'Thẻ nhân viên không hợp lệ.'}, status=401
            )
        user = employee.user_id
        if not user.has_group('t4_sqc_kios.group_t4_sqc_kcs_employee'):
            return request.make_json_response(
                {'error': 'Nhân viên không có quyền KCS.'}, status=403
            )
        request.session['sqc_kiosk_employee_id'] = user.id
        request.session['sqc_kiosk_device_uid'] = kiosk.device_uid
        return request.make_json_response({
            'ok': True,
            'employee': {'id': user.id, 'name': user.name},
        })

    @http.route('/api/kcs-kiosk/logout/<string:device_uid>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def employee_logout(self, device_uid, **kwargs):
        request.session.pop('sqc_kiosk_employee_id', None)
        request.session.pop('sqc_kiosk_device_uid', None)
        request.session.pop('sqc_kiosk_repair_employee_id', None)
        return request.make_json_response({'ok': True})

    @http.route('/api/kcs-kiosk/scan/<string:device_uid>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def scan_rfid(self, device_uid, **kwargs):
        kiosk, error = self._require_kiosk(device_uid)
        if error:
            return error
        if not self._employee():
            return request.make_json_response(
                {'error': 'Chưa đăng nhập nhân viên KCS.'}, status=401
            )
        tid = (kwargs.get('tid') or '').strip()
        if not tid:
            return request.make_json_response({'error': 'Thiếu RFID TID.'}, status=400)

        lot = request.env['stock.lot'].sudo().search([
            ('name', '=', tid),
            ('product_id', '!=', False),
        ], limit=1)
        if not lot:
            return request.make_json_response(
                {'error': 'RFID TID không hợp lệ hoặc chưa có Product Item.'}, status=404
            )

        product = lot.product_id
        if product.product_tmpl_id != kiosk.product_tmpl_id:
            return request.make_json_response(
                {'error': 'Product Item không thuộc loại sản phẩm của Kiosk.'}, status=400
            )
        if kiosk.product_id and product != kiosk.product_id:
            return request.make_json_response(
                {'error': 'Product Variant không thuộc Kiosk.'}, status=400
            )

        context = SqcKioskContextService.build(
            request.env, kiosk, self._employee(), lot
        )
        if context.get('status') not in ('ready', 'ready_re_kcs'):
            message = {
                'needs_repair': 'Sản phẩm đang chờ sửa chữa trước khi Re-KCS.',
                'already_passed': 'Product Item đã PASS và chưa có trạng thái Re-KCS.',
                'no_active_plan': 'Product không thuộc KCS Plan đang hoạt động.',
                'configuration_error': 'Kiosk đang có nhiều KCS Plan phù hợp.',
            }.get(context.get('status'), 'Product không thuộc KCS Plan đang hoạt động.')
            return request.make_json_response({'error': message}, status=400)
        return request.make_json_response({
            'ok': True,
            'item': context.get('item'),
            'context': context,
        })

    @http.route('/api/kcs-kiosk/submit/<string:device_uid>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def submit_inspection(self, device_uid, **kwargs):
        kiosk, error = self._require_kiosk(device_uid)
        if error:
            return error
        employee = self._employee()
        if not employee:
            return request.make_json_response(
                {'error': 'Chưa đăng nhập nhân viên KCS.'}, status=401
            )
        result = SqcKioskContextService.create_result(
            request.env, kiosk, employee,
            kwargs.get('tid'), kwargs.get('overall_result'),
            kwargs.get('defects'),
        )
        if result.get('error'):
            return request.make_json_response(result, status=400)
        return request.make_json_response(result)

    @http.route('/api/kcs-kiosk/repair/login/<string:device_uid>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def repair_login(self, device_uid, **kwargs):
        kiosk, error = self._require_kiosk(device_uid)
        if error:
            return error
        login = (kwargs.get('employee_code') or '').strip()
        password = kwargs.get('password') or ''
        users = request.env['res.users'].sudo().search([
            '|', ('login', '=', login), ('employee_ids.barcode', '=', login)
        ], limit=1)
        if not users:
            return request.make_json_response({'error': 'Không tìm thấy nhân viên Repair.'}, status=401)
        user = users[0]
        try:
            credential = {
                'type': 'password',
                'password': password,
            }
            user.with_user(user)._check_credentials(
                credential,
                {'interactive': True},
            )
        except AccessDenied:
            return request.make_json_response(
                {'error': 'Mã nhân viên hoặc mật khẩu không đúng.'},
                status=401
            )
        if not user.has_group('t4_sqc_kios.group_t4_sqc_repair_employee'):
            return request.make_json_response({'error': 'Nhân viên không có quyền Repair.'}, status=403)
        request.session['sqc_kiosk_repair_employee_id'] = user.id
        request.session['sqc_kiosk_device_uid'] = kiosk.device_uid
        return request.make_json_response({'ok': True, 'employee': {'id': user.id, 'name': user.name}})

    @http.route('/api/kcs-kiosk/repair/tasks/<string:device_uid>', type='http',
                auth='public', methods=['GET'], csrf=False)
    def repair_tasks(self, device_uid, **kwargs):
        kiosk, error = self._require_kiosk(device_uid)
        if error:
            return error
        uid = request.session.get('sqc_kiosk_repair_employee_id')
        if not uid:
            return request.make_json_response({'error': 'Chưa đăng nhập nhân viên Repair.'}, status=401)
        return request.make_json_response(
            SqcKioskContextService.repair_tasks(request.env, kiosk)
        )

    @http.route('/api/kcs-kiosk/repair/done/<string:device_uid>/<int:task_id>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def repair_done(self, device_uid, task_id, **kwargs):
        kiosk, error = self._require_kiosk(device_uid)
        if error:
            return error
        uid = request.session.get('sqc_kiosk_repair_employee_id')
        if not uid:
            return request.make_json_response({'error': 'Chưa đăng nhập nhân viên Repair.'}, status=401)
        task = request.env['t4.sqc.repair.task'].sudo().browse(task_id).exists()
        if not task:
            return request.make_json_response({'error': 'Không tìm thấy Repair Task.'}, status=404)
        if task.result_id.product_id and task.result_id.product_id.product_tmpl_id != kiosk.product_tmpl_id:
            return request.make_json_response({'error': 'Repair Task không thuộc Kiosk này.'}, status=400)
        task.sudo().write({'state': 'done', 'employee_id': uid})
        return request.make_json_response({'ok': True, 'task_id': task.id, 'state': task.state})

    @http.route('/api/kcs-kiosk/history/<string:device_uid>', type='http',
                auth='public', methods=['GET'], csrf=False)
    def history(self, device_uid, **kwargs):
        kiosk, error = self._require_kiosk(device_uid)
        if error:
            return error
        term = (kwargs.get('q') or '').strip()
        return request.make_json_response(
            SqcKioskContextService.history(request.env, kiosk, term)
        )

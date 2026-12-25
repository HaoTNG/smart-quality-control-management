import base64
import json

from odoo import http, fields, _
from odoo.http import request
from odoo.tools.mimetypes import guess_mimetype


def _json_response(payload, status=200):
    return request.make_json_response(payload, status=status)


def _error(message, status=400):
    return _json_response({'ok': False, 'error': str(message)}, status=status)


class T4SqcKioskController(http.Controller):

    SESSION_UUID = 't4_sqc_kiosk_uuid'
    SESSION_EMPLOYEE = 't4_sqc_kiosk_employee_id'
    SESSION_INSPECTION = 't4_sqc_kiosk_inspection_id'
    SESSION_RFID = 't4_sqc_kiosk_rfid'
    SESSION_STARTED = 't4_sqc_kiosk_started'

    @staticmethod
    def _body():
        raw = request.httprequest.data or b'{}'
        try:
            if isinstance(raw, bytes):
                raw = raw.decode('utf-8')
            return json.loads(raw or '{}')
        except (TypeError, ValueError):
            return {}

    def _get_kiosk(self, kiosk_uuid):
        kiosk = request.env['t4.sqc.kiosk'].sudo().search([
            ('uuid', '=', kiosk_uuid),
            ('active', '=', True),
        ], limit=1)
        if not kiosk:
            raise ValueError(_('Không tìm thấy thiết bị Kiosk theo UUID.'))
        return kiosk

    def _get_session(self, kiosk_uuid):
        emp_token = request.httprequest.headers.get('X-Employee-Token') or request.httprequest.headers.get('Employee-Token')
        if emp_token and 't4.sqc.kiosk.session' in request.env:
            employee = request.env['t4.sqc.kiosk.session'].sudo().validate_token(kiosk_uuid, emp_token)
            if employee:
                request.session[self.SESSION_UUID] = kiosk_uuid
                request.session[self.SESSION_EMPLOYEE] = employee.id
                return employee

        if request.session.get(self.SESSION_UUID) != kiosk_uuid:
            raise ValueError(_('Phiên đăng nhập Kiosk không hợp lệ.'))

        employee_id = request.session.get(self.SESSION_EMPLOYEE)
        if not employee_id:
            raise ValueError(_('Chưa đăng nhập nhân viên Kiosk.'))

        employee = request.env['hr.employee'].sudo().browse(employee_id).exists()
        if not employee:
            raise ValueError(_('Không tìm thấy nhân viên trong phiên Kiosk.'))

        return employee

    def _get_inspection(self, kiosk_uuid):
        self._get_session(kiosk_uuid)
        inspection_id = request.session.get(self.SESSION_INSPECTION)
        if not inspection_id:
            raise ValueError(_('Chưa quét RFID để bắt đầu lượt KCS.'))
        inspection = request.env['t4.sqc.inspection'].sudo().browse(
            inspection_id
        ).exists()
        if not inspection:
            raise ValueError(_('Không tìm thấy lượt KCS hiện tại.'))
        return inspection

    @http.route(
        '/kcs-kiosk/<string:kiosk_uuid>',
        type='http',
        auth='public',
        methods=['GET'],
        csrf=False,
    )
    def kiosk_page(self, kiosk_uuid, **kwargs):
        try:
            self._get_kiosk(kiosk_uuid)
        except Exception:
            return request.not_found()

        return request.render(
            't4_sqc.kcs_kiosk_page',
            {'kiosk_uuid': kiosk_uuid},
        )

    @http.route(
        '/api/kcs-kiosk/document-image/<string:kiosk_uuid>',
        type='http',
        auth='public',
        methods=['GET'],
        csrf=False,
    )
    def document_image(self, kiosk_uuid, **kwargs):
        """Ảnh thật của sản phẩm (Tài liệu KCS) để hiển thị ở panel bên phải.

        Phục vụ bằng sudo cho đúng kiosk đã đăng nhập nhân viên, vì user
        "public" của trang kiosk không đọc được t4.sqc.document.
        """
        try:
            kiosk = self._get_kiosk(kiosk_uuid)
            self._get_session(kiosk_uuid)
        except Exception:
            return request.not_found()

        plan = kiosk._find_plan()
        document = plan.document_id or plan._find_kcs_document()
        if not document:
            return request.not_found()

        side = (kwargs.get('side') or 'front').strip().lower()
        field_name = 'product_image_back' if side == 'back' else 'product_image'
        image_data = document.sudo()[field_name]
        if not image_data:
            return request.not_found()

        binary = base64.b64decode(image_data)
        return request.make_response(binary, headers=[
            ('Content-Type', guess_mimetype(binary, default='image/png')),
            ('Cache-Control', 'private, max-age=86400'),
        ])

    @http.route(
        '/api/kcs-kiosk/login/<string:kiosk_uuid>',
        type='http',
        auth='public',
        methods=['POST'],
        csrf=False,
    )
    def login(self, kiosk_uuid, **kwargs):
        try:
            kiosk = self._get_kiosk(kiosk_uuid)
            body = self._body()
            credential = request.env['t4.sqc.kiosk.employee'].authenticate(
                body.get('code'),
                body.get('password'),
            )

            # Làm mới trạng thái Kiosk nhưng không thay đổi phiên DB của trình duyệt.
            request.session[self.SESSION_UUID] = kiosk.uuid
            request.session[self.SESSION_EMPLOYEE] = credential.employee_id.id
            request.session[self.SESSION_INSPECTION] = False
            request.session[self.SESSION_RFID] = False
            request.session[self.SESSION_STARTED] = False

            context = kiosk.get_runtime_context()
            return _json_response({
                'ok': True,
                'employee': {
                    'id': credential.employee_id.id,
                    'name': credential.employee_id.name,
                    'code': credential.code,
                },
                # Context được trả về nhưng frontend không hiển thị thông tin
                # thiết bị/kế hoạch/sản phẩm ở màn hình KCS.
                'context': context,
                'locked': True,
                'message': 'Đăng nhập thành công. Vui lòng quét RFID để bắt đầu.',
            })
        except Exception as exc:
            return _error(exc)

    @http.route(
        '/api/kcs-kiosk/check/<int:check_id>',
        type='http',
        auth='public',
        methods=['POST'],
        csrf=False,
    )
    def answer_check(self, check_id, **kwargs):
        try:
            body = self._body()
            kiosk_uuid = body.get('kiosk_uuid')
            if not kiosk_uuid:
                raise ValueError(_('Thiếu UUID Kiosk.'))
            employee = self._get_session(kiosk_uuid)
            inspection = self._get_inspection(kiosk_uuid)

            check = request.env['t4.sqc.inspection.check'].sudo().browse(
                check_id
            ).exists()
            if not check or check.inspection_id.id != inspection.id:
                raise ValueError(_('Dòng kiểm tra không thuộc lượt KCS hiện tại.'))

            result = 'fail' if body.get('has_defect') else 'pass'
            check.action_answer(
                result,
                quantity=body.get('quantity'),
                location=body.get('location'),
                note=body.get('note'),
                image=body.get('image'),
                employee_user_id=employee.user_id.id,
            )

            return _json_response({
                'ok': True,
                'check': check._to_dict(),
            })
        except Exception as exc:
            return _error(exc)

    @http.route(
        '/api/kcs-kiosk/state/<string:kiosk_uuid>',
        type='http',
        auth='public',
        methods=['POST'],
        csrf=False,
    )
    def state(self, kiosk_uuid, **kwargs):
        try:
            self._get_session(kiosk_uuid)
            inspection = self._get_inspection(kiosk_uuid)
            return _json_response({
                'ok': True,
                'inspection': inspection._to_dict(),
                'locked': not bool(request.session.get(self.SESSION_STARTED)),
            })
        except Exception as exc:
            return _error(exc)

    @http.route(
        '/sqc-kiosk/context/<string:device_uid>',
        type='http',
        auth='public',
        methods=['GET'],
        csrf=False,
    )
    def sqc_kiosk_context(self, device_uid, **kwargs):
        auth_header = request.httprequest.headers.get('Authorization', '').strip()
        token = ''
        if auth_header.lower().startswith('bearer '):
            token = auth_header[7:].strip()
        elif auth_header:
            token = auth_header
        elif request.httprequest.cookies.get('sqc_terminal_token'):
            token = request.httprequest.cookies.get('sqc_terminal_token')
        elif kwargs.get('device_token'):
            token = kwargs.get('device_token')
        elif request.params.get('device_token'):
            token = request.params.get('device_token')

        res = resolve_kiosk_context(request.env, device_uid, device_token=token)
        if not res.get('ok'):
            status = res.get('status', 400)
            res_out = {k: v for k, v in res.items() if k != 'status'}
            return request.make_json_response(res_out, status=status)
        return request.make_json_response(res, status=200)

    @http.route(
        '/login/<string:device_uid>',
        type='http',
        auth='public',
        methods=['POST'],
        csrf=False,
    )
    def sqc_kiosk_login(self, device_uid, **kwargs):
        auth_header = request.httprequest.headers.get('Authorization', '').strip()
        token = ''
        if auth_header.lower().startswith('bearer '):
            token = auth_header[7:].strip()
        elif auth_header:
            token = auth_header
        elif request.httprequest.cookies.get('sqc_terminal_token'):
            token = request.httprequest.cookies.get('sqc_terminal_token')
        elif kwargs.get('device_token'):
            token = kwargs.get('device_token')
        elif request.params.get('device_token'):
            token = request.params.get('device_token')

        payload = None
        if hasattr(request, 'get_json_data'):
            try:
                payload = request.get_json_data()
            except Exception:
                pass
        if not payload and hasattr(request.httprequest, 'get_json'):
            try:
                payload = request.httprequest.get_json(silent=True)
            except Exception:
                pass
        if not payload:
            payload = self._body()
        if not payload:
            payload = request.params or {}

        tag = (
            payload.get('tag')
            or kwargs.get('tag')
            or payload.get('face_code')
            or kwargs.get('face_code')
            or payload.get('code')
            or kwargs.get('code')
        )

        res = resolve_kiosk_login(request.env, device_uid, tag=tag, device_token=token)
        if not res.get('ok'):
            status = res.get('status', 400)
            res_out = {k: v for k, v in res.items() if k != 'status'}
            return request.make_json_response(res_out, status=status)

        if hasattr(request, 'session') and request.session and res.get('employee'):
            try:
                emp_id = res.get('_employee_id')
                request.session[self.SESSION_UUID] = device_uid
                if emp_id:
                    request.session[self.SESSION_EMPLOYEE] = emp_id
                request.session[self.SESSION_INSPECTION] = False
                request.session[self.SESSION_RFID] = False
                request.session[self.SESSION_STARTED] = False
                request.session['sqc_kiosk_device'] = device_uid
                if emp_id:
                    request.session['sqc_kiosk_employee_id'] = emp_id
            except Exception:
                pass

        res_out = {k: v for k, v in res.items() if k not in ('status', '_employee_id')}
        return request.make_json_response(res_out, status=200)

    @http.route(
        '/logout/<string:device_uid>',
        type='http',
        auth='public',
        methods=['POST'],
        csrf=False,
    )
    def sqc_kiosk_logout(self, device_uid, **kwargs):
        auth_header = request.httprequest.headers.get('Authorization', '').strip()
        employee_token = ''
        if auth_header.lower().startswith('bearer '):
            employee_token = auth_header[7:].strip()
        elif auth_header:
            employee_token = auth_header

        if not employee_token:
            employee_token = request.httprequest.headers.get('X-Employee-Token', '').strip()
        if not employee_token:
            payload = None
            if hasattr(request, 'get_json_data'):
                try:
                    payload = request.get_json_data()
                except Exception:
                    pass
            if not payload and hasattr(request.httprequest, 'get_json'):
                try:
                    payload = request.httprequest.get_json(silent=True)
                except Exception:
                    pass
            if not payload and hasattr(self, '_body'):
                payload = self._body()
            if payload and isinstance(payload, dict):
                employee_token = payload.get('employee_token', '') or payload.get('token', '')
        if not employee_token:
            employee_token = kwargs.get('employee_token') or request.params.get('employee_token', '')

        res = resolve_kiosk_logout(request.env, device_uid, employee_token=employee_token)
        if not res.get('ok'):
            status = res.get('status', 400)
            res_out = {k: v for k, v in res.items() if k != 'status'}
            return request.make_json_response(res_out, status=status)

        if hasattr(request, 'session') and request.session:
            try:
                for key in (
                    self.SESSION_UUID,
                    self.SESSION_EMPLOYEE,
                    self.SESSION_INSPECTION,
                    self.SESSION_RFID,
                    self.SESSION_STARTED,
                    'sqc_kiosk_device',
                    'sqc_kiosk_employee_id',
                ):
                    request.session[key] = False
            except Exception:
                pass

        return request.make_json_response({'ok': True}, status=200)

    @http.route(
        '/inspection/start/<string:device_uid>',
        type='http',
        auth='public',
        methods=['POST'],
        csrf=False,
    )
    def sqc_inspection_start(self, device_uid, **kwargs):
        auth_header = request.httprequest.headers.get('Authorization', '').strip()
        employee_token = ''
        if auth_header.lower().startswith('bearer '):
            employee_token = auth_header[7:].strip()
        elif auth_header:
            employee_token = auth_header

        if not employee_token:
            employee_token = request.httprequest.headers.get('X-Employee-Token', '').strip()

        payload = None
        if hasattr(request, 'get_json_data'):
            try:
                payload = request.get_json_data()
            except Exception:
                pass
        if not payload and hasattr(request.httprequest, 'get_json'):
            try:
                payload = request.httprequest.get_json(silent=True)
            except Exception:
                pass
        if not payload and hasattr(self, '_body'):
            try:
                payload = self._body()
            except Exception:
                pass
        if not payload:
            try:
                raw_data = request.httprequest.get_data()
                if raw_data:
                    payload = json.loads(raw_data.decode('utf-8'))
            except Exception:
                pass
        if not payload:
            payload = request.params or {}

        if not employee_token:
            employee_token = payload.get('employee_token', '') or payload.get('token', '')

        epc = payload.get('epc') or kwargs.get('epc') or request.params.get('epc') or ''
        tid = payload.get('tid') or kwargs.get('tid') or request.params.get('tid') or ''
        session_emp_id = None
        if hasattr(request, 'session') and request.session:
            session_emp_id = request.session.get(self.SESSION_EMPLOYEE)

        try:
            res = resolve_inspection_start(
                request.env(su=True),
                device_uid,
                employee_token=employee_token,
                epc=epc,
                tid=tid,
                employee_id=session_emp_id,
            )
        except Exception as exc:
            import traceback
            traceback.print_exc()
            return request.make_json_response({'ok': False, 'error': str(exc)}, status=500)

        if not res.get('ok'):
            status = res.get('status', 400)
            res_out = {k: v for k, v in res.items() if k != 'status'}
            return request.make_json_response(res_out, status=status)

        # Cập nhật session cho tương thích các màn hình cũ nếu cần
        if hasattr(request, 'session') and request.session:
            try:
                insp_id = res.get('_inspection_id')
                if insp_id:
                    request.session[self.SESSION_UUID] = device_uid
                    request.session[self.SESSION_INSPECTION] = insp_id
                    request.session[self.SESSION_RFID] = res.get('epc')
                    request.session[self.SESSION_STARTED] = True
            except Exception:
                pass

        res_out = {k: v for k, v in res.items() if k not in ('status', '_inspection_id')}
        return request.make_json_response(res_out, status=200)

    @http.route(
        '/inspection/finish/<string:device_uid>',
        type='http',
        auth='public',
        methods=['POST'],
        csrf=False,
    )
    def sqc_inspection_finish(self, device_uid, **kwargs):
        auth_header = request.httprequest.headers.get('Authorization', '').strip()
        employee_token = ''
        if auth_header.lower().startswith('bearer '):
            employee_token = auth_header[7:].strip()
        elif auth_header:
            employee_token = auth_header

        if not employee_token:
            employee_token = request.httprequest.headers.get('X-Employee-Token', '').strip()

        payload = None
        if hasattr(request, 'get_json_data'):
            try:
                payload = request.get_json_data()
            except Exception:
                pass
        if not payload and hasattr(request.httprequest, 'get_json'):
            try:
                payload = request.httprequest.get_json(silent=True)
            except Exception:
                pass
        if not payload and hasattr(self, '_body'):
            try:
                payload = self._body()
            except Exception:
                pass
        if not payload:
            try:
                raw_data = request.httprequest.get_data()
                if raw_data:
                    payload = json.loads(raw_data.decode('utf-8'))
            except Exception:
                pass
        if not payload:
            payload = request.params or {}

        if not employee_token:
            employee_token = payload.get('employee_token', '') or payload.get('token', '')

        epc = payload.get('epc') or kwargs.get('epc') or request.params.get('epc') or ''
        inspection_at = payload.get('inspection_at') or kwargs.get('inspection_at') or request.params.get('inspection_at')
        results = payload.get('results') if 'results' in payload else kwargs.get('results')

        session_emp_id = None
        if hasattr(request, 'session') and request.session:
            session_emp_id = request.session.get(self.SESSION_EMPLOYEE)

        try:
            res = resolve_inspection_finish(
                request.env(su=True),
                device_uid,
                employee_token=employee_token,
                epc=epc,
                inspection_at=inspection_at,
                results=results,
                employee_id=session_emp_id,
            )
        except Exception as exc:
            import traceback
            traceback.print_exc()
            return request.make_json_response({'ok': False, 'error': str(exc)}, status=500)

        if not res.get('ok'):
            status = res.get('status', 400)
            res_out = {k: v for k, v in res.items() if k != 'status'}
            return request.make_json_response(res_out, status=status)

        # Xóa session KCS sau khi hoàn thành
        if hasattr(request, 'session') and request.session:
            try:
                request.session[self.SESSION_STARTED] = False
                request.session[self.SESSION_INSPECTION] = None
                request.session[self.SESSION_RFID] = None
            except Exception:
                pass

        res_out = {k: v for k, v in res.items() if k not in ('status', '_inspection_id')}
        return request.make_json_response(res_out, status=200)


def resolve_kiosk_context(env, device_uid, device_token=None, employee_id=None):
    """
    API lấy thông tin cho màn hình kiosk (sqc-kiosk-context):
    URL: /sqc-kiosk/context/<device-uid>
    Method: GET
    Header: Authorization: Bearer <device_token>

    Xác thực:
    - 401 token thiết bị sai/hết hạn
    - 404 không tìm thấy kiosk hoặc kiosk bị khóa
    - 400 kế hoạch chưa có Tài liệu KCS / chưa chọn Variant / chưa có Kế hoạch đang thực hiện

    Dữ liệu trả về khi thành công:
    kiosk{name, factory, line, location}
    plan{name, time}
    product{sku, name}
    document{name, image_url_front, image_url_back}  (null nếu chưa có ảnh)
    """
    now = fields.Datetime.now()

    # 1. Xác thực device_token bắt buộc
    if not device_token:
        return {'ok': False, 'error': 'token thiết bị sai/hết hạn', 'status': 401}

    # 2. Tìm Kiosk theo device_uid (hoặc uuid)
    kiosk = False
    if 't4.sqc.kiosk.device' in env:
        kiosk = env['t4.sqc.kiosk.device'].sudo().search([
            ('device_uid', '=', device_uid),
        ], limit=1)
    if not kiosk and 't4.sqc.kiosk' in env:
        kiosk = env['t4.sqc.kiosk'].sudo().search([
            ('uuid', '=', device_uid),
        ], limit=1)

    if not kiosk or not kiosk.active:
        return {'ok': False, 'error': 'không tìm thấy kiosk hoặc kiosk bị khóa', 'status': 404}
    if hasattr(kiosk, 'pairing_state') and kiosk.pairing_state == 'disabled':
        return {'ok': False, 'error': 'không tìm thấy kiosk hoặc kiosk bị khóa', 'status': 404}

    # 3. Kiểm tra tính hợp lệ của token thiết bị (device_token chính là uuid)
    import hmac

    kiosk_uid = getattr(kiosk, 'device_uid', False) or getattr(kiosk, 'uuid', False) or device_uid
    clean_token = str(device_token).strip()

    is_valid = False
    if hmac.compare_digest(clean_token, str(kiosk_uid).strip()) or hmac.compare_digest(clean_token, str(device_uid).strip()):
        is_valid = True
    elif hasattr(kiosk, 'verify_device_token') and kiosk.verify_device_token(clean_token):
        is_valid = True
    elif hasattr(kiosk, 'device_token') and kiosk.device_token and hmac.compare_digest(str(kiosk.device_token).strip(), clean_token):
        is_valid = True

    if not is_valid:
        return {'ok': False, 'error': 'token thiết bị sai/hết hạn', 'status': 401}

    # Cập nhật thời điểm hoạt động cuối
    if hasattr(kiosk, 'last_seen'):
        try:
            kiosk.sudo().write({'last_seen': now})
        except Exception:
            pass

    # 4. Xác định Kế hoạch KCS hiện hành
    Plan = env['t4.sqc.plan'].sudo()
    plan = False

    if kiosk.plan_id:
        p = kiosk.plan_id.sudo()
        if p.state != 'in_progress':
            return {'ok': False, 'error': 'chưa có Kế hoạch đang thực hiện', 'status': 400}
        if (p.date_start and p.date_start > now) or (p.date_end and p.date_end < now):
            return {'ok': False, 'error': 'Kế hoạch chưa tới giờ/hết hạn', 'status': 400}
        if kiosk.line_id and p.line_id and p.line_id != kiosk.line_id:
            return {'ok': False, 'error': 'Kế hoạch KCS không thuộc Chuyền của thiết bị', 'status': 400}
        if kiosk.factory_id and p.factory_id and p.factory_id != kiosk.factory_id:
            return {'ok': False, 'error': 'Kế hoạch KCS không thuộc Nhà xưởng của thiết bị', 'status': 400}
        plan = p
    else:
        base_domain = [('state', '=', 'in_progress')]
        if kiosk.line_id:
            base_domain.append(('line_id', '=', kiosk.line_id.id))
        if kiosk.factory_id:
            base_domain.append(('factory_id', '=', kiosk.factory_id.id))

        all_in_progress = Plan.search(base_domain)
        if not all_in_progress:
            return {'ok': False, 'error': 'chưa có Kế hoạch đang thực hiện', 'status': 400}

        time_domain = [
            ('date_start', '<=', now),
            '|',
            ('date_end', '=', False),
            ('date_end', '>=', now),
        ]
        valid_plans = Plan.search(base_domain + time_domain, order='date_start desc, id desc')
        if not valid_plans:
            return {'ok': False, 'error': 'Kế hoạch chưa tới giờ/hết hạn', 'status': 400}

        if len(valid_plans) > 1:
            return {'ok': False, 'error': 'khớp nhiều Kế hoạch', 'status': 400}

        plan = valid_plans[0]

    # 5. Xác định Sản phẩm / Variant
    product = plan.product_id
    if not product and hasattr(kiosk, 'product_id') and kiosk.product_id and kiosk.product_id.product_tmpl_id == plan.product_tmpl_id:
        product = kiosk.product_id
    if not product:
        variants = plan.product_tmpl_id.product_variant_ids
        if len(variants) == 1:
            product = variants[0]

    if not product:
        return {'ok': False, 'error': 'chưa chọn Variant', 'status': 400}

    # 6. Xác định Tài liệu KCS
    document = plan.document_id
    if not document:
        if hasattr(plan, '_find_kcs_document'):
            document = plan._find_kcs_document()
        if not document:
            Doc = env['t4.sqc.document'].sudo()
            document = Doc.search([('product_id', '=', product.id), ('active', '=', True)], limit=1)
            if not document:
                document = Doc.search([('product_tmpl_id', '=', product.product_tmpl_id.id), ('product_id', '=', False), ('active', '=', True)], limit=1)

    if not document:
        return {'ok': False, 'error': 'kế hoạch chưa có Tài liệu KCS', 'status': 400}

    # 7. Định dạng dữ liệu trả về cho UI
    product_tmpl = plan.product_tmpl_id
    sku = (
        getattr(product, 'sku', False)
        or getattr(product_tmpl, 'sku', False)
        or product.default_code
        or product.barcode
        or product_tmpl.default_code
        or ''
    )

    if plan.date_start and plan.date_end:
        plan_time = f"{fields.Datetime.to_string(plan.date_start)} - {fields.Datetime.to_string(plan.date_end)}"
    elif plan.date_start:
        plan_time = fields.Datetime.to_string(plan.date_start)
    elif plan.date_end:
        plan_time = f"Đến {fields.Datetime.to_string(plan.date_end)}"
    else:
        plan_time = ''

    image_url_front = None
    if hasattr(document, 'image_front') and document.image_front:
        image_url_front = f'/web/image/t4.sqc.document/{document.id}/image_front'
    elif document.product_image:
        image_url_front = f'/web/image/t4.sqc.document/{document.id}/product_image'

    image_url_back = None
    if hasattr(document, 'image_back') and document.image_back:
        image_url_back = f'/web/image/t4.sqc.document/{document.id}/image_back'

    result = {
        'ok': True,
        'kiosk': {
            'name': kiosk.name or '',
            'factory': kiosk.factory_id.display_name if kiosk.factory_id else (plan.factory_id.display_name if plan.factory_id else ''),
            'line': kiosk.line_id.display_name if kiosk.line_id else (plan.line_id.display_name if plan.line_id else ''),
            'location': kiosk.location or '',
        },
        'plan': {
            'name': plan.name or '',
            'time': plan_time,
        },
        'product': {
            'sku': sku,
            'name': product.name or product.display_name or '',
        },
        'document': {
            'name': document.display_name or document.name or '',
            'image_url_front': image_url_front,
            'image_url_back': image_url_back,
        },
    }

    return result


def resolve_kiosk_login(env, device_uid, tag=None, face_code=None, device_token=None, code=None, password=None):
    """
    API dang nhap KCS Kiosk (API Dang nhap):
    - URL: /login/<device-uid>
    - Method: POST
    - Header: Authorization: Bearer <device_token>
    - Body: {"tag": "string"}

    Xu ly:
    1. Xac thuc device_token va kiem tra Kiosk dang hoat dong.
    2. Gioi han so lan sai theo thiet bi (429 sai qua nhieu lan).
    3. Xac thuc tag qua t4.sqc.kiosk.employee (401 ma khuon mat khong khop).
    4. Kiem tra trang thai va quyen cua nhan vien, lien ket User Odoo (403 nhan vien chua duoc cap quyen dung kiosk / chua lien ket User).
    5. Tao employee_token gan voi device-uid co thoi han va co the thu hoi (t4.sqc.kiosk.session).
    6. Ghi nhan thoi diem dang nhap va kiosk dang su dung de phuc vu audit.
    7. Tra ve:
       - employee_token: token phien nhan vien
       - expires_in: so giay hieu luc (mac dinh 28800)
       - employee: {
           employee_code: string,
           name: string,
           avatar: URL anh (https://.../web/image/hr.employee/<id>/avatar)
         }
    """
    now = fields.Datetime.now()
    from datetime import timedelta

    # 1. Xac thuc device_token
    if not device_token:
        return {'ok': False, 'error': 'token thiết bị sai/hết hạn', 'status': 401}

    kiosk = False
    if 't4.sqc.kiosk.device' in env:
        kiosk = env['t4.sqc.kiosk.device'].sudo().search([('device_uid', '=', device_uid)], limit=1)
    if not kiosk and 't4.sqc.kiosk' in env:
        kiosk = env['t4.sqc.kiosk'].sudo().search([('uuid', '=', device_uid)], limit=1)

    if not kiosk or not kiosk.active:
        return {'ok': False, 'error': 'không tìm thấy kiosk hoặc kiosk bị khóa', 'status': 404}
    if hasattr(kiosk, 'pairing_state') and kiosk.pairing_state == 'disabled':
        return {'ok': False, 'error': 'không tìm thấy kiosk hoặc kiosk bị khóa', 'status': 404}

    # device_token chinh la uuid cua kiosk
    import hmac

    kiosk_uid = getattr(kiosk, 'device_uid', False) or getattr(kiosk, 'uuid', False) or device_uid
    clean_token = str(device_token).strip()

    is_valid = False
    if hmac.compare_digest(clean_token, str(kiosk_uid).strip()) or hmac.compare_digest(clean_token, str(device_uid).strip()):
        is_valid = True
    elif hasattr(kiosk, 'verify_device_token') and kiosk.verify_device_token(clean_token):
        is_valid = True
    elif hasattr(kiosk, 'device_token') and kiosk.device_token and hmac.compare_digest(str(kiosk.device_token).strip(), clean_token):
        is_valid = True

    if not is_valid:
        return {'ok': False, 'error': 'token thiết bị sai/hết hạn', 'status': 401}

    # 2. Kiem tra gioi han so lan sai theo thiet bi (429 sai qua nhieu lan)
    if hasattr(kiosk, 'login_locked_until') and kiosk.login_locked_until and kiosk.login_locked_until > now:
        return {'ok': False, 'error': 'sai quá nhiều lần', 'status': 429}

    def _record_failed():
        if hasattr(kiosk, 'failed_login_count'):
            count = (kiosk.failed_login_count or 0) + 1
            vals = {'failed_login_count': count}
            is_locked = False
            if count >= 5:
                vals['login_locked_until'] = now + timedelta(minutes=5)
                is_locked = True
            kiosk.sudo().write(vals)
            return is_locked
        return False

    # 3. Kiem tra tag / face_code
    search_tag = (tag or face_code or code or '').strip()

    if not search_tag:
        if _record_failed():
            return {'ok': False, 'error': 'sai quá nhiều lần', 'status': 429}
        return {'ok': False, 'error': 'mã khuôn mặt không khớp', 'status': 401}

    if 't4.sqc.kiosk.employee' not in env:
        if _record_failed():
            return {'ok': False, 'error': 'sai quá nhiều lần', 'status': 429}
        return {'ok': False, 'error': 'mã khuôn mặt không khớp', 'status': 401}

    KioskEmployee = env['t4.sqc.kiosk.employee'].sudo()
    credential = False
    if hasattr(KioskEmployee, 'face_code'):
        credential = KioskEmployee.search([
            ('face_code', '=', search_tag),
            ('active', '=', True),
        ], limit=1)
    if not credential:
        credential = KioskEmployee.search([
            ('code', '=', search_tag),
            ('active', '=', True),
        ], limit=1)
    if not credential and 'employee_id' in KioskEmployee._fields:
        matched_emp = env['hr.employee'].sudo().search([
            '|',
            ('barcode', '=', search_tag),
            ('identification_id', '=', search_tag),
            ('active', '=', True),
        ], limit=1)
        if matched_emp:
            credential = KioskEmployee.search([
                ('employee_id', '=', matched_emp.id),
                ('active', '=', True),
            ], limit=1)

    if not credential:
        if _record_failed():
            return {'ok': False, 'error': 'sai quá nhiều lần', 'status': 429}
        return {'ok': False, 'error': 'mã khuôn mặt không khớp', 'status': 401}

    # 4. Kiem tra trang thai va quyen cua nhan vien
    employee = credential.employee_id
    if not employee or not employee.active or not credential.active:
        if _record_failed():
            return {'ok': False, 'error': 'sai quá nhiều lần', 'status': 429}
        return {
            'ok': False,
            'error': 'nhân viên chưa được cấp quyền dùng kiosk / chưa liên kết User',
            'status': 403,
        }

    if not employee.user_id or not employee.user_id.active:
        if _record_failed():
            return {'ok': False, 'error': 'sai quá nhiều lần', 'status': 429}
        return {
            'ok': False,
            'error': 'nhân viên chưa được cấp quyền dùng kiosk / chưa liên kết User',
            'status': 403,
        }

    # 5. Dang nhap thanh cong -> Reset dem sai va tao employee_token
    reset_vals = {}
    if hasattr(kiosk, 'failed_login_count') and kiosk.failed_login_count:
        reset_vals['failed_login_count'] = 0
    if hasattr(kiosk, 'login_locked_until') and kiosk.login_locked_until:
        reset_vals['login_locked_until'] = False
    if hasattr(kiosk, 'last_seen'):
        reset_vals['last_seen'] = now
    if hasattr(kiosk, 'last_operator_id') and employee.user_id:
        reset_vals['last_operator_id'] = employee.user_id.id
    if reset_vals:
        try:
            kiosk.sudo().write(reset_vals)
        except Exception:
            pass

    expires_in = 28800  # 8 gio (ca lam viec tieu chuan)
    token = False
    if 't4.sqc.kiosk.session' in env:
        kiosk_rec = kiosk if kiosk._name == 't4.sqc.kiosk' else False
        token, expires_in, _ = env['t4.sqc.kiosk.session'].sudo().create_session(
            device_uid=device_uid,
            employee=employee,
            duration_seconds=expires_in,
            kiosk=kiosk_rec,
        )
    else:
        import secrets
        token = secrets.token_urlsafe(32)

    base_url = ''
    try:
        from odoo.http import request as current_request
        if current_request and hasattr(current_request, 'httprequest') and current_request.httprequest.host_url:
            base_url = current_request.httprequest.host_url.rstrip('/')
    except Exception:
        pass
    if not base_url:
        base_url = env['ir.config_parameter'].sudo().get_param('web.base.url', '').rstrip('/')
    if not base_url:
        base_url = 'http://localhost:8069'

    avatar_url = f"{base_url}/web/image/hr.employee/{employee.id}/avatar"

    emp_code = (
        credential.code
        or getattr(employee, 'barcode', False)
        or getattr(employee, 'identification_id', False)
        or credential.face_code
        or str(employee.id)
    )

    return {
        'ok': True,
        'employee_token': token,
        'expires_in': expires_in,
        'employee': {
            'employee_code': emp_code,
            'name': employee.name,
            'avatar': avatar_url,
        },
        '_employee_id': employee.id,
    }


def resolve_kiosk_logout(env, device_uid, employee_token=None):
    """
    API Dang xuat KCS Kiosk (API Dang xuat):
    - URL: /logout/<device-uid>
    - Method: POST
    - Header: Authorization: Bearer <employee_token>
    - Body: {}

    Xu ly:
    1. Xac thuc Kiosk theo device_uid dang hoat dong (404 khong tim thay kiosk hoac kiosk bi khoa).
    2. Kiem tra employee_token:
       - Neu thieu token, token khong ton tai hoac da het han/da thu hoi:
         -> 401 token sai/hết hạn
       - Neu token hop le nhung khong thuoc ve kiosk/device-uid nay:
         -> 403 không phải token nhân viên đã đăng nhập
    3. Thu hoi employee_token trong t4.sqc.kiosk.session
    4. Tra ve: {"ok": true}
    """
    if not employee_token:
        return {'ok': False, 'error': 'token sai/hết hạn', 'status': 401}

    kiosk = False
    if 't4.sqc.kiosk.device' in env:
        kiosk = env['t4.sqc.kiosk.device'].sudo().search([('device_uid', '=', device_uid)], limit=1)
    if not kiosk and 't4.sqc.kiosk' in env:
        kiosk = env['t4.sqc.kiosk'].sudo().search([('uuid', '=', device_uid)], limit=1)

    if not kiosk or not kiosk.active:
        return {'ok': False, 'error': 'không tìm thấy kiosk hoặc kiosk bị khóa', 'status': 404}
    if hasattr(kiosk, 'pairing_state') and kiosk.pairing_state == 'disabled':
        return {'ok': False, 'error': 'không tìm thấy kiosk hoặc kiosk bị khóa', 'status': 404}

    if 't4.sqc.kiosk.session' not in env:
        return {'ok': True}

    Session = env['t4.sqc.kiosk.session'].sudo()
    now = fields.Datetime.now()
    import hashlib
    clean_token = str(employee_token).strip()
    token_hash = hashlib.sha256(clean_token.encode('utf-8')).hexdigest()

    session = Session.search([
        '|',
        ('token', '=', clean_token),
        ('token_hash', '=', token_hash),
    ], limit=1)

    if not session:
        return {'ok': False, 'error': 'token sai/hết hạn', 'status': 401}

    if session.revoked or session.expires_at <= now:
        return {'ok': False, 'error': 'token sai/hết hạn', 'status': 401}

    # Kiem tra token co dung duoc dang nhap tren kiosk/device-uid nay khong
    kiosk_uid = getattr(kiosk, 'device_uid', False) or getattr(kiosk, 'uuid', False) or device_uid
    if session.device_uid not in (device_uid, kiosk_uid):
        return {'ok': False, 'error': 'không phải token nhân viên đã đăng nhập', 'status': 403}

    # Thu hoi employee_token
    session.revoke()
    return {'ok': True}


def resolve_inspection_start(env, device_uid, employee_token=None, epc=None, tid=None, employee_id=None):
    """
    API khi bắt đầu KCS:
    - URL: /inspection/start/<device-uid>
    - Method: POST
    - Header: Authorization: Bearer <employee_token>
    - Body:
      {
        "epc": "E2801198200050A1B2C3D4E5",
        "tid": "E280119020007F84182C"
      }

    Xử lý:
    1. Xác thực kiosk & employee_token:
       - Thiếu token / sai token / hết hạn / thu hồi / không thuộc kiosk này:
         -> 401 token sai
    2. Xác định Kế hoạch KCS đang thực hiện (in_progress).
    3. Tìm hoặc tạo Product Item (stock.lot) theo RFID (epc/tid), chọn Tài liệu KCS theo Variant:
       - Nếu epc truyền vào trống: sản phẩm lần đầu KCS, backend tạo lot và sinh EPC 96-bit (manufacturer_epc),
         sau đó trả về epc.
    4. Kiểm tra trạng thái KCS của sản phẩm:
       - Nếu RFID/sản phẩm đang có lượt KCS in_progress của nhân viên khác (hoặc kiosk khác):
         -> 409 RFID đang được lượt khác (nhân viên/kiosk khác) giữ, hoặc lượt KCS trước chưa hoàn tất sửa chữa
       - Nếu lượt KCS trước có lỗi và chưa hoàn tất sửa chữa (repair task chưa xong):
         -> 409 RFID đang được lượt khác (nhân viên/kiosk khác) giữ, hoặc lượt KCS trước chưa hoàn tất sửa chữa
       - Nếu sản phẩm đã hoàn tất KCS (đạt PASS / không còn lỗi cần kiểm tra):
         -> 400 sản phẩm đã KCS hoàn tất
       - Nếu RFID đã có lượt đang chạy của chính nhân viên + kiosk này:
         -> Trả lại lượt đó.
       - Ngược lại: Tạo lượt KCS mới (t4.sqc.inspection) với toàn bộ lỗi của tài liệu.
    5. Trả về Response 200:
       - sku
       - epc
       - document {document_name, document_version, image_url}
       - error_list [{error_code, error_name, error_fix: {instruction_text, video_url}}]
       - history:
         null (nếu lần đầu kiểm tra / không có lỗi lần trước)
         hoặc {inspection_code, inspected_at, document_version, errors [{error_code, location_points [{x, y}]}]}
    """
    env = env(su=True)
    now = fields.Datetime.now()

    # 1. Xác thực kiosk
    kiosk = False
    if 't4.sqc.kiosk.device' in env:
        kiosk = env['t4.sqc.kiosk.device'].sudo().search([('device_uid', '=', device_uid)], limit=1)
    if not kiosk and 't4.sqc.kiosk' in env:
        kiosk = env['t4.sqc.kiosk'].sudo().search([('uuid', '=', device_uid)], limit=1)

    if not kiosk or not kiosk.active:
        return {'ok': False, 'error': 'không tìm thấy kiosk hoặc kiosk bị khóa', 'status': 404}
    if hasattr(kiosk, 'pairing_state') and kiosk.pairing_state == 'disabled':
        return {'ok': False, 'error': 'không tìm thấy kiosk hoặc kiosk bị khóa', 'status': 404}

    # 2. Xác thực employee_token (401 token sai)
    employee = False
    if employee_token:
        if 't4.sqc.kiosk.session' not in env:
            return {'ok': False, 'error': 'token sai', 'status': 401}

        Session = env['t4.sqc.kiosk.session'].sudo()
        import hashlib
        clean_token = str(employee_token).strip()
        token_hash = hashlib.sha256(clean_token.encode('utf-8')).hexdigest()

        session = Session.search([
            '|',
            ('token', '=', clean_token),
            ('token_hash', '=', token_hash),
        ], limit=1)

        if not session or session.revoked or session.expires_at <= now:
            return {'ok': False, 'error': 'token sai', 'status': 401}

        kiosk_uid = getattr(kiosk, 'device_uid', False) or getattr(kiosk, 'uuid', False) or device_uid
        if session.device_uid not in (device_uid, kiosk_uid):
            return {'ok': False, 'error': 'token sai', 'status': 401}

        employee = session.employee_id
    elif employee_id:
        employee = env['hr.employee'].sudo().browse(employee_id)
    else:
        return {'ok': False, 'error': 'token sai', 'status': 401}

    if not employee or not employee.active:
        return {'ok': False, 'error': 'token sai', 'status': 401}

    # Cập nhật last_seen của kiosk
    if hasattr(kiosk, 'last_seen'):
        try:
            kiosk.sudo().write({'last_seen': now})
        except Exception:
            pass

    # 3. Xác định Kế hoạch KCS đang thực hiện
    Plan = env['t4.sqc.plan'].sudo()
    plan = False
    if hasattr(kiosk, 'plan_id') and kiosk.plan_id:
        p = kiosk.plan_id.sudo()
        if p.state == 'in_progress':
            plan = p
    if not plan and hasattr(kiosk, '_find_plan'):
        try:
            plan = kiosk._find_plan()
        except Exception:
            pass
    if not plan:
        base_domain = [('state', '=', 'in_progress')]
        if hasattr(kiosk, 'line_id') and kiosk.line_id:
            base_domain.append(('line_id', '=', kiosk.line_id.id))
        if hasattr(kiosk, 'factory_id') and kiosk.factory_id:
            base_domain.append(('factory_id', '=', kiosk.factory_id.id))

        time_domain = [
            ('date_start', '<=', now),
            '|',
            ('date_end', '=', False),
            ('date_end', '>=', now),
        ]
        valid_plans = Plan.search(base_domain + time_domain, order='date_start desc, id desc')
        if valid_plans:
            plan = valid_plans[0]
        else:
            valid_plans = Plan.search(base_domain, order='date_start desc, id desc')
            if valid_plans:
                plan = valid_plans[0]

    if not plan:
        return {'ok': False, 'error': 'chưa có Kế hoạch đang thực hiện', 'status': 400}

    # 4. Xác định Sản phẩm / Variant và Stock Lot (Product Item)
    Lot = env['stock.lot'].sudo()
    epc_clean = (epc or '').strip()
    tid_clean = (tid or '').strip()

    lot = False
    domain_or = []
    if epc_clean:
        domain_or += [
            ('name', '=', epc_clean),
            ('manufacturer_epc', '=', epc_clean),
            ('customer_epc', '=', epc_clean),
        ]
    if tid_clean:
        domain_or += [
            ('manufacturer_tid', '=', tid_clean),
            ('customer_tid', '=', tid_clean),
        ]
    if domain_or:
        search_domain = ['|'] * (len(domain_or) - 1) + domain_or if len(domain_or) > 1 else domain_or
        lot = Lot.search(search_domain, limit=1)

    product = False
    if lot and lot.product_id:
        product = lot.product_id
    else:
        product = plan.product_id
        if not product and hasattr(kiosk, 'product_id') and kiosk.product_id and kiosk.product_id.product_tmpl_id == plan.product_tmpl_id:
            product = kiosk.product_id
        if not product:
            variants = plan.product_tmpl_id.product_variant_ids
            if len(variants) == 1:
                product = variants[0]
            elif hasattr(kiosk, '_resolve_product'):
                try:
                    product = kiosk._resolve_product(plan)
                except Exception:
                    pass

    if not product:
        return {'ok': False, 'error': 'chưa chọn Variant', 'status': 400}

    if hasattr(product, '_t4_assign_sku') and not product.sku:
        try:
            product._t4_assign_sku()
        except Exception:
            pass

    effective_epc = epc_clean
    if not effective_epc and lot:
        effective_epc = lot.manufacturer_epc or lot.customer_epc or lot.name or ''
    elif not lot:
        # Backend tự tìm hoặc tạo Product Item (stock.lot) theo RFID
        company_id = plan.company_id.id if plan.company_id else env.company.id
        if epc_clean:
            lot_vals = {
                'name': epc_clean,
                'product_id': product.id,
                'plan_id': plan.id,
                'company_id': company_id,
                'manufacturer_epc': epc_clean,
            }
            if tid_clean:
                lot_vals['manufacturer_tid'] = tid_clean
            if plan.factory_id:
                lot_vals['factory_id'] = plan.factory_id.id
            if plan.line_id:
                lot_vals['line_id'] = plan.line_id.id
            lot = Lot.create(lot_vals)
            effective_epc = epc_clean
        else:
            # Nếu epc truyền vào trống tức là đó là sản phẩm lần đầu kcs, backend tạo epc rồi trả về epc
            seq_name = env['ir.sequence'].next_by_code('stock.lot.serial') or f"LOT-{now.strftime('%Y%m%d%H%M%S')}"
            lot_vals = {
                'name': seq_name,
                'product_id': product.id,
                'plan_id': plan.id,
                'company_id': company_id,
            }
            if tid_clean:
                lot_vals['manufacturer_tid'] = tid_clean
            if plan.factory_id:
                lot_vals['factory_id'] = plan.factory_id.id
            if plan.line_id:
                lot_vals['line_id'] = plan.line_id.id
            lot = Lot.create(lot_vals)
            if hasattr(lot, 'action_generate_manufacturer_epc') and not lot.manufacturer_epc:
                try:
                    lot.action_generate_manufacturer_epc()
                except Exception:
                    pass
            if not lot.manufacturer_epc and hasattr(lot, 'compute_epc_hex'):
                try:
                    lot.manufacturer_epc = lot.compute_epc_hex()
                except Exception:
                    pass
            effective_epc = lot.manufacturer_epc or lot.name

    # 5. Xác định Tài liệu KCS
    document = plan.document_id
    if not document and hasattr(plan, '_find_kcs_document'):
        document = plan._find_kcs_document()
    if not document and product:
        Doc = env['t4.sqc.document'].sudo()
        document = Doc.search([('product_id', '=', product.id), ('active', '=', True)], limit=1)
        if not document:
            document = Doc.search([('product_tmpl_id', '=', product.product_tmpl_id.id), ('product_id', '=', False), ('active', '=', True)], limit=1)

    if not document:
        return {'ok': False, 'error': 'kế hoạch chưa có Tài liệu KCS', 'status': 400}

    # 6. Kiểm tra các điều kiện lỗi 409 & 400
    Inspection = env['t4.sqc.inspection'].sudo()
    serial_names = [s for s in [effective_epc, epc_clean, lot.name if lot else None, lot.manufacturer_epc if lot else None, lot.customer_epc if lot else None] if s]

    # Kiểm tra lượt đang running (in_progress)
    active_insp = Inspection.search([
        ('serial_number', 'in', serial_names),
        ('product_id', '=', product.id),
        ('state', '=', 'in_progress'),
    ], order='id desc', limit=1)
    if not active_insp:
        active_insp = Inspection.search([
            ('serial_number', 'in', serial_names),
            ('state', '=', 'in_progress'),
        ], order='id desc', limit=1)

    if active_insp:
        # Nếu đang được lượt khác (nhân viên/kiosk khác) giữ: 409
        if active_insp.employee_id and active_insp.employee_id.id != employee.id:
            return {
                'ok': False,
                'error': 'RFID đang được lượt khác (nhân viên/kiosk khác) giữ, hoặc lượt KCS trước chưa hoàn tất sửa chữa',
                'status': 409,
            }
        # Nếu chính nhân viên này đang chạy lượt đó -> tiếp tục trả lại lượt đó
    else:
        # Kiểm tra lượt KCS trước chưa hoàn tất sửa chữa (409)
        if 't4.sqc.repair.task' in env:
            RepairTask = env['t4.sqc.repair.task'].sudo()
            pending_repair = RepairTask.search([
                ('inspection_id.serial_number', 'in', serial_names),
                ('state', 'in', ('todo', 'in_progress', 'draft')),
            ], limit=1)
            if not pending_repair and lot:
                pending_repair = RepairTask.search([
                    ('inspection_id.product_id', '=', product.id),
                    ('inspection_id.serial_number', '=', lot.name),
                    ('state', 'in', ('todo', 'in_progress', 'draft')),
                ], limit=1)
            if pending_repair:
                return {
                    'ok': False,
                    'error': 'RFID đang được lượt khác (nhân viên/kiosk khác) giữ, hoặc lượt KCS trước chưa hoàn tất sửa chữa',
                    'status': 409,
                }

        # Kiểm tra sản phẩm đã KCS hoàn tất (400)
        Result = env['t4.sqc.result'].sudo()
        res_done = Result.search([
            '|',
            ('lot_id', '=', lot.id if lot else 0),
            ('serial_number', 'in', serial_names),
        ], order='inspect_time desc, id desc', limit=1)

        insp_done = Inspection.search([
            ('serial_number', 'in', serial_names),
            ('state', '=', 'done'),
        ], order='id desc', limit=1)

        is_completed = False
        if lot and getattr(lot, 'sqc_status', False) == 'pass':
            is_completed = True
        elif res_done:
            if res_done.overall_result == 'pass':
                is_completed = True
            elif res_done.overall_result in ('fail', 'unrepairable'):
                is_completed = False
        elif insp_done and insp_done.check_ids:
            has_failed = insp_done.check_ids.filtered(lambda c: c.result == 'fail')
            if not has_failed:
                is_completed = True

        if is_completed:
            return {'ok': False, 'error': 'sản phẩm đã KCS hoàn tất', 'status': 400}

    # 7. Tạo lượt KCS mới nếu chưa có lượt đang chạy
    if not active_insp:
        inspection = Inspection.create({
            'plan_id': plan.id,
            'document_id': document.id,
            'product_id': product.id,
            'serial_number': effective_epc,
            'inspector_id': employee.user_id.id if employee.user_id else env.user.id,
            'employee_id': employee.id,
            'date_start': now,
            'state': 'in_progress',
        })
        if not inspection.phase_ids and hasattr(inspection, '_prepare_phases'):
            try:
                inspection._prepare_phases()
                inspection._open_next_phase()
            except Exception:
                pass
    else:
        inspection = active_insp
        if not inspection.phase_ids and hasattr(inspection, '_prepare_phases'):
            try:
                inspection._prepare_phases()
                inspection._open_next_phase()
            except Exception:
                pass

    # 8. Danh sách lỗi của tài liệu KCS (error_list)
    # error_fix: dữ liệu trong nút view của 1 lỗi trong tài liệu KCS (hướng dẫn kiểm tra, video hướng dẫn)
    error_list = []
    seen_codes = set()
    for line in document.line_ids.sorted(lambda l: (l.sequence, l.id)):
        defect = line.defect_id
        if not defect:
            continue
        code = defect.code or f"ERR-{defect.id:04d}"
        if code in seen_codes:
            continue
        seen_codes.add(code)
        fix_instruction = line.instruction_text or defect.description or ''
        fix_video = line.video_url or ''
        error_list.append({
            'error_code': code,
            'error_name': defect.name or '',
            'error_fix': {
                'instruction_text': fix_instruction,
                'video_url': fix_video,
            },
        })

    # Nếu tài liệu chưa có line_ids, lấy từ inspection.check_ids (công đoạn KCS-TONG) hoặc toàn bộ lỗi
    if not error_list and hasattr(inspection, 'check_ids') and inspection.check_ids:
        for check in inspection.check_ids.sorted(lambda c: (c.sequence, c.id)):
            defect = check.defect_id
            if not defect:
                continue
            code = defect.code or f"ERR-{defect.id:04d}"
            if code in seen_codes:
                continue
            seen_codes.add(code)
            doc_line = document.line_ids.filtered(lambda l: l.defect_id.id == defect.id)[:1]
            fix_instruction = check.instruction_text or (doc_line.instruction_text if doc_line else '') or defect.description or ''
            fix_video = (doc_line.video_url if doc_line else '') or ''
            error_list.append({
                'error_code': code,
                'error_name': defect.name or '',
                'error_fix': {
                    'instruction_text': fix_instruction,
                    'video_url': fix_video,
                },
            })

    # 9. Lịch sử lượt KCS trước (history)
    history_data = None
    Result = env['t4.sqc.result'].sudo()
    prior_result = Result.search([
        '|',
        ('lot_id', '=', lot.id if lot else 0),
        ('serial_number', 'in', serial_names),
    ], order='inspect_time desc, id desc', limit=1)

    if prior_result:
        failed_lines = prior_result.defect_line_ids.filtered(lambda l: l.is_defect)
        if failed_lines:
            err_items = []
            for d in failed_lines:
                pts = d.location_points or []
                if isinstance(pts, str):
                    try:
                        pts = json.loads(pts)
                    except Exception:
                        pts = []
                clean_pts = []
                for p in pts:
                    if isinstance(p, dict) and 'x' in p and 'y' in p:
                        try:
                            x = float(p['x'])
                            y = float(p['y'])
                            if x > 1.0:
                                x = round(x / 100.0, 4)
                            if y > 1.0:
                                y = round(y / 100.0, 4)
                            pt_val = {'x': x, 'y': y}
                            if 'side' in p and p['side']:
                                pt_val['side'] = p['side']
                            clean_pts.append(pt_val)
                        except Exception:
                            pass
                err_items.append({
                    'error_code': d.defect_id.code or f"ERR-{d.defect_id.id:04d}",
                    'location_points': clean_pts,
                })
            t_str = ''
            if prior_result.inspect_time:
                import pytz
                tz_vn = pytz.timezone('Asia/Ho_Chi_Minh')
                utc_dt = pytz.utc.localize(prior_result.inspect_time)
                t_str = utc_dt.astimezone(tz_vn).isoformat()
            p_doc_ver = getattr(prior_result.plan_id.document_id, 'version', False) or getattr(document, 'version', False) or '1.0'
            history_data = {
                'inspection_code': prior_result.name or f"QLS-{prior_result.id:05d}",
                'inspected_at': t_str,
                'document_version': str(p_doc_ver),
                'errors': err_items,
            }

    if not history_data:
        prior_insp = Inspection.search([
            ('serial_number', 'in', serial_names),
            ('id', '!=', inspection.id),
        ], order='id desc', limit=1)
        if prior_insp:
            failed_checks = prior_insp.check_ids.filtered(lambda c: c.result == 'fail')
            if failed_checks:
                err_items = []
                for c in failed_checks:
                    pts = c.location_points or []
                    if isinstance(pts, str):
                        try:
                            pts = json.loads(pts)
                        except Exception:
                            pts = []
                    clean_pts = []
                    for p in pts:
                        if isinstance(p, dict) and 'x' in p and 'y' in p:
                            try:
                                x = float(p['x'])
                                y = float(p['y'])
                                if x > 1.0:
                                    x = round(x / 100.0, 4)
                                if y > 1.0:
                                    y = round(y / 100.0, 4)
                                pt_val = {'x': x, 'y': y}
                                if 'side' in p and p['side']:
                                    pt_val['side'] = p['side']
                                clean_pts.append(pt_val)
                            except Exception:
                                pass
                    err_items.append({
                        'error_code': c.defect_id.code or f"ERR-{c.defect_id.id:04d}",
                        'location_points': clean_pts,
                    })
                t_str = ''
                insp_time = prior_insp.date_done or prior_insp.date_start
                if insp_time:
                    import pytz
                    tz_vn = pytz.timezone('Asia/Ho_Chi_Minh')
                    utc_dt = pytz.utc.localize(insp_time)
                    t_str = utc_dt.astimezone(tz_vn).isoformat()
                p_doc_ver = getattr(prior_insp.document_id, 'version', False) or getattr(document, 'version', False) or '1.0'
                history_data = {
                    'inspection_code': prior_insp.name or f"QLS-{prior_insp.id:05d}",
                    'inspected_at': t_str,
                    'document_version': str(p_doc_ver),
                    'errors': err_items,
                }

    # 10. Trả về Response 200
    sku = (
        getattr(product, 'sku', False)
        or getattr(product.product_tmpl_id, 'sku', False)
        or product.default_code
        or product.barcode
        or plan.product_tmpl_id.default_code
        or ''
    )
    if not sku and hasattr(product, '_t4_assign_sku'):
        try:
            product._t4_assign_sku()
            sku = getattr(product, 'sku', False) or getattr(product.product_tmpl_id, 'sku', False) or ''
        except Exception:
            pass

    base_url = ''
    try:
        from odoo.http import request as cur_req
        if cur_req and hasattr(cur_req, 'httprequest') and cur_req.httprequest.host_url:
            base_url = cur_req.httprequest.host_url.rstrip('/')
    except Exception:
        pass
    if not base_url:
        base_url = env['ir.config_parameter'].sudo().get_param('web.base.url', '').rstrip('/')
    if not base_url:
        base_url = 'http://localhost:8069'

    image_url = ''
    if hasattr(document, 'product_image') and document.product_image:
        image_url = f"{base_url}/web/image/t4.sqc.document/{document.id}/product_image"
    elif hasattr(document, 'image_front') and document.image_front:
        image_url = f"{base_url}/web/image/t4.sqc.document/{document.id}/image_front"
    elif hasattr(product, 'image_1920') and product.image_1920:
        image_url = f"{base_url}/web/image/product.product/{product.id}/image_1920"

    doc_ver = getattr(document, 'version', False) or '1.0'

    return {
        'ok': True,
        'sku': sku,
        'epc': effective_epc,
        'document': {
            'document_name': document.name or document.display_name or '',
            'document_version': str(doc_ver),
            'image_url': image_url,
        },
        'error_list': error_list,
        'history': history_data,
        '_inspection_id': inspection.id,
    }


def resolve_inspection_finish(env, device_uid, employee_token=None, epc=None, inspection_at=None, results=None, employee_id=None):
    """
    API khi hoàn thành KCS:
    URL: /inspection/finish/<device-uid>
    Method: POST
    Header: Authorization: Bearer <employee_token>
    Body:
    {
      "epc": "...",
      "inspection_at": "2022-12-22T18:00:00+07:00",
      "results": [
        {
          "error_code": "ERR-0001",
          "location_points": [
            {"x": 0.42, "y": 0.51},
            {"x": 0.55, "y": 0.64}
          ]
        }
      ]
    }
    Response 200: {"ok": true}

    Errors:
    - 400 dữ liệu không hợp lệ / thiếu vị trí khi FAIL / error_code trùng hoặc không thuộc tài liệu của lượt
    - 401 token sai
    - 404 không có lượt đang chạy / không tìm thấy kiosk hoặc kiosk bị khóa
    - 409 Inspection đã submit/finish
    """
    import hashlib
    env = env(su=True)
    now = fields.Datetime.now()

    # 1. Kiểm tra đầu vào cơ bản (400 dữ liệu không hợp lệ)
    if not epc or not str(epc).strip():
        return {'ok': False, 'error': 'dữ liệu không hợp lệ', 'status': 400}
    clean_epc = str(epc).strip()

    if results is None or not isinstance(results, list):
        return {'ok': False, 'error': 'dữ liệu không hợp lệ', 'status': 400}

    # 2. Xác thực Kiosk
    kiosk = False
    if 't4.sqc.kiosk.device' in env:
        kiosk = env['t4.sqc.kiosk.device'].sudo().search([('device_uid', '=', device_uid)], limit=1)
    if not kiosk and 't4.sqc.kiosk' in env:
        kiosk = env['t4.sqc.kiosk'].sudo().search([('uuid', '=', device_uid)], limit=1)

    if not kiosk or not kiosk.active:
        return {'ok': False, 'error': 'không tìm thấy kiosk hoặc kiosk bị khóa', 'status': 404}
    if hasattr(kiosk, 'pairing_state') and kiosk.pairing_state == 'disabled':
        return {'ok': False, 'error': 'không tìm thấy kiosk hoặc kiosk bị khóa', 'status': 404}

    # 3. Xác thực employee_token (401 token sai)
    employee = False
    if employee_token:
        clean_token = employee_token.strip()
        if clean_token.lower().startswith('bearer '):
            clean_token = clean_token[7:].strip()
        token_hash = hashlib.sha256(clean_token.encode('utf-8')).hexdigest()
        Session = env['t4.sqc.kiosk.session'].sudo()
        session = Session.search([
            '|',
            ('token', '=', clean_token),
            ('token_hash', '=', token_hash),
        ], limit=1)
        if not session or session.revoked or session.expires_at <= now:
            return {'ok': False, 'error': 'token sai', 'status': 401}
        kiosk_uid = getattr(kiosk, 'device_uid', False) or getattr(kiosk, 'uuid', False) or device_uid
        if session.device_uid not in (device_uid, kiosk_uid):
            return {'ok': False, 'error': 'token sai', 'status': 401}
        employee = session.employee_id
    elif employee_id:
        employee = env['hr.employee'].sudo().browse(employee_id)
    else:
        return {'ok': False, 'error': 'token sai', 'status': 401}

    if not employee or not employee.active:
        return {'ok': False, 'error': 'token sai', 'status': 401}

    # 4. Tìm lượt KCS cho EPC này
    Inspection = env['t4.sqc.inspection'].sudo()
    Lot = env['stock.lot'].sudo()
    lot = Lot.search([
        '|', '|',
        ('name', '=', clean_epc),
        ('manufacturer_epc', '=', clean_epc),
        ('customer_epc', '=', clean_epc),
    ], limit=1)
    serial_names = [clean_epc]
    if lot:
        for n in (lot.name, lot.manufacturer_epc, lot.customer_epc):
            if n and n not in serial_names:
                serial_names.append(n)

    active_insp = Inspection.search([
        ('serial_number', 'in', serial_names),
        ('state', '=', 'in_progress'),
    ], order='id desc', limit=1)

    if not active_insp:
        finished_insp = Inspection.search([
            ('serial_number', 'in', serial_names),
            ('state', '=', 'done'),
        ], order='id desc', limit=1)
        if finished_insp:
            return {'ok': False, 'error': 'Inspection đã submit/finish', 'status': 409}
        return {'ok': False, 'error': 'không có lượt đang chạy', 'status': 404}

    inspection = active_insp
    document = inspection.document_id

    # 5. Xác thực danh sách kết quả lỗi (results)
    valid_defect_map = {}
    if document:
        for l in document.line_ids:
            if l.defect_id:
                c = l.defect_id.code or f"ERR-{l.defect_id.id:04d}"
                valid_defect_map[c] = l.defect_id
    if hasattr(inspection, 'check_ids') and inspection.check_ids:
        for chk in inspection.check_ids:
            if chk.defect_id:
                c = chk.defect_id.code or f"ERR-{chk.defect_id.id:04d}"
                if c not in valid_defect_map:
                    valid_defect_map[c] = chk.defect_id

    seen_codes = set()
    clean_results = []
    for item in results:
        if not isinstance(item, dict):
            return {'ok': False, 'error': 'dữ liệu không hợp lệ', 'status': 400}
        code = item.get('error_code')
        if not code or not isinstance(code, str):
            return {'ok': False, 'error': 'dữ liệu không hợp lệ', 'status': 400}
        code = code.strip()

        if code in seen_codes:
            return {'ok': False, 'error': 'error_code trùng', 'status': 400}
        seen_codes.add(code)

        if code not in valid_defect_map:
            return {'ok': False, 'error': 'error_code không thuộc tài liệu của lượt', 'status': 400}

        loc_points = item.get('location_points')
        if not loc_points or not isinstance(loc_points, list) or len(loc_points) == 0:
            return {'ok': False, 'error': 'thiếu vị trí khi FAIL', 'status': 400}

        clean_pts = []
        for p in loc_points:
            if not isinstance(p, dict) or 'x' not in p or 'y' not in p:
                return {'ok': False, 'error': 'dữ liệu không hợp lệ', 'status': 400}
            try:
                x = float(p['x'])
                y = float(p['y'])
            except Exception:
                return {'ok': False, 'error': 'dữ liệu không hợp lệ', 'status': 400}
            if x > 1.0:
                x = round(x / 100.0, 4)
            if y > 1.0:
                y = round(y / 100.0, 4)
            pt_dict = {'x': x, 'y': y}
            if 'side' in p and p['side']:
                pt_dict['side'] = p['side']
            clean_pts.append(pt_dict)

        clean_results.append({
            'error_code': code,
            'defect': valid_defect_map[code],
            'location_points': clean_pts,
        })

    # 6. Parse inspection_at
    finished_at = fields.Datetime.now()
    if inspection_at and isinstance(inspection_at, str):
        try:
            from dateutil import parser
            import datetime as dt_module
            dt = parser.parse(inspection_at)
            if dt.tzinfo:
                dt = dt.astimezone(dt_module.timezone.utc).replace(tzinfo=None)
            finished_at = dt
        except Exception:
            pass

    # 7. Cập nhật Inspection & Checks (Ghi đè toàn bộ kết quả của lượt đang chạy)
    results_by_code = {r['error_code']: r for r in clean_results}
    inspector_uid = employee.user_id.id if employee.user_id else env.user.id

    if hasattr(inspection, 'check_ids') and inspection.check_ids:
        for check in inspection.check_ids:
            defect = check.defect_id
            code = defect.code or f"ERR-{defect.id:04d}" if defect else ''
            if code in results_by_code:
                pts = results_by_code[code]['location_points']
                check.write({
                    'result': 'fail',
                    'quantity': len(pts) or 1,
                    'location_points': pts,
                    'checked_by': inspector_uid,
                    'checked_at': finished_at,
                })
            else:
                check.write({
                    'result': 'pass',
                    'quantity': 0,
                    'location_points': False,
                    'checked_by': inspector_uid,
                    'checked_at': finished_at,
                })

    for phase in inspection.phase_ids:
        phase.write({
            'state': 'done',
            'date_done': finished_at,
        })

    inspection.write({
        'state': 'done',
        'date_done': finished_at,
        'inspector_id': inspector_uid,
        'employee_id': employee.id,
    })

    # 8. Cập nhật / Ghi đè Phiếu kết quả KCS (t4.sqc.result)
    overall = 'fail' if clean_results else 'pass'
    Result = env['t4.sqc.result'].sudo()
    result_rec = Result.search([('inspection_id', '=', inspection.id)], order='id desc', limit=1)
    if not result_rec:
        result_rec = Result.create({
            'plan_id': inspection.plan_id.id,
            'inspection_id': inspection.id,
            'product_tmpl_id': inspection.product_tmpl_id.id,
            'product_id': inspection.product_id.id,
            'lot_id': lot.id if lot else False,
            'serial_number': clean_epc,
            'inspector_id': inspector_uid,
            'employee_id': employee.id,
            'inspect_time': finished_at,
            'overall_result': overall,
        })
    else:
        result_rec.write({
            'inspect_time': finished_at,
            'overall_result': overall,
            'inspector_id': inspector_uid,
            'employee_id': employee.id,
        })
        result_rec.defect_line_ids.unlink()

    if clean_results:
        ResultDefect = env['t4.sqc.result.defect'].sudo()
        for item in clean_results:
            defect = item['defect']
            pts = item['location_points']
            doc_line = document.line_ids.filtered(lambda l: l.defect_id.id == defect.id)[:1] if document else False
            ResultDefect.create({
                'result_id': result_rec.id,
                'defect_id': defect.id,
                'severity_id': defect.severity_id.id if defect.severity_id else False,
                'document_line_id': doc_line.id if doc_line else False,
                'location': doc_line.location if doc_line else False,
                'location_points': pts,
                'is_defect': True,
            })

    # 9. Cập nhật trạng thái lot
    if lot:
        lot.write({'sqc_status': overall})

    # 10. Tạo Repair Task nếu FAIL
    if clean_results and 't4.sqc.repair.task' in env:
        RepairTask = env['t4.sqc.repair.task'].sudo()
        task = RepairTask.search([
            ('inspection_id', '=', inspection.id),
            ('state', '=', 'todo'),
        ], limit=1)
        if not task:
            RepairTask.create({
                'name': f'Repair {clean_epc}',
                'inspection_id': inspection.id,
                'employee_id': employee.id,
                'state': 'todo',
            })

    return {'ok': True}


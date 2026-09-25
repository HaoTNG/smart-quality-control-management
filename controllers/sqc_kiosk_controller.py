import base64
import json
import logging

from odoo import fields, http
from odoo.http import request
from odoo.exceptions import UserError
from odoo.tools.mimetypes import guess_mimetype

from ..services.sqc_kiosk_context import SqcKioskContextService
from ..services.uhf_rfid_gateway import UHFReaderGateway


_logger = logging.getLogger(__name__)


class SqcKioskController(http.Controller):
    SESSION_DEVICE = 'sqc_kiosk_device_uid'
    SESSION_EMPLOYEE = 'sqc_kiosk_employee_id'
    SESSION_INSPECTION = 'sqc_kiosk_inspection_id'
    SESSION_RFID = 'sqc_kiosk_rfid'

    @staticmethod
    def _body():
        raw = request.httprequest.data or b'{}'
        if isinstance(raw, bytes):
            raw = raw.decode('utf-8')
        try:
            return json.loads(raw or '{}')
        except (TypeError, ValueError):
            return {}

    def _get_kiosk(self, device_uid):
        return SqcKioskContextService.get_kiosk(request.env, device_uid)

    def _require_kiosk(self, device_uid):
        kiosk = self._get_kiosk(device_uid)
        if not kiosk:
            raise UserError('Kiosk không tồn tại hoặc đã bị tắt.')
        return kiosk

    def _employee(self, device_uid=None):
        if device_uid and request.session.get(self.SESSION_DEVICE) != device_uid:
            return request.env['hr.employee']
        employee_id = request.session.get(self.SESSION_EMPLOYEE)
        return SqcKioskContextService._employee(request.env, employee_id)

    def _inspection(self, device_uid):
        self._require_kiosk(device_uid)
        employee = self._employee(device_uid)
        if not employee:
            raise UserError('Chưa đăng nhập nhân viên KCS.')
        inspection_id = request.session.get(self.SESSION_INSPECTION)
        if not inspection_id:
            raise UserError('Chưa quét RFID để bắt đầu lượt KCS.')
        inspection = request.env['t4.sqc.inspection'].sudo().browse(
            int(inspection_id)
        ).exists()
        if not inspection:
            raise UserError('Không tìm thấy lượt KCS hiện tại.')
        return employee, inspection

    @staticmethod
    def _response(payload, status=200):
        return request.make_json_response(payload, status=status)

    @classmethod
    def _error_response(cls, exc, status=400, where='kcs-kiosk'):
        # IMPORTANT: psycopg2 errors leave the current PostgreSQL transaction
        # aborted. If we only catch the exception and return JSON, Odoo will
        # flush again at the end of the request and raise the misleading:
        #   current transaction is aborted, commands ignored...
        # Roll back first so the original database error remains visible and
        # the next request is not poisoned by the failed transaction.
        try:
            request.env.cr.rollback()
        except Exception:
            _logger.exception('KCS Kiosk rollback itself failed')

        _logger.exception('KCS Kiosk request failed at %s: %s', where, exc)
        return cls._response({'ok': False, 'error': str(exc)}, status=status)

    @http.route('/kcs-kiosk/<string:device_uid>', type='http', auth='public',
                website=True, sitemap=False)
    def render_kiosk(self, device_uid, **kwargs):
        kiosk = self._get_kiosk(device_uid)
        if not kiosk:
            return request.not_found()
        return request.render('t4_sqc_kios.kcs_kiosk_page', {
            'kiosk': kiosk,
        })

    @http.route('/api/kcs-kiosk/context/<string:device_uid>', type='http',
                auth='public', methods=['GET'], csrf=False)
    def get_kiosk_context(self, device_uid, **kwargs):
        try:
            kiosk = self._require_kiosk(device_uid)
            employee = self._employee(device_uid)
            if not employee:
                return self._response({
                    'ok': True,
                    'authenticated': False,
                    'setup_state': kiosk.setup_state,
                    'pairing_state': kiosk.pairing_state,
                    'uuid': kiosk.device_uid,
                })
            # Session co the con inspection_id cu sau khi DB/module duoc reset.
            # Khong coi day la loi; kiosk phai tro ve trang san sang quet RFID.
            inspection_id = request.session.get(self.SESSION_INSPECTION)
            if inspection_id:
                inspection = request.env['t4.sqc.inspection'].sudo().browse(
                    int(inspection_id)
                ).exists()
                if not inspection or inspection.state != 'in_progress':
                    request.session[self.SESSION_INSPECTION] = False
                    request.session[self.SESSION_RFID] = False
                    inspection_id = False

            return self._response({
                'ok': True,
                'authenticated': True,
                'locked': not bool(inspection_id),
                'employee': {
                    'id': employee.id,
                    'name': employee.name,
                },
                'context': SqcKioskContextService.build(request.env, kiosk, employee),
            })
        except Exception as exc:
            return self._error_response(exc, 404)

    @http.route('/api/kcs-kiosk/setup/<string:device_uid>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def setup(self, device_uid, **kwargs):
        try:
            kiosk = self._require_kiosk(device_uid)
            body = self._body()
            backend_url = (body.get('backend_url') or kwargs.get('backend_url') or '').strip().rstrip('/')
            auth_code = (body.get('auth_code') or kwargs.get('auth_code') or '').strip()
            if not backend_url or not auth_code:
                raise UserError('URL Backend và Mã xác thực là bắt buộc.')
            kiosk.sudo().write({
                'backend_url': backend_url,
                'auth_code': auth_code,
                'setup_state': 'connected',
            })
            return self._response({
                'ok': True,
                'uuid': kiosk.device_uid,
                'status': 'Connected',
                'backend_url': backend_url,
            })
        except Exception as exc:
            return self._error_response(exc)

    @http.route('/api/kcs-kiosk/login/<string:device_uid>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def employee_login(self, device_uid, **kwargs):
        try:
            kiosk = self._require_kiosk(device_uid)
            body = self._body()
            code = (body.get('code') or body.get('employee_code') or kwargs.get('employee_code') or '').strip()
            password = body.get('password') or kwargs.get('password') or ''
            credential = request.env['t4.sqc.kiosk.employee'].authenticate(code, password)
            employee = credential.employee_id.sudo()

            request.session[self.SESSION_DEVICE] = kiosk.device_uid
            request.session[self.SESSION_EMPLOYEE] = employee.id
            request.session[self.SESSION_INSPECTION] = False
            request.session[self.SESSION_RFID] = False

            kiosk.sudo().write({
                'last_operator_id': employee.user_id.id if employee.user_id else False,
                'last_seen': fields.Datetime.now(),
            })

            context = SqcKioskContextService.build(request.env, kiosk, employee)
            return self._response({
                'ok': True,
                'employee': {
                    'id': employee.id,
                    'name': employee.name,
                    'code': credential.code,
                },
                'context': context,
                'locked': True,
                'message': 'Đăng nhập thành công. Vui lòng quét RFID để bắt đầu.',
            })
        except Exception as exc:
            return self._error_response(exc, 401)

    @http.route('/api/kcs-kiosk/logout/<string:device_uid>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def employee_logout(self, device_uid, **kwargs):
        if request.session.get(self.SESSION_DEVICE) == device_uid:
            for key in (
                self.SESSION_DEVICE,
                self.SESSION_EMPLOYEE,
                self.SESSION_INSPECTION,
                self.SESSION_RFID,
            ):
                request.session.pop(key, None)
        return self._response({'ok': True})

    @http.route('/api/kcs-kiosk/rfid/<string:device_uid>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def rfid(self, device_uid, **kwargs):
        try:
            kiosk = self._require_kiosk(device_uid)
            employee = self._employee(device_uid)
            if not employee:
                raise UserError('Chưa đăng nhập nhân viên KCS.')
            body = self._body()
            rfid = (body.get('rfid') or body.get('tid') or '').strip()
            if not rfid:
                raise UserError('Vui lòng nhập mã RFID giả lập.')

            inspection_id = request.session.get(self.SESSION_INSPECTION)
            active_rfid = request.session.get(self.SESSION_RFID)

            # RFID lần 1: tạo lượt KCS và lấy thời gian thực ngay tại thời điểm quét.
            if not inspection_id:
                inspection, previous_result = SqcKioskContextService.start_inspection(
                    request.env, kiosk, employee, rfid
                )
                request.session[self.SESSION_INSPECTION] = inspection.id
                request.session[self.SESSION_RFID] = rfid
                return self._response({
                    'ok': True,
                    'mode': 'start',
                    'locked': False,
                    'inspection': inspection._to_dict(),
                    'previous_result': (
                        SqcKioskContextService.serialize_result(previous_result)
                        if previous_result else False
                    ),
                    'message': (
                        'Đã quét RFID. Bắt đầu KCS.'
                        if not previous_result
                        else 'Đã quét RFID. Đã nạp các lỗi của đợt KCS trước để kiểm tra lại.'
                    ),
                })

            # RFID lần 2: phải trùng tag đã dùng để bắt đầu.
            if rfid != active_rfid:
                raise UserError('RFID kết thúc không trùng với RFID lúc bắt đầu.')

            _, inspection = self._inspection(device_uid)
            now = fields.Datetime.now()
            duration = max(0, int((now - inspection.date_start).total_seconds())) if inspection.date_start else 0
            min_seconds = request.env['t4.sqc.config'].get_int('kcs_min_seconds')
            confirmed = bool(body.get('confirm_short_duration'))

            if duration < min_seconds and not confirmed:
                return self._response({
                    'ok': True,
                    'mode': 'confirm_duration',
                    'duration_seconds': duration,
                    'min_seconds': min_seconds,
                    'message': (
                        'Bạn chỉ mới KCS sản phẩm này trong vòng %s giây. '
                        'Bạn có chắc chắn muốn xác nhận và lưu kết quả không?' % duration
                    ),
                })

            # Chốt trực tiếp bằng thời gian thực của lần quét RFID thứ 2.
            inspection.action_finish_kiosk(
                employee_user_id=employee.user_id.id if employee.user_id else False,
                finished_at=now,
            )
            result = SqcKioskContextService.save_result(
                request.env, inspection, employee
            )

            request.session.pop(self.SESSION_INSPECTION, None)
            request.session.pop(self.SESSION_RFID, None)

            return self._response({
                'ok': True,
                'mode': 'saved',
                'result': SqcKioskContextService.serialize_result(result),
                'inspection': inspection._to_dict(),
                'duration_seconds': duration,
                'message': 'Đã lưu record KCS thành công.',
            })
        except Exception as exc:
            return self._error_response(exc)

    @http.route('/api/kcs-kiosk/check/<int:check_id>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def answer_check(self, check_id, **kwargs):
        try:
            body = self._body()
            kiosk_uuid = body.get('kiosk_uuid') or request.session.get(self.SESSION_DEVICE)
            employee, inspection = self._inspection(kiosk_uuid)
            check = request.env['t4.sqc.inspection.check'].sudo().browse(check_id).exists()
            if not check or check.inspection_id.id != inspection.id:
                raise UserError('Dòng kiểm tra không thuộc lượt KCS hiện tại.')

            result = 'fail' if body.get('has_defect') else 'pass'
            check.action_answer(
                result,
                quantity=body.get('quantity') or 1,
                location=(body.get('location') or '').strip(),
                note=(body.get('note') or '').strip(),
                image=body.get('image'),
                employee_user_id=employee.user_id.id if employee.user_id else False,
                location_points=body.get('location_points') or [],
            )
            return self._response({
                'ok': True,
                'check': check._to_dict(),
            })
        except Exception as exc:
            return self._error_response(exc)

    @http.route('/api/kcs-kiosk/repair/<int:inspection_id>/complete',
                type='http', auth='public', methods=['POST'], csrf=False)
    def complete_repair(self, inspection_id, **kwargs):
        try:
            body = self._body()
            kiosk_uuid = body.get('kiosk_uuid') or request.session.get(self.SESSION_DEVICE)
            employee, inspection = self._inspection(kiosk_uuid)
            if inspection.id != inspection_id:
                raise UserError('Lượt KCS không thuộc phiên hiện tại.')

            current = inspection.current_phase_id
            if not current or current.state != 'repair':
                raise UserError('Lượt KCS hiện tại không ở trạng thái Repair.')

            task = request.env['t4.sqc.repair.task'].sudo().search([
                ('inspection_id', '=', inspection.id),
                ('state', '=', 'todo'),
            ], order='id desc', limit=1)
            if not task:
                task = SqcKioskContextService.ensure_repair_task(
                    request.env, inspection, employee
                )

            task.write({
                'state': 'done',
                'employee_id': employee.id,
                'note': (body.get('note') or '').strip() or task.note,
            })
            current.action_finish_repair()

            return self._response({
                'ok': True,
                'inspection': inspection._to_dict(),
                'message': (
                    'Đã hoàn tất Repair. Chuyển sang Re-KCS các lỗi cần kiểm lại.'
                ),
            })
        except Exception as exc:
            return self._error_response(exc)

    @http.route('/api/kcs-kiosk/finish/<int:inspection_id>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def finish(self, inspection_id, **kwargs):
        try:
            body = self._body()
            kiosk_uuid = body.get('kiosk_uuid') or request.session.get(self.SESSION_DEVICE)
            _, inspection = self._inspection(kiosk_uuid)
            if inspection.id != inspection_id:
                raise UserError('Lượt KCS không thuộc phiên hiện tại.')
            current = inspection.current_phase_id
            if not current:
                return self._response({
                    'ok': True,
                    'inspection': inspection._to_dict(),
                    'message': 'Lượt KCS đã hoàn tất. Vui lòng quét RFID lần nữa để lưu.',
                })
            current.action_finish_check(
                employee_user_id=(
                    inspection.employee_id.user_id.id
                    if inspection.employee_id and inspection.employee_id.user_id
                    else False
                )
            )
            return self._response({
                'ok': True,
                'inspection': inspection._to_dict(),
                'message': 'Đã hoàn tất công đoạn hiện tại.',
            })
        except Exception as exc:
            return self._error_response(exc, where='RFID scan')

    def _hardware_kiosk(self, device_uid):
        kiosk = self._require_kiosk(device_uid)
        if not self._employee(device_uid):
            raise UserError('Chưa đăng nhập nhân viên KCS.')
        return kiosk

    @http.route('/api/kcs-kiosk/rfid-hardware/status/<string:device_uid>', type='http',
                auth='public', methods=['GET'], csrf=False)
    def rfid_hardware_status(self, device_uid, **kwargs):
        try:
            kiosk = self._hardware_kiosk(device_uid)
            return self._response({'ok': True, 'gateway_url': UHFReaderGateway.base_url(kiosk),
                                  'ws_url': UHFReaderGateway.ws_url(kiosk),
                                  'status': UHFReaderGateway.status(kiosk)})
        except Exception as exc:
            return self._error_response(exc, 503, where='RFID Gateway status')

    @http.route('/api/kcs-kiosk/rfid-hardware/mode/<string:device_uid>/<string:mode>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def rfid_hardware_mode(self, device_uid, mode, **kwargs):
        try:
            kiosk = self._hardware_kiosk(device_uid)
            return self._response({'ok': True, 'mode': mode, 'result': UHFReaderGateway.set_mode(kiosk, mode)})
        except Exception as exc:
            return self._error_response(exc, 400, where='RFID Gateway mode')

    @http.route('/api/kcs-kiosk/rfid-hardware/buzzer/<string:device_uid>/<string:state>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def rfid_hardware_buzzer(self, device_uid, state, **kwargs):
        try:
            kiosk = self._hardware_kiosk(device_uid)
            return self._response({'ok': True, 'state': state, 'result': UHFReaderGateway.set_buzzer(kiosk, state)})
        except Exception as exc:
            return self._error_response(exc, 400, where='RFID Gateway buzzer')

    @http.route('/api/kcs-kiosk/rfid-hardware/inventory/<string:device_uid>/<string:action>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def rfid_hardware_inventory(self, device_uid, action, **kwargs):
        try:
            kiosk = self._hardware_kiosk(device_uid)
            return self._response({'ok': True, 'action': action, 'result': UHFReaderGateway.inventory(kiosk, action)})
        except Exception as exc:
            return self._error_response(exc, 400, where='RFID Gateway inventory')

    @http.route('/api/kcs-kiosk/rfid-hardware/read/<string:device_uid>/<string:bank>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def rfid_hardware_read(self, device_uid, bank, **kwargs):
        try:
            kiosk = self._hardware_kiosk(device_uid)
            body = self._body()
            result = UHFReaderGateway.read_memory(
                kiosk, bank, body.get('words', 6), body.get('word_pointer')
            )
            return self._response({'ok': True, 'bank': bank, 'result': result,
                                  'tag': UHFReaderGateway.normalize_tag(result)})
        except Exception as exc:
            return self._error_response(exc, 400, where='RFID Gateway read')

    @http.route('/api/kcs-kiosk/rfid-hardware/write/<string:device_uid>/<string:bank>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def rfid_hardware_write(self, device_uid, bank, **kwargs):
        try:
            kiosk = self._hardware_kiosk(device_uid)
            body = self._body()
            result = UHFReaderGateway.write_memory(
                kiosk, bank, body.get('hex_data'), body.get('word_pointer'), body.get('access_password')
            )
            return self._response({'ok': True, 'bank': bank, 'result': result})
        except Exception as exc:
            return self._error_response(exc, 400, where='RFID Gateway write')

    @http.route('/api/kcs-kiosk/rfid-hardware/connect/<string:device_uid>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def rfid_hardware_connect(self, device_uid, **kwargs):
        try:
            kiosk = self._hardware_kiosk(device_uid)
            body = self._body()
            result = UHFReaderGateway.webmin_connect(kiosk, body.get('whitelist') or [])
            return self._response({'ok': True, 'result': result})
        except Exception as exc:
            return self._error_response(exc, 400, where='RFID Gateway webmin connect')

    @http.route('/api/kcs-kiosk/rfid-hardware/power/<string:device_uid>/<int:dbm>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def rfid_hardware_power(self, device_uid, dbm, **kwargs):
        try:
            kiosk = self._hardware_kiosk(device_uid)
            return self._response({'ok': True, 'dbm': dbm, 'result': UHFReaderGateway.set_power(kiosk, dbm)})
        except Exception as exc:
            return self._error_response(exc, 400, where='RFID Gateway power')

    @http.route('/api/kcs-kiosk/state/<string:device_uid>', type='http',
                auth='public', methods=['GET'], csrf=False)
    def state(self, device_uid, **kwargs):
        try:
            kiosk = self._require_kiosk(device_uid)
            employee = self._employee(device_uid)
            if not employee:
                raise UserError('Chưa đăng nhập nhân viên KCS.')

            inspection_id = request.session.get(self.SESSION_INSPECTION)
            if not inspection_id:
                return self._response({
                    'ok': True,
                    'employee': {'id': employee.id, 'name': employee.name},
                    'inspection': False,
                    'locked': True,
                })

            inspection = request.env['t4.sqc.inspection'].sudo().browse(
                int(inspection_id)
            ).exists()
            if not inspection or inspection.state != 'in_progress':
                request.session[self.SESSION_INSPECTION] = False
                request.session[self.SESSION_RFID] = False
                return self._response({
                    'ok': True,
                    'employee': {'id': employee.id, 'name': employee.name},
                    'inspection': False,
                    'locked': True,
                })

            return self._response({
                'ok': True,
                'employee': {'id': employee.id, 'name': employee.name},
                'inspection': inspection._to_dict(),
                'locked': False,
            })
        except Exception as exc:
            return self._error_response(exc, 401)

    @http.route('/api/kcs-kiosk/document-image/<string:device_uid>', type='http',
                auth='public', methods=['GET'], csrf=False)
    def document_image(self, device_uid, **kwargs):
        """
        Hình ảnh sản phẩm của Tài liệu KCS, làm canvas đánh dấu vị trí lỗi.

        Phục vụ bằng sudo cho đúng kiosk đã đăng nhập nhân viên, vì user
        "public" của trang kiosk không đọc được t4.sqc.document.
        """
        try:
            kiosk = self._require_kiosk(device_uid)
            if not self._employee(device_uid):
                return request.not_found()
            document = False
            inspection_id = request.session.get(self.SESSION_INSPECTION)
            if inspection_id:
                inspection = request.env['t4.sqc.inspection'].sudo().browse(
                    int(inspection_id)
                ).exists()
                if inspection and inspection.state == 'in_progress' and inspection.document_id:
                    document = inspection.document_id

            if not document:
                plan = kiosk._find_plan()
                document = kiosk._resolve_document(plan)

            side = (kwargs.get('side') or 'front').strip().lower()
            if side not in ('front', 'back'):
                side = 'front'
            record, field_name = kiosk._get_document_image_source(document, side)
            if not record:
                return request.not_found()
            data = base64.b64decode(record[field_name])
            return request.make_response(data, headers=[
                ('Content-Type', guess_mimetype(data, default='image/png')),
                ('Cache-Control', 'private, max-age=86400'),
            ])
        except Exception:
            return request.not_found()

    # Các API Repair/History cũ được giữ lại để không phá luồng phụ hiện có.
    @http.route('/api/kcs-kiosk/history/<string:device_uid>', type='http',
                auth='public', methods=['GET'], csrf=False)
    def history(self, device_uid, **kwargs):
        try:
            kiosk = self._require_kiosk(device_uid)
            self._employee(device_uid) or (_ for _ in ()).throw(UserError('Chưa đăng nhập nhân viên KCS.'))
            return self._response(SqcKioskContextService.history(
                request.env, kiosk, kwargs.get('q', ''),
            ))
        except Exception as exc:
            return self._error_response(exc, 401)

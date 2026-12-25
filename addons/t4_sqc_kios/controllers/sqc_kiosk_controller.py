import base64
import json
import logging

from odoo import fields, http
from odoo.http import request
from odoo.exceptions import UserError
from odoo.tools.mimetypes import guess_mimetype

from ..models.sqc_kiosk_device_session import SqcKioskSessionConflict
from ..services.rfid_gateway import SqcRfidGatewayService
from ..services.sqc_kiosk_context import SqcKioskContextService
from ..services.terminal_service import SqcKioskTerminalService

_logger = logging.getLogger(__name__)


def _device_status(device):
    if device.pairing_state == 'disabled':
        return 'disabled', 'Vô hiệu hóa'
    return device.status, dict(device._fields['status'].selection).get(
        device.status, device.status,
    )


def _availability_payload(device):
    """Trạng thái + lý do chặn (màn hình chặn trên kiosk) gửi cho JS."""
    status, status_label = _device_status(device)
    block = device._kiosk_block()
    return {
        'available': not block,
        'status': status,
        'status_label': status_label,
        'block_code': block['code'] if block else False,
        'block_title': block['title'] if block else False,
        'block_message': block['message'] if block else False,
    }


def _no_store(response):
    """Trang kiosk luôn lấy mới từ server: máy bật lại / khôi phục tab không
    được hiện bản cache cũ khi thiết bị đã bị chặn."""
    response.headers['Cache-Control'] = 'no-store'
    return response


class SqcKioskSessionExpired(UserError):
    """Phiên đăng nhập kiosk không còn hợp lệ (hết hạn, bị thay, bị buộc đăng xuất)."""


class SqcKioskDeviceMismatch(UserError):
    """Không có cookie terminal hợp lệ cho UUID trên URL."""


class SqcKioskDeviceUnavailable(UserError):
    """Thiết bị không ở trạng thái cho phép chạy kiosk."""

    def __init__(self, device):
        self.payload = _availability_payload(device)
        self.status = self.payload['status']
        self.status_label = self.payload['status_label']
        super().__init__(
            '%s. %s' % (self.payload['block_title'], self.payload['block_message'])
            if self.payload['block_code'] else
            'Terminal đang ở trạng thái "%s".' % self.status_label
        )


class SqcKioskController(http.Controller):
    SESSION_DEVICE = 'sqc_kiosk_device_uid'
    SESSION_EMPLOYEE = 'sqc_kiosk_kcs_employee_id'
    SESSION_INSPECTION = 'sqc_kiosk_inspection_id'
    SESSION_RFID = 'sqc_kiosk_rfid'
    SESSION_RECORD = 'sqc_kiosk_session_id'
    SESSION_KEYS = (
        SESSION_DEVICE,
        SESSION_EMPLOYEE,
        SESSION_INSPECTION,
        SESSION_RFID,
        SESSION_RECORD,
    )

    @staticmethod
    def _body():
        raw = request.httprequest.data or b'{}'
        if isinstance(raw, bytes):
            raw = raw.decode('utf-8')
        try:
            return json.loads(raw or '{}')
        except (TypeError, ValueError):
            return {}

    def _get_device(self, device_uid=None):
        """Thiết bị của cookie terminal. UUID trên URL chỉ là định tuyến: nó
        phải khớp với thiết bị của cookie, nếu không coi như chưa đăng ký."""
        device = SqcKioskTerminalService.resolve_current_device(request.env)
        if device and device_uid is not None and device.device_uid != device_uid:
            return device.browse()
        return device

    def _require_device(self, device_uid, allow_unavailable=False):
        device = self._get_device(device_uid)
        if not device:
            raise SqcKioskDeviceMismatch(
                'Kiosk chưa được đăng ký trên trình duyệt này. '
                'Vui lòng kết nối tại /sqc-kiosk/connect.'
            )
        if not allow_unavailable and device._kiosk_block():
            raise SqcKioskDeviceUnavailable(device)
        return device

    def _clear_kiosk_session(self):
        for key in self.SESSION_KEYS:
            request.session.pop(key, None)

    def _employee(self, device=None):
        """Nhân viên KCS (t4.sqc.kiosk.employee) đang đăng nhập kiosk trên `device`.

        Bản ghi t4.sqc.kiosk.device.session là nguồn sự thật: phiên Odoo chỉ
        giữ id của bản ghi đó. Bản ghi đã đóng (logout/timeout/bị thay/bị buộc
        đăng xuất) hoặc quá hạn không hoạt động -> coi như chưa đăng nhập.
        """
        empty = request.env['t4.sqc.kiosk.employee']
        if device and request.session.get(self.SESSION_DEVICE) != device.id:
            return empty
        employee_id = request.session.get(self.SESSION_EMPLOYEE)
        session_id = request.session.get(self.SESSION_RECORD)
        if not employee_id or not session_id:
            return empty
        session = request.env['t4.sqc.kiosk.device.session'].sudo().with_context(
            active_test=False
        ).browse(int(session_id)).exists()
        if (
            not session
            or not session.active
            or session.kcs_employee_id.id != employee_id
            or (device and session.device_id != device)
        ):
            self._clear_kiosk_session()
            return empty
        if session._is_expired():
            session.action_close('timeout')
            self._clear_kiosk_session()
            return empty
        session.touch()
        SqcKioskTerminalService.touch(device)
        return SqcKioskContextService._employee(request.env, employee_id)

    def _require_employee(self, device):
        employee = self._employee(device)
        if not employee:
            raise SqcKioskSessionExpired(
                'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.'
            )
        return employee

    def _inspection(self, device_uid=None):
        device = self._require_device(device_uid)
        employee = self._require_employee(device)
        inspection_id = request.session.get(self.SESSION_INSPECTION)
        if not inspection_id:
            raise UserError('Chưa quét RFID để bắt đầu lượt KCS.')
        inspection = request.env['t4.sqc.inspection'].sudo().browse(
            int(inspection_id)
        ).exists()
        if not inspection:
            raise UserError('Không tìm thấy lượt KCS hiện tại.')
        return employee, inspection

    def _active_inspection(self):
        """Lượt KCS đang chạy của phiên, hoặc rỗng.

        Phiên có thể còn giữ inspection_id cũ sau khi DB/module được reset
        hoặc lượt đã chốt ở nơi khác. Không coi đó là lỗi: dọn phiên để kiosk
        trở về trạng thái sẵn sàng quét RFID.
        """
        inspection_model = request.env['t4.sqc.inspection'].sudo()
        inspection_id = request.session.get(self.SESSION_INSPECTION)
        if not inspection_id:
            return inspection_model
        inspection = inspection_model.browse(int(inspection_id)).exists()
        if not inspection or inspection.state != 'in_progress':
            request.session[self.SESSION_INSPECTION] = False
            request.session[self.SESSION_RFID] = False
            return inspection_model
        return inspection

    @staticmethod
    def _employee_payload(employee):
        """Thông tin nhân viên gửi cho Kiosk, kèm avatar (hr.employee đi kèm) dạng data URI."""
        payload = dict(SqcKioskContextService.serialize_employee(employee), avatar='')
        try:
            raw = employee.sudo().employee_id.avatar_128
            if raw:
                raw_b64 = raw.decode() if isinstance(raw, bytes) else raw
                data = base64.b64decode(raw_b64)
                if b'<svg' in data[:512].lower():
                    mimetype = 'image/svg+xml'
                else:
                    mimetype = guess_mimetype(data, default='image/png')
                payload['avatar'] = 'data:%s;base64,%s' % (mimetype, raw_b64)
        except Exception:
            _logger.exception('KCS Kiosk: cannot read avatar of employee %s', employee.id)
        return payload

    @staticmethod
    def _inspection_payload(inspection):
        """inspection._to_dict() + số giây đã trôi qua (tính theo đồng hồ server)
        và thời gian KCS tối thiểu để Kiosk hiển thị bộ đếm giây."""
        data = inspection._to_dict()
        elapsed = 0.0
        if inspection.date_start:
            elapsed = max(0.0, (fields.Datetime.now() - inspection.date_start).total_seconds())
        data['elapsed_seconds'] = round(elapsed, 1)
        data['min_seconds'] = request.env['t4.sqc.config'].get_int('kcs_min_seconds')
        return data

    @staticmethod
    def _response(payload, status=200):
        return request.make_json_response(payload, status=status)

    @classmethod
    def _error_response(cls, exc, status=400, where='sqc-kiosk'):
        # Lỗi psycopg2 để transaction PostgreSQL ở trạng thái aborted. Nếu chỉ
        # bắt lỗi rồi trả JSON, Odoo flush lại cuối request và ném lỗi thứ cấp
        # "current transaction is aborted". Rollback trước để giữ lỗi gốc.
        # UserError nghiệp vụ không rollback: vd. đóng phiên hết hạn trước khi
        # báo session_expired vẫn phải được lưu.
        if not isinstance(exc, UserError):
            _logger.exception('SQC Kiosk request failed at %s: %s', where, exc)
            try:
                request.env.cr.rollback()
            except Exception:
                _logger.exception('SQC Kiosk rollback failed')
        if isinstance(exc, SqcKioskSessionExpired):
            return cls._response(
                {'ok': False, 'error': str(exc), 'code': 'session_expired'},
                status=401,
            )
        if isinstance(exc, SqcKioskDeviceMismatch):
            return cls._response(
                {'ok': False, 'error': str(exc), 'code': 'terminal_required'},
                status=401,
            )
        if isinstance(exc, SqcKioskDeviceUnavailable):
            return cls._response(dict(
                exc.payload, ok=False, error=str(exc), code='device_unavailable',
            ), status=403)
        return cls._response({'ok': False, 'error': str(exc)}, status=status)

    def _render_unavailable(self, device, block):
        self._clear_kiosk_session()
        _, status_label = _device_status(device)
        return SqcKioskTerminalService.renew_cookie(_no_store(request.render('t4_sqc_kios.kiosk_terminal_page', {
            'terminal': False,
            'mode': 'unavailable',
            'device_uid': device.device_uid,
            'device_name': device.name,
            'device_place': ' › '.join(filter(None, [
                device.factory_id.display_name, device.line_id.display_name,
            ])),
            'status_label': status_label,
            'block': block,
        })), device)

    @staticmethod
    def _redirect_connect():
        # Cookie không còn hợp lệ (thanh lý / lưu trữ / cấp lại cho trình duyệt
        # khác): xóa luôn để trình duyệt về hẳn trạng thái máy chưa đăng ký.
        response = request.redirect('/sqc-kiosk/connect')
        return SqcKioskTerminalService.clear_stale_cookie(response)

    @http.route('/sqc-kiosk', type='http', auth='public', website=True, sitemap=False)
    def open_kiosk(self, **kwargs):
        device = self._get_device()
        if not device:
            return self._redirect_connect()
        block = device._kiosk_block()
        if block:
            return self._render_unavailable(device, block)
        return SqcKioskTerminalService.renew_cookie(
            request.redirect('/kcs-kiosk/%s' % device.device_uid), device,
        )

    @http.route('/kcs-kiosk/<string:device_uid>', type='http', auth='public',
                website=True, sitemap=False)
    def render_kiosk(self, device_uid, **kwargs):
        device = self._get_device()
        if not device:
            return self._redirect_connect()
        if device.device_uid != device_uid:
            return request.redirect('/kcs-kiosk/%s' % device.device_uid)
        block = device._kiosk_block()
        if block:
            return self._render_unavailable(device, block)
        return SqcKioskTerminalService.renew_cookie(_no_store(request.render('t4_sqc_kios.kcs_kiosk_page', {
            'kiosk': device,
        })), device)

    @http.route('/api/kcs-kiosk/context/<string:device_uid>',
                type='http', auth='public', methods=['GET'], csrf=False)
    def get_kiosk_context(self, device_uid, **kwargs):
        try:
            device = self._require_device(device_uid, allow_unavailable=True)
            available = device.pairing_state != 'disabled' and device.status == 'in_use'
            status, status_label = _device_status(device)
            employee = self._employee(device) if available else None
            if not employee:
                return self._response({
                    'ok': True,
                    'authenticated': False,
                    'uuid': device.device_uid,
                    'setup_state': 'connected',
                    'pairing_state': device.pairing_state,
                    'available': available,
                    'status': status,
                    'status_label': status_label,
                })
            return self._response({
                'ok': True,
                'authenticated': True,
                'locked': not self._active_inspection(),
                'employee': self._employee_payload(employee),
                'context': SqcKioskContextService.build(request.env, device, employee),
                'available': available,
                'status': status,
                'status_label': status_label,
            })
        except Exception as exc:
            return self._error_response(exc, 404)

    @http.route('/api/kcs-kiosk/setup/<string:device_uid>',
                type='http', auth='public', methods=['POST'], csrf=False)
    def setup(self, device_uid, **kwargs):
        """Giữ cho client theo hợp đồng cũ. Terminal đã đăng ký bằng mã nên
        không còn bước thiết lập backend_url/auth_code: body bị bỏ qua."""
        try:
            device = self._require_device(device_uid)
            return self._response({
                'ok': True,
                'setup_state': 'connected',
                'pairing_state': device.pairing_state,
            })
        except Exception as exc:
            return self._error_response(exc)

    @http.route('/api/kcs-kiosk/heartbeat/<string:device_uid>',
                type='http', auth='public', methods=['POST'], csrf=False)
    def heartbeat(self, device_uid, **kwargs):
        """Heartbeat chỉ ghi nhận hoạt động (last_seen) khi có phiên nhân viên
        hợp lệ, nhưng luôn gia hạn cookie terminal để máy biết khi nào được dùng lại."""
        device = self._get_device(device_uid)
        if not device:
            return self._response({'ok': False, 'error': 'Kiosk chưa được đăng ký.'}, status=401)
        available = device.pairing_state != 'disabled' and device.status == 'in_use'
        employee = self._employee(device) if available else None
        status, status_label = _device_status(device)
        return SqcKioskTerminalService.renew_cookie(self._response({
            'ok': True,
            'authenticated': bool(employee),
            'pairing_state': device.pairing_state,
            'available': available,
            'status': status,
            'status_label': status_label,
        }), device)

    @http.route('/api/kcs-kiosk/login/<string:device_uid>',
                type='http', auth='public', methods=['POST'], csrf=False)
    def employee_login(self, device_uid, **kwargs):
        try:
            device = self._require_device(device_uid)
            # Kiểm máy trước khi xác thực: máy chưa setup / bảo trì / hỏng /
            # ngừng hoạt động thì không tốn lượt thử PIN.
            device._check_usable()
            body = self._body()
            code = (body.get('code') or body.get('login') or kwargs.get('code') or '').strip()
            pin = body.get('pin') or body.get('password') or kwargs.get('pin') or ''
            # Mã + PIN, rồi kiểm quyền: Nhân viên KCS không vào terminal Sửa chữa
            # và ngược lại.
            employee = SqcKioskContextService.authenticate_employee(
                request.env, device, code, pin,
            )

            # Dựng context trước: thiết bị chưa có Kế hoạch KCS thì báo lỗi mà
            # không mở phiên, tránh nhân viên bị khóa ở máy khác dù chưa vào được.
            context = SqcKioskContextService.build(request.env, device, employee)
            session = request.env['t4.sqc.kiosk.device.session'].open_session(device, employee)

            self._clear_kiosk_session()
            request.session[self.SESSION_DEVICE] = device.id
            request.session[self.SESSION_EMPLOYEE] = employee.id
            request.session[self.SESSION_RECORD] = session.id
            request.session[self.SESSION_INSPECTION] = False
            request.session[self.SESSION_RFID] = False

            device.sudo().write({
                'last_employee_id': employee.id,
                'last_seen': fields.Datetime.now(),
            })
            return self._response({
                'ok': True,
                'employee': self._employee_payload(employee),
                'context': context,
                'locked': True,
                'message': 'Đăng nhập thành công. Vui lòng quét RFID để bắt đầu.',
            })
        except SqcKioskSessionConflict as exc:
            return self._error_response(exc, 409)
        except Exception as exc:
            return self._error_response(exc, 401)

    @http.route('/api/kcs-kiosk/logout/<string:device_uid>',
                type='http', auth='public', methods=['POST'], csrf=False)
    def employee_logout(self, device_uid, **kwargs):
        device = self._get_device(device_uid)
        if device and request.session.get(self.SESSION_DEVICE) == device.id:
            session_id = request.session.get(self.SESSION_RECORD)
            if session_id:
                session = request.env['t4.sqc.kiosk.device.session'].sudo().browse(
                    int(session_id)
                ).exists()
                if session.device_id == device:
                    session.action_close('logout')
            self._clear_kiosk_session()
        return self._response({'ok': True})

    @http.route('/api/kcs-kiosk/rfid/scan/<string:device_uid>',
                type='http', auth='public', methods=['POST'], csrf=False)
    def rfid_scan(self, device_uid, **kwargs):
        """Lấy một EPC thật từ UHF RFID Gateway vật lý.

        Route /rfid vẫn là thao tác nghiệp vụ biến EPC đã quét thành
        stock.lot -> product -> lượt KCS.
        """
        try:
            device = self._require_device(device_uid)
            self._require_employee(device)
            timeout = self._body().get('timeout_seconds') or 8
            scan = SqcRfidGatewayService.scan(
                request.env, device, timeout_seconds=timeout
            )
            return self._response({
                'ok': True,
                'rfid': scan['epc'],
                'epc': scan['epc'],
                'antenna': scan.get('antenna'),
                'rssi_raw': scan.get('rssi_raw'),
                'at': scan.get('at'),
                'message': 'Đã đọc RFID thật từ đầu đọc UHF.',
            })
        except Exception as exc:
            return self._error_response(exc, where='RFID Gateway scan')

    @http.route('/api/kcs-kiosk/rfid/<string:device_uid>',
                type='http', auth='public', methods=['POST'], csrf=False)
    def rfid(self, device_uid, **kwargs):
        try:
            device = self._require_device(device_uid)
            employee = self._require_employee(device)
            body = self._body()
            rfid = (body.get('rfid') or body.get('tid') or '').strip()
            if not rfid:
                raise UserError('Vui lòng quét RFID của sản phẩm.')

            inspection_id = request.session.get(self.SESSION_INSPECTION)
            active_rfid = request.session.get(self.SESSION_RFID)

            # RFID lần 1: tạo/mở inspection, nạp lỗi lần trước nếu có.
            if not inspection_id:
                inspection, previous_result = SqcKioskContextService.start_inspection(
                    request.env, device, employee, rfid
                )
                request.session[self.SESSION_INSPECTION] = inspection.id
                request.session[self.SESSION_RFID] = rfid
                return self._response({
                    'ok': True,
                    'mode': 'start',
                    'locked': False,
                    'inspection': self._inspection_payload(inspection),
                    'previous_result': (
                        SqcKioskContextService.serialize_result(previous_result)
                        if previous_result else False
                    ),
                    'message': (
                        'Đã nạp các lỗi của đợt KCS trước để kiểm tra lại.'
                        if previous_result else 'Đã quét RFID. Bắt đầu KCS.'
                    ),
                })

            # RFID lần 2: phải trùng tag đã dùng để bắt đầu.
            if rfid != active_rfid:
                raise UserError('RFID kết thúc không trùng với RFID lúc bắt đầu.')

            _, inspection = self._inspection(device_uid)
            now = fields.Datetime.now()
            duration = (
                max(0, int((now - inspection.date_start).total_seconds()))
                if inspection.date_start else 0
            )
            min_seconds = request.env['t4.sqc.config'].get_int('kcs_min_seconds')
            if duration < min_seconds and not body.get('confirm_short_duration'):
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

            # Chốt bằng thời điểm quét RFID lần 2; các ô chưa tick được tính PASS.
            # Savepoint: lưu Result lỗi thì Inspection không bị kẹt ở 'done'.
            with request.env.cr.savepoint():
                inspection.action_finish_kiosk(
                    employee_user_id=employee.employee_id.user_id.id or False,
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
            return self._error_response(exc, where='RFID')

    @http.route('/api/kcs-kiosk/check/<int:check_id>', type='http',
                auth='public', methods=['POST'], csrf=False)
    def answer_check(self, check_id, **kwargs):
        try:
            body = self._body()
            employee, inspection = self._inspection(body.get('kiosk_uuid'))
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
                employee_user_id=employee.employee_id.user_id.id or False,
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
            employee, inspection = self._inspection()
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
                'employee_id': employee.employee_id.id,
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
            _, inspection = self._inspection()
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
                employee_user_id=inspection.inspector_id.id or False,
            )
            return self._response({
                'ok': True,
                'inspection': inspection._to_dict(),
                'message': 'Đã hoàn tất công đoạn hiện tại.',
            })
        except Exception as exc:
            return self._error_response(exc)

    @http.route('/api/kcs-kiosk/state/<string:device_uid>',
                type='http', auth='public', methods=['GET'], csrf=False)
    def state(self, device_uid, **kwargs):
        try:
            device = self._require_device(device_uid)
            employee = self._require_employee(device)
            inspection = self._active_inspection()
            if not inspection:
                return self._response({
                    'ok': True,
                    'employee': self._employee_payload(employee),
                    'inspection': False,
                    'locked': True,
                })
            return self._response({
                'ok': True,
                'employee': self._employee_payload(employee),
                'inspection': self._inspection_payload(inspection),
                'locked': False,
            })
        except Exception as exc:
            return self._error_response(exc, 401)

    @http.route('/api/kcs-kiosk/document-image/<string:device_uid>',
                type='http', auth='public', methods=['GET'], csrf=False)
    def document_image(self, device_uid, **kwargs):
        """
        Hình ảnh sản phẩm của Tài liệu KCS, làm canvas đánh dấu vị trí lỗi.

        Phục vụ bằng sudo cho đúng kiosk đã có người đăng nhập, vì user
        "public" của trang kiosk không đọc được t4.sqc.document.
        """
        try:
            device = self._require_device(device_uid)
            if not self._employee(device):
                return request.not_found()
            document = request.env['t4.sqc.document']
            inspection_id = request.session.get(self.SESSION_INSPECTION)
            if inspection_id:
                inspection = request.env['t4.sqc.inspection'].sudo().browse(
                    int(inspection_id)
                ).exists()
                if inspection.state == 'in_progress':
                    document = inspection.document_id
            if not document:
                document = device._resolve_document(device._find_plan())

            side = (kwargs.get('side') or 'front').strip().lower()
            if side not in ('front', 'back'):
                side = 'front'
            record, field_name = device._get_document_image_source(document, side)
            if not record:
                return request.not_found()
            data = base64.b64decode(record[field_name])
            return request.make_response(data, headers=[
                ('Content-Type', guess_mimetype(data, default='image/png')),
                ('Cache-Control', 'private, max-age=86400'),
            ])
        except Exception:
            return request.not_found()

    @http.route('/api/kcs-kiosk/history/<string:device_uid>',
                type='http', auth='public', methods=['GET'], csrf=False)
    def history(self, device_uid, **kwargs):
        try:
            device = self._require_device(device_uid)
            self._require_employee(device)
            return self._response(SqcKioskContextService.history(
                request.env, device, kwargs.get('q', ''),
            ))
        except Exception as exc:
            return self._error_response(exc, 401)

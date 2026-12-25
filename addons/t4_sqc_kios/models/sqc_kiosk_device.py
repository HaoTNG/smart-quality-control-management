import hashlib
import uuid
from collections import Counter
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError
from odoo.fields import Domain

OPERATIONAL_STATUSES = [
    ('in_stock', 'Tồn kho'),
    ('in_use', 'Đang sử dụng'),
    ('maintenance', 'Bảo trì'),
    ('broken', 'Hỏng'),
    ('retired', 'Ngừng hoạt động'),
    ('disabled', 'Vô hiệu hóa'),
]
OPERATIONAL_RANK = {
    'in_stock': 0, 'in_use': 1, 'maintenance': 2,
    'broken': 3, 'retired': 4, 'disabled': 5,
}
CONNECTION_STATUSES = [
    ('online', 'Online'),
    ('warning', 'Cảnh báo'),
    ('offline', 'Offline'),
    ('unknown', 'Chưa xác định'),
]
# Ngưỡng (phút) tính từ hoạt động kiosk gần nhất sau khi nhân viên đăng nhập.
ONLINE_MINUTES_PARAM = 't4_sqc_kios.connection_online_minutes'
OFFLINE_MINUTES_PARAM = 't4_sqc_kios.connection_offline_minutes'
DEFAULT_ONLINE_MINUTES = 6
DEFAULT_OFFLINE_MINUTES = 15


class SqcKioskDevice(models.Model):
    _name = 't4.sqc.kiosk.device'
    _description = 'KCS Kiosk Device'
    _order = 'name, id'

    name = fields.Char(string='Tên kiosk', required=True)
    device_uid = fields.Char(
        string='UUID',
        required=True,
        readonly=True,
        copy=False,
        index=True,
        default=lambda self: str(uuid.uuid4()),
        help='UUID định danh duy nhất của kiosk.',
    )
    backend_url = fields.Char(
        string='URL Backend',
        default=lambda self: self.env['ir.config_parameter'].sudo().get_param('web.base.url'),
    )
    rfid_gateway_url = fields.Char(
        string='URL RFID Gateway',
        default=lambda self: self.env['ir.config_parameter'].sudo().get_param(
            't4_sqc_kios.rfid_gateway_url',
            'http://127.0.0.1:8090',
        ),
        help=(
            'URL của FastAPI UHF RFID Gateway. Gateway phải chạy trên máy '
            'có đầu đọc RFID. Ví dụ http://127.0.0.1:8090 (t4_sqc_terminal/app, '
            'gateway phần cứng thật) hoặc http://127.0.0.1:8091 '
            '(t4_sqc_terminal/virtual_device, Mock Simulator dùng để test '
            'không cần phần cứng — xem docker/Dockerfile expose port 8091), '
            'hoặc http://rfid-gateway:8090 khi chạy Docker với tên service.'
        ),
    )
    auth_code = fields.Char(
        string='Mã xác thực',
        copy=False,
        readonly=True,
        help='Không còn sử dụng. Mã đăng ký chỉ được lưu dạng hash trong Enrollment Code.',
    )
    location = fields.Char(string='Vị trí')
    setup_state = fields.Selection(
        [('pending', 'Chưa kết nối'), ('connected', 'Connected'), ('failed', 'Failed')],
        string='Trạng thái setup',
        default='pending',
        required=True,
    )
    terminal_type = fields.Selection(
        [('kcs', 'KCS'), ('repair', 'Sửa chữa')], string='Loại terminal'
    )
    category_id = fields.Many2one(
        't4.sqc.kiosk.device.category',
        string='Danh mục thiết bị',
        ondelete='restrict',
        index=True,
        help='Nguồn category chính thức của thiết bị. terminal_type được giữ để tương thích ngược và tự đồng bộ theo field này.',
    )
    status = fields.Selection(
        [
            ('in_stock', 'Tồn kho'),
            ('in_use', 'Đang sử dụng'),
            ('maintenance', 'Bảo trì'),
            ('broken', 'Hỏng'),
            ('retired', 'Ngừng hoạt động'),
        ],
        string='Tình trạng thiết bị',
        default='in_stock',
        required=True,
        copy=False,
        help='Vòng đời tồn kho của thiết bị, độc lập với pairing_state (trạng thái kết nối/cấu hình).',
    )
    pairing_state = fields.Selection(
        [('unconfigured', 'Chờ cấu hình'), ('ready', 'Đã cấu hình'), ('disabled', 'Đã vô hiệu hóa')],
        string='Trạng thái cấu hình', required=True, default='unconfigured', copy=False,
    )
    # Trạng thái thiết bị phản ánh vòng đời tài sản; cấu hình, phiên nhân viên
    # và kết nối được theo dõi riêng, không làm thay đổi trạng thái tài sản.
    operational_status = fields.Selection(
        OPERATIONAL_STATUSES, string='Trạng thái thiết bị',
        compute='_compute_operational_status', store=True, index=True,
    )
    # Thứ tự trạng thái trong danh sách thiết bị.
    operational_rank = fields.Integer(compute='_compute_operational_status', store=True)
    connection_status = fields.Selection(
        CONNECTION_STATUSES, string='Trạng thái kết nối',
        compute='_compute_connection_status', search='_search_connection_status',
    )
    pairing_state_before_disable = fields.Selection(
        [('unconfigured', 'Chờ cấu hình'), ('ready', 'Đã cấu hình')],
        string='Trạng thái trước khi vô hiệu hóa', readonly=True, copy=False,
        help='Khôi phục trạng thái này khi kích hoạt lại terminal.',
    )
    terminal_token_hash = fields.Char(string='Hash terminal token', readonly=True, copy=False)
    paired_at = fields.Datetime(string='Kết nối lúc', readonly=True, copy=False)
    last_seen = fields.Datetime(
        string='Hoạt động cuối', readonly=True, copy=False,
        help='Lần hoạt động cuối của kiosk trong phiên nhân viên đã đăng nhập.',
    )
    token_last_used_at = fields.Datetime(
        string='Cookie dùng lần cuối', readonly=True, copy=False,
        help='Lần cuối trình duyệt của máy gửi cookie terminal hợp lệ (mở trang kiosk / '
             'heartbeat 5 phút/lần, kể cả khi chưa có nhân viên đăng nhập).',
    )
    retired_at = fields.Datetime(
        string='Ngừng hoạt động lúc', readonly=True, copy=False,
        help='Thời điểm thanh lý / ngừng hoạt động: cookie terminal và UUID cũ bị thu hồi, '
             'máy về trạng thái chưa setup.',
    )
    browser_info = fields.Text(string='Thông tin browser', readonly=True, copy=False)
    # Employee contract is provided by t4_sqc/main as t4.sqc.kiosk.employee.
    last_employee_id = fields.Many2one('t4.sqc.kiosk.employee', string='Nhân viên đăng nhập cuối', readonly=True, copy=False)
    session_ids = fields.One2many(
        't4.sqc.kiosk.device.session',
        'device_id',
        string='Lịch sử đăng nhập',
        context={'active_test': False},
        readonly=True,
    )
    current_session_id = fields.Many2one(
        't4.sqc.kiosk.device.session',
        string='Phiên hiện tại',
        compute='_compute_current_session',
    )
    current_employee_id = fields.Many2one(
        't4.sqc.kiosk.employee',
        string='Nhân viên đang sử dụng',
        compute='_compute_current_session',
    )
    log_count = fields.Integer(string='Lịch sử', compute='_compute_log_count')
    current_login_at = fields.Datetime(
        string='Đăng nhập lúc',
        compute='_compute_current_session',
    )

    # factory/line/location nằm trên thiết bị để xác định vị trí vật lý.
    # Kế hoạch KCS không lưu trên thiết bị: tìm theo thời gian + factory_id/line_id
    # lúc sử dụng (xem _find_plan).
    factory_id = fields.Many2one(
        'mrp.workcenter',
        string='Nhà xưởng',
        required=False,
        ondelete='restrict',
        domain="[('workcenter_type', '=', 'factory')]",
        help='Trạm làm việc đại diện cho Nhà xưởng, dùng để khớp với KCS Plan.',
    )
    line_id = fields.Many2one(
        'mrp.workcenter',
        string='Chuyền may',
        required=False,
        ondelete='restrict',
        domain="[('workcenter_type', '=', 'line')]",
        help='Trạm làm việc đại diện cho Chuyền may, dùng để khớp với KCS Plan.',
    )
    active = fields.Boolean(string='Đang hoạt động', default=True)

    def _compute_log_count(self):
        groups = self.env['t4.sqc.kiosk.device.log'].sudo()._read_group(
            [('device_id', 'in', self.ids)], ['device_id'], ['__count'],
        )
        counts = {device.id: count for device, count in groups}
        for record in self:
            record.log_count = counts.get(record.id, 0)

    def _compute_current_session(self):
        session_model = self.env['t4.sqc.kiosk.device.session'].sudo()
        threshold = session_model._expiry_threshold()
        for record in self:
            session = session_model.search([
                ('device_id', '=', record.id),
                ('active', '=', True),
            ], limit=1) if record.id else session_model
            if session and session._is_expired(threshold):
                session = session_model
            record.current_session_id = session
            record.current_employee_id = session.kcs_employee_id
            record.current_login_at = session.login_at

    # ------------------------------------------------------------
    # TRẠNG THÁI THIẾT BỊ (vòng đời tài sản, không phụ thuộc phiên đăng nhập)
    # ------------------------------------------------------------

    @api.depends('status', 'pairing_state')
    def _compute_operational_status(self):
        for record in self:
            record.operational_status = (
                'disabled' if record.pairing_state == 'disabled' else record.status
            )
            record.operational_rank = OPERATIONAL_RANK[record.operational_status]

    # ------------------------------------------------------------
    # TRẠNG THÁI KẾT NỐI (suy ra từ hoạt động trong phiên nhân viên)
    # ------------------------------------------------------------

    @api.model
    def _connection_thresholds(self):
        """(mốc Online, mốc Offline): hoạt động sau mốc Online là Online, trước
        mốc Offline là Offline, ở giữa là Cảnh báo."""
        icp = self.env['ir.config_parameter'].sudo()

        def minutes(key, default):
            try:
                value = int(icp.get_param(key) or default)
            except (TypeError, ValueError):
                return default
            return value if value > 0 else default

        online = minutes(ONLINE_MINUTES_PARAM, DEFAULT_ONLINE_MINUTES)
        offline = max(minutes(OFFLINE_MINUTES_PARAM, DEFAULT_OFFLINE_MINUTES), online)
        now = fields.Datetime.now()
        return now - timedelta(minutes=online), now - timedelta(minutes=offline)

    @api.depends('last_seen')
    def _compute_connection_status(self):
        online_after, offline_before = self._connection_thresholds()
        for record in self:
            if not record.last_seen:
                record.connection_status = 'unknown'
            elif record.last_seen >= online_after:
                record.connection_status = 'online'
            elif record.last_seen >= offline_before:
                record.connection_status = 'warning'
            else:
                record.connection_status = 'offline'

    @api.model
    def _connection_status_domain(self, value):
        online_after, offline_before = self._connection_thresholds()
        if value == 'unknown':
            return [('last_seen', '=', False)]
        if value == 'online':
            return [('last_seen', '>=', online_after)]
        if value == 'warning':
            return [('last_seen', '<', online_after), ('last_seen', '>=', offline_before)]
        if value == 'offline':
            return [('last_seen', '<', offline_before)]
        return [('id', '=', False)]

    def _search_connection_status(self, operator, value):
        if operator != 'in':
            return NotImplemented
        return Domain.OR(Domain(self._connection_status_domain(item)) for item in value)

    # ------------------------------------------------------------
    # DANH SÁCH GỘP NHÓM (Trạng thái thiết bị)
    # ------------------------------------------------------------

    def _open_groups(self, *, auto_unfold, **kwargs):
        """List expand="1" của web chỉ mở nhóm cấp 1, nhóm con luôn đóng. Màn hình
        Trạng thái thiết bị (context sqc_kiosk_unfold_subgroups) mở sẵn mọi cấp để
        thấy ngay Xưởng › Chuyền › máy; nhóm người dùng tự đóng vẫn giữ đóng."""
        if self.env.context.get('sqc_kiosk_unfold_subgroups'):
            auto_unfold = True
        return super()._open_groups(auto_unfold=auto_unfold, **kwargs)

    @staticmethod
    def hash_secret(value):
        return hashlib.sha256((value or '').encode('utf-8')).hexdigest()

    # Danh mục mặc định cho từng loại màn hình khi chỉ biết terminal_type.
    _TERMINAL_TYPE_TO_CATEGORY_CODE = {'kcs': 'KCS', 'repair': 'SC'}

    def _sync_category_and_terminal_type(self, vals):
        """Giữ category_id (nguồn chính thức) và terminal_type (tương thích ngược)
        luôn khớp nhau, bất kể phía nào được ghi trước. Loại màn hình lấy từ
        "Loại màn hình" của danh mục, nên danh mục thêm mới cũng dùng được."""
        vals = dict(vals)
        Category = self.env['t4.sqc.kiosk.device.category'].sudo().with_context(active_test=False)
        if vals.get('category_id'):
            category = Category.browse(vals['category_id'])
            if category.terminal_type:
                vals['terminal_type'] = category.terminal_type
        elif vals.get('terminal_type'):
            terminal_type = vals['terminal_type']
            category = Category.search(
                [('code', '=', self._TERMINAL_TYPE_TO_CATEGORY_CODE.get(terminal_type))], limit=1,
            ) or Category.search([('terminal_type', '=', terminal_type)], limit=1)
            if category:
                vals['category_id'] = category.id
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [self._sync_category_and_terminal_type(vals) for vals in vals_list]
        # Mọi thiết bị active đều chiếm một suất của danh mục: kiểm tra ngay tại
        # backend, kể cả khi tạo tay trên Backend chứ không riêng enrollment.
        self.env['t4.sqc.kiosk.device.category']._reserve_capacity(Counter(
            vals['category_id'] for vals in vals_list
            if vals.get('category_id') and vals.get('active', True)
        ))
        devices = super().create(vals_list)
        self.env['t4.sqc.kiosk.device.log']._log(
            devices, 'registered', note=self.env.context.get('sqc_kiosk_log_note'),
        )
        return devices

    # Thanh lý / ngừng hoạt động trả máy về lúc chưa setup: thu hồi cookie
    # terminal + UUID (trình duyệt cũ rơi về /sqc-kiosk/connect như máy chưa
    # đăng ký), xóa Xưởng/Chuyền/Vị trí. Vị trí cũ còn trong Lịch sử thiết bị.
    def _retire_vals(self):
        return {
            'terminal_token_hash': False,
            'device_uid': str(uuid.uuid4()),
            'pairing_state': 'unconfigured',
            'pairing_state_before_disable': False,
            'factory_id': False,
            'line_id': False,
            'location': False,
            'retired_at': fields.Datetime.now(),
        }

    def write(self, vals):
        retiring = vals.get('status') == 'retired'
        if retiring:
            if len(self) > 1:
                for record in self:
                    record.write(vals)
                return True
            vals = dict(vals, terminal_token_hash=False)
            if self.status != 'retired':
                vals.update(self._retire_vals())
        setup_fields = {
            'name',
            'backend_url',
            'rfid_gateway_url',
            'location',
            'factory_id',
            'line_id',
        }
        if not retiring and setup_fields.intersection(vals) and any(
            record.pairing_state != 'unconfigured' for record in self
        ):
            raise UserError(
                'Thiết bị đã cấu hình nên thông tin thiết bị đang bị khóa. '
                'Hãy dùng "Đưa về chờ cấu hình" trước khi thay đổi.'
            )
        if vals.get('active'):
            # Bỏ lưu trữ = lấy lại một suất của danh mục.
            self.env['t4.sqc.kiosk.device.category']._reserve_capacity(Counter(
                record.category_id.id for record in self
                if not record.active and record.category_id
            ))
        if 'category_id' in vals or 'terminal_type' in vals:
            if any(record.id for record in self):
                raise ValidationError(
                    'Danh mục thiết bị và Loại terminal được cố định khi đăng ký '
                    'thiết bị, không thể thay đổi sau đó vì mỗi terminal đại diện '
                    'cho một thiết bị vật lý khác nhau.'
                )
            vals = self._sync_category_and_terminal_type(vals)
        tracked = self._LOG_TRACKED_FIELDS.intersection(vals)
        before = {
            record.id: {name: record[name] for name in tracked} for record in self
        } if tracked else {}
        res = super().write(vals)
        if before:
            self._log_changes(before)
        if vals.get('status') and vals['status'] != 'in_use':
            self._open_sessions().action_close('device_unavailable')
        return res

    _LOG_TRACKED_FIELDS = {
        'status', 'pairing_state', 'active', 'factory_id', 'line_id',
        'terminal_token_hash', 'device_uid',
    }
    _STATUS_EVENTS = {
        'in_use': 'in_use', 'in_stock': 'in_stock', 'maintenance': 'maintenance',
        'broken': 'broken', 'retired': 'retired',
    }

    def _log_changes(self, before):
        """Ghi Lịch sử thiết bị cho các thay đổi status / setup / lưu trữ / vị trí."""
        Log = self.env['t4.sqc.kiosk.device.log']
        employee = self.env.context.get('sqc_kiosk_log_employee')
        for record in self:
            old = before.get(record.id, {})
            events = []
            retired_now = 'status' in old and old['status'] != 'retired' and record.status == 'retired'
            # Thanh lý tự đưa về chờ cấu hình: không ghi thêm sự kiện cấu hình.
            if retired_now:
                old.pop('pairing_state', None)
            if 'pairing_state' in old and old['pairing_state'] != record.pairing_state:
                if record.pairing_state == 'disabled':
                    events.append(('disabled', False))
                elif old['pairing_state'] == 'disabled':
                    events.append(('enabled', False))
                else:
                    events.append((record.pairing_state, False))
            if 'status' in old and old['status'] != record.status:
                # "Đưa về chờ cấu hình" tự trả máy về kho: không ghi trùng.
                if not (events and events[-1][0] == 'unconfigured' and record.status == 'in_stock'):
                    labels = dict(self._fields['status'].selection)
                    note = '%s → %s' % (labels.get(old['status'], ''), labels.get(record.status, ''))
                    reason = retired_now and self.env.context.get('sqc_kiosk_retire_reason')
                    if reason:
                        note = '%s. Lý do: %s' % (note, reason)
                    events.append((self._STATUS_EVENTS[record.status], note))
            revoked = []
            if old.get('terminal_token_hash') and not record.terminal_token_hash:
                revoked.append('cookie terminal')
            if old.get('device_uid') and old['device_uid'] != record.device_uid:
                revoked.append('UUID %s' % old['device_uid'])
            if revoked:
                events.append((
                    'credential_revoked',
                    'Thanh lý: thu hồi %s; máy về trạng thái chưa setup.' % ', '.join(revoked),
                ))
            if 'active' in old and old['active'] != record.active:
                events.append(('unarchived' if record.active else 'archived', False))
            moved = [
                name for name in ('factory_id', 'line_id')
                if name in old and old[name] != record[name]
            ]
            if moved:
                def where(factory, line):
                    return ' › '.join(filter(None, [factory.display_name, line.display_name])) or '—'
                old_factory = old.get('factory_id', record.factory_id)
                old_line = old.get('line_id', record.line_id)
                events.append(('location', '%s → %s' % (
                    where(old_factory, old_line), where(record.factory_id, record.line_id),
                )))
            for event, note in events:
                Log._log(record, event, note=note, employee=employee)

    def action_view_logs(self):
        self.ensure_one()
        return {
            'name': 'Lịch sử thiết bị - %s' % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 't4.sqc.kiosk.device.log',
            'view_mode': 'list',
            'domain': [('device_id', '=', self.id)],
            'context': {'create': False},
        }

    # Máy phải được cấu hình và bàn giao trước khi được dùng để đăng nhập kiosk.
    USABLE_STATUSES = ('in_use',)

    def _check_configured(self):
        """Máy chưa setup chỉ được xác nhận cấu hình khi vẫn ở Tồn kho."""
        unconfigured = self.filtered(lambda record: record.pairing_state == 'unconfigured')
        if unconfigured:
            raise ValidationError(
                'Thiết bị %s chưa setup. Hãy "Xác nhận đã cấu hình" trước.'
                % ', '.join(unconfigured.mapped('name'))
            )

    def _set_status(self, status):
        self._check_not_retired()
        self._check_configured()
        self.write({'status': status})
        return True

    def action_put_in_use(self):
        not_ready = self.filtered(lambda record: record.pairing_state != 'ready')
        if not_ready:
            raise ValidationError(
                'Thiết bị %s chưa setup xong. Hãy "Xác nhận đã cấu hình" trước.'
                % ', '.join(not_ready.mapped('name'))
            )
        return self._set_status('in_use')

    def action_set_maintenance(self):
        return self._set_status('maintenance')

    def action_set_broken(self):
        return self._set_status('broken')

    def action_retire(self):
        # Có thể thanh lý cả thiết bị đã đăng ký nhưng chưa từng cấu hình.
        # write() thu hồi cookie + UUID, đóng phiên và đưa máy về chưa setup.
        self.filtered(lambda record: record.status != 'retired').write({'status': 'retired'})
        return True

    def action_open_retire_wizard(self):
        self.ensure_one()
        return self.env['t4.sqc.kiosk.device.retire.wizard'].create({
            'device_id': self.id,
        }).action_open()

    def action_return_to_stock(self):
        # Giữ nguyên cấu hình, Xưởng/Chuyền và gateway: máy thành dự phòng.
        return self._set_status('in_stock')

    # Màn hình chặn trên kiosk theo từng trạng thái (code -> tiêu đề, lời nhắn, tông màu).
    KIOSK_BLOCKS = {
        'disabled': (
            'Máy đã bị vô hiệu hóa',
            'Quản trị viên đã khóa terminal này. Liên hệ quản trị viên để kích hoạt lại.',
            'danger',
        ),
        'maintenance': (
            'Máy đang bảo trì',
            'Thiết bị đang được bảo trì, tạm ngừng làm KCS. Liên hệ quản trị viên khi bảo trì xong.',
            'warning',
        ),
        'broken': (
            'Máy đang báo hỏng',
            'Thiết bị đã được đánh dấu Hỏng. Liên hệ bộ phận kỹ thuật để kiểm tra, sửa chữa.',
            'danger',
        ),
        'retired': (
            'Máy đã ngừng hoạt động',
            'Thiết bị đã được thanh lý / ngừng hoạt động và không còn dùng được.',
            'danger',
        ),
        'unconfigured': (
            'Máy chưa được setup',
            'Quản trị viên cần nhập Nhà xưởng, Chuyền và Xác nhận đã cấu hình cho máy này.',
            'info',
        ),
        'in_stock': (
            'Máy chưa được bàn giao',
            'Máy đang ở Tồn kho. Quản trị viên cần Bàn giao / Đưa vào sử dụng trước khi đăng nhập.',
            'info',
        ),
    }

    def _kiosk_block(self):
        """Lý do máy không được chạy màn hình KCS: dict(code, title, message,
        tone), hoặc False khi máy dùng được (Đã cấu hình + Đang sử dụng)."""
        self.ensure_one()
        if self.status == 'retired':
            code = 'retired'
        elif self.pairing_state == 'disabled':
            code = 'disabled'
        elif self.pairing_state != 'ready':
            code = 'unconfigured'
        elif self.status in self.USABLE_STATUSES:
            return False
        else:
            code = self.status
        title, message, tone = self.KIOSK_BLOCKS[code]
        return {'code': code, 'title': title, 'message': message, 'tone': tone}

    def _check_usable(self):
        """Chặn đăng nhập kiosk nếu máy không ở trạng thái dùng được."""
        block = self._kiosk_block()
        if block:
            raise UserError('%s: %s' % (block['title'], block['message']))

    def _check_not_retired(self):
        retired = self.filtered(lambda record: record.status == 'retired')
        if retired:
            raise UserError(
                'Thiết bị %s đã ngừng hoạt động / thanh lý, không thể cấu hình hay sử dụng lại. '
                'Đăng ký máy bằng mã đăng ký mới nếu muốn dùng lại.'
                % ', '.join(retired.mapped('name'))
            )

    def _find_plan(self):
        """Kế hoạch KCS đang thực hiện của thiết bị này.

        Lấy theo thời gian: kế hoạch đang thực hiện có khoảng
        date_start..date_end chứa thời điểm hiện tại, trên đúng Nhà xưởng/Chuyền
        của thiết bị. Phải ra đúng một kế hoạch, nhiều hơn là lỗi cấu hình.
        """
        self.ensure_one()
        Plan = self.env['t4.sqc.plan'].sudo()
        now = fields.Datetime.now()

        domain = [
            ('state', '=', 'in_progress'),
            ('date_start', '<=', now),
            '|',
            ('date_end', '=', False),
            ('date_end', '>=', now),
        ]
        if self.line_id:
            domain.append(('line_id', '=', self.line_id.id))
        if self.factory_id:
            domain.append(('factory_id', '=', self.factory_id.id))

        plans = Plan.search(domain, order='date_start desc, id desc')
        if not plans:
            raise UserError(
                _('Không tìm thấy Kế hoạch KCS đang thực hiện cho thiết bị "%s".')
                % self.name
            )
        if len(plans) > 1:
            raise UserError(
                _('Thiết bị "%(device)s" đang khớp với nhiều Kế hoạch KCS cùng thời gian: '
                  '%(plans)s. Hãy chỉnh thời gian các kế hoạch trên Chuyền để không '
                  'chồng lên nhau.')
                % {
                    'device': self.name,
                    'plans': ', '.join(plans.mapped('display_name')),
                }
            )
        return plans

    def _resolve_product(self, plan):
        """Resolve the concrete product variant used by the Kiosk inspection."""
        self.ensure_one()
        product = plan.product_id
        if not product:
            variants = plan.product_tmpl_id.product_variant_ids
            if len(variants) == 1:
                product = variants[0]
        if not product:
            raise UserError(
                _('Kế hoạch KCS "%s" chưa xác định được Variant sản phẩm.')
                % plan.display_name
            )
        return product

    def _resolve_document(self, plan):
        document = plan.document_id or plan._find_kcs_document()
        if not document:
            raise UserError(
                _('Kế hoạch KCS "%s" chưa có Tài liệu KCS phù hợp.')
                % plan.display_name
            )
        return document

    def get_runtime_context(self):
        """Resolve Kiosk -> Plan -> Product -> Document.

        Kiosk không còn phụ thuộc cấu hình Công đoạn. Danh sách lỗi được
        tạo từ toàn bộ lỗi đang sử dụng trong hệ thống khi bắt đầu một lượt KCS.
        """
        self.ensure_one()
        if not self.active:
            raise UserError(_('Thiết bị Kiosk này đang bị khóa.'))

        plan = self._find_plan()
        product = self._resolve_product(plan)
        document = self._resolve_document(plan)

        # Ảnh canvas được phục vụ qua route riêng của kiosk: user "public" của
        # kiosk không có quyền đọc t4.sqc.document nên /web/image/... chỉ trả
        # về ảnh placeholder.
        def image_url(side):
            record, _field = self._get_document_image_source(document, side)
            if not record:
                return False
            # Cache-buster: ghép model + id vì write_date chỉ chính xác tới giây,
            # hai tài liệu nạp cùng lúc sẽ trùng version và trình duyệt trả nhầm
            # ảnh cache.
            write_date = (
                record.write_date.strftime('%Y%m%d%H%M%S')
                if record.write_date else '0'
            )
            return '/api/kcs-kiosk/document-image/%s?side=%s&v=%s-%s-%s' % (
                self.device_uid, side, record._name, record.id, write_date,
            )

        front_url = image_url('front')
        back_url = image_url('back')

        return {
            'kcs_min_seconds': self.env['t4.sqc.config'].get_int('kcs_min_seconds'),
            'kiosk': {
                'id': self.id,
                'name': self.name,
                'uuid': self.device_uid,
                'factory': self.factory_id.display_name if self.factory_id else (
                    plan.factory_id.display_name if plan.factory_id else ''
                ),
                'line': self.line_id.display_name if self.line_id else (
                    plan.line_id.display_name if plan.line_id else ''
                ),
                'location': self.location or '',
                # Terminal đăng ký bằng mã luôn đã kết nối backend; mức sẵn
                # sàng nằm ở pairing_state.
                'setup_state': 'connected',
                'pairing_state': self.pairing_state,
            },
            'plan': {
                'id': plan.id,
                'name': plan.name,
                'factory': plan.factory_id.display_name if plan.factory_id else '',
                'line': plan.line_id.display_name if plan.line_id else '',
                'date_start': fields.Datetime.to_string(plan.date_start) if plan.date_start else False,
                'date_end': fields.Datetime.to_string(plan.date_end) if plan.date_end else False,
                'state': plan.state,
            },
            'product': {
                'template_id': plan.product_tmpl_id.id,
                'template_name': plan.product_tmpl_id.display_name,
                'variant_id': product.id,
                'variant_name': product.display_name,
                'sku': product.sku or plan.product_tmpl_id.sku or '',
            },
            'document': {
                'id': document.id,
                'name': document.display_name,
                'line_count': len(document.line_ids),
                'image_url': front_url,
                'image_url_front': front_url,
                'image_url_back': back_url,
            },
            'documents': [{
                'id': document.id,
                'name': document.display_name,
                'variant_id': document.product_id.id if document.product_id else False,
                'line_count': len(document.line_ids),
                'image_url': front_url,
                'image_url_front': front_url,
                'image_url_back': back_url,
            }],
            'checks': [],
        }

    def _get_document_image_source(self, document, side='front'):
        """
        Nguồn ảnh sản phẩm làm canvas đánh dấu lỗi: (record, tên field).

        Mặt trước: Hình ảnh sản phẩm của tài liệu -> của tài liệu Product
        (khi tài liệu Variant chưa có ảnh) -> ảnh đính kèm của tài liệu.
        Mặt sau: chỉ lấy product_image_back, không có thì trả về rỗng.
        """
        self.ensure_one()
        documents = document
        if document.product_id:
            documents |= self.env['t4.sqc.document'].sudo().search([
                ('active', '=', True),
                ('product_tmpl_id', '=', document.product_tmpl_id.id),
                ('product_id', '=', False),
            ], order='id desc', limit=1)
        if side == 'back':
            for candidate in documents:
                if candidate.product_image_back:
                    return candidate, 'product_image_back'
            return self.env['t4.sqc.document'], False
        for candidate in documents:
            if candidate.product_image:
                return candidate, 'product_image'
        for candidate in documents:
            attachment = candidate.attachment_ids.filtered(
                lambda item: (item.mimetype or '').startswith('image/')
            )[:1]
            if attachment:
                return attachment, 'datas'
        return self.env['t4.sqc.document'], False

    def action_mark_ready(self):
        self.ensure_one()
        self._check_not_retired()
        missing = []
        for field_name, label in (
            ('terminal_type', 'loại terminal'),
            ('factory_id', 'nhà xưởng'),
            ('line_id', 'chuyền'),
        ):
            if not self[field_name]:
                missing.append(label)
        if missing:
            raise ValidationError('Vui lòng nhập: %s.' % ', '.join(missing))
        # Cấu hình kỹ thuật không thay đổi tình trạng tài sản. Thiết bị ở kho
        # vẫn ở kho cho tới khi quản lý chủ động đưa vào sử dụng.
        self.write({
            'pairing_state': 'ready',
            'setup_state': 'connected',
        })

    def action_mark_unconfigured(self):
        # Cần setup lại thì máy rời chuyền: về Tồn kho, đóng phiên đang mở.
        self._check_not_retired()
        self.write({'pairing_state': 'unconfigured', 'status': 'in_stock'})
        self._open_sessions().action_close('device_unavailable')
        return True

    def _open_sessions(self):
        return self.env['t4.sqc.kiosk.device.session'].sudo().search([
            ('device_id', 'in', self.ids),
            ('active', '=', True),
        ])

    def action_force_logout(self):
        self._open_sessions().action_force_logout()
        return True

    def action_disable_terminal(self):
        """Khóa tạm terminal: GIỮ cookie (terminal_token_hash) để kích hoạt lại
        là máy chạy tiếp, không phải đăng ký lại bằng mã mới."""
        self._check_configured()
        for record in self.filtered(lambda r: r.pairing_state != 'disabled'):
            record.write({
                'pairing_state_before_disable': record.pairing_state,
                'pairing_state': 'disabled',
            })
        self._open_sessions().action_close('device_disabled')
        return True

    def action_enable_terminal(self):
        for record in self.filtered(lambda r: r.active and r.pairing_state == 'disabled'):
            state = record.pairing_state_before_disable or 'unconfigured'
            # Setup bị xóa bớt trong lúc khóa thì phải cấu hình lại.
            if state == 'ready' and not (record.terminal_type and record.factory_id and record.line_id):
                state = 'unconfigured'
            record.write({
                'pairing_state': state,
                'pairing_state_before_disable': False,
            })
        return True

    _device_uid_uniq = models.Constraint(
        'unique(device_uid)',
        'UUID kiosk phải là duy nhất.',
    )

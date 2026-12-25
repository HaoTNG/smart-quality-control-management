from uuid import uuid4

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError

from .qsc_document import normalize_sqc_location


class T4SqcKiosk(models.Model):
    _name = 't4.sqc.kiosk'
    _description = 'Thiết bị Kiosk KCS'
    _order = 'name, id'

    name = fields.Char(
        string='Tên thiết bị',
        required=True,
        default='Kiosk KCS',
    )
    uuid = fields.Char(
        string='UUID',
        required=True,
        copy=False,
        readonly=True,
        index=True,
        default=lambda self: str(uuid4()),
    )
    active = fields.Boolean(string='Đang sử dụng', default=True)

    device_token = fields.Char(
        string='Device Token',
        copy=False,
        index=True,
        help='Token do Terminal cấp cho kiosk.',
    )
    device_token_hash = fields.Char(
        string='Hash Device Token',
        copy=False,
        index=True,
        help='SHA-256 hash của device token.',
    )
    token_expires_at = fields.Datetime(
        string='Token hết hạn lúc',
        copy=False,
        help='Thời điểm token thiết bị hết hạn.',
    )
    last_seen = fields.Datetime(
        string='Lần cuối hoạt động',
        copy=False,
    )
    failed_login_count = fields.Integer(
        string='Số lần đăng nhập sai',
        default=0,
        copy=False,
    )
    login_locked_until = fields.Datetime(
        string='Khóa đăng nhập đến',
        copy=False,
    )

    factory_id = fields.Many2one(
        'mrp.workcenter',
        string='Nhà xưởng',
        domain="[('workcenter_type', '=', 'factory')]",
        ondelete='restrict',
        index=True,
    )
    line_id = fields.Many2one(
        'mrp.workcenter',
        string='Chuyền',
        domain="[('workcenter_type', '=', 'line')]",
        ondelete='restrict',
        index=True,
    )

    @api.onchange('line_id')
    def _onchange_line_id(self):
        """Khi chọn Chuyền, tự động điền Nhà xưởng trực thuộc nếu có."""
        for record in self:
            if record.line_id and record.line_id.parent_id:
                record.factory_id = record.line_id.parent_id

    @api.onchange('factory_id')
    def _onchange_factory_id(self):
        """Khi đổi Nhà xưởng, nếu Chuyền hiện tại không thuộc Nhà xưởng mới thì reset."""
        for record in self:
            if record.factory_id and record.line_id and record.line_id.parent_id and record.line_id.parent_id != record.factory_id:
                record.line_id = False

    @api.constrains('factory_id', 'line_id')
    def _check_factory_line_consistency(self):
        """Kiểm tra Chuyền phải thuộc đúng Nhà xưởng đã chọn."""
        for record in self:
            if record.factory_id and record.line_id and record.line_id.parent_id:
                if record.line_id.parent_id != record.factory_id:
                    raise ValidationError(
                        _('Chuyền "%s" không thuộc Nhà xưởng "%s" (thuộc Nhà xưởng "%s")!')
                        % (record.line_id.name, record.factory_id.name, record.line_id.parent_id.name)
                    )

    location = fields.Char(
        string='Vị trí',
        help='Vị trí vật lý của thiết bị Kiosk.',
    )
    plan_id = fields.Many2one(
        't4.sqc.plan',
        string='Kế hoạch KCS',
        ondelete='restrict',
        index=True,
    )

    url = fields.Char(
        string='URL Kiosk',
        compute='_compute_url',
    )

    _sql_constraints = [
        ('uuid_uniq', 'unique(uuid)', 'UUID thiết bị phải là duy nhất.'),
    ]

    @api.depends('uuid')
    def _compute_url(self):
        base_url = self.env['ir.config_parameter'].sudo().get_param(
            'web.base.url',
            default='http://localhost:8069',
        )
        for record in self:
            record.url = '%s/kcs-kiosk/%s' % (base_url.rstrip('/'), record.uuid)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('uuid'):
                vals['uuid'] = str(uuid4())
            if vals.get('device_token') and not vals.get('device_token_hash'):
                import hashlib
                vals['device_token_hash'] = hashlib.sha256(vals['device_token'].encode('utf-8')).hexdigest()
            if vals.get('line_id') and not vals.get('factory_id'):
                line_wc = self.env['mrp.workcenter'].browse(vals['line_id'])
                if line_wc.parent_id:
                    vals['factory_id'] = line_wc.parent_id.id
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('line_id') and not vals.get('factory_id'):
            line_wc = self.env['mrp.workcenter'].browse(vals['line_id'])
            if line_wc.parent_id:
                vals['factory_id'] = line_wc.parent_id.id
        return super().write(vals)

    def set_device_token(self, token, expires_at=None):
        import hashlib
        token_hash = hashlib.sha256((token or '').encode('utf-8')).hexdigest() if token else False
        self.write({
            'device_token': token,
            'device_token_hash': token_hash,
            'token_expires_at': expires_at,
        })

    def verify_device_token(self, token):
        import hmac
        if not token:
            return False
        clean_token = str(token).strip()
        # device_token thực chất chính là uuid của thiết bị
        if self.uuid and hmac.compare_digest(self.uuid.strip(), clean_token):
            return True
        if self.device_token and hmac.compare_digest(self.device_token.strip(), clean_token):
            return True
        return False

    def _find_plan(self):
        """Lấy kế hoạch mà UUID này được phép sử dụng.

        Ưu tiên kế hoạch gắn trực tiếp vào thiết bị.
        Nếu chưa gắn, tìm kế hoạch đang chạy theo chuyền/nhà xưởng/thời gian.
        """
        self.ensure_one()
        Plan = self.env['t4.sqc.plan'].sudo()
        now = fields.Datetime.now()

        if self.plan_id:
            plan = self.plan_id
            if plan.state != 'in_progress':
                raise UserError(
                    _('Kế hoạch KCS "%s" của thiết bị chưa ở trạng thái Đang thực hiện.')
                    % plan.display_name
                )
            if plan.date_start and plan.date_start > now:
                raise UserError(_('Kế hoạch KCS chưa đến thời gian bắt đầu.'))
            if plan.date_end and plan.date_end < now:
                raise UserError(_('Kế hoạch KCS đã hết thời gian.'))
            if self.line_id and plan.line_id and plan.line_id != self.line_id:
                raise UserError(_('Kế hoạch KCS không thuộc Chuyền của thiết bị.'))
            if self.factory_id and plan.factory_id and plan.factory_id != self.factory_id:
                raise UserError(_('Kế hoạch KCS không thuộc Nhà xưởng của thiết bị.'))
            return plan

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

        plan = Plan.search(domain, order='date_start desc, id desc', limit=1)
        if not plan:
            raise UserError(
                _('Không tìm thấy Kế hoạch KCS đang thực hiện cho thiết bị UUID %s.')
                % self.uuid
            )
        return plan

    def action_open_kiosk(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'url': self.url,
            'target': 'new',
        }

    def get_runtime_context(self):
        """Context đầy đủ của UUID; frontend chỉ dùng dữ liệu này để chạy KCS,
        không hiển thị phần thông tin thiết bị/kế hoạch theo yêu cầu UI."""
        self.ensure_one()
        if not self.active:
            raise UserError(_('Thiết bị Kiosk này đang bị khóa.'))

        plan = self._find_plan()
        document = plan.document_id or plan._find_kcs_document()
        if not document:
            raise UserError(
                _('Kế hoạch "%s" chưa có Tài liệu KCS phù hợp.') % plan.display_name
            )

        product = plan.product_id
        if not product:
            variants = plan.product_tmpl_id.product_variant_ids
            if len(variants) == 1:
                product = variants
            else:
                raise UserError(
                    _('Kế hoạch "%s" chưa chọn Biến thể sản phẩm cụ thể.')
                    % plan.display_name
                )

        # Không còn công đoạn: trả về toàn bộ lỗi đang sử dụng trong hệ thống.
        defects = self.env['sqc.defect.type'].sudo().search(
            [('active', '=', True)],
            order='category_id, sequence, code, id',
        )
        lines_by_defect = {}
        for line in document.line_ids.sorted(lambda l: (l.sequence, l.id)):
            lines_by_defect.setdefault(line.defect_id.id, line)
        checks = []
        for defect in defects:
            line = lines_by_defect.get(defect.id)
            checks.append({
                'id': line.id if line else False,
                'defect_id': defect.id,
                'code': defect.code,
                'name': defect.name,
                'category': defect.category_id.display_name if defect.category_id else '',
                'severity': defect.severity_id.display_name if defect.severity_id else '',
                'location': (line.location or '') if line else '',
                'location_code': normalize_sqc_location(line.location) if line else '',
                'instruction': (line.instruction_text or '') if line else '',
            })
        phases = [{
            'id': False,
            'name': 'KCS',
            'code': 'KCS-TONG',
            'sequence': 1,
            'checks': checks,
        }]

        return {
            'kiosk': {
                'id': self.id,
                'uuid': self.uuid,
                'name': self.name,
                'factory': self.factory_id.display_name if self.factory_id else '',
                'line': self.line_id.display_name if self.line_id else '',
                'location': self.location or '',
            },
            'plan': {
                'id': plan.id,
                'name': plan.name,
                'date_start': fields.Datetime.to_string(plan.date_start),
                'date_end': fields.Datetime.to_string(plan.date_end),
            },
            'product': {
                'template_id': plan.product_tmpl_id.id,
                'template_name': plan.product_tmpl_id.display_name,
                'variant_id': product.id,
                'variant_name': product.display_name,
            },
            'document': {
                'id': document.id,
                'name': document.display_name,
                'has_image_front': bool(document.product_image),
                'has_image_back': bool(document.product_image_back),
            },
            'phases': phases,
        }


class T4SqcKioskEmployee(models.Model):
    _name = 't4.sqc.kiosk.employee'
    _description = 'Nhân viên đăng nhập Kiosk KCS'
    _order = 'employee_id, id'

    employee_id = fields.Many2one(
        'hr.employee',
        string='Nhân viên',
        required=True,
        ondelete='cascade',
        index=True,
    )
    code = fields.Char(
        string='Mã nhân viên Kiosk',
        required=True,
        copy=False,
        index=True,
    )
    password = fields.Char(
        string='Mật khẩu Kiosk',
        required=True,
        copy=False,
    )
    face_code = fields.Char(
        string='Mã khuôn mặt',
        index=True,
        copy=False,
        help='Mã nhận diện khuôn mặt của nhân viên (chuỗi định danh).',
    )
    active = fields.Boolean(string='Đang sử dụng', default=True)

    _sql_constraints = [
        ('code_uniq', 'unique(code)', 'Mã nhân viên Kiosk đã tồn tại.'),
    ]

    @api.constrains('employee_id')
    def _check_employee_user(self):
        for record in self:
            if not record.employee_id.user_id:
                raise ValidationError(
                    _('Nhân viên "%s" phải được liên kết với một Người dùng Odoo '
                      'để ghi nhận người kiểm tra.') % record.employee_id.display_name
                )

    @api.model
    def authenticate(self, code, password):
        code = (code or '').strip()
        password = password or ''
        if not code or not password:
            raise UserError(_('Vui lòng nhập Mã nhân viên và Mật khẩu.'))

        credential = self.sudo().search([
            ('code', '=', code),
            ('active', '=', True),
            ('employee_id.active', '=', True),
        ], limit=1)
        if not credential or credential.password != password:
            raise UserError(_('Mã nhân viên hoặc Mật khẩu không đúng.'))
        if not credential.employee_id.user_id:
            raise UserError(
                _('Nhân viên "%s" chưa được liên kết Người dùng Odoo.')
                % credential.employee_id.display_name
            )
        return credential


class T4SqcKioskSession(models.Model):
    _name = 't4.sqc.kiosk.session'
    _description = 'Phiên làm việc Kiosk KCS'
    _order = 'login_time desc, id desc'

    token = fields.Char(
        string='Employee Token',
        required=True,
        index=True,
        copy=False,
    )
    token_hash = fields.Char(
        string='Hash Employee Token',
        index=True,
        copy=False,
    )
    device_uid = fields.Char(
        string='Device UID',
        required=True,
        index=True,
    )
    kiosk_id = fields.Many2one(
        't4.sqc.kiosk',
        string='Kiosk',
        ondelete='set null',
        index=True,
    )
    employee_id = fields.Many2one(
        'hr.employee',
        string='Nhân viên',
        required=True,
        ondelete='cascade',
        index=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='Người dùng Odoo',
        related='employee_id.user_id',
        store=True,
        index=True,
    )
    login_time = fields.Datetime(
        string='Thời điểm đăng nhập',
        default=fields.Datetime.now,
        required=True,
    )
    expires_at = fields.Datetime(
        string='Hết hạn lúc',
        required=True,
        index=True,
    )
    revoked = fields.Boolean(
        string='Đã thu hồi',
        default=False,
        index=True,
    )
    revoked_at = fields.Datetime(
        string='Thu hồi lúc',
        copy=False,
    )
    last_activity = fields.Datetime(
        string='Hoạt động cuối',
        default=fields.Datetime.now,
    )

    @api.model
    def create_session(self, device_uid, employee, duration_seconds=28800, kiosk=None):
        import secrets
        import hashlib
        from datetime import timedelta
        now = fields.Datetime.now()
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode('utf-8')).hexdigest()
        expires_at = now + timedelta(seconds=duration_seconds)
        session = self.sudo().create({
            'token': token,
            'token_hash': token_hash,
            'device_uid': device_uid,
            'kiosk_id': kiosk.id if kiosk else False,
            'employee_id': employee.id,
            'login_time': now,
            'expires_at': expires_at,
            'last_activity': now,
            'revoked': False,
        })
        return token, duration_seconds, session

    @api.model
    def validate_token(self, device_uid, token):
        if not token or not device_uid:
            return False
        import hashlib
        token_hash = hashlib.sha256(token.encode('utf-8')).hexdigest()
        now = fields.Datetime.now()
        session = self.sudo().search([
            ('device_uid', '=', device_uid),
            ('revoked', '=', False),
            ('expires_at', '>', now),
            '|',
            ('token', '=', token),
            ('token_hash', '=', token_hash),
        ], limit=1)
        if not session or session.revoked or session.expires_at <= now:
            return False
        session.sudo().write({'last_activity': now})
        return session.employee_id

    def revoke(self):
        now = fields.Datetime.now()
        self.write({'revoked': True, 'revoked_at': now})

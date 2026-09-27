import hashlib
import uuid

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError

from odoo.addons.t4_sqc.models.qsc_document import normalize_sqc_location


class SqcKioskDevice(models.Model):
    _name = 't4.sqc.kiosk.device'
    _description = 'KCS Kiosk Device'
    _order = 'name, id'

    name = fields.Char(string='Tên kiosk', required=True)
    device_uid = fields.Char(
        string='UUID',
        required=True,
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
        help='Mã xác thực dùng khi setup kiosk với Backend.',
    )
    location = fields.Char(string='Vị trí')
    setup_state = fields.Selection(
        [('pending', 'Chưa kết nối'), ('connected', 'Connected'), ('failed', 'Failed')],
        string='Trạng thái setup',
        default='pending',
        required=True,
    )
    kiosk_url = fields.Char(
        string='Kiosk URL',
        compute='_compute_kiosk_url',
        help='URL public để mở workspace KCS Kiosk trên tablet hoặc browser.',
    )
    terminal_type = fields.Selection(
        [('kcs', 'KCS'), ('repair', 'Sửa chữa')], string='Loại terminal'
    )
    pairing_state = fields.Selection(
        [('unconfigured', 'Chờ cấu hình'), ('ready', 'Sẵn sàng'), ('disabled', 'Đã vô hiệu hóa')],
        string='Trạng thái kết nối', required=True, default='unconfigured', copy=False,
    )
    pairing_code_hash = fields.Char(string='Hash mã kết nối', readonly=True, copy=False)
    pairing_expires_at = fields.Datetime(string='Mã kết nối hết hạn lúc', readonly=True, copy=False)
    terminal_token_hash = fields.Char(string='Hash terminal token', readonly=True, copy=False)
    paired_at = fields.Datetime(string='Kết nối lúc', readonly=True, copy=False)
    last_seen = fields.Datetime(string='Lần cuối hoạt động', readonly=True, copy=False)
    browser_info = fields.Text(string='Thông tin browser', readonly=True, copy=False)
    last_operator_id = fields.Many2one('res.users', string='Nhân viên đăng nhập cuối', readonly=True, copy=False)

    # Context được lấy từ UUID -> Plan -> Product/Variant -> Document.
    # factory/line/location vẫn nằm trên thiết bị để UUID có thể xác định vị trí vật lý.
    factory_id = fields.Many2one(
        'mrp.workcenter',
        string='Nhà xưởng',
        required=False,
        ondelete='restrict',
        help='Trạm làm việc đại diện cho Nhà xưởng, dùng để khớp với KCS Plan.',
    )
    line_id = fields.Many2one(
        'mrp.workcenter',
        string='Chuyền may',
        required=False,
        ondelete='restrict',
        help='Trạm làm việc đại diện cho Chuyền may, dùng để khớp với KCS Plan.',
    )
    location = fields.Char(string='Vị trí')
    plan_id = fields.Many2one(
        't4.sqc.plan',
        string='Kế hoạch KCS',
        ondelete='restrict',
        index=True,
        help=(
            'Nếu chọn, UUID sẽ lấy chính Kế hoạch này. Nếu để trống, hệ thống '
            'tự tìm Kế hoạch đang thực hiện theo Nhà xưởng/Chuyền và thời gian.'
        ),
    )
    product_tmpl_id = fields.Many2one(
        'product.template',
        string='Loại sản phẩm',
        required=False,
        ondelete='restrict',
        help='Fallback cũ; ưu tiên sản phẩm/variant lấy từ Kế hoạch KCS.',
    )
    product_id = fields.Many2one(
        'product.product',
        string='Biến thể sản phẩm',
        ondelete='restrict',
        domain="[('product_tmpl_id', '=', product_tmpl_id)]",
        help='Fallback cũ; ưu tiên Variant lấy từ Kế hoạch KCS.',
    )
    active = fields.Boolean(string='Đang hoạt động', default=True)

    @api.depends('device_uid')
    def _compute_kiosk_url(self):
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url')
        for record in self:
            record.kiosk_url = (
                f'{base_url}/kcs-kiosk/{record.device_uid}'
                if base_url and record.device_uid
                else False
            )

    @staticmethod
    def hash_secret(value):
        return hashlib.sha256((value or '').encode('utf-8')).hexdigest()

    def _find_plan(self):
        """Resolve exactly one active KCS plan for this kiosk UUID."""
        self.ensure_one()
        Plan = self.env['t4.sqc.plan'].sudo()
        now = fields.Datetime.now()

        if self.plan_id:
            plan = self.plan_id.sudo()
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
        if self.product_tmpl_id:
            domain.append(('product_tmpl_id', '=', self.product_tmpl_id.id))
        if self.product_id:
            domain += ['|', ('product_id', '=', self.product_id.id), ('product_id', '=', False)]

        plans = Plan.search(domain, order='date_start desc, id desc', limit=2)
        if not plans:
            raise UserError(
                _('Không tìm thấy Kế hoạch KCS đang thực hiện cho UUID %s.')
                % self.device_uid
            )
        if len(plans) > 1:
            raise UserError(
                _('UUID %s đang khớp với nhiều Kế hoạch KCS. Hãy gắn trực tiếp một Kế hoạch KCS cho thiết bị.')
                % self.device_uid
            )
        return plans[0]

    def _resolve_product(self, plan):
        """Resolve the concrete product variant used by the Kiosk inspection."""
        self.ensure_one()
        product = plan.product_id
        if not product and self.product_id and self.product_id.product_tmpl_id == plan.product_tmpl_id:
            product = self.product_id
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

        front_record, front_field = self._get_document_image_source(document, 'front')
        back_record, back_field = self._get_document_image_source(document, 'back')

        def image_url(record, field_name):
            if not record:
                return False
            # "v" là cache-buster cho trình duyệt (Cache-Control 24h). Nếu chỉ
            # dùng write_date (độ chính xác tới GIÂY) thì 2 tài liệu KCS khác
            # nhau có thể trùng version (rất dễ xảy ra với dữ liệu demo/seed
            # nạp hàng loạt cùng lúc) -> URL bị trùng -> trình duyệt trả nhầm
            # ảnh cache của tài liệu/sản phẩm khác mà không gọi lại server.
            # Ghép thêm record.id (luôn duy nhất) để loại bỏ khả năng đụng độ.
            write_date = (
                record.write_date.strftime('%Y%m%d%H%M%S')
                if record.write_date else '0'
            )
            version = '%s-%s-%s' % (record._name, record.id, write_date)
            side = 'back' if field_name == 'product_image_back' else 'front'
            return '/api/kcs-kiosk/document-image/%s?side=%s&v=%s' % (
                self.device_uid, side, version
            )

        front_url = image_url(front_record, front_field)
        back_url = image_url(back_record, back_field)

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
                'setup_state': self.setup_state,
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
                'sku': product.default_code or plan.product_tmpl_id.default_code or '',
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
        """Lấy ảnh mặt trước/mặt sau của tài liệu."""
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
        self._find_plan()
        self.write({
            'pairing_state': 'ready',
            'setup_state': 'connected',
        })

    def action_mark_unconfigured(self):
        self.write({'pairing_state': 'unconfigured'})
        return True

    def action_disable_terminal(self):
        self.write({'pairing_state': 'disabled', 'terminal_token_hash': False})
        return True

    def action_enable_terminal(self):
        self.filtered(lambda record: record.active).write({'pairing_state': 'unconfigured'})
        return True

    _sql_constraints = [
        (
            'device_uid_uniq',
            'unique(device_uid)',
            'UUID kiosk phải là duy nhất.',
        ),
    ]

    @api.constrains('product_tmpl_id', 'product_id')
    def _check_product_matches_template(self):
        for record in self:
            if (
                record.product_id
                and record.product_id.product_tmpl_id != record.product_tmpl_id
            ):
                raise ValidationError(
                    'Biến thể sản phẩm phải thuộc loại sản phẩm đã chọn.'
                )

    @api.onchange('product_tmpl_id')
    def _onchange_product_tmpl_id(self):
        for record in self:
            if (
                record.product_id
                and record.product_id.product_tmpl_id != record.product_tmpl_id
            ):
                record.product_id = False
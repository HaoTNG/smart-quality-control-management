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
        """Resolve the complete UUID -> Plan -> Product -> Document -> Process chain."""
        self.ensure_one()
        if not self.active:
            raise UserError(_('Thiết bị Kiosk này đang bị khóa.'))

        plan = self._find_plan()
        product = self._resolve_product(plan)
        document = self._resolve_document(plan)
        phase_configs = document._get_phase_configs()

        if not phase_configs:
            raise UserError(
                _('Tài liệu KCS "%s" chưa cấu hình Công đoạn KCS. '
                  'Hãy vào tab "Công đoạn KCS" và cấu hình ít nhất một công đoạn.')
                % document.display_name
            )

        Category = self.env['sqc.defect.category'].sudo()
        phases = []
        all_checks = []

        for config in phase_configs:
            category_scope = Category.search([
                ('id', 'child_of', config.category_ids.ids),
            ])
            lines = document.line_ids.filtered(
                lambda line: (
                    line.defect_id.active
                    and line.category_id in category_scope
                )
            ).sorted(lambda line: (line.sequence, line.id))

            # Nếu Document line chưa có, lấy trực tiếp các lỗi của Category.
            # Đây là fallback để quy trình vẫn có checklist, nhưng vị trí sẽ trống.
            if not lines:
                defects = config._get_defects()
                phase_checks = [{
                    'id': False,
                    'defect_id': defect.id,
                    'code': defect.code,
                    'name': defect.name,
                    'category_id': defect.category_id.id,
                    'category': defect.category_id.display_name,
                    'severity': defect.severity_id.display_name if defect.severity_id else '',
                    'location': '',
                    'location_code': '',
                    'instruction': '',
                    'phase_id': config.phase_id.id,
                    'phase_name': config.phase_id.name,
                } for defect in defects]
            else:
                phase_checks = [{
                    'id': line.id,
                    'defect_id': line.defect_id.id,
                    'code': line.defect_id.code,
                    'name': line.defect_id.name,
                    'category_id': line.category_id.id,
                    'category': line.category_id.display_name,
                    'severity': line.defect_id.severity_id.display_name
                    if line.defect_id.severity_id else '',
                    'location': line.location or '',
                    'location_code': normalize_sqc_location(line.location),
                    'instruction': line.instruction_text or '',
                    'phase_id': config.phase_id.id,
                    'phase_name': config.phase_id.name,
                } for line in lines]

            phases.append({
                'id': config.phase_id.id,
                'name': config.phase_id.name,
                'code': config.phase_id.code,
                'sequence': config.sequence,
                'checks': phase_checks,
            })
            all_checks.extend(phase_checks)

        # Ảnh canvas được phục vụ qua route riêng của kiosk: user "public" của
        # kiosk không có quyền đọc t4.sqc.document nên /web/image/... chỉ trả
        # về ảnh placeholder.
        image_record, _image_field = self._get_document_image_source(document)
        product_image_url = False
        if image_record:
            version = (
                image_record.write_date.strftime('%Y%m%d%H%M%S')
                if image_record.write_date else '0'
            )
            product_image_url = '/api/kcs-kiosk/document-image/%s?v=%s' % (
                self.device_uid, version
            )

        return {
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
            },
            'document': {
                'id': document.id,
                'name': document.display_name,
                'line_count': len(document.line_ids),
                'image_url': product_image_url,
            },
            'documents': [{
                'id': document.id,
                'name': document.display_name,
                'variant_id': document.product_id.id if document.product_id else False,
                'line_count': len(document.line_ids),
                'image_url': product_image_url,
            }],
            'phases': phases,
            'checks': all_checks,
        }

    def _get_document_image_source(self, document):
        """
        Nguồn ảnh sản phẩm làm canvas đánh dấu lỗi: (record, tên field).

        Thứ tự ưu tiên: Hình ảnh sản phẩm của tài liệu -> của tài liệu Product
        (khi tài liệu Variant chưa có ảnh) -> ảnh đính kèm của tài liệu.
        """
        self.ensure_one()
        documents = document
        if document.product_id:
            documents |= self.env['t4.sqc.document'].sudo().search([
                ('active', '=', True),
                ('product_tmpl_id', '=', document.product_tmpl_id.id),
                ('product_id', '=', False),
            ], order='id desc', limit=1)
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

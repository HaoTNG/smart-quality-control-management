from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class T4SqcPlan(models.Model):
    _name = 't4.sqc.plan'
    _description = 'KCS Plan'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_start desc, id desc'

    # ============================================================
    # BASIC INFORMATION
    # ============================================================

    name = fields.Char(
        string='Mã kế hoạch',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New'),
        tracking=True,
    )

    factory_id = fields.Many2one(
        'mrp.workcenter',
        string='Nhà xưởng',
        domain="[('workcenter_type', '=', 'factory')]",
        ondelete='restrict',
        tracking=True,
        index=True,
    )

    line_id = fields.Many2one(
        'mrp.workcenter',
        string='Chuyền may',
        domain="[('workcenter_type', '=', 'line')]",
        ondelete='restrict',
        tracking=True,
        index=True,
    )

    @api.onchange('line_id')
    def _onchange_line_id(self):
        """Khi chọn Chuyền may, tự động điền Nhà xưởng trực thuộc nếu có."""
        for record in self:
            if record.line_id and record.line_id.parent_id:
                record.factory_id = record.line_id.parent_id

    @api.onchange('factory_id')
    def _onchange_factory_id(self):
        """Khi đổi Nhà xưởng, nếu Chuyền may hiện tại không thuộc Nhà xưởng mới thì reset."""
        for record in self:
            if record.factory_id and record.line_id and record.line_id.parent_id and record.line_id.parent_id != record.factory_id:
                record.line_id = False

    @api.constrains('factory_id', 'line_id')
    def _check_factory_line_consistency(self):
        """Kiểm tra Chuyền may phải thuộc đúng Nhà xưởng đã chọn."""
        for record in self:
            if record.factory_id and record.line_id and record.line_id.parent_id:
                if record.line_id.parent_id != record.factory_id:
                    raise ValidationError(
                        _('Chuyền may "%s" không thuộc Nhà xưởng "%s" (thuộc Nhà xưởng "%s")!')
                        % (record.line_id.name, record.factory_id.name, record.line_id.parent_id.name)
                    )

    # ============================================================
    # PRODUCT
    # ============================================================

    product_tmpl_id = fields.Many2one(
        'product.template',
        string='Sản phẩm',
        required=True,
        ondelete='restrict',
        tracking=True,
        index=True,
    )

    product_id = fields.Many2one(
        'product.product',
        string='Biến thể sản phẩm',
        ondelete='restrict',
        tracking=True,
        index=True,
        domain="[('product_tmpl_id', '=', product_tmpl_id)]",
        help=(
            'Chọn biến thể cụ thể nếu sản phẩm có nhiều biến thể '
            '(màu, size...). Để trống nếu áp dụng chung.'
        ),
    )

    # ============================================================
    # KCS DOCUMENT
    # ============================================================

    document_id = fields.Many2one(
        't4.sqc.document',
        string='Tài liệu KCS',
        ondelete='restrict',
        tracking=True,
        index=True,
        domain="[('active', '=', True), "
               "('product_tmpl_id', '=', product_tmpl_id)]",
        help=(
            'Tài liệu KCS được tự động tìm theo Sản phẩm và Biến thể. '
            'Nếu có tài liệu riêng cho Variant thì ưu tiên tài liệu đó. '
            'Nếu không có thì sử dụng tài liệu chung của Sản phẩm.'
        ),
    )

    # ============================================================
    # KCS RESULTS
    # ============================================================

    result_ids = fields.One2many(
        't4.sqc.result',
        'plan_id',
        string='Kết quả KCS',
    )

    result_count = fields.Integer(
        string='Số lượt kiểm tra',
        compute='_compute_result_count',
    )

    fail_count = fields.Integer(
        string='Số lượt lỗi',
        compute='_compute_result_count',
    )

    # ============================================================
    # DATE
    # ============================================================

    date_start = fields.Datetime(
        string='Bắt đầu',
        required=True,
        tracking=True,
    )

    date_end = fields.Datetime(
        string='Kết thúc',
        tracking=True,
    )

    # ============================================================
    # STATE
    # ============================================================

    state = fields.Selection(
        [
            ('draft', 'Nháp'),
            ('in_progress', 'Đang thực hiện'),
            ('done', 'Hoàn tất'),
            ('cancel', 'Hủy'),
        ],
        string='Trạng thái',
        default='draft',
        required=True,
        tracking=True,
    )

    # ============================================================
    # COMPUTE
    # ============================================================

    @api.depends(
        'result_ids',
        'result_ids.overall_result',
    )
    def _compute_result_count(self):
        for record in self:
            record.result_count = len(record.result_ids)

            record.fail_count = len(
                record.result_ids.filtered(
                    lambda result: result.overall_result == 'fail'
                )
            )

    # ============================================================
    # FIND KCS DOCUMENT
    # ============================================================

    def _find_kcs_document(self):
        """
        Tự động tìm Tài liệu KCS phù hợp.

        Thứ tự ưu tiên:

        1. Tài liệu riêng cho Variant:
           - active = True
           - product_tmpl_id = Sản phẩm
           - product_id = Variant

        2. Nếu không có tài liệu Variant:
           - active = True
           - product_tmpl_id = Sản phẩm
           - product_id = False

        3. Nếu không tìm thấy:
           - trả về recordset rỗng.
        """

        self.ensure_one()

        Document = self.env['t4.sqc.document']

        # Không có sản phẩm thì không thể tìm tài liệu
        if not self.product_tmpl_id:
            return Document

        # --------------------------------------------------------
        # DOMAIN CƠ BẢN
        # --------------------------------------------------------

        base_domain = [
            ('active', '=', True),
            (
                'product_tmpl_id',
                '=',
                self.product_tmpl_id.id,
            ),
        ]

        # --------------------------------------------------------
        # 1. ƯU TIÊN DOCUMENT THEO VARIANT
        # --------------------------------------------------------

        if self.product_id:
            document = Document.search(
                base_domain + [
                    (
                        'product_id',
                        '=',
                        self.product_id.id,
                    ),
                ],
                order='id desc',
                limit=1,
            )

            if document:
                return document

        # --------------------------------------------------------
        # 2. NẾU KHÔNG CÓ -> DOCUMENT CHUNG CHO PRODUCT
        # --------------------------------------------------------

        document = Document.search(
            base_domain + [
                (
                    'product_id',
                    '=',
                    False,
                ),
            ],
            order='id desc',
            limit=1,
        )

        if document:
            return document

        # --------------------------------------------------------
        # 3. KHÔNG TÌM THẤY
        # --------------------------------------------------------

        return Document

    # ============================================================
    # AUTO FIND DOCUMENT - ONCHANGE PRODUCT
    # ============================================================

    @api.onchange('product_tmpl_id')
    def _onchange_product_tmpl_id(self):
        for record in self:

            # Nếu đổi Product Template thì kiểm tra lại Variant
            if (
                record.product_id
                and record.product_id.product_tmpl_id
                != record.product_tmpl_id
            ):
                record.product_id = False

            # Tự động tìm tài liệu KCS
            record.document_id = record._find_kcs_document()

    # ============================================================
    # AUTO FIND DOCUMENT - ONCHANGE VARIANT
    # ============================================================

    @api.onchange('product_id')
    def _onchange_product_id(self):
        for record in self:

            # Nếu Variant không thuộc Product đang chọn
            if (
                record.product_id
                and record.product_tmpl_id
                and record.product_id.product_tmpl_id
                != record.product_tmpl_id
            ):
                record.product_id = False

            # Tự động tìm tài liệu KCS
            record.document_id = record._find_kcs_document()

    # ============================================================
    # SEQUENCE
    # ============================================================

    @api.model
    def _next_plan_name(self):
        sequence = self.env['ir.sequence'].sudo().search(
            [
                (
                    'code',
                    '=',
                    't4.sqc.plan',
                ),
            ],
            limit=1,
        )

        if not sequence:
            sequence = self.env['ir.sequence'].sudo().create({
                'name': 'Mã kế hoạch KCS',
                'code': 't4.sqc.plan',
                'prefix': 'PLAN-',
                'padding': 5,
                'number_increment': 1,
            })

        return sequence.next_by_id()

    # ============================================================
    # CREATE
    # ============================================================

    @api.model_create_multi
    def create(self, vals_list):

        # --------------------------------------------------------
        # TỰ TẠO MÃ PLAN
        # --------------------------------------------------------

        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == 'New':
                vals['name'] = self._next_plan_name()
            if vals.get('line_id') and not vals.get('factory_id'):
                line_wc = self.env['mrp.workcenter'].browse(vals['line_id'])
                if line_wc.parent_id:
                    vals['factory_id'] = line_wc.parent_id.id

        records = super().create(vals_list)

        # --------------------------------------------------------
        # TỰ TÌM DOCUMENT SAU KHI CREATE
        # --------------------------------------------------------

        for record in records:

            document = record._find_kcs_document()

            record.document_id = (
                document.id
                if document
                else False
            )

        return records

    # ============================================================
    # WRITE
    # ============================================================

    def write(self, vals):
        if vals.get('line_id') and not vals.get('factory_id'):
            line_wc = self.env['mrp.workcenter'].browse(vals['line_id'])
            if line_wc.parent_id:
                vals['factory_id'] = line_wc.parent_id.id

        result = super().write(vals)

        # --------------------------------------------------------
        # NẾU THAY ĐỔI PRODUCT / VARIANT
        # -> TÌM LẠI DOCUMENT
        # --------------------------------------------------------

        if (
            'product_tmpl_id' in vals
            or 'product_id' in vals
        ):
            for record in self:

                document = record._find_kcs_document()

                record.document_id = (
                    document.id
                    if document
                    else False
                )

        return result

    # ============================================================
    # VIEW RESULTS
    # ============================================================

    def action_view_results(self):
        self.ensure_one()

        return {
            'type': 'ir.actions.act_window',
            'name': 'Kết quả KCS',
            'res_model': 't4.sqc.result',
            'view_mode': 'list,form',
            'domain': [
                (
                    'plan_id',
                    '=',
                    self.id,
                ),
            ],
            'context': {
                'default_plan_id': self.id,
            },
        }

    # ============================================================
    # START PLAN
    # ============================================================

    def action_start(self):

        for record in self:

            if record.state != 'draft':
                continue

            # ----------------------------------------------------
            # LUÔN TÌM LẠI DOCUMENT TRƯỚC KHI START
            # ----------------------------------------------------

            document = record._find_kcs_document()

            if document:
                record.document_id = document.id

            # ----------------------------------------------------
            # KHÔNG CÓ DOCUMENT -> KHÔNG CHO START
            # ----------------------------------------------------

            if not record.document_id:

                product_name = (
                    record.product_tmpl_id.display_name
                    if record.product_tmpl_id
                    else _('Chưa chọn sản phẩm')
                )

                raise ValidationError(
                    _(
                        'Không tìm thấy Tài liệu KCS phù hợp '
                        'cho sản phẩm "%s".\n\n'
                        'Vui lòng kiểm tra:\n'
                        '1. Tài liệu KCS đang được kích hoạt.\n'
                        '2. Tài liệu có đúng Sản phẩm.\n'
                        '3. Nếu chọn Variant, kiểm tra tài liệu '
                        'dành cho đúng Variant.\n'
                        '4. Nếu không có tài liệu Variant, cần có '
                        'Tài liệu chung cho Sản phẩm.'
                    )
                    % product_name
                )

            # ----------------------------------------------------
            # START
            # ----------------------------------------------------

            record.state = 'in_progress'

    # ============================================================
    # DONE
    # ============================================================

    def action_done(self):
        self.write({
            'state': 'done',
        })

    # ============================================================
    # CANCEL
    # ============================================================

    def action_cancel(self):
        self.write({
            'state': 'cancel',
        })

    # ============================================================
    # RESET TO DRAFT
    # ============================================================

    def action_reset_draft(self):
        self.write({
            'state': 'draft',
        })

from odoo import api, fields, models
from odoo.exceptions import ValidationError


def normalize_sqc_location(value):
    """Chuẩn hóa vị trí KCS về mã dùng chung giữa Document/Kiosk."""
    value = (value or '').strip().casefold()
    aliases = {
        'cổ áo': 'collar',
        'co ao': 'collar',
        'cổ': 'collar',
        'tay trái': 'left_sleeve',
        'tay trai': 'left_sleeve',
        'tay phải': 'right_sleeve',
        'tay phai': 'right_sleeve',
        'tay áo': 'sleeve',
        'tay ao': 'sleeve',
        'thân áo': 'body',
        'than ao': 'body',
        'thân': 'body',
        'gấu áo': 'hem',
        'gau ao': 'hem',
        'gấu': 'hem',
    }
    return aliases.get(value, value.replace(' ', '_')) if value else ''




# ============================================================
# KCS DOCUMENT
# ============================================================

class T4SqcDocument(models.Model):
    _name = 't4.sqc.document'
    _description = 'KCS Testing Document'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    # ============================================================
    # THÔNG TIN DOCUMENT
    # ============================================================

    name = fields.Char(
        string='Tên tài liệu',
        required=True,
        copy=False,
        default='New',
        readonly=True,
        tracking=True,
    )

    active = fields.Boolean(
        string='Đang sử dụng',
        default=True,
        tracking=True,
    )

    version = fields.Char(
        string='Phiên bản tài liệu',
        default='1.0',
        copy=True,
        tracking=True,
    )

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
            'Để trống nếu tài liệu áp dụng chung cho Product Template. '
            'Chọn Variant nếu đây là tài liệu tùy chỉnh cho một Variant.'
        ),
    )

    # Tất cả Variant thuộc Product Template
    variant_ids = fields.One2many(
        related='product_tmpl_id.product_variant_ids',
        string='Product Variants',
        readonly=True,
    )

    product_name = fields.Char(
        string='Tên sản phẩm',
        related='product_tmpl_id.name',
        readonly=True,
    )

    variant_name = fields.Char(
        string='Tên Variant',
        related='product_id.display_name',
        readonly=True,
    )

    product_image = fields.Image(
        string='Hình ảnh sản phẩm',
        max_width=1600,
        max_height=1600,
        attachment=True,
        help='Hình ảnh chiếc áo/sản phẩm dùng làm nền canvas KCS tại Kiosk.',
    )
    image_front = fields.Image(
        string='Hình ảnh mặt trước',
        max_width=1600,
        max_height=1600,
        attachment=True,
        help='Hình ảnh mặt trước sản phẩm dùng tại Kiosk.',
    )
    image_back = fields.Image(
        string='Hình ảnh mặt sau',
        max_width=1600,
        max_height=1600,
        attachment=True,
        help='Hình ảnh mặt sau sản phẩm dùng tại Kiosk.',
    )
    kcs_min_seconds = fields.Integer(
        string='Thời gian KCS tối thiểu (giây)',
        default=0,
        help='Thời gian kiểm tra tối thiểu cho một sản phẩm (giây).',
    )

    product_image_back = fields.Image(
        string='Hình ảnh sản phẩm - Mặt sau',
        max_width=1600,
        max_height=1600,
        attachment=True,
        help='Hình ảnh mặt sau của chiếc áo/sản phẩm dùng làm canvas KCS tại Kiosk.',
    )

    # ============================================================
    # LOẠI DOCUMENT
    # ============================================================

    is_variant_document = fields.Boolean(
        string='Document Variant',
        compute='_compute_is_variant_document',
        store=True,
    )

    # ============================================================
    # CÁC DÒNG KCS
    # ============================================================

    line_ids = fields.One2many(
        't4.sqc.document.line',
        'document_id',
        string='Tiêu chí kiểm tra',
        copy=True,
    )

    line_count = fields.Integer(
        string='Số tiêu chí',
        compute='_compute_line_count',
    )

    # ============================================================
    # FILE ĐÍNH KÈM
    # ============================================================

    attachment_ids = fields.Many2many(
        'ir.attachment',
        't4_sqc_document_attachment_rel',
        'document_id',
        'attachment_id',
        string='Tài liệu đính kèm',
    )

    attachment_count = fields.Integer(
        string='Số tài liệu',
        compute='_compute_attachment_count',
    )

    # ============================================================
    # KCS PLAN
    # ============================================================

    plan_ids = fields.One2many(
        't4.sqc.plan',
        'document_id',
        string='Kế hoạch áp dụng',
    )

    plan_count = fields.Integer(
        string='Số kế hoạch',
        compute='_compute_plan_count',
    )

    # ============================================================
    # COMPUTE
    # ============================================================

    @api.depends('product_id')
    def _compute_is_variant_document(self):
        for record in self:
            record.is_variant_document = bool(record.product_id)

    @api.depends('line_ids')
    def _compute_line_count(self):
        for record in self:
            record.line_count = len(record.line_ids)

    @api.depends('attachment_ids')
    def _compute_attachment_count(self):
        for record in self:
            record.attachment_count = len(record.attachment_ids)

    @api.depends('plan_ids')
    def _compute_plan_count(self):
        for record in self:
            record.plan_count = len(record.plan_ids)

    # ============================================================
    # TẠO TÊN DOCUMENT
    # ============================================================

    def _generate_document_name(self, product_tmpl, product=False):
        """
        Tạo tên Document:

        Document Template:
            KCS - Tên sản phẩm

        Document Variant:
            KCS - Tên sản phẩm - Tên variant
        """

        if not product_tmpl:
            return 'New'

        product_name = product_tmpl.name or 'Sản phẩm'

        if product:
            variant_name = product.display_name or product_name

            return (
                f'KCS - {product_name} - {variant_name}'
            )

        return f'KCS - {product_name}'

    # ============================================================
    # ONCHANGE PRODUCT
    # ============================================================

    @api.onchange('product_tmpl_id')
    def _onchange_product_tmpl_id(self):
        for record in self:

            if (
                record.product_id
                and record.product_id.product_tmpl_id
                != record.product_tmpl_id
            ):
                record.product_id = False

            if record.product_tmpl_id:
                record.name = record._generate_document_name(
                    record.product_tmpl_id,
                    record.product_id,
                )
            else:
                record.name = 'New'

    # ============================================================
    # ONCHANGE VARIANT
    # ============================================================

    @api.onchange('product_id')
    def _onchange_product_id(self):
        for record in self:

            if (
                record.product_id
                and record.product_tmpl_id
                and record.product_id.product_tmpl_id
                != record.product_tmpl_id
            ):
                record.product_id = False

            if record.product_tmpl_id:
                record.name = record._generate_document_name(
                    record.product_tmpl_id,
                    record.product_id,
                )

    # ============================================================
    # CREATE
    # ============================================================

    @api.model_create_multi
    def create(self, vals_list):

        for vals in vals_list:

            product_tmpl_id = vals.get('product_tmpl_id')
            product_id = vals.get('product_id')

            if product_tmpl_id:

                product_tmpl = self.env[
                    'product.template'
                ].browse(
                    product_tmpl_id
                ).exists()

                if product_tmpl:

                    product = False

                    if product_id:
                        product = self.env[
                            'product.product'
                        ].browse(
                            product_id
                        ).exists()

                    vals['name'] = self._generate_document_name(
                        product_tmpl,
                        product,
                    )

        return super().create(vals_list)

    # ============================================================
    # KIỂM TRA PRODUCT / VARIANT
    # ============================================================

    @api.constrains(
        'product_tmpl_id',
        'product_id',
    )
    def _check_product_id_matches_template(self):

        for record in self:

            if (
                record.product_id
                and record.product_id.product_tmpl_id
                != record.product_tmpl_id
            ):
                raise ValidationError(
                    'Biến thể sản phẩm phải thuộc Sản phẩm đã chọn.'
                )

    # ============================================================
    # ĐỒNG BỘ LỖI TỪ TEMPLATE
    # ============================================================

    def _sync_variant_lines_from_template(self):
        self.ensure_one()

        if not self.product_id:
            return

        if not self.product_tmpl_id:
            return

        Line = self.env['t4.sqc.document.line']

        # =========================================================
        # Tìm KCS Document của Product Template
        # =========================================================

        template_document = self.search(
            [
                ('active', '=', True),
                ('product_tmpl_id', '=', self.product_tmpl_id.id),
                ('product_id', '=', False),
            ],
            order='id desc',
            limit=1,
        )

        if not template_document:
            return

        # =========================================================
        # Đồng bộ từng dòng lỗi
        # =========================================================

        for template_line in template_document.line_ids:

            # -----------------------------------------------------
            # Tìm dòng Variant đã được liên kết với dòng Template
            # -----------------------------------------------------

            variant_line = Line.search(
                [
                    ('document_id', '=', self.id),
                    ('template_line_id', '=', template_line.id),
                ],
                limit=1,
            )

            # -----------------------------------------------------
            # Chưa có → tạo mới và kế thừa toàn bộ dữ liệu
            # -----------------------------------------------------

            if not variant_line:

                Line.create({
                    'document_id': self.id,
                    'sequence': template_line.sequence,
                    'category_id': template_line.category_id.id,
                    'defect_id': template_line.defect_id.id,
                    'location': template_line.location,
                    'instruction_text': template_line.instruction_text,
                    'attachment_ids': [
                        (6, 0, template_line.attachment_ids.ids)
                    ],
                    'video_url': template_line.video_url,
                    'template_line_id': template_line.id,
                    'is_customized': False,
                })

                continue

            # -----------------------------------------------------
            # Đã có dòng Variant
            #
            # Nếu Variant CHƯA tùy chỉnh:
            # → cập nhật toàn bộ thông tin từ Template
            #
            # Nếu Variant ĐÃ tùy chỉnh:
            # → giữ nguyên dữ liệu Variant
            # -----------------------------------------------------

            if not variant_line.is_customized:

                variant_line.with_context(
                    sync_from_template=True
                ).write({
                    'sequence': template_line.sequence,
                    'category_id': template_line.category_id.id,
                    'defect_id': template_line.defect_id.id,
                    'location': template_line.location,
                    'instruction_text': template_line.instruction_text,
                    'attachment_ids': [
                        (6, 0, template_line.attachment_ids.ids)
                    ],
                    'video_url': template_line.video_url,
                })

    # ============================================================
    # ĐỒNG BỘ LỖI MỚI TỪ TEMPLATE
    # ============================================================

    def action_sync_template_lines(self):
        """
        Nút dùng để đồng bộ các lỗi mới từ Product Template
        sang Document Variant.
        """

        for record in self:
            if record.product_id:
                record._sync_variant_lines_from_template()

        return True

    # ============================================================
    # MỞ KẾ HOẠCH KCS
    # ============================================================

    def action_view_plans(self):
        self.ensure_one()

        return {
            'type': 'ir.actions.act_window',
            'name': 'Kế hoạch KCS',
            'res_model': 't4.sqc.plan',
            'view_mode': 'list,form',
            'domain': [
                ('document_id', '=', self.id),
            ],
            'context': {
                'default_document_id': self.id,
            },
        }


# ============================================================
# KCS DOCUMENT LINE
# ============================================================

class T4SqcDocumentLine(models.Model):
    _name = 't4.sqc.document.line'
    _description = 'KCS Testing Document Line'
    _order = 'sequence, id'

    # ============================================================
    # DOCUMENT
    # ============================================================

    document_id = fields.Many2one(
        't4.sqc.document',
        string='Tài liệu KCS',
        required=True,
        ondelete='cascade',
        index=True,
    )

    product_tmpl_id = fields.Many2one(
        'product.template',
        string='Sản phẩm',
        related='document_id.product_tmpl_id',
        readonly=True,
    )

    product_image = fields.Image(
        string='Hình ảnh sản phẩm',
        related='document_id.product_image',
        readonly=True,
    )

    # ============================================================
    # THỨ TỰ
    # ============================================================

    sequence = fields.Integer(
        string='Thứ tự',
        default=10,
    )

    # ============================================================
    # LỖI
    # ============================================================

    category_id = fields.Many2one(
        'sqc.defect.category',
        string='Category lỗi',
        required=True,
        ondelete='restrict',
        index=True,
    )

    defect_id = fields.Many2one(
        'sqc.defect.type',
        string='Mã lỗi',
        required=True,
        ondelete='restrict',
        index=True,
        domain="[('category_id', '=', category_id)]",
    )

    # ============================================================
    # CHI TIẾT KIỂM TRA
    # ============================================================

    location = fields.Char(
        string='Vị trí kiểm tra',
    )

    location_code = fields.Char(
        string='Mã vị trí',
        compute='_compute_location_code',
        store=True,
        index=True,
        readonly=True,
    )

    @api.depends('location')
    def _compute_location_code(self):
        for record in self:
            record.location_code = normalize_sqc_location(record.location)

    instruction_text = fields.Text(
        string='Hướng dẫn kiểm tra',
    )

    # ============================================================
    # TÀI LIỆU
    # ============================================================

    attachment_ids = fields.Many2many(
        'ir.attachment',
        't4_sqc_document_line_attachment_rel',
        'line_id',
        'attachment_id',
        string='Tài liệu đính kèm',
    )

    # ============================================================
    # VIDEO
    # ============================================================

    video_url = fields.Char(
        string='Video hướng dẫn',
    )

    # ============================================================
    # KẾ THỪA TỪ PRODUCT TEMPLATE
    # ============================================================

    template_line_id = fields.Many2one(
        't4.sqc.document.line',
        string='Lỗi kế thừa từ',
        ondelete='set null',
        index=True,
        readonly=True,
        help=(
            'Dòng lỗi gốc được kế thừa từ KCS Document '
            'của Product Template.'
        ),
    )

    is_inherited = fields.Boolean(
        string='Kế thừa',
        compute='_compute_inheritance_status',
        store=True,
    )

    is_customized = fields.Boolean(
        string='Đã tùy chỉnh',
        default=False,
        readonly=True,
        copy=False,
    )

    # ============================================================
    # COMPUTE TRẠNG THÁI KẾ THỪA
    # ============================================================

    @api.depends(
        'template_line_id',
        'is_customized',
    )
    def _compute_inheritance_status(self):

        for record in self:

            record.is_inherited = bool(
                record.template_line_id
                and not record.is_customized
            )

    # ============================================================
    # ONCHANGE CATEGORY
    # ============================================================

    @api.onchange('category_id')
    def _onchange_category_id(self):

        for record in self:

            if (
                record.defect_id
                and record.defect_id.category_id
                != record.category_id
            ):
                record.defect_id = False

    # ============================================================
    # CREATE LINE
    # ============================================================

    @api.model_create_multi
    def create(self, vals_list):

        records = super().create(vals_list)

        return records

    # ============================================================
    # WRITE LINE
    # ============================================================

    def write(self, vals):
        customizable_fields = {
            'sequence',
            'category_id',
            'defect_id',
            'location',
            'instruction_text',
            'attachment_ids',
            'video_url',
        }

        is_customizing = bool(
            customizable_fields.intersection(vals.keys())
        )

        result = super().write(vals)

        # Nếu đây là quá trình hệ thống đồng bộ từ Template
        # thì KHÔNG đánh dấu là người dùng đã tùy chỉnh.
        if (
            is_customizing
            and not self.env.context.get('sync_from_template')
        ):
            for record in self:
                if (
                    record.template_line_id
                    and record.document_id.product_id
                ):
                    record.is_customized = True

        return result

    # ============================================================
    # VIEW DETAIL
    # ============================================================

    def action_view_detail(self):

        self.ensure_one()

        return {
            'type': 'ir.actions.act_window',
            'name': 'Chi tiết tiêu chí KCS',
            'res_model': 't4.sqc.document.line',
            'view_mode': 'form',
            'view_id': self.env.ref(
                't4_sqc.view_t4_sqc_document_line_form'
            ).id,
            'res_id': self.id,
            'target': 'new',
        }


# ============================================================
# PRODUCT TEMPLATE - KCS
# ============================================================

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    # ============================================================
    # DOCUMENTS
    # ============================================================

    sqc_document_ids = fields.One2many(
        't4.sqc.document',
        'product_tmpl_id',
        string='Tài liệu KCS',
    )

    sqc_document_count = fields.Integer(
        string='Số tài liệu KCS',
        compute='_compute_sqc_document_count',
    )

    sqc_defect_count = fields.Integer(
        string='Số lỗi KCS',
        compute='_compute_sqc_defect_count',
    )

    # ============================================================
    # COUNT DOCUMENT
    # ============================================================

    @api.depends(
        'sqc_document_ids',
        'sqc_document_ids.active',
    )
    def _compute_sqc_document_count(self):

        for product in self:

            product.sqc_document_count = len(
                product.sqc_document_ids.filtered(
                    'active'
                )
            )

    # ============================================================
    # COUNT DEFECT
    # ============================================================

    @api.depends(
        'sqc_document_ids',
        'sqc_document_ids.active',
        'sqc_document_ids.line_ids',
    )
    def _compute_sqc_defect_count(self):

        for product in self:

            documents = product.sqc_document_ids.filtered(
                'active'
            )

            # Chỉ tính Document Template
            documents = documents.filtered(
                lambda document: not document.product_id
            )

            product.sqc_defect_count = len(
                documents.mapped('line_ids')
            )

    # ============================================================
    # VIEW DOCUMENT
    # ============================================================

    def action_view_sqc_documents(self):

        self.ensure_one()

        return {
            'type': 'ir.actions.act_window',
            'name': 'Tài liệu KCS',
            'res_model': 't4.sqc.document',
            'view_mode': 'list,form',
            'domain': [
                (
                    'product_tmpl_id',
                    '=',
                    self.id,
                ),
            ],
            'context': {
                'default_product_tmpl_id': self.id,
            },
        }


# ============================================================
# PRODUCT VARIANT - KCS
# ============================================================

class ProductProduct(models.Model):
    _inherit = 'product.product'

    # ============================================================
    # DOCUMENT VARIANT
    # ============================================================

    sqc_document_ids = fields.One2many(
        't4.sqc.document',
        'product_id',
        string='Tài liệu KCS',
    )

    sqc_document_count = fields.Integer(
        string='Số tài liệu',
        compute='_compute_sqc_document_count',
    )

    sqc_defect_count = fields.Integer(
        string='Số lỗi',
        compute='_compute_sqc_defect_count',
    )

    # ============================================================
    # COUNT DOCUMENT
    # ============================================================

    @api.depends(
        'sqc_document_ids',
        'sqc_document_ids.active',
    )
    def _compute_sqc_document_count(self):

        for variant in self:

            variant.sqc_document_count = len(
                variant.sqc_document_ids.filtered(
                    'active'
                )
            )

    # ============================================================
    # COUNT DEFECT
    # ============================================================

    @api.depends(
        'sqc_document_ids',
        'sqc_document_ids.active',
        'sqc_document_ids.line_ids',
    )
    def _compute_sqc_defect_count(self):

        for variant in self:

            documents = variant.sqc_document_ids.filtered(
                'active'
            )

            variant.sqc_defect_count = len(
                documents.mapped('line_ids')
            )

    # ============================================================
    # VIEW / CREATE DOCUMENT VARIANT
    # ============================================================

    def action_view_sqc_documents(self):

        self.ensure_one()

        Document = self.env['t4.sqc.document']

        # --------------------------------------------------------
        # 1. TÌM DOCUMENT RIÊNG CỦA VARIANT
        # --------------------------------------------------------

        document = Document.search(
            [
                (
                    'product_tmpl_id',
                    '=',
                    self.product_tmpl_id.id,
                ),
                (
                    'product_id',
                    '=',
                    self.id,
                ),
            ],
            order='id desc',
            limit=1,
        )

        # --------------------------------------------------------
        # 2. CHƯA CÓ -> TẠO DOCUMENT VARIANT
        # --------------------------------------------------------

        if not document:

            document = Document.create({
                'product_tmpl_id': self.product_tmpl_id.id,
                'product_id': self.id,
            })

        # --------------------------------------------------------
        # 3. ĐỒNG BỘ LỖI TỪ TEMPLATE
        # --------------------------------------------------------

        document._sync_variant_lines_from_template()

        # --------------------------------------------------------
        # 4. MỞ DOCUMENT VARIANT
        # --------------------------------------------------------

        return {
            'type': 'ir.actions.act_window',
            'name': 'KCS - %s' % self.display_name,
            'res_model': 't4.sqc.document',
            'view_mode': 'form',
            'view_id': self.env.ref(
                't4_sqc.view_t4_sqc_document_form'
            ).id,
            'res_id': document.id,
            'target': 'current',
        }

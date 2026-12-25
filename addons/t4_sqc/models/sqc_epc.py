from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class T4SqcEpcHeader(models.Model):
    """
    Model quản lý cấu trúc và công thức phân bổ bit cho mã EPC 96-bit (RFID Gen2).

    Cấu trúc tổng thể 96 bits bao gồm:
    - Header: 8 bits (0 - 255, mặc định 48 = 0x30).
    - Phân vùng nhà máy (Tổng cố định 24 bits):
      + Company (Công ty sản xuất): 12 bits (1 - 4095, lấy từ res.company.epc_code).
      + Factory (Nhà xưởng): 5 bits (0 - 31, lấy từ mrp.workcenter.epc_code).
      + Line (Chuyền may): 7 bits (0 - 127, lấy từ mrp.workcenter.epc_code).
    - SKU (Mã sản phẩm): 26 bits (lấy từ product.product.id).
    - Serial (Số sê-ri): 38 bits (lấy từ stock.lot.id).
    Tổng cộng: 8 + 24 + 26 + 38 = 96 bits.
    """
    _name = 't4.sqc.epc.header'
    _description = 'Cấu trúc & Công thức tính Header EPC'
    _order = 'is_default desc, id desc'

    name = fields.Char(
        string='Tên cấu hình',
        required=True,
        default='Chuẩn EPC 96-bit',
        help='Tên gọi của cấu hình phân bổ bit EPC.',
    )
    header_value = fields.Integer(
        string='Giá trị Header (8 bits)',
        required=True,
        default=48,
        help='Giá trị số nguyên của Header (0 - 255). Mặc định 48 tương đương Hex 0x30.',
    )
    header_hex = fields.Char(
        string='Mã Hex Header',
        compute='_compute_header_hex',
        store=True,
        help='Định dạng Hexadecimal 2 ký tự của Header.',
    )
    company_bits = fields.Integer(
        string='Company Bits',
        required=True,
        default=12,
        help='Số bit phân bổ cho Công ty (mặc định 12 bits, tối đa 4095).',
    )
    factory_bits = fields.Integer(
        string='Factory Bits',
        required=True,
        default=5,
        help='Số bit phân bổ cho Nhà xưởng (mặc định 5 bits, tối đa 31).',
    )
    line_bits = fields.Integer(
        string='Line Bits',
        required=True,
        default=7,
        help='Số bit phân bổ cho Chuyền may (mặc định 7 bits, tối đa 127).',
    )
    sku_bits = fields.Integer(
        string='SKU Bits',
        required=True,
        default=26,
        readonly=True,
        help='Số bit phân bổ cho SKU (26 bits, lấy từ product.product.id, tối đa 67,108,863).',
    )
    serial_bits = fields.Integer(
        string='Serial Bits',
        required=True,
        default=38,
        readonly=True,
        help='Số bit phân bổ cho Sê-ri (38 bits, lấy từ stock.lot.id, tối đa 274,877,906,943).',
    )
    total_partition_bits = fields.Integer(
        string='Tổng bit phân chia (Company+Factory+Line)',
        compute='_compute_bit_totals',
        store=True,
        help='Bắt buộc phải đúng bằng 24 bits.',
    )
    total_bits = fields.Integer(
        string='Tổng số bit EPC',
        compute='_compute_bit_totals',
        store=True,
        help='Bắt buộc phải đúng bằng 96 bits.',
    )
    is_default = fields.Boolean(
        string='Mặc định',
        default=False,
        help='Sử dụng làm công thức mặc định khi tạo sê-ri mới.',
    )
    active = fields.Boolean(
        string='Đang hoạt động',
        default=True,
    )
    note = fields.Text(
        string='Ghi chú',
    )

    @api.depends('header_value')
    def _compute_header_hex(self):
        """
        Tính chuỗi biểu diễn Hexadecimal 2 ký tự in hoa từ giá trị số nguyên Header.
        Ví dụ: Giá trị 48 -> Hex '30'.
        """
        for rec in self:
            if 0 <= (rec.header_value or 0) <= 255:
                rec.header_hex = f"{rec.header_value:02X}"
            else:
                rec.header_hex = '00'

    @api.depends('company_bits', 'factory_bits', 'line_bits', 'sku_bits', 'serial_bits')
    def _compute_bit_totals(self):
        """
        Tính tổng số bit phân chia nhà máy (Company + Factory + Line)
        và tổng số bit của toàn bộ mã EPC (Header 8 bit + phân vùng 24 bit + SKU 26 bit + Serial 38 bit).
        """
        for rec in self:
            partition = (rec.company_bits or 0) + (rec.factory_bits or 0) + (rec.line_bits or 0)
            rec.total_partition_bits = partition
            rec.total_bits = 8 + partition + (rec.sku_bits or 0) + (rec.serial_bits or 0)

    @api.constrains('header_value', 'company_bits', 'factory_bits', 'line_bits', 'sku_bits', 'serial_bits')
    def _check_epc_bits(self):
        """
        Kiểm tra các ràng buộc tính toán hợp lệ của cấu trúc EPC:
        1. Giá trị Header nằm trong phạm vi 8 bit: 0 đến 255.
        2. Số bit của từng thành phần Company, Factory, Line phải > 0.
        3. Tổng số bit của phân vùng (Company + Factory + Line) bắt buộc đúng bằng 24 bits.
        4. Tổng số bit của toàn bộ mã EPC bắt buộc đúng bằng 96 bits.
        """
        for rec in self:
            if not (0 <= rec.header_value <= 255):
                raise ValidationError(_('Giá trị Header phải nằm trong khoảng từ 0 đến 255 (8 bits).'))
            if rec.company_bits <= 0 or rec.factory_bits <= 0 or rec.line_bits <= 0:
                raise ValidationError(_('Số bit phân bổ cho Company, Factory, Line phải lớn hơn 0.'))
            if rec.company_bits + rec.factory_bits + rec.line_bits != 24:
                raise ValidationError(
                    _('Tổng số bit phân chia Company (%s) + Factory (%s) + Line (%s) bắt buộc phải bằng 24 bits.')
                    % (rec.company_bits, rec.factory_bits, rec.line_bits)
                )
            if rec.total_bits != 96:
                raise ValidationError(_('Tổng số bit của EPC bắt buộc phải bằng đúng 96 bits (hiện tại: %s bits).') % rec.total_bits)

    @api.constrains('is_default', 'active')
    def _check_default_header(self):
        """
        Đảm bảo trong hệ thống chỉ có duy nhất một cấu hình Header được chọn làm mặc định (is_default=True).
        Khi một bản ghi được bật mặc định, các bản ghi khác sẽ tự động bỏ chọn mặc định.
        """
        for rec in self:
            if rec.is_default and rec.active:
                others = self.search([('id', '!=', rec.id), ('is_default', '=', True), ('active', '=', True)])
                if others:
                    others.write({'is_default': False})

    @api.model
    def get_default_header(self):
        """
        Lấy cấu hình Header mặc định đang hoạt động.
        Được gọi khi tạo sê-ri mới hoặc khi cần công thức giải mã chuẩn.

        Cơ chế:
        - Ưu tiên tìm bản ghi có is_default=True và active=True.
        - Nếu không có, lấy bản ghi active đầu tiên.
        - Bọc trong khối try-except để đảm bảo an toàn tuyệt đối trong quá trình
          khởi tạo database khi bảng chưa được tạo.
        """
        try:
            header = self.search([('is_default', '=', True), ('active', '=', True)], limit=1)
            if not header:
                header = self.search([('active', '=', True)], order='id asc', limit=1)
            return header
        except Exception:
            return self.browse()


class ResCompany(models.Model):
    """
    Kế thừa model Công ty có sẵn của Odoo (res.company):
    Bổ sung trường epc_code (mã định danh EPC 12 bits) để định danh công ty trong mã EPC 96-bit.
    """
    _inherit = 'res.company'

    epc_code = fields.Integer(
        string='Mã định danh EPC (Company Code)',
        help='Mã số nguyên định danh công ty, dùng để mã hóa vào trường Company trong EPC (tối đa 12 bits: 1 - 4095).',
    )

    @api.constrains('epc_code')
    def _check_company_epc_code(self):
        """
        Kiểm tra tính hợp lệ và duy nhất của mã epc_code trên res.company:
        1. Phải là số nguyên dương > 0 nếu được nhập.
        2. Không vượt quá 4095 (giới hạn 12 bit của Company trong EPC).
        3. Không trùng lặp với công ty khác trong hệ thống.
        """
        for rec in self:
            if rec.epc_code:
                if rec.epc_code <= 0:
                    raise ValidationError(_('Mã định danh EPC của công ty phải là số nguyên dương lớn hơn 0.'))
                if rec.epc_code >= (1 << 12):
                    raise ValidationError(_('Mã định danh EPC của công ty không được vượt quá 4095 (giới hạn 12 bit).'))
                domain = [('id', '!=', rec.id), ('epc_code', '=', rec.epc_code)]
                if self.search_count(domain):
                    raise ValidationError(_('Mã định danh EPC %s đã được sử dụng bởi công ty khác!') % rec.epc_code)


class MrpWorkcenter(models.Model):
    """
    Kế thừa model Trạm sản xuất (mrp.workcenter) trong Odoo:
    Bổ sung phân loại trạm (Nhà xưởng hoặc Chuyền may), phân cấp Cha - Con
    (Chuyền may trực thuộc Nhà xưởng), và mã số nguyên EPC tương ứng.
    """
    _inherit = 'mrp.workcenter'

    workcenter_type = fields.Selection(
        [
            ('factory', 'Nhà xưởng'),
            ('line', 'Chuyền may'),
            ('other', 'Khác'),
        ],
        string='Loại trạm',
        default='other',
        help='Phân loại trạm làm việc phục vụ nhận diện Nhà xưởng hoặc Chuyền may.',
    )
    parent_id = fields.Many2one(
        'mrp.workcenter',
        string='Thuộc Nhà xưởng',
        domain="[('workcenter_type', '=', 'factory')]",
        ondelete='restrict',
        index=True,
        help='Nhà xưởng quản lý chuyền may này.',
    )
    line_ids = fields.One2many(
        'mrp.workcenter',
        'parent_id',
        string='Danh sách Chuyền may',
        domain="[('workcenter_type', '=', 'line')]",
    )
    epc_code = fields.Integer(
        string='Mã định danh EPC',
        default=0,
        help='Mã số nguyên mã hóa EPC: Factory (tối đa 5 bits: 0 - 31), Chuyền may (tối đa 7 bits: 0 - 127).',
    )

    @api.depends('name', 'workcenter_type', 'parent_id.name')
    def _compute_display_name(self):
        super()._compute_display_name()
        for wc in self:
            if wc.workcenter_type == 'line' and wc.parent_id:
                wc.display_name = f"[{wc.parent_id.name}] {wc.name}"

    @api.constrains('parent_id', 'workcenter_type')
    def _check_workcenter_hierarchy(self):
        if not self._check_recursion():
            raise ValidationError(_('Lỗi cấu trúc lặp vòng: Trạm làm việc không thể trực thuộc chính nó!'))
        for rec in self:
            if rec.workcenter_type == 'line':
                if rec.parent_id and rec.parent_id.workcenter_type != 'factory':
                    raise ValidationError(
                        _('Chuyền may "%s" chỉ có thể trực thuộc một Nhà xưởng (trạm cha phải có loại là "Nhà xưởng").')
                        % rec.name
                    )
            elif rec.workcenter_type == 'factory':
                if rec.parent_id:
                    raise ValidationError(
                        _('Nhà xưởng "%s" là đơn vị cấp cao nhất, không thể trực thuộc trạm làm việc khác!')
                        % rec.name
                    )

    @api.constrains('workcenter_type', 'epc_code', 'parent_id', 'company_id')
    def _check_workcenter_epc_code(self):
        """
        Kiểm tra độ lớn của mã định danh epc_code theo từng loại trạm sản xuất:
        - Nhà xưởng (factory): Chiếm 5 bits trong mã EPC -> Giá trị hợp lệ từ 0 đến 31 (2^5 - 1).
        - Chuyền may (line): Chiếm 7 bits trong mã EPC -> Giá trị hợp lệ từ 0 đến 127 (2^7 - 1).
        Kiểm tra tính duy nhất của mã EPC.
        """
        for rec in self:
            if rec.workcenter_type == 'factory':
                if rec.epc_code < 0 or rec.epc_code >= (1 << 5):
                    raise ValidationError(
                        _('Mã định danh EPC của Nhà xưởng "%s" phải từ 0 đến 31 (giới hạn 5 bits). Thực tế: %s')
                        % (rec.name, rec.epc_code)
                    )
                if rec.epc_code > 0:
                    domain = [
                        ('id', '!=', rec.id),
                        ('workcenter_type', '=', 'factory'),
                        ('epc_code', '=', rec.epc_code),
                    ]
                    if rec.company_id:
                        domain.append(('company_id', '=', rec.company_id.id))
                    if self.search_count(domain):
                        raise ValidationError(
                            _('Mã định danh EPC %s đã được sử dụng bởi một Nhà xưởng khác!')
                            % rec.epc_code
                        )
            elif rec.workcenter_type == 'line':
                if rec.epc_code < 0 or rec.epc_code >= (1 << 7):
                    raise ValidationError(
                        _('Mã định danh EPC của Chuyền may "%s" phải từ 0 đến 127 (giới hạn 7 bits). Thực tế: %s')
                        % (rec.name, rec.epc_code)
                    )
                if rec.parent_id and rec.epc_code > 0:
                    domain = [
                        ('id', '!=', rec.id),
                        ('workcenter_type', '=', 'line'),
                        ('parent_id', '=', rec.parent_id.id),
                        ('epc_code', '=', rec.epc_code),
                    ]
                    if self.search_count(domain):
                        raise ValidationError(
                            _('Mã định danh EPC %s của Chuyền may "%s" đã tồn tại trong cùng Nhà xưởng "%s"!')
                            % (rec.epc_code, rec.name, rec.parent_id.name)
                        )


class T4SqcPlan(models.Model):
    """
    Kế thừa Kế hoạch KCS (t4.sqc.plan):
    Bổ sung liên kết tới Công ty (company_id) từ res.company để kế hoạch mang đầy đủ
    thông tin phục vụ tự động gán sang sê-ri sản phẩm (Company, Factory, Line).
    """
    _inherit = 't4.sqc.plan'

    company_id = fields.Many2one(
        'res.company',
        string='Công ty',
        default=lambda self: self.env.company,
        tracking=True,
        help='Công ty sản xuất/gia công theo kế hoạch.',
    )


class StockLot(models.Model):
    """
    Kế thừa model Quản lý Sê-ri sản phẩm (stock.lot):
    - Sử dụng trường company_id có sẵn của Odoo để liên kết với res.company.
    - Quản lý các trường nguồn gốc: Kế hoạch KCS, Nhà xưởng, Chuyền may.
    - Cung cấp thuật toán tính toán mã định danh EPC nhà sản xuất (manufacturer_epc) 96-bit.
    - Tự động lấy thông tin từ Kế hoạch KCS và tự động sinh mã EPC.
    - Cung cấp hàm giải mã ngược (Decode) từ chuỗi Hex 24 ký tự ra các trường ban đầu.
    """
    _inherit = 'stock.lot'

    plan_id = fields.Many2one(
        't4.sqc.plan',
        string='Kế hoạch KCS',
        tracking=True,
        help='Kế hoạch KCS chứa thông tin Công ty, Nhà xưởng, Chuyền may.',
    )
    factory_id = fields.Many2one(
        'mrp.workcenter',
        string='Nhà xưởng',
        domain="[('workcenter_type', '=', 'factory')]",
        tracking=True,
        help='Nhà xưởng sản xuất sản phẩm.',
    )
    line_id = fields.Many2one(
        'mrp.workcenter',
        string='Chuyền may',
        domain="[('workcenter_type', '=', 'line')]",
        tracking=True,
        help='Chuyền may sản xuất sản phẩm.',
    )

    @api.onchange('plan_id')
    def _onchange_plan_id(self):
        """
        Sự kiện Onchange khi người dùng chọn hoặc thay đổi Kế hoạch KCS trên Form:
        Tự động lấy thông tin từ Kế hoạch KCS đã chọn:
        - Công ty (company_id)
        - Nhà xưởng (factory_id)
        - Chuyền may (line_id)
        - Sản phẩm / Biến thể (product_id) nếu trên lot chưa được chọn.
        """
        if self.plan_id:
            if self.plan_id.company_id:
                self.company_id = self.plan_id.company_id
            if self.plan_id.factory_id:
                self.factory_id = self.plan_id.factory_id
            if self.plan_id.line_id:
                self.line_id = self.plan_id.line_id
            if not self.product_id and self.plan_id.product_id:
                self.product_id = self.plan_id.product_id
            elif not self.product_id and self.plan_id.product_tmpl_id:
                variants = self.plan_id.product_tmpl_id.product_variant_ids
                if len(variants) == 1:
                    self.product_id = variants[0]

    @api.onchange('line_id')
    def _onchange_line_id(self):
        """Khi chọn Chuyền may, tự động điền Nhà xưởng trực thuộc nếu có."""
        if self.line_id and self.line_id.parent_id:
            self.factory_id = self.line_id.parent_id

    @api.onchange('factory_id')
    def _onchange_factory_id(self):
        """Khi đổi Nhà xưởng, nếu Chuyền may hiện tại không thuộc Nhà xưởng mới thì reset."""
        if self.factory_id and self.line_id and self.line_id.parent_id and self.line_id.parent_id != self.factory_id:
            self.line_id = False

    def _find_matching_kcs_plan(self):
        """
        Tìm kế hoạch KCS phù hợp nhất với sê-ri hiện tại để lấy thông tin sản xuất/gia công.

        Thứ tự ưu tiên tìm kiếm:
        1. Kế hoạch đã chọn trực tiếp trên sê-ri (self.plan_id).
        2. Kế hoạch từ phiếu KCS gần nhất (self.sqc_result_id.plan_id).
        3. Kế hoạch từ các phiếu KCS trong lịch sử kiểm tra (self.sqc_result_ids.plan_id).
        4. Kế hoạch KCS đang thực hiện (state='in_progress') của biến thể trong khoảng thời gian hiện tại.
        5. Kế hoạch KCS đang thực hiện gần nhất của biến thể.
        6. Kế hoạch KCS đang thực hiện của mẫu sản phẩm chung (product_tmpl_id).
        7. Kế hoạch KCS gần nhất bất kỳ của sản phẩm.

        Trả về: Recordset t4.sqc.plan phù hợp hoặc False.
        """
        self.ensure_one()
        if self.plan_id:
            return self.plan_id
        if hasattr(self, 'sqc_result_id') and self.sqc_result_id and self.sqc_result_id.plan_id:
            return self.sqc_result_id.plan_id
        if hasattr(self, 'sqc_result_ids') and self.sqc_result_ids:
            plans = self.sqc_result_ids.mapped('plan_id')
            if plans:
                return plans[0]

        Plan = self.env['t4.sqc.plan']
        now = fields.Datetime.now()
        if self.product_id:
            plan = Plan.search([
                ('state', '=', 'in_progress'),
                ('product_id', '=', self.product_id.id),
                ('date_start', '<=', now),
                ('date_end', '>=', now),
            ], limit=1)
            if not plan:
                plan = Plan.search([
                    ('state', '=', 'in_progress'),
                    ('product_id', '=', self.product_id.id),
                ], order='date_start desc, id desc', limit=1)
            if not plan:
                tmpl_id = self.product_id.product_tmpl_id.id
                plan = Plan.search([
                    ('state', '=', 'in_progress'),
                    ('product_tmpl_id', '=', tmpl_id),
                ], order='date_start desc, id desc', limit=1)
            if not plan:
                plan = Plan.search([
                    ('product_id', '=', self.product_id.id),
                ], order='id desc', limit=1)
            return plan
        return False

    def _sync_from_kcs_plan(self, plan=None):
        """
        Đồng bộ thông tin Company, Factory, Line từ Kế hoạch KCS sang sê-ri hiện tại.

        Tham số:
        - plan (tùy chọn): Kế hoạch KCS cụ thể. Nếu không truyền, hệ thống sẽ tự động
          gọi _find_matching_kcs_plan() để xác định kế hoạch tương ứng.

        Cơ chế: Chỉ ghi đè vào các trường còn đang để trống (plan_id, factory_id, line_id)
        hoặc cập nhật company_id nếu kế hoạch có company_id có cấu hình EPC code.
        """
        for lot in self:
            p = plan or lot._find_matching_kcs_plan()
            if p and p.exists():
                vals = {}
                if not lot.plan_id:
                    vals['plan_id'] = p.id
                if p.company_id and (not lot.company_id or not lot.company_id.epc_code):
                    vals['company_id'] = p.company_id.id
                if not lot.factory_id and p.factory_id:
                    vals['factory_id'] = p.factory_id.id
                if not lot.line_id and p.line_id:
                    vals['line_id'] = p.line_id.id
                if vals:
                    lot.write(vals)

    def _default_epc_header(self):
        """
        Hàm xác định giá trị mặc định cho trường cấu hình Header (epc_header_id).
        Kiểm tra trạng thái sẵn sàng của registry Odoo để tránh lỗi truy vấn bảng
        khi hệ thống đang cài đặt/nâng cấp module.
        """
        if not self.env.registry.ready:
            return False
        try:
            return self.env['t4.sqc.epc.header'].get_default_header()
        except Exception:
            return False

    epc_header_id = fields.Many2one(
        't4.sqc.epc.header',
        string='Cấu trúc Header EPC',
        default=_default_epc_header,
        help='Cấu trúc Header và phân bổ bit áp dụng cho mã EPC.',
    )
    sku_id_int = fields.Integer(
        string='SKU ID',
        compute='_compute_epc_source_ids',
        help='Giá trị product.product.id (26 bits).',
    )
    serial_id_int = fields.Integer(
        string='Serial ID',
        compute='_compute_epc_source_ids',
        help='Giá trị stock.lot.id (38 bits).',
    )

    @api.depends('product_id')
    def _compute_epc_source_ids(self):
        """
        Tính toán hiển thị hai giá trị định danh gốc phục vụ mã hóa:
        - sku_id_int: ID số nguyên của biến thể sản phẩm (product.product.id), chiếm 26 bits.
        - serial_id_int: ID số nguyên của sê-ri sản phẩm (stock.lot.id), chiếm 38 bits.
        """
        for rec in self:
            rec.sku_id_int = rec.product_id.id if rec.product_id else 0
            rec.serial_id_int = (rec._origin.id or rec.id) if (rec._origin.id or rec.id) else 0

    def compute_epc_hex(self, header=None, company=None, factory=None, line=None, product=None, lot_id=None):
        """
        Thuật toán cốt lõi: Tính toán và tạo chuỗi mã EPC 96-bit chuẩn Hexadecimal (24 ký tự).

        Tham số:
        - header: Cấu hình Header (mặc định lấy self.epc_header_id hoặc header active mặc định).
        - company: Công ty (res.company, mặc định lấy self.company_id hoặc self.env.company).
        - factory: Nhà xưởng (mặc định lấy self.factory_id).
        - line: Chuyền may (mặc định lấy self.line_id).
        - product: Sản phẩm / Biến thể (mặc định lấy self.product_id).
        - lot_id: ID sê-ri sản phẩm (mặc định lấy self.id).

        Quy trình ghép 96 bit (tương đương 12 byte = 24 ký tự Hex):
        1. Header (8 bits): Dịch trái 88 bit (chiếm bit 88 -> 95).
        2. Company (12 bits): Dịch trái (88 - 12) = 76 bit (chiếm bit 76 -> 87).
        3. Factory (5 bits): Dịch trái (76 - 5) = 71 bit (chiếm bit 71 -> 75).
        4. Line (7 bits): Dịch trái (71 - 7) = 64 bit (chiếm bit 64 -> 70).
           -> Tổng 3 trường Company (12) + Factory (5) + Line (7) = 24 bits (bit 64 -> 87).
        5. SKU (26 bits): Lấy từ product.product.id, dịch trái 38 bit (chiếm bit 38 -> 63).
        6. Serial (38 bits): Lấy từ stock.lot.id, dịch trái 0 bit (chiếm bit 0 -> 37).

        Trả về:
        - Chuỗi Hexadecimal 24 ký tự in hoa (VD: '30138AD8000048400000004E').
        """
        self.ensure_one()
        header_rec = header or self.epc_header_id or self.env['t4.sqc.epc.header'].get_default_header()
        if not header_rec:
            raise ValidationError(_('Chưa cấu hình Cấu trúc Header EPC mặc định.'))

        company_rec = company or self.company_id or self.env.company
        factory_rec = factory or self.factory_id
        line_rec = line or self.line_id
        product_rec = product or self.product_id
        cur_lot_id = lot_id if lot_id is not None else (self.id or 0)

        # Kiểm tra tính đầy đủ của các trường thông tin bắt buộc
        if not company_rec or not company_rec.epc_code:
            raise ValidationError(
                _('Vui lòng chọn Công ty có cấu hình Mã định danh EPC (1 - 4095) để tính mã EPC cho sê-ri "%s".')
                % self.name
            )
        if not factory_rec:
            raise ValidationError(_('Vui lòng chọn Nhà xưởng (Factory) để tính mã EPC cho sê-ri "%s".') % self.name)
        if not line_rec:
            raise ValidationError(_('Vui lòng chọn Chuyền may (Production Line) để tính mã EPC cho sê-ri "%s".') % self.name)
        if not product_rec or not product_rec.id:
            raise ValidationError(_('Sản phẩm (SKU) không hợp lệ để tính mã EPC cho sê-ri "%s".') % self.name)
        if not cur_lot_id:
            raise ValidationError(_('Sê-ri "%s" chưa có ID để tính mã EPC.') % self.name)

        # Lấy giá trị số nguyên và áp dụng mặt nạ bit (bitmask) an toàn
        h_val = header_rec.header_value & 0xFF
        comp_bits = header_rec.company_bits or 12
        fact_bits = header_rec.factory_bits or 5
        line_bits = header_rec.line_bits or 7

        comp_val = (company_rec.epc_code or 0) & ((1 << comp_bits) - 1)
        fact_val = (factory_rec.epc_code or 0) & ((1 << fact_bits) - 1)
        line_val = (line_rec.epc_code or 0) & ((1 << line_bits) - 1)

        # SKU là product.product.id (26 bits)
        sku_val = product_rec.id & ((1 << 26) - 1)
        # Serial number là stock.lot.id (38 bits)
        serial_val = cur_lot_id & ((1 << 38) - 1)

        # Ghép 96 bits nhị phân bằng toán tử dịch bit (<<) và phép bitwise OR (|)
        epc_int = (
            (h_val << 88) |
            (comp_val << (88 - comp_bits)) |
            (fact_val << (88 - comp_bits - fact_bits)) |
            (line_val << 64) |
            (sku_val << 38) |
            serial_val
        )

        # Định dạng chuỗi Hexadecimal 24 ký tự in hoa có đệm '0' bên trái
        return f"{epc_int:024X}"

    def action_generate_manufacturer_epc(self):
        """
        Nút bấm hành động 'Tính mã EPC' trên giao diện Form sê-ri sản phẩm (stock.lot).

        Quy trình xử lý:
        1. Nếu sê-ri còn thiếu thông tin (chưa có Công ty có EPC code, Nhà xưởng, Chuyền may),
           tự động gọi _sync_from_kcs_plan() để lấy thông tin từ Kế hoạch KCS phù hợp.
        2. Tính toán mã EPC 96-bit (chuỗi Hex 24 ký tự) qua hàm compute_epc_hex().
        3. Kiểm tra chống trùng lặp mã EPC: Không cho phép 2 sản phẩm sê-ri khác nhau
           có cùng mã manufacturer_epc trong hệ thống.
        4. Gán mã tính được vào trường lot.manufacturer_epc.
        """
        for lot in self:
            # 1. Tự động lấy thông tin từ kế hoạch KCS nếu còn thiếu
            if not lot.company_id or not lot.company_id.epc_code or not lot.factory_id or not lot.line_id:
                lot._sync_from_kcs_plan()

            epc_hex = lot.compute_epc_hex()
            # Kiểm tra trùng mã EPC với lot khác trong cơ sở dữ liệu
            existing = self.search([
                ('id', '!=', lot.id),
                ('manufacturer_epc', '=', epc_hex),
            ], limit=1)
            if existing:
                raise ValidationError(
                    _('Mã EPC "%s" tính ra đã tồn tại trên sản phẩm sê-ri "%s"!') % (epc_hex, existing.name)
                )
            lot.manufacturer_epc = epc_hex
        return True

    @api.model
    def decode_manufacturer_epc(self, epc_hex, header=None):
        """
        Hàm giải mã (Decode): Chuyển đổi ngược một chuỗi EPC Hex 24 ký tự (96 bits)
        trở lại các thông tin thành phần cấu thành ban đầu.

        Tham số:
        - epc_hex (str): Chuỗi Hexadecimal 24 ký tự.
        - header (tùy chọn): Cấu hình Header dùng để giải mã bit partition.

        Trả về: Dictionary gồm:
        - header_value (int): Giá trị số nguyên của Header (VD: 48).
        - header_hex (str): Mã Hex của Header (VD: '30').
        - company_epc_code (int): Mã định danh EPC của Công ty (12 bits).
        - company_id (int): ID của res.company tương ứng (nếu tìm thấy).
        - company_name (str): Tên của res.company tương ứng.
        - factory_epc_code (int): Mã định danh EPC của Nhà xưởng.
        - line_epc_code (int): Mã định danh EPC của Chuyền may.
        - product_id (int): ID sản phẩm / biến thể (product.product.id).
        - lot_id (int): ID của số sê-ri (stock.lot.id).
        """
        if not epc_hex or len(epc_hex.strip()) != 24:
            raise ValidationError(_('Mã EPC không hợp lệ. Mã EPC 96-bit bắt buộc phải đúng 24 ký tự Hexadecimal.'))

        epc_clean = epc_hex.strip().upper()
        try:
            epc_int = int(epc_clean, 16)
        except ValueError:
            raise ValidationError(_('Mã EPC chứa ký tự không hợp lệ (phải là số Hexadecimal 0-9, A-F).'))

        # Trích xuất 8 bit đầu tiên (bit 88 -> 95) để tìm giá trị Header
        h_val = (epc_int >> 88) & 0xFF

        # Xác định cấu hình Header tương ứng để biết số bit phân bổ của Company/Factory/Line
        header_rec = (
            header
            or (self and hasattr(self, 'epc_header_id') and self.epc_header_id)
            or self.env['t4.sqc.epc.header'].search(
                [('header_value', '=', h_val), ('active', '=', True)],
                order='is_default desc, id asc',
                limit=1
            )
        )
        comp_bits = header_rec.company_bits if header_rec else 12
        fact_bits = header_rec.factory_bits if header_rec else 5
        line_bits = header_rec.line_bits if header_rec else 7

        # Tách bit ngược lại theo đúng vị trí dịch ban đầu
        comp_val = (epc_int >> (88 - comp_bits)) & ((1 << comp_bits) - 1)
        fact_val = (epc_int >> (88 - comp_bits - fact_bits)) & ((1 << fact_bits) - 1)
        line_val = (epc_int >> 64) & ((1 << line_bits) - 1)
        sku_val = (epc_int >> 38) & ((1 << 26) - 1)
        serial_val = epc_int & ((1 << 38) - 1)

        company = self.env['res.company'].search([('epc_code', '=', comp_val)], limit=1)

        return {
            'header_value': h_val,
            'header_hex': f"{h_val:02X}",
            'company_epc_code': comp_val,
            'company_id': company.id if company else False,
            'company_name': company.name if company else '',
            'factory_epc_code': fact_val,
            'line_epc_code': line_val,
            'product_id': sku_val,
            'lot_id': serial_val,
        }

    @api.model_create_multi
    def create(self, vals_list):
        """
        Kế thừa phương thức tạo mới sê-ri sản phẩm (create):

        1. Gán cấu hình Header mặc định (epc_header_id) nếu người dùng chưa chọn.
        2. Tự động nhận diện Kế hoạch KCS:
           - Lấy từ vals['plan_id'] hoặc context ('default_plan_id').
           - Nếu chưa có, tự động tìm Kế hoạch KCS đang thực hiện (state='in_progress')
             của sản phẩm trong khoảng thời gian hiện tại.
           - Kế thừa company_id, factory_id, line_id từ kế hoạch vào vals.
        3. Tạo bản ghi sê-ri qua super().create(vals_list).
        4. Đối với các bản ghi vừa tạo:
           - Bù đắp thông tin từ kế hoạch KCS nếu còn thiếu (_sync_from_kcs_plan).
           - Tự động tính toán mã manufacturer_epc và gán vào sê-ri nếu đủ thông tin
             và chưa có mã.
        """
        # 1. Gán header mặc định nếu chưa chọn
        default_header = self.env['t4.sqc.epc.header'].get_default_header()
        Plan = self.env['t4.sqc.plan']

        for vals in vals_list:
            if default_header and not vals.get('epc_header_id'):
                vals['epc_header_id'] = default_header.id

            # 2. Tự động lấy plan từ vals hoặc context nếu có
            plan_id = vals.get('plan_id') or self.env.context.get('default_plan_id') or self.env.context.get('plan_id')
            plan = False
            if plan_id:
                plan = Plan.browse(plan_id)
            elif vals.get('product_id'):
                # Tìm kế hoạch KCS đang thực hiện của sản phẩm
                prod_id = vals['product_id']
                now = fields.Datetime.now()
                plan = Plan.search([
                    ('state', '=', 'in_progress'),
                    ('product_id', '=', prod_id),
                    ('date_start', '<=', now),
                    ('date_end', '>=', now),
                ], limit=1)
                if not plan:
                    plan = Plan.search([
                        ('state', '=', 'in_progress'),
                        ('product_id', '=', prod_id),
                    ], order='date_start desc, id desc', limit=1)

            # Tự động gán thông tin từ kế hoạch KCS vào vals
            if plan and plan.exists():
                if not vals.get('plan_id'):
                    vals['plan_id'] = plan.id
                if not vals.get('company_id') and plan.company_id:
                    vals['company_id'] = plan.company_id.id
                if not vals.get('factory_id') and plan.factory_id:
                    vals['factory_id'] = plan.factory_id.id
                if not vals.get('line_id') and plan.line_id:
                    vals['line_id'] = plan.line_id.id

            if vals.get('line_id') and not vals.get('factory_id'):
                line_wc = self.env['mrp.workcenter'].browse(vals['line_id'])
                if line_wc.parent_id:
                    vals['factory_id'] = line_wc.parent_id.id

        records = super().create(vals_list)

        # 3. Căn cứ stock.lot được tạo ra: kiểm tra và tính EPC
        for rec in records:
            # Nếu còn thiếu thông tin, thử lấy từ plan_id hoặc tìm kế hoạch KCS
            if not rec.company_id or not rec.company_id.epc_code or not rec.factory_id or not rec.line_id:
                rec._sync_from_kcs_plan()

            # Tự động tính EPC nếu có đủ thông tin
            if not rec.manufacturer_epc and rec.company_id and rec.company_id.epc_code and rec.factory_id and rec.line_id and rec.product_id:
                try:
                    epc_hex = rec.compute_epc_hex()
                    # Kiểm tra trùng lặp trước khi gán
                    existing = self.search([('id', '!=', rec.id), ('manufacturer_epc', '=', epc_hex)], limit=1)
                    if not existing:
                        rec.manufacturer_epc = epc_hex
                except Exception:
                    pass
        return records

import datetime
import pytz
from odoo import Command, api, fields, models
from odoo.exceptions import ValidationError, UserError


class T4SqcResult(models.Model):
    _name = 't4.sqc.result'
    _description = 'KCS Result'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'inspect_time desc, id desc'

    name = fields.Char(
        string='Mã lượt kiểm tra',
        required=True,
        copy=False,
        default='New',
        tracking=True,
    )

    plan_id = fields.Many2one(
        't4.sqc.plan',
        string='Kế hoạch KCS',
        required=True,
        ondelete='restrict',
        index=True,
        tracking=True,
    )
    phase_id = fields.Many2one(
        't4.sqc.phase',
        string='Công đoạn KCS',
        index=True,
        tracking=True,
        domain="[('id', 'in', available_phase_ids)]",
    )
    available_phase_ids = fields.Many2many(
        't4.sqc.phase',
        compute='_compute_available_phase_ids',
        string='Công đoạn khả dụng',
    )
    inspection_id = fields.Many2one(
        't4.sqc.inspection',
        string='Lượt kiểm tra KCS',
        ondelete='set null',
        index=True,
    )

    employee_id = fields.Many2one(
        'hr.employee',
        string='Nhân viên KCS',
        ondelete='restrict',
        index=True,
    )

    product_tmpl_id = fields.Many2one(
        'product.template',
        string='Sản phẩm',
        related='plan_id.product_tmpl_id',
        store=True,
        readonly=True,
    )

    product_id = fields.Many2one(
        'product.product',
        string='Biến thể sản phẩm',
        related='plan_id.product_id',
        store=True,
        readonly=True,
    )

    inspector_id = fields.Many2one(
        'res.users',
        string='Nhân viên KCS',
        required=True,
        default=lambda self: self.env.user,
        tracking=True,
    )

    inspect_time = fields.Datetime(
        string='Thời gian kiểm tra',
        required=True,
        default=fields.Datetime.now,
        tracking=True,
    )

    serial_number = fields.Char(
        string='Serial / Barcode',
        copy=False,
        tracking=True,
        help='Mã định danh duy nhất của con hàng (quét bằng barcode/RFID).',
    )

    lot_id = fields.Many2one(
        'stock.lot',
        string='Số Serial/Lot',
        index=True,
        copy=False,
        tracking=True,
        help='Bản ghi Lot/Serial number tương ứng trong kho/sản xuất.',
    )

    start_time = fields.Datetime(
        string='Thời gian bắt đầu',
        default=fields.Datetime.now,
        copy=False,
        tracking=True,
        help='Thời gian lưu lần 1 khi bắt đầu KCS.',
    )

    end_time = fields.Datetime(
        string='Thời gian kết thúc',
        copy=False,
        tracking=True,
        help='Thời gian lưu lần 2 khi hoàn thành KCS.',
    )

    duration = fields.Char(
        string='Thời gian KCS',
        compute='_compute_duration',
        store=True,
    )

    duration_seconds = fields.Integer(
        string='Thời gian KCS (giây)',
        compute='_compute_duration',
        store=True,
    )

    previous_result_id = fields.Many2one(
        't4.sqc.result',
        string='Lần KCS trước',
        readonly=True,
        copy=False,
        help='Lượt KCS gần nhất trước đó của cùng Barcode này.',
    )

    previous_overall_result = fields.Selection(
        related='previous_result_id.overall_result',
        string='Kết quả lần trước',
        readonly=True,
    )

    history_result_ids = fields.Many2many(
        't4.sqc.result',
        compute='_compute_history_results',
        string='Lịch sử KCS của Barcode',
    )

    history_count = fields.Integer(
        string='Số lượt KCS',
        compute='_compute_history_results',
    )

    defect_count = fields.Integer(
        string='Số lỗi phát hiện',
        compute='_compute_history_defect_stats',
        store=True,
    )

    repaired_count = fields.Integer(
        string='Số lỗi đã sửa',
        compute='_compute_history_defect_stats',
        store=True,
    )

    total_criteria_count = fields.Integer(
        string='Tổng số tiêu chí KCS',
        compute='_compute_history_defect_stats',
        store=True,
    )

    overall_result = fields.Selection(
        [
            ('in_progress', 'Đang KCS'),
            ('pass', 'OK'),
            ('fail', 'FAILED'),
            ('repaired', 'Đã sửa chữa'),
            ('unrepairable', 'Không thể sửa'),
        ],
        string='Kết quả',
        store=True,
        tracking=True,
        copy=False,
    )

    defect_line_ids = fields.One2many(
        't4.sqc.result.defect',
        'result_id',
        string='Lỗi ghi nhận',
    )

    document_image_front = fields.Image(
        string='Ảnh sản phẩm - Mặt trước',
        compute='_compute_document_images',
        help='Dùng làm ảnh nền để vẽ lại vị trí lỗi đã đánh dấu tại Kiosk.',
    )

    document_image_back = fields.Image(
        string='Ảnh sản phẩm - Mặt sau',
        compute='_compute_document_images',
        help='Dùng làm ảnh nền để vẽ lại vị trí lỗi đã đánh dấu tại Kiosk.',
    )

    @api.depends('plan_id', 'plan_id.document_id', 'product_tmpl_id')
    def _compute_document_images(self):
        for record in self:
            document = False
            if record.plan_id:
                document = record.plan_id.document_id or record.plan_id._find_kcs_document()
            if not document and record.product_tmpl_id:
                document = self.env['t4.sqc.document'].search([
                    ('product_tmpl_id', '=', record.product_tmpl_id.id),
                    ('active', '=', True),
                ], order='id desc', limit=1)
            record.document_image_front = document.product_image if document else False
            record.document_image_back = document.product_image_back if document else False
    repair_defect_line_ids = fields.One2many(
        't4.sqc.result.defect',
        'result_id',
        string='Lỗi cần sửa chữa',
        domain=[('is_defect', '=', True)],
    )

    is_repair = fields.Boolean(
        string='Là phiếu sửa chữa',
        default=False,
        index=True,
    )

    source_result_id = fields.Many2one(
        't4.sqc.result',
        string='Lượt KCS gốc',
        domain="[('is_repair', '=', False)]",
        tracking=True,
    )

    repair_ids = fields.One2many(
        't4.sqc.result',
        'source_result_id',
        string='Phiếu sửa chữa liên quan',
    )

    repair_count = fields.Integer(
        string='Số phiếu sửa chữa',
        compute='_compute_repair_count',
    )

    repair_state = fields.Selection(
        [
            ('draft', 'Chờ sửa chữa'),
            ('in_progress', 'Đang sửa chữa'),
            ('done', 'Đã sửa xong'),
            ('cancel', 'Không thể sửa'),
        ],
        string='Trạng thái sửa chữa',
        default='draft',
        tracking=True,
    )

    repairer_id = fields.Many2one(
        'res.users',
        string='Người sửa chữa',
        default=lambda self: self.env.user,
        tracking=True,
    )

    repair_time = fields.Datetime(
        string='Thời gian hoàn tất sửa',
        tracking=True,
    )

    repair_note = fields.Text(
        string='Ghi chú sửa chữa',
    )

    _sql_constraints = [
        ('name_uniq', 'unique(name)', 'Mã lượt kiểm tra đã tồn tại.'),
    ]

    @api.depends('start_time', 'end_time', 'create_date', 'write_date')
    def _compute_duration(self):
        for rec in self:
            s = rec.start_time or rec.create_date
            e = rec.end_time or (rec.write_date if rec.end_time else False)
            if s and e and e >= s:
                total_sec = int((e - s).total_seconds())
                rec.duration_seconds = total_sec
                minutes, seconds = divmod(total_sec, 60)
                hours, minutes = divmod(minutes, 60)
                if hours > 0:
                    rec.duration = f"{hours} giờ {minutes:02d} phút {seconds:02d} giây"
                elif minutes > 0:
                    rec.duration = f"{minutes} phút {seconds:02d} giây"
                else:
                    rec.duration = f"{seconds} giây"
            else:
                rec.duration_seconds = 0
                rec.duration = False

    @api.depends('defect_line_ids', 'defect_line_ids.is_defect', 'defect_line_ids.is_repaired')
    def _compute_history_defect_stats(self):
        for record in self:
            record.total_criteria_count = len(record.defect_line_ids)
            record.defect_count = len(record.defect_line_ids.filtered(lambda l: l.is_defect))
            record.repaired_count = len(record.defect_line_ids.filtered(lambda l: l.is_defect and l.is_repaired))

    @api.depends('serial_number')
    def _compute_history_results(self):
        for record in self:
            serial = (record.serial_number or '').strip()
            if serial:
                domain = [('serial_number', '=', serial)]
                records = self.search(domain, order='inspect_time desc, id desc')
                record.history_result_ids = records
                record.history_count = len(records)
            else:
                record.history_result_ids = self.env['t4.sqc.result']
                record.history_count = 0

    def action_view_history(self):
        self.ensure_one()
        serial = (self.serial_number or '').strip()
        domain = [('serial_number', '=', serial)] if serial else [('id', '=', self.id)]
        return {
            'name': f'Lịch sử các lần KCS - Barcode: {serial}',
            'type': 'ir.actions.act_window',
            'res_model': 't4.sqc.result',
            'view_mode': 'list,form',
            'views': [
                (self.env.ref('t4_sqc.view_t4_sqc_result_history_list').id, 'list'),
                (self.env.ref('t4_sqc.view_t4_sqc_result_history_popup').id, 'form'),
            ],
            'domain': domain,
            'context': {
                'default_serial_number': serial,
                'create': False,
                'edit': False,
                'delete': False,
            },
            'target': 'current',
        }

    def action_open_history_detail_popup(self):
        self.ensure_one()
        # Đảm bảo nạp đầy đủ tiêu chí kiểm tra từ tài liệu nếu phiếu chưa có defect lines
        if not self.defect_line_ids and self.plan_id:
            lines = self._get_document_defects_vals()
            if lines:
                self.write({
                    'defect_line_ids': [Command.create(vals) for vals in lines]
                })
        return {
            'name': f'Chi tiết kiểm tra KCS - {self.name} (Barcode: {self.serial_number or ""})',
            'type': 'ir.actions.act_window',
            'res_model': 't4.sqc.result',
            'view_mode': 'form',
            'res_id': self.id,
            'views': [(self.env.ref('t4_sqc.view_t4_sqc_result_history_popup').id, 'form')],
            'target': 'new',
            'context': {
                'create': False,
                'edit': False,
                'delete': False,
            },
        }

    def action_finish_inspection(self):
        self.ensure_one()
        now = fields.Datetime.now()
        vals = {'end_time': now}
        if not self.start_time:
            vals['start_time'] = self.create_date or now
        self.write(vals)
        return True

    @api.model
    def _find_today_plan(self, barcode=False, product_tmpl_id=False, product_id=False):
        """Tìm kế hoạch KCS của ngày hôm đó:
        - Xác định khoảng thời gian ngày hôm nay theo timezone của user.
        - Tìm các kế hoạch có thời gian hiệu lực bao gồm ngày hôm nay:
          + date_start <= utc_end
          + date_end >= utc_start hoặc date_end là False
        - Ưu tiên kế hoạch theo sản phẩm nếu có barcode/product_id/product_tmpl_id.
        - Ưu tiên kế hoạch 'in_progress' so với 'draft'.
        - Tự động nạp document_id nếu kế hoạch chưa gán.
        """
        tz_name = self.env.context.get('tz') or self.env.user.tz or 'UTC'
        try:
            user_tz = pytz.timezone(tz_name)
        except Exception:
            user_tz = pytz.UTC

        today = fields.Date.context_today(self)
        local_start = user_tz.localize(datetime.datetime.combine(today, datetime.time.min))
        local_end = user_tz.localize(datetime.datetime.combine(today, datetime.time.max))
        utc_start = local_start.astimezone(pytz.UTC).replace(tzinfo=None)
        utc_end = local_end.astimezone(pytz.UTC).replace(tzinfo=None)

        base_domain = [
            ('state', 'in', ['in_progress', 'draft']),
            ('date_start', '<=', utc_end),
            '|', ('date_end', '>=', utc_start), ('date_end', '=', False),
        ]

        p_tmpl_id = product_tmpl_id
        p_id = product_id

        if not p_tmpl_id and barcode:
            b_str = barcode.strip()
            lot = self.env['stock.lot'].search([
                '|', '|', '|', '|',
                ('name', '=', b_str),
                ('customer_epc', '=', b_str),
                ('customer_tid', '=', b_str),
                ('manufacturer_epc', '=', b_str),
                ('manufacturer_tid', '=', b_str),
            ], limit=1)
            if lot and lot.product_id:
                p_tmpl_id = lot.product_id.product_tmpl_id.id
                p_id = lot.product_id.id

        plan = False
        Plan = self.env['t4.sqc.plan']

        # 1. Tìm kế hoạch theo đúng sản phẩm
        if p_tmpl_id:
            domain_product = base_domain + [('product_tmpl_id', '=', p_tmpl_id)]
            if p_id:
                plan = Plan.search(
                    domain_product + [('product_id', '=', p_id)],
                    order='state desc, date_start desc, id desc',
                    limit=1,
                )
            if not plan:
                plan = Plan.search(
                    domain_product,
                    order='state desc, date_start desc, id desc',
                    limit=1,
                )

        # 2. Nếu barcode chưa có sản phẩm trong hệ thống, lấy kế hoạch đang chạy cho ngày hôm nay
        if not plan and not p_tmpl_id:
            plan = Plan.search(
                base_domain,
                order='state desc, date_start desc, id desc',
                limit=1,
            )

        # Đảm bảo kế hoạch có document_id
        if plan and not plan.document_id:
            doc = plan._find_kcs_document()
            if doc:
                plan.document_id = doc.id

        return plan

    @api.model
    def action_scan_barcode(self, barcode):
        """Xử lý quét/nhập barcode từ giao diện Kết quả KCS:
        1. Tìm Kế hoạch KCS của ngày hôm đó:
           - Nếu không có kế hoạch KCS của ngày hôm đó: Thông báo không có kế hoạch KCS.
           - Nếu có: Lấy thông tin từ tài liệu KCS trong kế hoạch KCS đó.
        2. Nếu barcode đã tồn tại và kết quả gần nhất là 'fail':
           Thông báo chưa được sửa chữa.
        3. Nếu barcode đã tồn tại và kết quả gần nhất là 'unrepairable':
           Thông báo không thể sửa.
        4. Nếu barcode đã tồn tại và kết quả là 'repaired' (hoặc 'pass'):
           Tạo mới phiếu KCS với barcode, kế hoạch KCS ngày hôm nay, lỗi từ tài liệu KCS, mở form.
        5. Nếu barcode chưa tồn tại:
           Tạo mới 1 phiếu KCS với kế hoạch KCS ngày hôm nay, lỗi từ tài liệu KCS, mở form.
        """
        barcode = (barcode or '').strip()
        if not barcode:
            return False

        domain = [
            ('serial_number', '=', barcode),
            ('is_repair', '=', False),
        ]
        prev = self.search(domain, order='id desc', limit=1)

        # 1. Barcode đã tồn tại và kết quả gần nhất là 'fail' -> Thông báo chưa được sửa chữa
        if prev and prev.overall_result == 'fail':
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Chưa sửa chữa!',
                    'message': f'Barcode "{barcode}" đang có lỗi ở phiếu {prev.name} và CHƯA ĐƯỢC SỬA CHỮA!\n\nVui lòng hoàn thành sửa chữa trước khi kiểm tra lại.',
                    'type': 'danger',
                    'sticky': True,
                    'next': {
                        'name': f'Sửa chữa KCS - {prev.name}',
                        'type': 'ir.actions.act_window',
                        'res_model': 't4.sqc.result',
                        'view_mode': 'form',
                        'res_id': prev.id,
                        'views': [(self.env.ref('t4_sqc.view_t4_sqc_repair_form').id, 'form')],
                        'target': 'current',
                    },
                },
            }

        # 2. Barcode đã tồn tại và kết quả gần nhất là 'unrepairable' -> Thông báo không thể sửa
        if prev and prev.overall_result == 'unrepairable':
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Không thể sửa!',
                    'message': f'Barcode "{barcode}" đã được xác định là KHÔNG THỂ SỬA ở phiếu {prev.name}!\n\nKhông thể tạo phiếu kiểm tra mới cho sản phẩm này.',
                    'type': 'danger',
                    'sticky': True,
                    'next': {
                        'name': f'Sửa chữa KCS - {prev.name}',
                        'type': 'ir.actions.act_window',
                        'res_model': 't4.sqc.result',
                        'view_mode': 'form',
                        'res_id': prev.id,
                        'views': [(self.env.ref('t4_sqc.view_t4_sqc_repair_form').id, 'form')],
                        'target': 'current',
                    },
                },
            }

        # 3. Lấy kế hoạch KCS của ngày hôm đó
        plan = self._find_today_plan(
            barcode=barcode,
            product_tmpl_id=prev.product_tmpl_id.id if prev and prev.product_tmpl_id else False,
            product_id=prev.product_id.id if prev and prev.product_id else False,
        )

        if not plan:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Không có kế hoạch KCS!',
                    'message': 'Không có kế hoạch KCS cho ngày hôm nay!\nVui lòng tạo hoặc kích hoạt Kế hoạch KCS trước khi kiểm tra.',
                    'type': 'warning',
                    'sticky': True,
                },
            }

        # 4. Lấy thông tin từ tài liệu KCS trong kế hoạch KCS đó
        dummy = self.new({'plan_id': plan.id})
        plan_defects_vals = dummy._get_document_defects_vals()

        lot = self.env['stock.lot'].search([('name', '=', barcode)], limit=1)

        if not prev:
            # Barcode chưa tồn tại -> Tạo mới 1 phiếu KCS
            vals = {
                'serial_number': barcode,
                'plan_id': plan.id,
                'overall_result': 'in_progress',
                'start_time': fields.Datetime.now(),
            }
            if lot:
                vals['lot_id'] = lot.id
            if plan_defects_vals:
                vals['defect_line_ids'] = [
                    Command.create(dval) for dval in plan_defects_vals
                ]

            new_result = self.create(vals)
            return {
                'name': f'Kết quả KCS - {new_result.name}',
                'type': 'ir.actions.act_window',
                'res_model': 't4.sqc.result',
                'view_mode': 'form',
                'res_id': new_result.id,
                'views': [(self.env.ref('t4_sqc.view_t4_sqc_result_form').id, 'form')],
                'target': 'current',
                'context': {'create': False},
            }

        # Barcode đã tồn tại và kết quả là 'repaired' (hoặc 'pass') -> Tạo mới phiếu KCS kiểm tra lại
        prev_defect_map = {
            l.defect_id.id: l
            for l in prev.defect_line_ids
        }

        lines = []
        seen_defects = set()
        for dval in plan_defects_vals:
            def_id = dval['defect_id']
            seen_defects.add(def_id)
            prev_line = prev_defect_map.get(def_id)
            doc_line_id = dval.get('document_line_id') or (prev_line.document_line_id.id if prev_line and prev_line.document_line_id else False)
            lines.append(Command.create({
                'document_line_id': doc_line_id,
                'defect_id': def_id,
                'severity_id': dval.get('severity_id'),
                'location': prev_line.location if prev_line else dval.get('location'),
                'note': prev_line.note if prev_line else dval.get('note'),
                'is_defect': False,
                'is_repaired': False,
            }))

        for def_id, prev_line in prev_defect_map.items():
            if def_id not in seen_defects:
                lines.append(Command.create({
                    'document_line_id': prev_line.document_line_id.id if prev_line and prev_line.document_line_id else False,
                    'defect_id': def_id,
                    'severity_id': prev_line.severity_id.id if prev_line.severity_id else False,
                    'location': prev_line.location,
                    'note': prev_line.note,
                    'is_defect': False,
                    'is_repaired': False,
                }))

        vals = {
            'serial_number': barcode,
            'plan_id': plan.id,
            'previous_result_id': prev.id,
            'overall_result': 'in_progress',
            'start_time': fields.Datetime.now(),
            'defect_line_ids': lines,
        }
        if prev.lot_id:
            vals['lot_id'] = prev.lot_id.id
        elif lot:
            vals['lot_id'] = lot.id

        new_result = self.create(vals)
        return {
            'name': f'Kiểm tra lại KCS - {new_result.name}',
            'type': 'ir.actions.act_window',
            'res_model': 't4.sqc.result',
            'view_mode': 'form',
            'res_id': new_result.id,
            'views': [(self.env.ref('t4_sqc.view_t4_sqc_result_form').id, 'form')],
            'target': 'current',
            'context': {'create': False},
        }

    @api.model
    def action_scan_repair_barcode(self, barcode):
        """Xử lý quét/nhập barcode từ giao diện Sửa chữa KCS:
        1. Tìm phiếu KCS gần nhất của barcode này.
        2. Nếu không tìm thấy: Báo chưa từng qua KCS.
        3. Nếu tìm thấy và kết quả là 'fail': Mở ngay form Sửa chữa để sửa lỗi.
        4. Nếu tìm thấy và kết quả là 'repaired': Thông báo đã sửa chữa xong, mở form để xem.
        5. Nếu tìm thấy và kết quả là 'unrepairable': Thông báo không thể sửa, mở form để xem.
        6. Nếu tìm thấy và kết quả là 'pass': Thông báo sản phẩm đạt chuẩn, không có lỗi.
        7. Nếu tìm thấy và kết quả là 'in_progress': Thông báo đang KCS chưa xong.
        """
        barcode = (barcode or '').strip()
        if not barcode:
            return False

        domain = [
            ('serial_number', '=', barcode),
            ('is_repair', '=', False),
        ]
        prev = self.search(domain, order='id desc', limit=1)

        if not prev:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Chưa kiểm tra KCS!',
                    'message': f'Barcode "{barcode}" chưa có phiếu kiểm tra KCS nào trong hệ thống!\nVui lòng chuyển sang giao diện "Kết quả KCS" để quét kiểm tra trước.',
                    'type': 'danger',
                    'sticky': True,
                },
            }

        repair_form_id = self.env.ref('t4_sqc.view_t4_sqc_repair_form').id

        # 1. Barcode có lỗi FAILED -> Mở trực tiếp form sửa chữa
        if prev.overall_result == 'fail':
            return {
                'name': f'Sửa chữa KCS - {prev.name}',
                'type': 'ir.actions.act_window',
                'res_model': 't4.sqc.result',
                'view_mode': 'form',
                'res_id': prev.id,
                'views': [(repair_form_id, 'form')],
                'target': 'current',
                'context': {'create': False},
            }

        # 2. Barcode đã sửa chữa xong
        if prev.overall_result == 'repaired':
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Đã sửa chữa!',
                    'message': f'Barcode "{barcode}" đã được sửa chữa hoàn tất ở phiếu {prev.name}!',
                    'type': 'warning',
                    'sticky': True,
                    'next': {
                        'name': f'Sửa chữa KCS - {prev.name}',
                        'type': 'ir.actions.act_window',
                        'res_model': 't4.sqc.result',
                        'view_mode': 'form',
                        'res_id': prev.id,
                        'views': [(repair_form_id, 'form')],
                        'target': 'current',
                        'context': {'create': False},
                    },
                },
            }

        # 3. Barcode không thể sửa
        if prev.overall_result == 'unrepairable':
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Không thể sửa!',
                    'message': f'Barcode "{barcode}" đã được xác định là KHÔNG THỂ SỬA ở phiếu {prev.name}!',
                    'type': 'danger',
                    'sticky': True,
                    'next': {
                        'name': f'Sửa chữa KCS - {prev.name}',
                        'type': 'ir.actions.act_window',
                        'res_model': 't4.sqc.result',
                        'view_mode': 'form',
                        'res_id': prev.id,
                        'views': [(repair_form_id, 'form')],
                        'target': 'current',
                        'context': {'create': False},
                    },
                },
            }

        # 4. Barcode đạt chuẩn (OK/PASS)
        if prev.overall_result == 'pass':
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Sản phẩm đạt chuẩn!',
                    'message': f'Barcode "{barcode}" đạt chuẩn (OK) ở phiếu {prev.name}, không có lỗi nào cần sửa chữa.',
                    'type': 'info',
                    'sticky': True,
                },
            }

        # 5. Barcode đang KCS
        if prev.overall_result == 'in_progress':
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Đang kiểm tra KCS!',
                    'message': f'Barcode "{barcode}" đang được kiểm tra KCS ở phiếu {prev.name} và chưa hoàn thành.',
                    'type': 'warning',
                    'sticky': True,
                },
            }

        return False

    @api.onchange('serial_number')
    def _onchange_serial_number(self):
        if not self.serial_number:
            self.previous_result_id = False
            return

        if self.is_repair:
            return

        barcode = self.serial_number.strip()
        self.serial_number = barcode

        origin_id = self._origin.id if self._origin else (self.id if isinstance(self.id, int) else False)
        domain = [
            ('serial_number', '=', barcode),
            ('is_repair', '=', False),
        ]
        if origin_id:
            domain.append(('id', '!=', origin_id))

        prev_results = self.search(domain, order='id desc', limit=1)
        if prev_results:
            prev = prev_results[0]
            # Nếu barcode tồn tại và kết quả là FAIL -> Cảnh báo chưa được sửa chữa
            if prev.overall_result == 'fail':
                self.serial_number = False
                self.previous_result_id = False
                return {
                    'warning': {
                        'title': 'Chưa sửa chữa!',
                        'message': (
                            f'Barcode "{barcode}" đang có lỗi ở phiếu {prev.name} và CHƯA ĐƯỢC SỬA CHỮA!\n\n'
                            'Vui lòng hoàn thành sửa chữa cho phiếu trước khi kiểm tra lại.'
                        ),
                    }
                }

            # Nếu barcode tồn tại và kết quả là UNREPAIRABLE -> Cảnh báo không thể sửa
            if prev.overall_result == 'unrepairable':
                self.serial_number = False
                self.previous_result_id = False
                return {
                    'warning': {
                        'title': 'Không thể sửa!',
                        'message': (
                            f'Barcode "{barcode}" đã được xác định là KHÔNG THỂ SỬA ở phiếu {prev.name}!\n\n'
                            'Không thể tạo phiếu kiểm tra mới cho sản phẩm này.'
                        ),
                    }
                }

            # Lấy kế hoạch KCS của ngày hôm đó
            today_plan = self._find_today_plan(
                barcode=barcode,
                product_tmpl_id=prev.product_tmpl_id.id if prev.product_tmpl_id else False,
                product_id=prev.product_id.id if prev.product_id else False,
            )
            if not today_plan:
                self.serial_number = False
                self.previous_result_id = False
                return {
                    'warning': {
                        'title': 'Không có kế hoạch KCS!',
                        'message': 'Không có kế hoạch KCS cho ngày hôm nay!\nVui lòng tạo hoặc kích hoạt Kế hoạch KCS trước khi kiểm tra.',
                    }
                }

            self.previous_result_id = prev.id
            if prev.lot_id:
                self.lot_id = prev.lot_id
            self.plan_id = today_plan

            plan_defects_vals = self._get_document_defects_vals()
            prev_defect_map = {
                l.defect_id.id: l
                for l in prev.defect_line_ids
            }

            lines = []
            seen_defects = set()
            for dval in plan_defects_vals:
                def_id = dval['defect_id']
                seen_defects.add(def_id)
                prev_line = prev_defect_map.get(def_id)
                lines.append(Command.create({
                    'defect_id': def_id,
                    'severity_id': dval.get('severity_id'),
                    'location': prev_line.location if prev_line else dval.get('location'),
                    'note': prev_line.note if prev_line else dval.get('note'),
                    'is_defect': False,
                    'is_repaired': False,
                }))

            for def_id, prev_line in prev_defect_map.items():
                if def_id not in seen_defects:
                    lines.append(Command.create({
                        'defect_id': def_id,
                        'severity_id': prev_line.severity_id.id if prev_line.severity_id else False,
                        'location': prev_line.location,
                        'note': prev_line.note,
                        'is_defect': False,
                        'is_repaired': False,
                    }))

            if lines:
                self.defect_line_ids = [Command.clear()] + lines
        else:
            self.previous_result_id = False
            lot = self.env['stock.lot'].search([('name', '=', barcode)], limit=1)
            if lot:
                self.lot_id = lot.id

            today_plan = self._find_today_plan(barcode=barcode)
            if not today_plan:
                self.serial_number = False
                return {
                    'warning': {
                        'title': 'Không có kế hoạch KCS!',
                        'message': 'Không có kế hoạch KCS cho ngày hôm nay!\nVui lòng tạo hoặc kích hoạt Kế hoạch KCS trước khi kiểm tra.',
                    }
                }

            self.plan_id = today_plan
            self._load_defect_lines()

    @api.depends('repair_ids')
    def _compute_repair_count(self):
        for record in self:
            record.repair_count = len(record.repair_ids)

    @api.onchange('source_result_id')
    def _onchange_source_result_id(self):
        if self.source_result_id:
            self.plan_id = self.source_result_id.plan_id
            self.serial_number = self.source_result_id.serial_number
            failed_defects = self.source_result_id.defect_line_ids.filtered(lambda l: l.is_defect)
            self.defect_line_ids = [Command.clear()] + [
                Command.create({
                    'defect_id': line.defect_id.id,
                    'severity_id': line.severity_id.id,
                    'location': line.location,
                    'location_points': line.location_points,
                    'note': line.note,
                    'is_defect': True,
                    'is_repaired': False,
                    'repair_note': False,
                })
                for line in failed_defects
            ]

    @api.depends('plan_id')
    def _compute_available_phase_ids(self):
        for record in self:
            if record.plan_id:
                document = (
                    record.plan_id.document_id
                    or record.plan_id._find_kcs_document()
                )
                # Cấu hình công đoạn theo tài liệu (t4.sqc.document.phase) đã bị
                # gỡ khỏi module; chỉ dùng nếu mô hình tài liệu còn cung cấp.
                if document and hasattr(document, '_get_phase_configs'):
                    configs = document._get_phase_configs()
                    record.available_phase_ids = configs.mapped('phase_id')
                    continue
            record.available_phase_ids = self.env['t4.sqc.phase']

    def _determine_overall_result(self):
        """Xác định kết quả dựa trên các dòng lỗi:
        - Chỉ cần có 1 lỗi có is_unrepairable = True -> trả về 'unrepairable'.
        - Nếu đang là 'unrepairable' -> giữ nguyên 'unrepairable'.
        - Nếu là phiếu sửa chữa:
          + Nếu có lỗi is_unrepairable -> 'unrepairable'.
          + Nếu tất cả lỗi is_defect đã có is_repaired=True -> 'repaired'.
          + Ngược lại -> 'fail'.
        - Nếu là phiếu KCS thông thường:
          + Lấy tất cả các lỗi có is_defect = True.
          + Nếu có lỗi -> 'fail'.
          + Không có lỗi nào -> 'pass'.
        """
        lines = self.repair_defect_line_ids if self.is_repair else self.defect_line_ids
        if not lines:
            lines = self.defect_line_ids

        # 1. Chỉ cần có 1 lỗi không thể sửa thì kết quả là không thể sửa
        if any(lines.mapped('is_unrepairable')):
            return 'unrepairable'

        if self.overall_result == 'unrepairable':
            return 'unrepairable'

        failed_lines = lines.filtered(lambda l: l.is_defect)

        if self.is_repair:
            if failed_lines and all(failed_lines.mapped('is_repaired')):
                return 'repaired'
            if self.overall_result == 'repaired':
                return 'repaired'
            return 'fail'

        if failed_lines:
            return 'fail'
        return 'pass'

    @api.onchange('defect_line_ids', 'repair_defect_line_ids')
    def _onchange_defect_line_ids(self):
        lines = self.repair_defect_line_ids if self.is_repair else self.defect_line_ids
        if any(lines.mapped('is_unrepairable')):
            self.overall_result = 'unrepairable'
        elif self.overall_result or self._origin.id:
            self.overall_result = self._determine_overall_result()

    def _get_document_defects_vals(self):
        """Lấy danh sách tất cả thông tin lỗi từ Tiêu chí kiểm tra trong Tài liệu KCS của sản phẩm theo Kế hoạch KCS:
        Kế hoạch KCS -> Tài liệu KCS -> Tiêu chí kiểm tra (line_ids) -> Mã lỗi.
        Bỏ qua công đoạn KCS (Phase).
        """
        self.ensure_one()
        if not self.plan_id:
            return []

        document = (
            self.plan_id.document_id
            or self.plan_id._find_kcs_document()
        )
        if not document:
            return []

        vals_list = []
        seen = set()

        # Lấy trực tiếp từ các tiêu chí kiểm tra (line_ids) trong tài liệu KCS
        lines = document.line_ids.sorted(lambda l: (l.sequence, l.id))
        for line in lines:
            if not line.defect_id:
                continue
            key = (line.defect_id.id, line.location or False)
            if key not in seen:
                seen.add(key)
                vals_list.append({
                    'document_line_id': line.id,
                    'defect_id': line.defect_id.id,
                    'severity_id': line.defect_id.severity_id.id if line.defect_id.severity_id else False,
                    'location': line.location or False,
                    'note': line.instruction_text or False,
                    'is_defect': False,
                    'is_repaired': False,
                })

        return vals_list

    def _load_defect_lines(self):
        new_lines_vals = self._get_document_defects_vals()
        self.defect_line_ids = [Command.clear()] + [
            Command.create(vals) for vals in new_lines_vals
        ]

    @api.onchange('plan_id')
    def _onchange_plan_id(self):
        if self.is_repair:
            return
        self._load_defect_lines()

    def action_reload_defects(self):
        """Nút tải lại danh sách lỗi từ Kế hoạch KCS."""
        for record in self:
            if not record.is_repair:
                record._load_defect_lines()
        return True

    def action_repair_start(self):
        self.ensure_one()
        self.write({'repair_state': 'in_progress'})

    def action_complete_repair(self):
        """Hoàn tất sửa chữa:
        - Kiểm tra nếu có bất kỳ lỗi nào có is_unrepairable=True:
          -> Cập nhật ngay kết quả là 'unrepairable' và đồng bộ stock.lot ngay lập tức.
        - Nếu không có lỗi unrepairable:
          + Kiểm tra xem tất cả các lỗi có is_defect=True đã được tích is_repaired=True chưa:
            * Nếu chưa: cảnh báo UserError rằng vẫn còn lỗi chưa sửa.
            * Nếu đã tích hết: đổi kết quả sang 'repaired', ghi nhận người sửa và thời gian.
        - Cập nhật trạng thái ngay lập tức (cả phiếu và stock.lot).
        """
        self.ensure_one()
        lines = self.repair_defect_line_ids or self.defect_line_ids
        failed_lines = lines.filtered(lambda l: l.is_defect)

        if not failed_lines:
            raise UserError('Phiếu này không có lỗi nào cần sửa chữa!')

        # 1. Chỉ cần có 1 lỗi không thể sửa -> Kết quả sẽ là Không thể sửa
        unrepairable_lines = failed_lines.filtered(lambda l: l.is_unrepairable)
        if unrepairable_lines:
            return self.action_set_unrepairable()

        # 2. Kiểm tra xem tất cả lỗi đã được sửa chữa chưa
        unrepaired = failed_lines.filtered(lambda l: not l.is_repaired)
        if unrepaired:
            def_names = ', '.join(unrepaired.mapped('defect_id.name')[:3])
            more = f' và {len(unrepaired) - 3} lỗi khác' if len(unrepaired) > 3 else ''
            raise UserError(
                f'Vẫn còn {len(unrepaired)} lỗi chưa được sửa chữa ({def_names}{more})!\n\n'
                'Vui lòng tích chọn "Đã sửa chữa" cho toàn bộ lỗi trước khi bấm hoàn tất, '
                'hoặc chọn "Không thể sửa" ở lỗi tương ứng nếu không khắc phục được.'
            )

        # 3. Tất cả lỗi đã sửa thành công -> kết quả là 'repaired'
        vals = {
            'overall_result': 'repaired',
            'repair_state': 'done',
            'repair_time': fields.Datetime.now(),
            'repairer_id': self.env.user.id,
        }
        self.with_context(skip_overall_result_update=True).write(vals)
        self._sync_lot()

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Hoàn tất sửa chữa!',
                'message': f'Đã cập nhật trạng thái "Đã sửa chữa" thành công cho phiếu {self.name}.',
                'type': 'success',
                'sticky': False,
                'next': {'type': 'ir.actions.client', 'tag': 'reload'},
            },
        }

    def action_set_unrepairable(self):
        """Đánh dấu sản phẩm là Không thể sửa và cập nhật trạng thái ngay lập tức."""
        self.ensure_one()
        vals = {
            'overall_result': 'unrepairable',
            'repair_state': 'done',
            'repair_time': fields.Datetime.now(),
            'repairer_id': self.env.user.id,
        }
        self.with_context(skip_overall_result_update=True).write(vals)
        self._sync_lot()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Không thể sửa!',
                'message': f'Phiếu {self.name} đã được đánh dấu là "Không thể sửa".',
                'type': 'danger',
                'sticky': False,
                'next': {'type': 'ir.actions.client', 'tag': 'reload'},
            },
        }

    def action_repair_done(self):
        return self.action_complete_repair()

    def action_repair_cancel(self):
        self.ensure_one()
        self.write({'repair_state': 'cancel'})

    def action_open_repair_form(self):
        """Mở giao diện sửa chữa trên chính record KCS này (không tạo record mới)."""
        self.ensure_one()
        return {
            'name': f'Sửa chữa KCS - {self.name}',
            'type': 'ir.actions.act_window',
            'res_model': 't4.sqc.result',
            'view_mode': 'form',
            'res_id': self.id,
            'views': [(self.env.ref('t4_sqc.view_t4_sqc_repair_form').id, 'form')],
            'target': 'current',
        }

    def action_open_result_form(self):
        """Quay lại giao diện kết quả KCS trên chính record này."""
        self.ensure_one()
        return {
            'name': f'Kết quả KCS - {self.name}',
            'type': 'ir.actions.act_window',
            'res_model': 't4.sqc.result',
            'view_mode': 'form',
            'res_id': self.id,
            'views': [(self.env.ref('t4_sqc.view_t4_sqc_result_form').id, 'form')],
            'target': 'current',
            'context': {'create': False},
        }

    def action_create_repair(self):
        self.ensure_one()
        failed_lines = self.defect_line_ids.filtered(lambda l: l.is_defect)
        repair_vals = {
            'is_repair': True,
            'source_result_id': self.id,
            'plan_id': self.plan_id.id,
            'serial_number': self.serial_number,
            'repairer_id': self.env.user.id,
            'repair_state': 'draft',
            'defect_line_ids': [
                Command.create({
                    'document_line_id': line.document_line_id.id if line.document_line_id else False,
                    'defect_id': line.defect_id.id,
                    'severity_id': line.severity_id.id,
                    'location': line.location,
                    'location_points': line.location_points,
                    'note': line.note,
                    'is_defect': True,
                    'is_repaired': False,
                    'repair_note': False,
                })
                for line in failed_lines
            ],
        }
        repair = self.create(repair_vals)
        return {
            'name': 'Phiếu sửa chữa KCS',
            'type': 'ir.actions.act_window',
            'res_model': 't4.sqc.result',
            'view_mode': 'form',
            'res_id': repair.id,
            'views': [(self.env.ref('t4_sqc.view_t4_sqc_repair_form').id, 'form')],
            'target': 'current',
        }

    def action_view_repairs(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('t4_sqc.action_t4_sqc_repair')
        action['domain'] = [('source_result_id', '=', self.id), ('is_repair', '=', True)]
        action['context'] = {
            'default_is_repair': True,
            'default_source_result_id': self.id,
            'default_plan_id': self.plan_id.id,
            'default_serial_number': self.serial_number,
        }
        if len(self.repair_ids) == 1:
            action['views'] = [(self.env.ref('t4_sqc.view_t4_sqc_repair_form').id, 'form')]
            action['res_id'] = self.repair_ids[0].id
        return action

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            is_repair = vals.get('is_repair')
            if is_repair is None:
                is_repair = self.env.context.get('default_is_repair', False)
                vals['is_repair'] = is_repair

            if not vals.get('name') or vals['name'] == 'New':
                seq_code = 't4.sqc.repair' if is_repair else 't4.sqc.result'
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    seq_code
                ) or 'New'

            # Ghi nhận thời gian bắt đầu khi lưu lần 1 và trạng thái Đang KCS
            if not is_repair:
                # Kiểm tra: Không cho tạo phiếu mới nếu barcode đó đang FAILED (chưa sửa chữa)
                serial = vals.get('serial_number')
                if serial and not vals.get('inspection_id'):
                    prev_fail = self.search([
                        ('serial_number', '=', serial.strip()),
                        ('is_repair', '=', False),
                    ], order='id desc', limit=1)
                    if prev_fail:
                        if prev_fail.overall_result == 'fail':
                            raise ValidationError(
                                f'Barcode "{serial.strip()}" đang có lỗi ở phiếu {prev_fail.name} và CHƯA ĐƯỢC SỬA CHỮA!\n\n'
                                'Vui lòng hoàn thành sửa chữa trước khi kiểm tra lại.'
                            )
                        elif prev_fail.overall_result == 'unrepairable':
                            raise ValidationError(
                                f'Barcode "{serial.strip()}" đã bị đánh dấu KHÔNG THỂ SỬA ở phiếu {prev_fail.name}!\n\n'
                                'Sản phẩm này không thể tạo phiếu KCS kiểm tra lại.'
                            )

                if not vals.get('start_time'):
                    vals['start_time'] = fields.Datetime.now()
                if not vals.get('overall_result'):
                    vals['overall_result'] = 'in_progress'

            # Tự động nạp lỗi nếu tạo qua code/API mà chưa truyền defect_line_ids (chỉ cho kết quả KCS thông thường)
            if (
                not is_repair
                and 'defect_line_ids' not in vals
                and not vals.get('inspection_id')
            ):
                serial = vals.get('serial_number')
                if serial:
                    prev = self.search([
                        ('serial_number', '=', serial.strip()),
                        ('is_repair', '=', False),
                    ], order='id desc', limit=1)
                    if prev:
                        if not vals.get('plan_id'):
                            today_plan = self._find_today_plan(
                                barcode=serial.strip(),
                                product_tmpl_id=prev.product_tmpl_id.id if prev.product_tmpl_id else False,
                                product_id=prev.product_id.id if prev.product_id else False,
                            )
                            if not today_plan:
                                raise ValidationError(
                                    'Không có kế hoạch KCS cho ngày hôm nay!\n'
                                    'Vui lòng tạo hoặc kích hoạt Kế hoạch KCS trước khi kiểm tra.'
                                )
                            vals['plan_id'] = today_plan.id
                        if not vals.get('previous_result_id'):
                            vals['previous_result_id'] = prev.id

                        repairs = self.search([
                            ('is_repair', '=', True),
                            '|',
                            ('source_result_id', '=', prev.id),
                            ('serial_number', '=', serial.strip()),
                        ])
                        repaired_defects = {
                            l.defect_id.id
                            for r in repairs
                            for l in r.defect_line_ids
                            if l.is_repaired
                        }
                        repaired_defects.update({
                            l.defect_id.id
                            for l in prev.defect_line_ids
                            if l.is_repaired
                        })

                        plan = self.env['t4.sqc.plan'].browse(vals['plan_id'])
                        dummy = self.new({'plan_id': plan.id})
                        plan_defects_vals = dummy._get_document_defects_vals()
                        prev_defect_map = {
                            l.defect_id.id: l
                            for l in prev.defect_line_ids
                        }

                        lines = []
                        seen_defects = set()
                        for dval in plan_defects_vals:
                            def_id = dval['defect_id']
                            seen_defects.add(def_id)
                            prev_line = prev_defect_map.get(def_id)
                            doc_line_id = dval.get('document_line_id') or (prev_line.document_line_id.id if prev_line and prev_line.document_line_id else False)
                            is_def = prev_line.is_defect if prev_line else False
                            is_rep = True if (def_id in repaired_defects and is_def) else False
                            is_def = False if is_rep else is_def
                            lines.append(Command.create({
                                'document_line_id': doc_line_id,
                                'defect_id': def_id,
                                'severity_id': dval.get('severity_id'),
                                'location': prev_line.location if prev_line else dval.get('location'),
                                'note': prev_line.note if prev_line else False,
                                'is_defect': is_def,
                                'is_repaired': is_rep,
                            }))

                        for def_id, prev_line in prev_defect_map.items():
                            if def_id not in seen_defects:
                                is_rep = True if (def_id in repaired_defects and prev_line.is_defect) else False
                                is_def = False if is_rep else prev_line.is_defect
                                lines.append(Command.create({
                                    'document_line_id': prev_line.document_line_id.id if prev_line and prev_line.document_line_id else False,
                                    'defect_id': def_id,
                                    'severity_id': prev_line.severity_id.id if prev_line.severity_id else False,
                                    'location': prev_line.location,
                                    'note': prev_line.note,
                                    'is_defect': is_def,
                                    'is_repaired': is_rep,
                                }))

                        if lines:
                            vals['defect_line_ids'] = lines
                    else:
                        if not vals.get('plan_id'):
                            today_plan = self._find_today_plan(barcode=serial.strip())
                            if not today_plan:
                                raise ValidationError(
                                    'Không có kế hoạch KCS cho ngày hôm nay!\n'
                                    'Vui lòng tạo hoặc kích hoạt Kế hoạch KCS trước khi kiểm tra.'
                                )
                            vals['plan_id'] = today_plan.id

                if not vals.get('plan_id'):
                    today_plan = self._find_today_plan()
                    if not today_plan:
                        raise ValidationError(
                            'Không có kế hoạch KCS cho ngày hôm nay!\n'
                            'Vui lòng tạo hoặc kích hoạt Kế hoạch KCS trước khi kiểm tra.'
                        )
                    vals['plan_id'] = today_plan.id

                if 'defect_line_ids' not in vals and vals.get('plan_id'):
                    plan = self.env['t4.sqc.plan'].browse(vals['plan_id'])
                    dummy = self.new({
                        'plan_id': plan.id,
                    })
                    vals_lines = dummy._get_document_defects_vals()
                    if vals_lines:
                        vals['defect_line_ids'] = [
                            Command.create(line_val) for line_val in vals_lines
                        ]

        records = super().create(vals_list)
        if not self.env.context.get('skip_lot_sync'):
            records._sync_lot()
        return records

    def write(self, vals):
        if not self.env.context.get('skip_end_time_update'):
            for record in self:
                if not record.is_repair and 'end_time' not in vals:
                    vals['end_time'] = fields.Datetime.now()
                    break

        res = super().write(vals)

        if not self.env.context.get('skip_overall_result_update'):
            for record in self:
                record.invalidate_recordset(['defect_line_ids', 'repair_defect_line_ids'])
                lines = record.repair_defect_line_ids if record.is_repair else record.defect_line_ids
                if not lines:
                    lines = record.defect_line_ids

                updates = {}
                # Chỉ cần có 1 lỗi không thể sửa -> kết quả là unrepairable ngay lập tức
                if any(lines.mapped('is_unrepairable')):
                    if record.overall_result != 'unrepairable':
                        updates['overall_result'] = 'unrepairable'
                        updates['repair_state'] = 'done'
                        if not record.repair_time:
                            updates['repair_time'] = fields.Datetime.now()
                        if not record.repairer_id:
                            updates['repairer_id'] = self.env.user.id
                elif not record.is_repair:
                    if record.overall_result != 'unrepairable':
                        new_result = record._determine_overall_result()
                        if record.overall_result != new_result:
                            updates['overall_result'] = new_result
                        if new_result == 'pass' and not record.end_time:
                            updates['end_time'] = fields.Datetime.now()
                        elif new_result == 'fail':
                            updates['end_time'] = False
                if updates:
                    record.with_context(
                        skip_end_time_update=True,
                        skip_overall_result_update=True,
                    ).write(updates)

        if not self.env.context.get('skip_lot_sync'):
            self._sync_lot()

        return res

    def unlink(self):
        lots = self.mapped('lot_id')
        serials = [s for s in self.mapped('serial_number') if s]
        if serials:
            lots |= self.env['stock.lot'].sudo().search([('name', 'in', serials)])
        res = super().unlink()
        if lots:
            lots.update_sqc_status_from_latest_result()
        return res

    def _sync_lot(self):
        """Tìm hoặc tạo stock.lot cho serial_number và cập nhật trạng thái KCS vào stock.lot dựa trên kết quả KCS gần nhất."""
        Lot = self.env['stock.lot'].sudo()
        status_map = {
            'none': 'Chưa KCS',
            'in_progress': 'Đang KCS',
            'pass': 'Đạt (OK)',
            'fail': 'Không đạt (FAILED)',
            'repaired': 'Đã sửa chữa',
            'unrepairable': 'Không thể sửa',
        }
        lots_to_update = self.env['stock.lot']
        for record in self:
            serial = (record.serial_number or '').strip()
            if not serial:
                continue

            # Xác định sản phẩm (product.product)
            product = (
                record.product_id
                or (record.lot_id.product_id if record.lot_id else False)
                or record.plan_id.product_id
                or (record.product_tmpl_id.product_variant_id if record.product_tmpl_id else False)
                or (record.plan_id.product_tmpl_id.product_variant_id if record.plan_id and record.plan_id.product_tmpl_id else False)
            )

            company_id = (
                record.plan_id.company_id.id if hasattr(record.plan_id, 'company_id') and record.plan_id.company_id
                else self.env.company.id
            )

            status_text = status_map.get(record.overall_result, record.overall_result or '')
            sqc_stat = record.overall_result or 'none'

            lot = record.lot_id
            if not lot:
                # 1. Tìm lot theo serial và product_id
                if product:
                    lot = Lot.search([
                        ('product_id', '=', product.id),
                        '|', '|', '|', '|',
                        ('name', '=', serial),
                        ('customer_epc', '=', serial),
                        ('customer_tid', '=', serial),
                        ('manufacturer_epc', '=', serial),
                        ('manufacturer_tid', '=', serial),
                    ], limit=1)
                # 2. Nếu không thấy, tìm theo serial và company_id
                if not lot:
                    lot = Lot.search([
                        ('company_id', '=', company_id),
                        '|', '|', '|', '|',
                        ('name', '=', serial),
                        ('customer_epc', '=', serial),
                        ('customer_tid', '=', serial),
                        ('manufacturer_epc', '=', serial),
                        ('manufacturer_tid', '=', serial),
                    ], limit=1)
                # 3. Nếu vẫn chưa có và đã có product -> Tạo mới stock.lot
                if not lot and product:
                    create_vals = {
                        'name': serial,
                        'product_id': product.id,
                        'company_id': company_id,
                        'sqc_status': sqc_stat,
                        'ref': status_text,
                        'note': f'<p>Trạng thái KCS: <b>{status_text}</b> - Phiếu: <b>{record.name}</b></p>',
                    }
                    if hasattr(record, 'id') and record.id:
                        create_vals['sqc_result_id'] = record.id
                    if record.plan_id:
                        create_vals['plan_id'] = record.plan_id.id
                        if record.plan_id.company_id:
                            create_vals['company_id'] = record.plan_id.company_id.id
                        if record.plan_id.factory_id:
                            create_vals['factory_id'] = record.plan_id.factory_id.id
                        if record.plan_id.line_id:
                            create_vals['line_id'] = record.plan_id.line_id.id
                    try:
                        lot = Lot.create(create_vals)
                    except Exception:
                        lot = Lot.search([('name', '=', serial)], limit=1)

            if lot:
                # Gán lot_id vào record nếu chưa có
                if record.lot_id != lot:
                    record.with_context(
                        skip_lot_sync=True,
                        skip_end_time_update=True,
                        skip_overall_result_update=True,
                    ).write({'lot_id': lot.id})
                # Tự động đồng bộ thông tin kế hoạch KCS sang lot nếu còn thiếu
                if record.plan_id:
                    lot_plan_vals = {}
                    if hasattr(lot, 'plan_id') and not lot.plan_id:
                        lot_plan_vals['plan_id'] = record.plan_id.id
                    if hasattr(lot, 'company_id') and (not lot.company_id or not lot.company_id.epc_code) and record.plan_id.company_id:
                        lot_plan_vals['company_id'] = record.plan_id.company_id.id
                    if hasattr(lot, 'factory_id') and not lot.factory_id and record.plan_id.factory_id:
                        lot_plan_vals['factory_id'] = record.plan_id.factory_id.id
                    if hasattr(lot, 'line_id') and not lot.line_id and record.plan_id.line_id:
                        lot_plan_vals['line_id'] = record.plan_id.line_id.id
                    if lot_plan_vals:
                        lot.write(lot_plan_vals)

                # Tự động tính EPC nếu chưa có
                if hasattr(lot, 'manufacturer_epc') and not lot.manufacturer_epc:
                    try:
                        lot.action_generate_manufacturer_epc()
                    except Exception:
                        pass
                lots_to_update |= lot

        if lots_to_update:
            lots_to_update.update_sqc_status_from_latest_result()

    @api.model
    def create_from_inspection(self, inspection, employee):
        """Tạo một Result FINAL từ lượt Inspection đã hoàn tất.

        Repair/Recheck phải tạo Result mới ở lần chốt cuối, không được
        trả lại snapshot/result cũ của cùng Inspection.
        """
        inspection.ensure_one()
        employee.ensure_one()

        if inspection.state != 'done':
            raise ValueError(
                'Chỉ được tạo kết quả KCS cuối cùng khi lượt kiểm tra đã hoàn tất.'
            )

        existing = self.search([
            ('inspection_id', '=', inspection.id),
        ], order='id desc', limit=1)
        if existing:
            return existing

        inspector = employee.user_id
        if not inspector:
            raise ValueError(
                'Nhân viên chưa được liên kết với Người dùng Odoo.'
            )

        result = self.create({
            'plan_id': inspection.plan_id.id,
            'inspection_id': inspection.id,
            'product_tmpl_id': inspection.product_tmpl_id.id,
            'product_id': inspection.product_id.id,
            'inspector_id': inspector.id,
            'employee_id': employee.id,
            'serial_number': inspection.serial_number,
            'inspect_time': fields.Datetime.now(),
        })

        # Chỉ lấy kết quả của LƯỢT HIỆN TẠI.
        # Các FAIL của lượt trước đã được sửa và PASS ở Recheck
        # không được kéo sang Result cuối.
        current_checks = inspection.env['t4.sqc.inspection.check']
        for phase in inspection.phase_ids:
            current_checks |= phase._current_checks()

        failed_checks = current_checks.filtered(
            lambda check: check.result == 'fail'
        )

        self.env['t4.sqc.result.defect'].create([
            {
                'result_id': result.id,
                'defect_id': check.defect_id.id,
                'severity_id': check.severity_id.id,
                'location': check.location or check.check_location or False,
                'location_points': check.location_points or [],
                'note': check.note or False,
                'image': check.image or False,
                'is_defect': True,
                'phase_id': check.phase_id.id if check.phase_id else False,
            }
            for check in failed_checks
        ])

        # create() ở trên mặc định overall_result='in_progress' (dùng cho luồng
        # quét barcode thủ công "lưu lần 1 rồi lưu lần 2" khác). Ở luồng kiosk
        # RFID, defect_line_ids được tạo bằng create() trên model con ngay sau
        # đó nên KHÔNG đi qua write() của t4.sqc.result -> không có gì kích
        # hoạt _determine_overall_result(). Phải tự tính lại ngay tại đây,
        # nếu không "Kết quả" sẽ kẹt ở "Đang KCS" dù đã hoàn tất thật.
        # Không skip write() override ở đây: để nó tự set luôn end_time
        # ("Thời gian kết thúc" = lưu lần 2 khi hoàn thành KCS), đúng ý nghĩa
        # field đã khai báo.
        result.invalidate_recordset(['defect_line_ids'])
        result.write({'overall_result': result._determine_overall_result()})
        return result



class T4SqcResultDefect(models.Model):
    _name = 't4.sqc.result.defect'
    _description = 'KCS Result Defect Line'
    _order = 'id'

    result_id = fields.Many2one(
        't4.sqc.result',
        string='Phiếu kết quả KCS',
        required=True,
        ondelete='cascade',
        index=True,
    )

    document_line_id = fields.Many2one(
        't4.sqc.document.line',
        string='Tiêu chí trong tài liệu KCS',
        ondelete='set null',
        index=True,
        help='Tiêu chí kiểm tra tương ứng trong Tài liệu KCS của sản phẩm.',
    )

    is_defect = fields.Boolean(
        string='Có lỗi',
        default=False,
    )

    is_repaired = fields.Boolean(
        string='Đã khắc phục',
        default=False,
    )

    is_unrepairable = fields.Boolean(
        string='Không thể sửa',
        default=False,
    )

    defect_error_status = fields.Selection(
        [
            ('ok', 'Đạt (Không lỗi)'),
            ('defect', 'CÓ LỖI'),
        ],
        string='Ghi nhận lỗi',
        compute='_compute_defect_display_statuses',
        store=True,
    )

    repair_status_display = fields.Selection(
        [
            ('none', '-'),
            ('pending', 'Chưa sửa'),
            ('repaired', 'Đã sửa chữa'),
            ('unrepairable', 'Không thể sửa'),
        ],
        string='Trạng thái sửa chữa',
        compute='_compute_defect_display_statuses',
        store=True,
    )

    @api.depends('is_defect', 'is_repaired', 'is_unrepairable')
    def _compute_defect_display_statuses(self):
        for line in self:
            line.defect_error_status = 'defect' if line.is_defect else 'ok'
            if not line.is_defect:
                line.repair_status_display = 'none'
            elif line.is_unrepairable:
                line.repair_status_display = 'unrepairable'
            elif line.is_repaired:
                line.repair_status_display = 'repaired'
            else:
                line.repair_status_display = 'pending'

    repair_note = fields.Char(
        string='Cách khắc phục',
    )

    phase_id = fields.Many2one(
        't4.sqc.phase',
        string='Công đoạn KCS',
        ondelete='restrict',
        index=True,
    )

    defect_id = fields.Many2one(
        'sqc.defect.type',
        string='Mã lỗi',
        required=True,
        ondelete='restrict',
        index=True,
    )

    severity_id = fields.Many2one(
        'sqc.defect.severity',
        string='Mức độ lỗi',
        ondelete='restrict',
        index=True,
        help='Mặc định lấy theo Mức độ lỗi của Mã lỗi, có thể chọn đè lại.',
    )

    location = fields.Char(
        string='Vị trí phát hiện',
    )

    location_points = fields.Json(
        string='Tọa độ trên ảnh',
        help='Danh sách tọa độ lỗi trên ảnh sản phẩm.',
    )

    note = fields.Text(
        string='Ghi chú',
    )

    image = fields.Binary(
        string='Ảnh chụp lỗi',
        attachment=True,
    )

    video = fields.Many2many(
        'ir.attachment',
        't4_sqc_result_defect_video_rel',
        'line_id',
        'attachment_id',
        string='Video giải thích lỗi',
    )

    defect_label = fields.Char(
        string='Nhãn hiển thị',
        compute='_compute_defect_label',
        help='Chuỗi "Tên lỗi · Mức độ" dựng sẵn để widget bản đồ lỗi hiển thị '
             'khi hover vào điểm đánh dấu, tránh phải đọc many2one ở JS.',
    )

    @api.depends('defect_id', 'severity_id')
    def _compute_defect_label(self):
        for record in self:
            parts = []
            if record.defect_id:
                parts.append(record.defect_id.display_name)
            if record.severity_id:
                parts.append(record.severity_id.display_name)
            record.defect_label = ' · '.join(parts)

    @api.onchange('defect_id')
    def _onchange_defect_id(self):
        for record in self:
            if record.defect_id:
                record.severity_id = record.defect_id.severity_id
                if not record.document_line_id and record.result_id:
                    plan = record.result_id.plan_id
                    if plan:
                        doc = plan.document_id or plan._find_kcs_document()
                        if doc:
                            match = doc.line_ids.filtered(lambda l: l.defect_id == record.defect_id)
                            if match:
                                record.document_line_id = match[0].id
                                if not record.location:
                                    record.location = match[0].location
                                if not record.note:
                                    record.note = match[0].instruction_text

    def action_view_defect_map(self):
        """Nút View ở phiếu sửa chữa: mở ảnh sản phẩm (mặt trước/sau) kèm các
        vị trí lỗi đã đánh dấu tại Kiosk - giống tab "Ảnh đánh dấu lỗi" của
        Kết quả KCS. Lỗi đang bấm View được làm nổi bật."""
        self.ensure_one()
        return {
            'name': 'Vị trí lỗi trên sản phẩm - %s' % (self.defect_id.display_name or ''),
            'type': 'ir.actions.act_window',
            'res_model': 't4.sqc.result',
            'res_id': self.result_id.id,
            'views': [(self.env.ref('t4_sqc.view_t4_sqc_result_defect_map_dialog').id, 'form')],
            'target': 'new',
            'context': {
                'create': False,
                'edit': False,
                'delete': False,
                'sqc_focus_line_id': self.id,
            },
        }
    def action_view_detail(self):
        """Mở chi tiết tiêu chí KCS từ Tài liệu KCS của sản phẩm."""
        self.ensure_one()
        doc_line = self.document_line_id
        if not doc_line:
            # 1. Tìm từ Kế hoạch KCS
            plan = self.result_id.plan_id
            if plan:
                document = plan.document_id or plan._find_kcs_document()
                if document:
                    match = document.line_ids.filtered(
                        lambda l: l.defect_id == self.defect_id and (not self.location or l.location == self.location)
                    )
                    if not match:
                        match = document.line_ids.filtered(lambda l: l.defect_id == self.defect_id)
                    if match:
                        doc_line = match[0]
                        self.write({'document_line_id': doc_line.id})

            # 2. Tìm từ Tài liệu KCS của Product Template
            if not doc_line and self.result_id.product_tmpl_id:
                document = self.env['t4.sqc.document'].search([
                    ('product_tmpl_id', '=', self.result_id.product_tmpl_id.id),
                    ('active', '=', True),
                ], order='id desc', limit=1)
                if document:
                    match = document.line_ids.filtered(
                        lambda l: l.defect_id == self.defect_id and (not self.location or l.location == self.location)
                    )
                    if not match:
                        match = document.line_ids.filtered(lambda l: l.defect_id == self.defect_id)
                    if match:
                        doc_line = match[0]
                        self.write({'document_line_id': doc_line.id})

        if not doc_line:
            raise UserError('Không tìm thấy tài liệu tiêu chí KCS tương ứng cho lỗi này trong Tài liệu KCS!')

        return {
            'name': f'Chi tiết tiêu chí KCS - {doc_line.defect_id.name or ""}',
            'type': 'ir.actions.act_window',
            'res_model': 't4.sqc.document.line',
            'view_mode': 'form',
            'res_id': doc_line.id,
            'views': [(self.env.ref('t4_sqc.view_t4_sqc_document_line_form').id, 'form')],
            'target': 'new',
            'context': {
                'form_view_initial_mode': 'readonly',
                'create': False,
                'edit': False,
                'delete': False,
            },
        }

    @api.onchange('is_repaired')
    def _onchange_is_repaired(self):
        if self.is_repaired:
            self.is_unrepairable = False

    @api.onchange('is_unrepairable')
    def _onchange_is_unrepairable(self):
        if self.is_unrepairable:
            self.is_repaired = False
            if self.result_id:
                self.result_id.overall_result = 'unrepairable'
        elif self.result_id:
            self.result_id.overall_result = self.result_id._determine_overall_result()

    def action_set_line_unrepairable(self):
        """Đánh dấu lỗi này là Không thể sửa, và lập tức cập nhật phiếu sang Không thể sửa."""
        self.ensure_one()
        self.write({
            'is_unrepairable': True,
            'is_repaired': False,
        })
        if self.result_id:
            return self.result_id.action_set_unrepairable()
        return True

    def action_unset_line_unrepairable(self):
        """Hủy đánh dấu Không thể sửa cho lỗi này."""
        self.ensure_one()
        self.write({'is_unrepairable': False})
        result = self.result_id
        if result:
            lines = result.repair_defect_line_ids or result.defect_line_ids
            other_unrep = lines.filtered(lambda l: l.id != self.id and l.is_unrepairable)
            if not other_unrep:
                failed = lines.filtered(lambda l: l.is_defect)
                all_rep = failed and all(failed.mapped('is_repaired'))
                new_res = 'repaired' if all_rep else 'fail'
                result.with_context(skip_overall_result_update=True).write({
                    'overall_result': new_res,
                    'repair_state': 'done' if all_rep else 'in_progress',
                })
                result._sync_lot()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Đã hủy!',
                'message': f'Đã hủy trạng thái "Không thể sửa" cho lỗi {self.defect_id.name}.',
                'type': 'info',
                'sticky': False,
                'next': {'type': 'ir.actions.client', 'tag': 'reload'},
            },
        }

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('is_unrepairable'):
                vals['is_repaired'] = False
            elif vals.get('is_repaired'):
                vals['is_unrepairable'] = False
        records = super().create(vals_list)
        for rec in records:
            if rec.is_unrepairable and rec.result_id and rec.result_id.overall_result != 'unrepairable':
                rec.result_id.with_context(skip_overall_result_update=True).write({
                    'overall_result': 'unrepairable',
                    'repair_state': 'done',
                    'repair_time': fields.Datetime.now(),
                    'repairer_id': self.env.user.id,
                })
                rec.result_id._sync_lot()
        return records

    def write(self, vals):
        if vals.get('is_unrepairable'):
            vals['is_repaired'] = False
        elif vals.get('is_repaired'):
            vals['is_unrepairable'] = False
        res = super().write(vals)
        for line in self:
            result = line.result_id
            if result:
                if line.is_unrepairable and result.overall_result != 'unrepairable':
                    result.with_context(skip_overall_result_update=True).write({
                        'overall_result': 'unrepairable',
                        'repair_state': 'done',
                        'repair_time': fields.Datetime.now(),
                        'repairer_id': self.env.user.id,
                    })
                    result._sync_lot()
        return res


class StockLot(models.Model):
    _inherit = 'stock.lot'

    sqc_status = fields.Selection(
        [
            ('none', 'Chưa KCS'),
            ('in_progress', 'Đang KCS'),
            ('pass', 'PASS'),
            ('fail', 'NG'),
            ('repaired', 'ReWorked'),
            ('unrepairable', 'Scrap'),
        ],
        string='Trạng thái KCS',
        default='none',
        index=True,
        tracking=True,
        copy=False,
    )
    sqc_result_id = fields.Many2one(
        't4.sqc.result',
        string='Phiếu KCS gần nhất',
        readonly=True,
        copy=False,
    )
    sqc_result_ids = fields.One2many(
        't4.sqc.result',
        'lot_id',
        string='Lịch sử KCS',
        readonly=True,
    )
    sqc_history_count = fields.Integer(
        string='Số lần KCS',
        compute='_compute_sqc_history_count',
    )

    # =========================================================
    # ĐỊNH DANH SẢN PHẨM (CUSTOMER & MANUFACTURER)
    # =========================================================
    customer_epc = fields.Char(
        string='Customer EPC',
        index=True,
        copy=False,
        tracking=True,
        help='Mã định danh EPC của khách hàng.',
    )
    customer_tid = fields.Char(
        string='Customer TID',
        index=True,
        copy=False,
        tracking=True,
        help='Mã định danh TID của khách hàng.',
    )
    manufacturer_epc = fields.Char(
        string='Manufacturer EPC',
        index=True,
        copy=False,
        tracking=True,
        help='Mã định danh EPC của nhà sản xuất.',
    )
    manufacturer_tid = fields.Char(
        string='Manufacturer TID',
        index=True,
        copy=False,
        tracking=True,
        help='Mã định danh TID của nhà sản xuất.',
    )

    # =========================================================
    # THÔNG TIN KCS LẦN CUỐI
    # =========================================================
    date_time = fields.Datetime(
        string='Lần KCS cuối',
        related='sqc_result_id.inspect_time',
        store=True,
        readonly=True,
        help='Thời gian của lần KCS cuối.',
    )
    kcs_inspector_id = fields.Many2one(
        'res.users',
        string='Người KCS lần cuối',
        related='sqc_result_id.inspector_id',
        store=True,
        readonly=True,
        help='Nhân viên KCS thực hiện lần KCS cuối.',
    )

    @api.depends('name', 'customer_epc', 'customer_tid', 'manufacturer_epc', 'manufacturer_tid')
    def _compute_sqc_history_count(self):
        for lot in self:
            name = (lot.name or '').strip()
            domain = [('lot_id', '=', lot.id)]
            sub_or = []
            if name:
                sub_or.append(('serial_number', '=', name))
            if lot.customer_epc:
                sub_or.append(('serial_number', '=', lot.customer_epc.strip()))
            if lot.customer_tid:
                sub_or.append(('serial_number', '=', lot.customer_tid.strip()))
            if lot.manufacturer_epc:
                sub_or.append(('serial_number', '=', lot.manufacturer_epc.strip()))
            if lot.manufacturer_tid:
                sub_or.append(('serial_number', '=', lot.manufacturer_tid.strip()))

            if sub_or:
                or_domain = []
                for cond in sub_or:
                    or_domain = ['|'] + or_domain + [cond] if or_domain else [cond]
                domain = ['|'] + domain + or_domain

            results = self.env['t4.sqc.result'].sudo().search(domain, order='inspect_time desc, id desc')
            lot.sqc_history_count = len(results)
            # Tự động đồng bộ trạng thái KCS theo kết quả KCS gần nhất nếu chưa khớp
            latest_result = results[0] if results else False
            latest_status = latest_result.overall_result if latest_result else 'none'
            if lot.sqc_status != latest_status or (latest_result and lot.sqc_result_id != latest_result):
                lot.update_sqc_status_from_latest_result()

    def update_sqc_status_from_latest_result(self):
        """Cập nhật trạng thái KCS và thông tin phiếu KCS gần nhất của stock.lot dựa trên kết quả KCS gần nhất."""
        status_map = {
            'none': 'Chưa KCS',
            'in_progress': 'Đang KCS',
            'pass': 'PASS',
            'fail': 'NG',
            'repaired': 'ReWorked',
            'unrepairable': 'Scrap',
        }
        Result = self.env['t4.sqc.result'].sudo()
        for lot in self:
            name = (lot.name or '').strip()
            domain = [('lot_id', '=', lot.id)]
            sub_or = []
            if name:
                sub_or.append(('serial_number', '=', name))
            if lot.customer_epc:
                sub_or.append(('serial_number', '=', lot.customer_epc.strip()))
            if lot.customer_tid:
                sub_or.append(('serial_number', '=', lot.customer_tid.strip()))
            if lot.manufacturer_epc:
                sub_or.append(('serial_number', '=', lot.manufacturer_epc.strip()))
            if lot.manufacturer_tid:
                sub_or.append(('serial_number', '=', lot.manufacturer_tid.strip()))

            if sub_or:
                or_domain = []
                for cond in sub_or:
                    or_domain = ['|'] + or_domain + [cond] if or_domain else [cond]
                domain = ['|'] + domain + or_domain

            latest_result = Result.search(domain, order='inspect_time desc, id desc', limit=1)

            sqc_stat = latest_result.overall_result if latest_result else 'none'
            sqc_res_id = latest_result.id if latest_result else False
            status_text = status_map.get(sqc_stat, sqc_stat) if sqc_stat != 'none' else ''

            vals = {}
            if lot.sqc_status != sqc_stat:
                vals['sqc_status'] = sqc_stat
            if (lot.sqc_result_id.id if lot.sqc_result_id else False) != sqc_res_id:
                vals['sqc_result_id'] = sqc_res_id
            if status_text and lot.ref != status_text:
                vals['ref'] = status_text
            elif not status_text and lot.ref in status_map.values():
                vals['ref'] = False

            if latest_result:
                note_content = f'<p>Trạng thái KCS: <b>{status_text}</b> - Phiếu: <b>{latest_result.name}</b></p>'
                if lot.note != note_content:
                    vals['note'] = note_content
            elif lot.note and 'Trạng thái KCS:' in lot.note:
                vals['note'] = False

            if vals:
                lot.with_context(skip_lot_status_update=True).write(vals)

    def write(self, vals):
        res = super().write(vals)
        if any(f in vals for f in ('name', 'customer_epc', 'customer_tid', 'manufacturer_epc', 'manufacturer_tid')) and not self.env.context.get('skip_lot_status_update'):
            self.update_sqc_status_from_latest_result()
        return res

    def action_view_sqc_history(self):
        self.ensure_one()
        name = (self.name or '').strip()
        domain = [('lot_id', '=', self.id)]
        sub_or = []
        if name:
            sub_or.append(('serial_number', '=', name))
        if self.customer_epc:
            sub_or.append(('serial_number', '=', self.customer_epc.strip()))
        if self.customer_tid:
            sub_or.append(('serial_number', '=', self.customer_tid.strip()))
        if self.manufacturer_epc:
            sub_or.append(('serial_number', '=', self.manufacturer_epc.strip()))
        if self.manufacturer_tid:
            sub_or.append(('serial_number', '=', self.manufacturer_tid.strip()))

        if sub_or:
            or_domain = []
            for cond in sub_or:
                or_domain = ['|'] + or_domain + [cond] if or_domain else [cond]
            domain = ['|'] + domain + or_domain

        return {
            'name': f'Lịch sử KCS - {name}',
            'type': 'ir.actions.act_window',
            'res_model': 't4.sqc.result',
            'view_mode': 'list,form',
            'views': [
                (self.env.ref('t4_sqc.view_t4_sqc_result_history_list').id, 'list'),
                (self.env.ref('t4_sqc.view_t4_sqc_result_history_popup').id, 'form'),
            ],
            'domain': domain,
            'context': {
                'default_serial_number': name,
                'default_lot_id': self.id,
                'create': False,
                'edit': False,
                'delete': False,
            },
            'target': 'current',
        }




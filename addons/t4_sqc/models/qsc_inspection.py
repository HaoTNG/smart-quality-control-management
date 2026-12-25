from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from psycopg2 import IntegrityError
import logging

_logger = logging.getLogger(__name__)

from .qsc_phase import get_defects_of_categories
from .qsc_document import normalize_sqc_location

PHASE_STATES = [
    ('pending', 'Chờ kiểm tra'),
    ('checking', 'Đang kiểm tra'),
    ('repair', 'Chờ sửa chữa'),
    ('recheck', 'Đang Recheck'),
    ('done', 'Hoàn tất'),
]


# ============================================================
# KCS INSPECTION - MỘT PRODUCT ITEM ĐI QUA CÁC CÔNG ĐOẠN
# ============================================================

class T4SqcInspection(models.Model):
    _name = 't4.sqc.inspection'
    _description = 'KCS Inspection theo công đoạn'
    _inherit = ['mail.thread']
    _order = 'id desc'

    name = fields.Char(
        string='Mã kiểm tra',
        required=True,
        copy=False,
        readonly=True,
        default='New',
    )
    plan_id = fields.Many2one(
        't4.sqc.plan',
        string='Kế hoạch KCS',
        required=True,
        ondelete='restrict',
        index=True,
        tracking=True,
    )
    document_id = fields.Many2one(
        't4.sqc.document',
        string='Tài liệu KCS',
        required=True,
        ondelete='restrict',
        index=True,
        help='Tài liệu KCS được chốt tại thời điểm bắt đầu kiểm tra.',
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
        required=True,
        ondelete='restrict',
        index=True,
    )
    serial_number = fields.Char(
        string='Serial / RFID',
        required=True,
        copy=False,
        index=True,
        tracking=True,
    )
    inspector_id = fields.Many2one(
        'res.users',
        string='Nhân viên KCS',
        default=lambda self: self.env.user,
        tracking=True,
    )
    employee_id = fields.Many2one(
        'hr.employee',
        string='Nhân viên',
        ondelete='restrict',
        index=True,
        tracking=True,
    )
    state = fields.Selection(
        [
            ('in_progress', 'Đang kiểm tra'),
            ('done', 'Hoàn tất'),
            ('cancel', 'Hủy'),
        ],
        string='Trạng thái',
        default='in_progress',
        required=True,
        tracking=True,
    )
    date_start = fields.Datetime(
        string='Bắt đầu',
        default=fields.Datetime.now,
    )
    date_done = fields.Datetime(string='Hoàn tất lúc')
    duration_seconds = fields.Integer(
        string='Thời gian KCS (giây)',
        compute='_compute_duration_seconds',
        store=True,
    )

    phase_ids = fields.One2many(
        't4.sqc.inspection.phase',
        'inspection_id',
        string='Công đoạn',
    )
    check_ids = fields.One2many(
        't4.sqc.inspection.check',
        'inspection_id',
        string='Chi tiết kiểm tra',
    )
    current_phase_id = fields.Many2one(
        't4.sqc.inspection.phase',
        string='Công đoạn hiện tại',
        compute='_compute_current_phase',
        store=True,
    )
    phase_count = fields.Integer(
        string='Số công đoạn',
        compute='_compute_phase_count',
    )
    done_phase_count = fields.Integer(
        string='Công đoạn hoàn tất',
        compute='_compute_phase_count',
    )

    # ------------------------------------------------------------
    # COMPUTE / CONSTRAINT
    # ------------------------------------------------------------

    @api.depends('date_start', 'date_done')
    def _compute_duration_seconds(self):
        for record in self:
            if record.date_start and record.date_done:
                record.duration_seconds = max(
                    0, int((record.date_done - record.date_start).total_seconds())
                )
            else:
                record.duration_seconds = 0

    @api.depends('phase_ids.state', 'phase_ids.sequence')
    def _compute_current_phase(self):
        for record in self:
            phases = record.phase_ids.sorted(lambda p: (p.sequence, p.id))
            record.current_phase_id = next(
                (p for p in phases if p.state != 'done'),
                self.env['t4.sqc.inspection.phase'],
            )

    @api.depends('phase_ids.state')
    def _compute_phase_count(self):
        for record in self:
            record.phase_count = len(record.phase_ids)
            record.done_phase_count = len(
                record.phase_ids.filtered(lambda p: p.state == 'done')
            )

    @api.constrains('serial_number', 'product_id', 'state')
    def _check_single_open_inspection(self):
        for record in self:
            if record.state != 'in_progress':
                continue
            duplicated = self.search_count([
                ('id', '!=', record.id),
                ('serial_number', '=', record.serial_number),
                ('product_id', '=', record.product_id.id),
                ('state', '=', 'in_progress'),
            ])
            if duplicated:
                raise ValidationError(
                    _('Product Item "%s" đang có một lượt KCS chưa hoàn tất.')
                    % record.serial_number
                )

    # ------------------------------------------------------------
    # TÌM PRODUCT ITEM / KẾ HOẠCH
    # ------------------------------------------------------------

    @api.model
    def _find_lot(self, serial_number=None, lot_id=None):
        """Tìm Product Item (stock.lot) theo lot_id hoặc Serial/RFID."""
        Lot = self.env['stock.lot'].sudo()

        if lot_id:
            lot = Lot.browse(int(lot_id)).exists()
        else:
            serial = (serial_number or '').strip()
            if not serial:
                raise UserError(_('Thiếu mã Serial/RFID của Product.'))
            lot = Lot.search(
                [('name', '=', serial), ('product_id', '!=', False)],
                limit=1,
            )

        if not lot or not lot.product_id:
            raise UserError(
                _('Không tìm thấy Product Item theo Serial/RFID đã quét.')
            )
        return lot

    @api.model
    def _find_plan_for_lot(self, lot, plan_id=None):
        Plan = self.env['t4.sqc.plan']

        if plan_id:
            plans = Plan.browse(int(plan_id)).exists()
            if not plans:
                raise UserError(_('Không tìm thấy Kế hoạch KCS.'))
        else:
            now = fields.Datetime.now()
            plans = Plan.search(
                [
                    ('state', '=', 'in_progress'),
                    ('product_tmpl_id', '=', lot.product_id.product_tmpl_id.id),
                    '|',
                    ('product_id', '=', False),
                    ('product_id', '=', lot.product_id.id),
                    ('date_start', '<=', now),
                    '|',
                    ('date_end', '=', False),
                    ('date_end', '>=', now),
                ],
                order='date_start desc, id desc',
            )

        if not plans:
            raise UserError(
                _('Product không thuộc Kế hoạch KCS nào đang thực hiện.')
            )
        if len(plans) > 1:
            raise UserError(
                _('Product thuộc nhiều Kế hoạch KCS đang thực hiện. '
                  'Vui lòng chọn Kế hoạch KCS.')
            )

        plan = plans
        if (
            plan.state != 'in_progress'
            or plan.product_tmpl_id != lot.product_id.product_tmpl_id
            or (plan.product_id and plan.product_id != lot.product_id)
        ):
            raise UserError(
                _('Product không thuộc Kế hoạch KCS "%s" hoặc kế hoạch '
                  'chưa ở trạng thái Đang thực hiện.') % plan.name
            )
        return plan

    @api.model
    def scan_product(self, serial_number=None, lot_id=None, plan_id=None):
        """
        KCS chọn/scan Product.

        - Product đang kiểm tra dở  -> mở lại lượt kiểm tra đó.
        - Product chưa kiểm tra     -> tạo lượt kiểm tra mới, tự động
          mở công đoạn kỹ thuật KCS-TONG gồm toàn bộ lỗi đang sử dụng.
        """
        lot = self._find_lot(serial_number, lot_id)

        inspection = self.search(
            [
                ('serial_number', '=', lot.name),
                ('product_id', '=', lot.product_id.id),
                ('state', '=', 'in_progress'),
            ],
            limit=1,
        )
        if inspection:
            return inspection

        plan = self._find_plan_for_lot(lot, plan_id)
        return self.create({
            'plan_id': plan.id,
            'product_id': lot.product_id.id,
            'serial_number': lot.name,
        })

    # ------------------------------------------------------------
    # CREATE
    # ------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    't4.sqc.inspection'
                ) or 'New'

            if not vals.get('document_id') and vals.get('plan_id'):
                plan = self.env['t4.sqc.plan'].browse(vals['plan_id'])
                document = plan.document_id or plan._find_kcs_document()
                if not document:
                    raise UserError(
                        _('Kế hoạch "%s" chưa có Tài liệu KCS phù hợp.')
                        % plan.name
                    )
                vals['document_id'] = document.id

        records = super().create(vals_list)
        for record in records:
            if record.document_id and hasattr(record.document_id, '_get_phase_configs'):
                try:
                    configs = record.document_id._get_phase_configs()
                    if configs:
                        record._prepare_phases()
                        record._open_next_phase()
                except Exception:
                    pass
        return records

    # ------------------------------------------------------------
    # PHASE FLOW
    # ------------------------------------------------------------

    def _prepare_phases(self):
        """Mỗi lượt KCS có đúng một công đoạn kỹ thuật nội bộ (KCS-TONG).

        Công đoạn này kiểm tra TOÀN BỘ lỗi đang sử dụng trong hệ thống, nên
        Tài liệu KCS không còn phải cấu hình công đoạn/Category nữa.
        """
        self.ensure_one()

        phase_model = self.env['t4.sqc.phase'].sudo().with_context(active_test=False)
        internal_phase = phase_model.search([('code', '=', 'KCS-TONG')], limit=1)
        if not internal_phase:
            try:
                with self.env.cr.savepoint():
                    internal_phase = phase_model.create({
                        'name': 'KCS Tổng',
                        'code': 'KCS-TONG',
                        'sequence': 1,
                        'active': False,
                        'description': 'Công đoạn kỹ thuật nội bộ - Kiosk kiểm tra toàn bộ lỗi.',
                    })
            except IntegrityError as exc:
                if 't4_sqc_phase_code_uniq' not in str(exc) and 'KCS-TONG' not in str(exc):
                    raise
                internal_phase = phase_model.search([('code', '=', 'KCS-TONG')], limit=1)
                if not internal_phase:
                    raise
                _logger.info(
                    'KCS internal phase race resolved: reused existing '
                    'inactive phase id=%s after concurrent create.',
                    internal_phase.id,
                )

        self.env['t4.sqc.inspection.phase'].create({
            'inspection_id': self.id,
            'phase_id': internal_phase.id,
            'sequence': 1,
        })

    def _open_next_phase(self):
        """Chuyển sang Phase kế tiếp; hết Phase thì hoàn tất lượt kiểm tra."""
        self.ensure_one()
        phase = self.phase_ids.filtered(
            lambda p: p.state == 'pending'
        ).sorted(lambda p: (p.sequence, p.id))[:1]

        if phase:
            phase._open()
        else:
            self.write({
                'state': 'done',
                'date_done': fields.Datetime.now(),
            })

    def action_cancel(self):
        for record in self:
            if record.state == 'in_progress':
                record.state = 'cancel'
        return True

    def action_finish_kiosk(self, employee_user_id=None, finished_at=None):
        """Chốt nhanh lượt KCS khi kiosk nhận lần quét RFID thứ 2.

        Các ô chưa tick được xem là PASS. Các FAIL đã ghi nhận vẫn giữ
        nguyên để Result/Repair xử lý theo workflow của module.
        """
        self.ensure_one()
        if self.state != 'in_progress':
            raise UserError(_('Lượt KCS không còn ở trạng thái đang kiểm tra.'))

        finished_at = finished_at or fields.Datetime.now()
        user_id = employee_user_id or self.env.user.id

        for phase in self.phase_ids.sorted(lambda p: (p.sequence, p.id)):
            if phase.state == 'pending':
                phase._open()
            if phase.state in ('checking', 'recheck'):
                pending = phase._current_checks().filtered(
                    lambda c: c.result == 'pending'
                )
                if pending:
                    pending.write({
                        'result': 'pass',
                        'quantity': 0,
                        'location': False,
                        'note': False,
                        'image': False,
                        'location_points': False,
                        'checked_by': user_id,
                        'checked_at': finished_at,
                    })
                phase.write({
                    'state': 'done',
                    'date_done': finished_at,
                })

        self.write({
            'state': 'done',
            'date_done': finished_at,
        })
        return True

    # ------------------------------------------------------------
    # SERIALIZE (dùng cho controller / kiosk)
    # ------------------------------------------------------------

    def _to_dict(self):
        self.ensure_one()
        current = self.current_phase_id
        return {
            'id': self.id,
            'name': self.name,
            'serial_number': self.serial_number,
            'state': self.state,
            'state_label': dict(self._fields['state'].selection).get(self.state),
            'plan': {'id': self.plan_id.id, 'name': self.plan_id.name},
            'document': {
                'id': self.document_id.id,
                'name': self.document_id.display_name,
            },
            'product': {
                'id': self.product_id.id,
                'name': self.product_id.display_name,
                'sku': self.product_id.sku or self.product_id.product_tmpl_id.sku or '',
            },
            'date_start': fields.Datetime.to_string(self.date_start),
            'date_done': fields.Datetime.to_string(self.date_done),
            'duration_seconds': self.duration_seconds,
            'current_phase_id': current.id or False,
            'phase_count': self.phase_count,
            'done_phase_count': self.done_phase_count,
            'phases': [
                phase._to_dict(with_checks=(phase == current))
                for phase in self.phase_ids.sorted(lambda p: (p.sequence, p.id))
            ],
        }


# ============================================================
# KCS INSPECTION PHASE - MỘT CÔNG ĐOẠN CỦA LƯỢT KIỂM TRA
# ============================================================

class T4SqcInspectionPhase(models.Model):
    _name = 't4.sqc.inspection.phase'
    _description = 'Công đoạn trong lượt KCS'
    _order = 'inspection_id, sequence, id'

    name = fields.Char(related='phase_id.name', string='Tên công đoạn')

    inspection_id = fields.Many2one(
        't4.sqc.inspection',
        string='Lượt kiểm tra',
        required=True,
        ondelete='cascade',
        index=True,
    )
    phase_id = fields.Many2one(
        't4.sqc.phase',
        string='Công đoạn',
        required=True,
        ondelete='restrict',
        index=True,
    )
    sequence = fields.Integer(string='Thứ tự', default=10)
    category_ids = fields.Many2many(
        'sqc.defect.category',
        't4_sqc_inspection_phase_category_rel',
        'inspection_phase_id',
        'category_id',
        string='Category lỗi',
    )
    state = fields.Selection(
        PHASE_STATES,
        string='Trạng thái',
        default='pending',
        required=True,
        index=True,
    )
    round_no = fields.Integer(
        string='Lượt',
        default=0,
        help='1 = KCS lần đầu, từ 2 trở đi là các lần Recheck sau Repair.',
    )
    date_start = fields.Datetime(string='Bắt đầu')
    date_done = fields.Datetime(string='Hoàn tất lúc')
    duration_seconds = fields.Integer(
        string='Thời gian công đoạn (giây)',
        compute='_compute_duration_seconds',
        store=True,
    )

    check_ids = fields.One2many(
        't4.sqc.inspection.check',
        'phase_line_id',
        string='Chi tiết kiểm tra',
    )
    total_count = fields.Integer(compute='_compute_counts', string='Tổng số lỗi')
    pending_count = fields.Integer(compute='_compute_counts', string='Chưa kiểm tra')
    pass_count = fields.Integer(compute='_compute_counts', string='PASS')
    fail_count = fields.Integer(compute='_compute_counts', string='FAIL')

    # ------------------------------------------------------------
    # COMPUTE
    # ------------------------------------------------------------

    @api.depends('date_start', 'date_done')
    def _compute_duration_seconds(self):
        for record in self:
            if record.date_start and record.date_done:
                record.duration_seconds = max(
                    0, int((record.date_done - record.date_start).total_seconds())
                )
            else:
                record.duration_seconds = 0

    @api.depends('check_ids.result', 'check_ids.round_no', 'round_no')
    def _compute_counts(self):
        for phase in self:
            checks = phase._current_checks()
            phase.total_count = len(checks)
            phase.pending_count = len(checks.filtered(lambda c: c.result == 'pending'))
            phase.pass_count = len(checks.filtered(lambda c: c.result == 'pass'))
            phase.fail_count = len(checks.filtered(lambda c: c.result == 'fail'))

    def _current_checks(self):
        """Các lỗi thuộc lượt kiểm tra hiện tại (KCS hoặc Recheck)."""
        self.ensure_one()
        return self.check_ids.filtered(
            lambda c: c.round_no == self.round_no
        ).sorted(lambda c: (c.sequence, c.id))

    def _get_defects(self):
        self.ensure_one()
        if self.phase_id.code == 'KCS-TONG':
            return self.env['sqc.defect.type'].sudo().search([
                ('active', '=', True),
            ], order='sequence, code, id')
        return get_defects_of_categories(self.env, self.category_ids)

    # ------------------------------------------------------------
    # FLOW
    # ------------------------------------------------------------

    def _ensure_inspection_active(self):
        self.ensure_one()
        if self.inspection_id.state != 'in_progress':
            raise UserError(_('Lượt kiểm tra KCS không còn ở trạng thái đang thực hiện.'))

    def _create_checks(self, defects=None, source_checks=None):
        self.ensure_one()
        check_type = 'kcs' if self.round_no == 1 else 'recheck'

        vals_list = []
        if source_checks is not None:
            for index, source in enumerate(source_checks):
                vals_list.append({
                    'phase_line_id': self.id,
                    'defect_id': source.defect_id.id,
                    'document_line_id': source.document_line_id.id or False,
                    'check_location': source.check_location or '',
                    'check_location_code': normalize_sqc_location(source.check_location),
                    'instruction_text': source.instruction_text or '',
                    'sequence': (index + 1) * 10,
                    'round_no': self.round_no,
                    'check_type': check_type,
                })
        else:
            defects = defects or self._get_defects()
            document = self.inspection_id.document_id
            for index, defect in enumerate(defects):
                # Mỗi lỗi đúng MỘT dòng kiểm tra (danh sách toàn bộ lỗi hệ thống).
                # Nếu Tài liệu KCS có tiêu chí cho lỗi này thì lấy hướng dẫn/vị
                # trí quy định của tiêu chí đầu tiên, không có cũng không sao.
                line = document.line_ids.filtered(
                    lambda l: l.defect_id == defect
                ).sorted(lambda l: (l.sequence, l.id))[:1]
                vals_list.append({
                    'phase_line_id': self.id,
                    'defect_id': defect.id,
                    'document_line_id': line.id or False,
                    'check_location': line.location or '',
                    'check_location_code': normalize_sqc_location(line.location),
                    'instruction_text': line.instruction_text or '',
                    'sequence': (index + 1) * 10,
                    'round_no': self.round_no,
                    'check_type': check_type,
                })

        self.env['t4.sqc.inspection.check'].create(vals_list)

    def _open(self):
        """Bắt đầu Phase: sinh danh sách lỗi của các Category để KCS kiểm tra."""
        for phase in self:
            if phase.state != 'pending':
                raise UserError(_('Công đoạn này đã được bắt đầu.'))

            defects = phase._get_defects()
            if not defects:
                raise UserError(
                    _('Hệ thống chưa có lỗi nào đang sử dụng để kiểm tra.')
                )

            phase.write({
                'state': 'checking',
                'round_no': 1,
                'date_start': fields.Datetime.now(),
            })
            phase._create_checks(defects)

    def action_finish_check(self, employee_user_id=None):
        """
        Hoàn tất kiểm tra (KCS hoặc Recheck) của Phase.

        - Ô chưa tick -> tự động PASS.
        - Có lỗi FAIL -> chuyển sang Repair.
        - Không có lỗi           -> hoàn tất Phase, sang Phase kế tiếp.
        """
        self.ensure_one()
        self._ensure_inspection_active()

        if self.state not in ('checking', 'recheck'):
            raise UserError(_('Công đoạn không ở trạng thái kiểm tra.'))

        checks = self._current_checks()

        # Kiosk workflow: ô không tick được hiểu là PASS khi người dùng
        # bấm Hoàn tất công đoạn. Chỉ các ô được tick mới tạo FAIL.
        pending = checks.filtered(lambda c: c.result == 'pending')
        if pending:
            pending.write({
                'result': 'pass',
                'quantity': 0,
                'location': False,
                'note': False,
                'image': False,
                'checked_by': employee_user_id or self.env.user.id,
                'checked_at': fields.Datetime.now(),
            })

        checks = self._current_checks()

        if checks.filtered(lambda c: c.result == 'fail'):
            self.state = 'repair'
            self._after_send_to_repair()
        else:
            self._complete()
        return True

    def action_finish_repair(self):
        """
        Repair xong -> Recheck.

        Mặc định chỉ Recheck các lỗi FAIL của lượt trước
        (System Parameter ``t4_sqc.recheck_scope``).
        """
        self.ensure_one()
        self._ensure_inspection_active()

        if self.state != 'repair':
            raise UserError(_('Công đoạn không ở trạng thái chờ sửa chữa.'))

        failed_checks = self._current_checks().filtered(
            lambda c: c.result == 'fail'
        )

        if self.env['t4.sqc.config'].get_str('recheck_scope') == 'all':
            self.write({'state': 'recheck', 'round_no': self.round_no + 1})
            self._create_checks(self._get_defects())
        else:
            self.write({'state': 'recheck', 'round_no': self.round_no + 1})
            self._create_checks(source_checks=failed_checks)
        return True

    def _complete(self):
        self.write({
            'state': 'done',
            'date_done': fields.Datetime.now(),
        })
        self.inspection_id._open_next_phase()

    def _after_send_to_repair(self):
        """
        Hook khi Phase chuyển sang Repair.

        Module khác (vd: t4_sqc_kios) có thể override để tạo Repair Task.
        """
        return True

    # ------------------------------------------------------------
    # SERIALIZE
    # ------------------------------------------------------------

    def _to_dict(self, with_checks=True):
        self.ensure_one()
        return {
            'id': self.id,
            'phase': {
                'id': self.phase_id.id,
                'code': self.phase_id.code,
                'name': self.phase_id.name,
            },
            'sequence': self.sequence,
            'state': self.state,
            'state_label': dict(self._fields['state'].selection).get(self.state),
            'round_no': self.round_no,
            'categories': [
                {'id': category.id, 'name': category.display_name}
                for category in self.category_ids
            ],
            'counts': {
                'total': self.total_count,
                'pending': self.pending_count,
                'pass': self.pass_count,
                'fail': self.fail_count,
            },
            'date_start': fields.Datetime.to_string(self.date_start),
            'date_done': fields.Datetime.to_string(self.date_done),
            'duration_seconds': self.duration_seconds,
            'checks': [
                check._to_dict() for check in self._current_checks()
            ] if with_checks else [],
        }


# ============================================================
# KCS INSPECTION CHECK - KẾT QUẢ KIỂM TRA TỪNG LỖI
# ============================================================

class T4SqcInspectionCheck(models.Model):
    _name = 't4.sqc.inspection.check'
    _description = 'Kết quả kiểm tra từng lỗi'
    _order = 'phase_line_id, round_no, sequence, id'

    name = fields.Char(related='defect_id.name', string='Tên lỗi')

    phase_line_id = fields.Many2one(
        't4.sqc.inspection.phase',
        string='Công đoạn',
        required=True,
        ondelete='cascade',
        index=True,
    )
    inspection_id = fields.Many2one(
        't4.sqc.inspection',
        string='Lượt kiểm tra',
        related='phase_line_id.inspection_id',
        store=True,
        index=True,
    )
    phase_id = fields.Many2one(
        't4.sqc.phase',
        string='Công đoạn (danh mục)',
        related='phase_line_id.phase_id',
        store=True,
    )
    defect_id = fields.Many2one(
        'sqc.defect.type',
        string='Mã lỗi',
        required=True,
        ondelete='restrict',
        index=True,
    )
    document_line_id = fields.Many2one(
        't4.sqc.document.line',
        string='Tiêu chí KCS',
        ondelete='set null',
        index=True,
    )
    check_location = fields.Char(
        string='Vị trí quy định',
        help='Vị trí trên sản phẩm lấy từ Tài liệu KCS; không bị ghi đè bởi vị trí lỗi thực tế.',
    )
    check_location_code = fields.Char(
        string='Mã vị trí quy định',
        index=True,
        readonly=True,
    )
    instruction_text = fields.Text(
        string='Hướng dẫn kiểm tra',
    )
    category_id = fields.Many2one(
        'sqc.defect.category',
        string='Category lỗi',
        related='defect_id.category_id',
        store=True,
    )
    severity_id = fields.Many2one(
        'sqc.defect.severity',
        string='Mức độ lỗi',
        related='defect_id.severity_id',
        store=True,
    )
    sequence = fields.Integer(string='Thứ tự', default=10)
    round_no = fields.Integer(string='Lượt', default=1)
    check_type = fields.Selection(
        [('kcs', 'KCS'), ('recheck', 'Recheck')],
        string='Loại kiểm tra',
        default='kcs',
        required=True,
    )
    result = fields.Selection(
        [
            ('pending', 'Chưa kiểm tra'),
            ('pass', 'PASS'),
            ('fail', 'FAIL'),
        ],
        string='Kết quả',
        default='pending',
        required=True,
        index=True,
    )
    quantity = fields.Integer(string='Số lượng lỗi', default=0)
    location = fields.Char(string='Vị trí')
    note = fields.Text(string='Mô tả')
    image = fields.Binary(string='Hình ảnh lỗi', attachment=True)
    location_points = fields.Json(
        string='Tọa độ trên ảnh',
        help='Danh sách điểm lỗi theo tỷ lệ phần trăm trên canvas: [{x: 0-100, y: 0-100}, ...].',
    )
    checked_by = fields.Many2one('res.users', string='Người kiểm tra')
    checked_at = fields.Datetime(string='Thời gian kiểm tra')

    @api.constrains('result', 'quantity')
    def _check_fail_quantity(self):
        for record in self:
            if record.result == 'fail' and record.quantity < 1:
                raise ValidationError(_('Số lượng lỗi FAIL phải lớn hơn 0.'))

    def action_answer(self, result, quantity=None, location=None, note=None,
                      image=None, employee_user_id=None, location_points=None):
        """
        KCS xác nhận từng lỗi.

        PASS: lỗi không phát sinh.
        FAIL: ghi nhận số lượng, vị trí, mô tả và hình ảnh lỗi.
        ``image`` là dữ liệu base64 (không kèm tiền tố data:).
        """
        self.ensure_one()
        phase = self.phase_line_id
        phase._ensure_inspection_active()

        if phase.state not in ('checking', 'recheck') or self.round_no != phase.round_no:
            raise UserError(_('Không thể sửa kết quả của lượt kiểm tra đã đóng.'))

        if result not in ('pass', 'fail'):
            raise UserError(_('Kết quả chỉ được là PASS hoặc FAIL.'))

        vals = {
            'result': result,
            'checked_by': employee_user_id or self.env.user.id,
            'checked_at': fields.Datetime.now(),
        }

        if result == 'pass':
            vals.update({
                'quantity': 0,
                'location': False,
                'note': False,
                'image': False,
                'location_points': False,
            })
        else:
            points = location_points or []
            if not isinstance(points, list):
                raise UserError(_('Tọa độ vị trí lỗi không hợp lệ.'))
            clean_points = []
            for point in points:
                if not isinstance(point, dict):
                    continue
                try:
                    x = float(point.get('x'))
                    y = float(point.get('y'))
                except (TypeError, ValueError):
                    continue
                if 0 <= x <= 100 and 0 <= y <= 100:
                    clean_points.append({
                        'x': round(x, 4),
                        'y': round(y, 4),
                        'side': 'back' if point.get('side') == 'back' else 'front',
                    })
            if not clean_points:
                raise UserError(_('Vui lòng bấm vị trí lỗi trên hình chiếc áo.'))

            location = (location or '').strip()
            if not location:
                location = ', '.join(
                    '(%s%%, %s%%)' % (p['x'], p['y'])
                    for p in clean_points
                )

            vals.update({
                'quantity': len(clean_points),
                'location': location,
                'location_points': clean_points,
            })
            if note is not None:
                vals['note'] = (note or '').strip() or False
            if image:
                vals['image'] = image

        self.write(vals)
        return True

    def _to_dict(self):
        self.ensure_one()
        defect = self.defect_id
        severity = self.severity_id
        category = self.category_id
        return {
            'id': self.id,
            'sequence': self.sequence,
            'round_no': self.round_no,
            'check_type': self.check_type,
            'result': self.result,
            'defect': {
                'id': defect.id,
                'code': defect.code,
                'name': defect.name,
            },
            'category': {
                'id': category.id,
                'name': category.display_name,
            } if category else False,
            'severity': {
                'id': severity.id,
                'name': severity.display_name,
                'color': severity.color,
            } if severity else False,
            'quantity': self.quantity,
            'location': self.location or '',
            'location_points': self.location_points or [],
            'check_location': self.check_location or '',
            'check_location_code': self.check_location_code or normalize_sqc_location(self.check_location),
            'instruction': self.instruction_text or '',
            'note': self.note or '',
            'has_image': bool(self.image),
            'image_url': (
                '/web/image/%s/%s/image' % (self._name, self.id)
                if self.image else False
            ),
            'checked_at': fields.Datetime.to_string(self.checked_at),
        }

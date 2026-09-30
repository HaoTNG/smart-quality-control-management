import json
import logging

from odoo import fields
from odoo.exceptions import UserError


_logger = logging.getLogger(__name__)


class SqcKioskContextService:
    """Runtime business logic for the hard-coded KCS kiosk."""

    @classmethod
    def get_kiosk(cls, env, device_uid):
        return env['t4.sqc.kiosk.device'].sudo().search([
            ('active', '=', True),
            ('device_uid', '=', device_uid),
        ], limit=1)

    @classmethod
    def _employee(cls, env, employee_id):
        if not employee_id:
            return env['hr.employee']
        return env['hr.employee'].sudo().browse(int(employee_id)).exists()

    @classmethod
    def build(cls, env, kiosk, employee=None):
        # Legacy terminal endpoint passed res.users; the Kiosk runtime uses hr.employee.
        if employee and getattr(employee, '_name', '') == 'res.users':
            employee = env['hr.employee'].sudo().search([
                ('user_id', '=', employee.id),
                ('active', '=', True),
            ], limit=1)
        context = kiosk.get_runtime_context()
        context['operator'] = {
            'id': employee.id if employee else False,
            'name': employee.name if employee else False,
            'code': False,
        }
        return context

    @classmethod
    def _resolve_product(cls, kiosk):
        plan = kiosk._find_plan()
        product = kiosk._resolve_product(plan)
        document = kiosk._resolve_document(plan)
        return plan, product, document

    @classmethod
    def _find_existing_inspection(cls, env, rfid, product):
        return env['t4.sqc.inspection'].sudo().search([
            ('serial_number', '=', rfid),
            ('product_id', '=', product.id),
            ('state', '=', 'in_progress'),
        ], order='id desc', limit=1)

    @classmethod
    def _previous_result(cls, env, rfid, product, plan):
        """Find the latest result for this Product Item.

        Do not depend only on inspection_id: Result keeps inspection_id with
        ondelete=set null, so deleting an old inspection must not make the
        previous KCS history invisible.  This is also what lets the same RFID
        be KCS again after a completed pass/fail result.
        """
        results = env['t4.sqc.result'].sudo().search([
            ('serial_number', '=', rfid),
            ('plan_id', '=', plan.id),
        ], order='inspect_time desc, id desc', limit=50)

        for result in results:
            # If the old inspection still exists, use its concrete product as
            # the strongest match.
            if result.inspection_id and result.inspection_id.product_id:
                if result.inspection_id.product_id.id == product.id:
                    return result
                continue

            # After an inspection is deleted, Result.inspection_id is NULL.
            # A stored product_id is still useful when the plan is variant-
            # specific.  If the plan is generic, the RFID itself is the
            # identity and this result is the matching history.
            if result.product_id and result.product_id.id != product.id:
                continue
            return result
        return env['t4.sqc.result']

    @classmethod
    def _find_or_create_lot(cls, env, product, serial_number):
        """Tìm hoặc tạo Product Item (stock.lot) với serial = tagID.

        Product KHÔNG được suy ra từ lot: Product luôn đến từ Kế hoạch KCS
        của kiosk (xem _resolve_rfid_context). Tag chỉ là serial number của
        Product Item đó, nên nếu tag lần đầu được quét (chưa có stock.lot
        tương ứng) thì phải tạo mới, không được báo lỗi "không tìm thấy".
        """
        Lot = env['stock.lot'].sudo()
        lot = Lot.search([
            ('name', '=', serial_number),
            ('product_id', '=', product.id),
        ], limit=1)
        if lot:
            return lot

        # Tag đã được dùng cho Product Item của sản phẩm khác: đây là lỗi
        # thao tác thật (trùng tag) chứ không phải "lần đầu quét", nên vẫn
        # phải chặn lại thay vì âm thầm tạo lot thứ hai trùng serial.
        conflicting = Lot.search([
            ('name', '=', serial_number),
            ('product_id', '!=', product.id),
        ], limit=1)
        if conflicting:
            raise UserError(
                'RFID "%s" đã được gán cho Product Item của sản phẩm khác '
                '("%s"), không phải "%s" theo Kế hoạch KCS hiện tại.'
                % (serial_number, conflicting.product_id.display_name, product.display_name)
            )

        return Lot.create({
            'name': serial_number,
            'product_id': product.id,
            'company_id': (product.company_id.id if product.company_id else env.company.id),
        })

    @classmethod
    def _resolve_rfid_context(cls, env, kiosk, rfid):
        """Resolve Kiosk -> Kế hoạch KCS -> Product, rồi tìm/tạo stock.lot.

        Product luôn lấy từ Kế hoạch KCS đã gắn cho kiosk (kiosk._find_plan()
        + kiosk._resolve_product()), KHÔNG suy ngược từ tag/serial. Tag chỉ
        được dùng làm serial number (name) của stock.lot: tạo mới nếu đây là
        lần đầu quét tag đó.
        """
        plan = kiosk._find_plan()
        product = kiosk._resolve_product(plan)
        lot = cls._find_or_create_lot(env, product, rfid)

        Document = env['t4.sqc.document'].sudo()
        document = env['t4.sqc.document']

        # Prefer a document specifically configured for the scanned variant.
        variant_document = Document.search([
            ('active', '=', True),
            ('product_tmpl_id', '=', product.product_tmpl_id.id),
            ('product_id', '=', product.id),
        ], order='id desc', limit=1)
        if variant_document:
            document = variant_document
        elif plan.document_id and (
            not plan.document_id.product_id or plan.document_id.product_id == product
        ):
            document = plan.document_id
        else:
            document = Document.search([
                ('active', '=', True),
                ('product_tmpl_id', '=', product.product_tmpl_id.id),
                ('product_id', '=', False),
            ], order='id desc', limit=1)

        if not document:
            raise UserError(
                'Sản phẩm "%s" chưa có Tài liệu KCS phù hợp.'
                % product.display_name
            )
        return lot, plan, product, document

    @classmethod
    def _seed_previous_result(cls, inspection, previous_result):
        if not previous_result:
            return
        checks = inspection.current_phase_id._current_checks()
        used = set()
        for line in previous_result.defect_line_ids:
            candidates = checks.filtered(
                lambda check: (
                    check.defect_id.id == line.defect_id.id
                    and check.id not in used
                )
            )
            check = candidates[:1]
            if not check:
                continue
            check.write({
                'result': 'fail',
                'quantity': len(line.location_points or []) or 1,
                'location': line.location or False,
                'note': line.note or False,
                'image': line.image or False,
                'location_points': line.location_points or [],
                'checked_by': inspection.employee_id.user_id.id if inspection.employee_id and inspection.employee_id.user_id else False,
                'checked_at': previous_result.inspect_time,
            })
            used.add(check.id)

    @classmethod
    def start_inspection(cls, env, kiosk, employee, rfid):
        rfid = (rfid or '').strip()
        if not rfid:
            raise UserError('Vui lòng quét RFID của sản phẩm.')

        _logger.info('KCS RFID start: device=%s employee=%s rfid=%s', kiosk.device_uid, employee.id, rfid)

        # Keep the whole RFID-start operation inside a PostgreSQL savepoint.
        # A database exception inside create/seed must not poison the outer
        # Odoo request transaction and turn into a secondary 500.
        with env.cr.savepoint():
            lot, plan, product, document = cls._resolve_rfid_context(env, kiosk, rfid)
            _logger.info(
                'KCS RFID resolved: rfid=%s lot=%s product=%s plan=%s document=%s',
                rfid, lot.id, product.id, plan.id, document.id,
            )

            inspection_model = env['t4.sqc.inspection'].sudo()
            inspection = cls._find_existing_inspection(env, lot.name, product)
            previous_result = cls._previous_result(env, lot.name, product, plan)
            _logger.info(
                'KCS RFID history: rfid=%s existing_inspection=%s previous_result=%s',
                rfid, inspection.id if inspection else False,
                previous_result.id if previous_result else False,
            )

            if not inspection:
                start_time = fields.Datetime.now()
                vals = {
                    'plan_id': plan.id,
                    'document_id': document.id,
                    'product_id': product.id,
                    'serial_number': lot.name,
                    'inspector_id': employee.user_id.id if employee.user_id else False,
                    'employee_id': employee.id,
                    'date_start': start_time,
                }
                _logger.info('KCS RFID creating inspection: %s', vals)
                inspection = inspection_model.create(vals)
                _logger.info(
                    'KCS RFID inspection created: inspection=%s phase=%s checks=%s',
                    inspection.id, inspection.current_phase_id.id if inspection.current_phase_id else False,
                    len(inspection.check_ids),
                )
                if previous_result:
                    _logger.info(
                        'KCS RFID seeding previous result: result=%s defects=%s',
                        previous_result.id, len(previous_result.defect_line_ids),
                    )
                    cls._seed_previous_result(inspection, previous_result)
                    _logger.info('KCS RFID previous result seeded: inspection=%s', inspection.id)

            return inspection, previous_result

    @classmethod
    def finish_for_rfid(cls, env, inspection):
        """Xử lý quét RFID lần 2.

        Pending được action_finish_check() tự động coi là PASS.
        Nếu Phase FAIL thì dừng ở Repair; chỉ khi toàn bộ Phase done
        mới cho phép lưu Result cuối.
        """
        inspection.ensure_one()

        if inspection.state == 'done':
            return inspection

        current = inspection.current_phase_id
        if not current:
            return inspection

        if current.state in ('checking', 'recheck'):
            # action_finish_check() tự động PASS các ô không tick.
            current.action_finish_check(
                employee_user_id=(
                    inspection.employee_id.user_id.id
                    if inspection.employee_id and inspection.employee_id.user_id
                    else False
                )
            )
            current = inspection.current_phase_id

        return inspection

    @classmethod
    def ensure_repair_task(cls, env, inspection, employee):
        """Tạo Repair Task cho lượt Inspection đang ở Repair, nếu chưa có."""
        task_model = env['t4.sqc.repair.task'].sudo()
        task = task_model.search([
            ('inspection_id', '=', inspection.id),
            ('state', '=', 'todo'),
        ], order='id desc', limit=1)
        if task:
            return task

        return task_model.create({
            'name': f'Repair {inspection.serial_number or inspection.name}',
            'inspection_id': inspection.id,
            'employee_id': employee.id,
            'state': 'todo',
        })


    @classmethod
    def save_result(cls, env, inspection, employee):
        inspection.ensure_one()
        if inspection.state != 'done':
            raise UserError(
                'Lượt KCS chưa hoàn tất toàn bộ công đoạn nên chưa thể lưu kết quả cuối.'
            )

        result = env['t4.sqc.result'].sudo().create_from_inspection(
            inspection,
            employee,
        )

        # Gắn Result cuối vào các Repair Task cũ của cùng lượt.
        if 't4.sqc.repair.task' in env:
            env['t4.sqc.repair.task'].sudo().search([
                ('inspection_id', '=', inspection.id),
            ]).write({
                'result_id': result.id,
            })
        return result

    @staticmethod
    def serialize_result(result):
        return {
            'id': result.id,
            'name': result.name,
            'serial_number': result.serial_number,
            'overall_result': result.overall_result,
            'inspect_time': fields.Datetime.to_string(result.inspect_time)
            if result.inspect_time else False,
            # t4.sqc.result dung start_time/end_time.
            # Khong doc result.kcs_start_time/kcs_end_time vi hai field nay
            # khong ton tai tren model Result hien tai.
            'kcs_start_time': fields.Datetime.to_string(result.start_time)
            if result.start_time else False,
            'kcs_end_time': fields.Datetime.to_string(result.end_time)
            if result.end_time else False,
            'duration_seconds': result.duration_seconds or 0,
            'inspector': result.inspector_id.display_name,
            'defect_count': len(result.defect_line_ids),
            'defects': [{
                'id': line.id,
                'defect_id': line.defect_id.id,
                'name': line.defect_id.display_name,
                'location': line.location or '',
                'location_points': line.location_points or [],
                'note': line.note or '',
                'is_defect': bool(line.is_defect),
                # Số vị trí lỗi đã đánh dấu (tối thiểu 1) - dùng cho lịch sử KCS.
                'quantity': len(line.location_points or []) or 1,
            } for line in result.defect_line_ids],
        }

    @classmethod
    def history(cls, env, kiosk, term=''):
        plan = kiosk._find_plan()
        domain = [('plan_id', '=', plan.id)]
        term = (term or '').strip()
        if term:
            domain += ['|', ('serial_number', 'ilike', term), ('name', 'ilike', term)]
        results = env['t4.sqc.result'].sudo().search(
            domain,
            order='inspect_time desc, id desc',
            limit=50,
        )
        return {'results': [cls.serialize_result(result) for result in results]}

    @classmethod
    def repair_tasks(cls, env, kiosk):
        domain = [
            ('state', '=', 'todo'),
            ('inspection_id.plan_id', '=', kiosk._find_plan().id),
        ]
        tasks = env['t4.sqc.repair.task'].sudo().search(
            domain,
            order='create_date asc, id asc',
            limit=50,
        )
        return {
            'tasks': [{
                'id': task.id,
                'name': task.name,
                'serial_number': task.inspection_id.serial_number,
                'result_name': task.result_id.name if task.result_id else False,
                'inspect_time': (
                    fields.Datetime.to_string(task.result_id.inspect_time)
                    if task.result_id and task.result_id.inspect_time else False
                ),
                'defects': [{
                    'id': check.id,
                    'code': check.defect_id.code,
                    'name': check.defect_id.name,
                    'location': check.location or check.check_location or '',
                    'note': check.note or '',
                } for check in (
                    task.inspection_id.check_ids.filtered(
                        lambda c: c.result == 'fail'
                    )
                )],
            } for task in tasks],
        }

    @staticmethod
    def parse_json(value):
        if isinstance(value, str):
            try:
                return json.loads(value)
            except (TypeError, ValueError):
                return {}
        return value or {}

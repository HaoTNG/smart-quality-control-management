import json

from odoo import fields
from odoo.exceptions import UserError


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
    def start_inspection(cls, env, kiosk, employee, rfid):
        rfid = (rfid or '').strip()
        if not rfid:
            raise UserError('Vui lòng nhập mã RFID giả lập.')

        plan, product, document = cls._resolve_product(kiosk)
        inspection_model = env['t4.sqc.inspection'].sudo()
        inspection = cls._find_existing_inspection(env, rfid, product)

        if not inspection:
            inspection = inspection_model.create({
                'plan_id': plan.id,
                'document_id': document.id,
                'product_id': product.id,
                'serial_number': rfid,
                'inspector_id': employee.user_id.id,
                'employee_id': employee.id,
            })

        return inspection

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
            'inspector': result.inspector_id.display_name,
            'defect_count': len(result.defect_line_ids),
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

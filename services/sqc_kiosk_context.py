import json

from odoo import fields


class SqcKioskContextService:
    """Business payload and write operations used by the KCS kiosk."""

    PLAN_STATES = {
        'draft': 'Nháp',
        'in_progress': 'Đang thực hiện',
        'done': 'Hoàn tất',
        'cancel': 'Hủy',
    }

    @classmethod
    def get_kiosk(cls, env, device_uid):
        return env['t4.sqc.kiosk.device'].sudo().search([
            ('active', '=', True),
            ('device_uid', '=', device_uid),
        ], limit=1)

    @classmethod
    def _serialize_plan(cls, plan):
        return {
            'id': plan.id,
            'name': plan.name,
            'factory_label': plan.factory_id.display_name if plan.factory_id else False,
            'line_label': plan.line_id.display_name if plan.line_id else False,
            'product_tmpl_id': plan.product_tmpl_id.id,
            'product_tmpl_name': plan.product_tmpl_id.display_name,
            'product_id': plan.product_id.id if plan.product_id else False,
            'product_name': plan.product_id.display_name if plan.product_id else False,
            'document_id': plan.document_id.id if plan.document_id else False,
            'document_name': plan.document_id.display_name if plan.document_id else False,
            'date_start': fields.Datetime.to_string(plan.date_start) if plan.date_start else False,
            'date_end': fields.Datetime.to_string(plan.date_end) if plan.date_end else False,
            'state': plan.state,
            'state_label': cls.PLAN_STATES.get(plan.state, plan.state),
        }

    @staticmethod
    def _serialize_document_line(line):
        defect = line.defect_id
        category = line.category_id
        severity = defect.severity_id if defect else False
        return {
            'id': line.id,
            'sequence': line.sequence,
            'category': {'id': category.id, 'name': category.display_name} if category else False,
            'defect': {'id': defect.id, 'name': defect.display_name, 'code': defect.code} if defect else False,
            'severity': {
                'id': severity.id,
                'name': severity.display_name,
                'color': severity.color,
            } if severity else False,
            'location': line.location,
            'instruction_text': line.instruction_text,
            'video_url': line.video_url,
        }

    @classmethod
    def _serialize_document(cls, document):
        return {
            'id': document.id,
            'name': document.display_name,
            'product_tmpl_name': document.product_tmpl_id.display_name,
            'product_name': document.product_id.display_name if document.product_id else False,
            'line_count': document.line_count,
            'lines': [cls._serialize_document_line(line) for line in document.line_ids],
        }

    @staticmethod
    def _serialize_result(result):
        return {
            'id': result.id,
            'name': result.name,
            'serial_number': result.serial_number,
            'overall_result': result.overall_result,
            'inspect_time': fields.Datetime.to_string(result.inspect_time) if result.inspect_time else False,
            'inspector': result.inspector_id.display_name,
            'defect_count': len(result.defect_line_ids),
        }

    @staticmethod
    def _latest_result(env, lot):
        return env['t4.sqc.result'].sudo().search(
            [('serial_number', '=', lot.name)],
            order='inspect_time desc, id desc',
            limit=1,
        )

    @staticmethod
    def _repair_task_for_result(env, result):
        return env['t4.sqc.repair.task'].sudo().search(
            [('result_id', '=', result.id)],
            order='id desc',
            limit=1,
        )

    @classmethod
    def _find_active_plans(cls, env, kiosk, product=None):
        product_tmpl = product.product_tmpl_id if product else kiosk.product_tmpl_id
        if not product_tmpl:
            return env['t4.sqc.plan']
        plan_domain = [
            ('state', '=', 'in_progress'),
            ('factory_id', '=', kiosk.factory_id.id),
            ('line_id', '=', kiosk.line_id.id),
            ('product_tmpl_id', '=', product_tmpl.id),
        ]
        selected_product = product or kiosk.product_id
        if selected_product:
            plan_domain += ['|', ('product_id', '=', selected_product.id), ('product_id', '=', False)]
        now = fields.Datetime.now()
        plan_domain += [
            ('date_start', '<=', now),
            '|', ('date_end', '=', False), ('date_end', '>=', now),
        ]
        return env['t4.sqc.plan'].sudo().search(
            plan_domain, order='date_start desc, id desc', limit=2
        )

    @classmethod
    def _item_status(cls, env, lot):
        result = cls._latest_result(env, lot)
        if not result:
            return 'new'
        if result.overall_result == 'pass':
            return 'already_passed'
        task = cls._repair_task_for_result(env, result)
        if task and task.state == 'done':
            return 'ready_re_kcs'
        return 'needs_repair'

    @classmethod
    def build(cls, env, kiosk, operator=None, lot=None):
        product = lot.product_id if lot else kiosk.product_id
        plans = cls._find_active_plans(env, kiosk, product)
        plan = plans[:1] if len(plans) == 1 else env['t4.sqc.plan']
        recent_results = env['t4.sqc.result'].sudo().search(
            [('plan_id', 'in', plans.ids)],
            order='inspect_time desc, id desc', limit=8
        ) if plans else env['t4.sqc.result']

        if len(plans) > 1:
            status = 'configuration_error'
        elif not plan:
            status = 'no_active_plan'
        elif lot:
            item_state = cls._item_status(env, lot)
            status = item_state if item_state != 'new' else 'ready'
        else:
            status = 'ready'

        item = False
        if lot:
            item = {
                'id': lot.id,
                'rfid_tid': lot.name,
                'product_id': lot.product_id.id,
                'product_name': lot.product_id.display_name,
                'product_tmpl_name': lot.product_id.product_tmpl_id.display_name,
                'status': cls._item_status(env, lot),
            }

        return {
            'kiosk': {
                'id': kiosk.id,
                'name': kiosk.name,
                'uuid': kiosk.device_uid,
                'backend_url': kiosk.backend_url,
                'setup_state': kiosk.setup_state,
                'location': kiosk.location,
                'factory_label': kiosk.factory_id.display_name if kiosk.factory_id else False,
                'line_label': kiosk.line_id.display_name if kiosk.line_id else False,
                'product_tmpl_name': kiosk.product_tmpl_id.display_name,
                'product_name': kiosk.product_id.display_name if kiosk.product_id else False,
            },
            'device': {
                'uuid': kiosk.device_uid,
                'location': kiosk.location or 'Chưa cấu hình',
                'line': kiosk.line_id.display_name if kiosk.line_id else False,
                'factory': kiosk.factory_id.display_name if kiosk.factory_id else False,
            },
            'operator': {
                'id': operator.id if operator and not operator._is_public() else False,
                'name': operator.name if operator and not operator._is_public() else False,
            },
            'status': status,
            'plan': cls._serialize_plan(plan) if plan else False,
            'document': cls._serialize_document(plan.document_id)
            if plan and plan.document_id else False,
            'item': item,
            'recent_results': [cls._serialize_result(r) for r in recent_results],
        }

    @classmethod
    def _result_values(cls, result_model, plan, employee, lot):
        values = {}
        candidates = {
            'plan_id': plan.id,
            'inspector_id': employee.id,
            'inspect_time': fields.Datetime.now(),
            'serial_number': lot.name,
            'product_id': lot.product_id.id,
        }
        for field_name, value in candidates.items():
            if field_name in result_model._fields and value:
                values[field_name] = value
        return values

    @classmethod
    def create_result(cls, env, kiosk, employee, tid, overall_result, defects):
        tid = (tid or '').strip()
        overall_result = (overall_result or '').lower()
        if overall_result not in ('pass', 'fail'):
            return {'error': 'Kết quả chỉ được là PASS hoặc FAIL.'}
        lot = env['stock.lot'].sudo().search([
            ('name', '=', tid), ('product_id', '!=', False)
        ], limit=1)
        if not lot:
            return {'error': 'Không tìm thấy Product Item theo RFID TID.'}
        plans = cls._find_active_plans(env, kiosk, lot.product_id)
        if len(plans) != 1:
            return {'error': 'Product không có đúng một KCS Plan đang hoạt động.'}

        item_status = cls._item_status(env, lot)
        if item_status == 'needs_repair':
            return {'error': 'Sản phẩm chưa hoàn tất sửa chữa. Không thể Re-KCS.'}
        if item_status == 'already_passed':
            return {'error': 'Product Item đã PASS.'}

        plan = plans[0]
        result_model = env['t4.sqc.result'].sudo()
        vals = cls._result_values(result_model, plan, employee, lot)
        required_missing = [
            name for name, field in result_model._fields.items()
            if field.required and name not in vals and not field.compute and not field.related
            and not field.default and name not in ('create_uid', 'write_uid', 'create_date', 'write_date')
        ]
        if required_missing:
            return {
                'error': 'Không thể tạo KCS record vì thiếu field bắt buộc: '
                + ', '.join(required_missing)
            }
        try:
            result = result_model.create(vals)
            if overall_result == 'fail':
                cls._create_defect_lines(result, defects)
                cls._create_repair_task_if_supported(env, result, employee)
            elif result.overall_result != 'pass':
                return {'error': 'Không thể xác định kết quả PASS.'}
        except Exception as exc:
            return {'error': f'Không thể lưu KCS record: {exc}'}
        return {'ok': True, 'result': cls._serialize_result(result)}

    @classmethod
    def _create_defect_lines(cls, result, defects):
        if not defects:
            return
        if isinstance(defects, str):
            try:
                defects = json.loads(defects)
            except (TypeError, ValueError):
                defects = []
        field = result._fields.get('defect_line_ids')
        if not field or not field.comodel_name:
            return
        line_model = result.env[field.comodel_name].sudo()
        for item in defects or []:
            if not item.get('defect_id'):
                continue
            vals = {}
            mapping = {
                'result_id': result.id,
                'defect_id': item.get('defect_id'),
                'severity_id': item.get('severity_id'),
                'location': item.get('location'),
                'note': item.get('description') or item.get('note'),
            }
            for key, value in mapping.items():
                if key in line_model._fields and value not in (None, ''):
                    vals[key] = value
            if vals:
                line = line_model.create(vals)
                image_data = item.get('image_data')
                if image_data:
                    try:
                        encoded = image_data.split(',', 1)[1] if ',' in image_data else image_data
                        if 'image' in line._fields:
                            line.write({'image': encoded})
                    except Exception:
                        pass

    @staticmethod
    def _create_repair_task_if_supported(env, result, employee):
        if 't4.sqc.repair.task' not in env:
            return
        model = env['t4.sqc.repair.task'].sudo()
        vals = {
            'result_id': result.id,
            'employee_id': employee.id,
            'name': f'Repair {result.serial_number or result.name}',
        }
        if 'state' in model._fields:
            vals['state'] = 'todo'
        model.create(vals)

    @classmethod
    def repair_tasks(cls, env, kiosk):
        domain = [
            ('state', '=', 'todo'),
            ('result_id.product_tmpl_id', '=', kiosk.product_tmpl_id.id),
        ]
        if kiosk.product_id:
            domain.append(('result_id.product_id', '=', kiosk.product_id.id))
        tasks = env['t4.sqc.repair.task'].sudo().search(
            domain, order='create_date asc, id asc', limit=50
        )
        return {
            'tasks': [{
                'id': task.id,
                'name': task.name,
                'serial_number': task.result_id.serial_number,
                'result_name': task.result_id.name,
                'inspect_time': fields.Datetime.to_string(task.result_id.inspect_time)
                if task.result_id.inspect_time else False,
                'defects': [{
                    'id': line.id,
                    'code': line.defect_id.code,
                    'name': line.defect_id.display_name,
                    'location': line.location,
                    'note': line.note,
                } for line in task.result_id.defect_line_ids],
            } for task in tasks]
        }

    @classmethod
    def history(cls, env, kiosk, term=''):
        domain = [
            ('product_tmpl_id', '=', kiosk.product_tmpl_id.id),
        ]
        if kiosk.product_id:
            domain.append(('product_id', '=', kiosk.product_id.id))
        if term:
            domain += ['|', ('serial_number', 'ilike', term), ('name', 'ilike', term)]
        results = env['t4.sqc.result'].sudo().search(
            domain, order='inspect_time desc, id desc', limit=50
        )
        return {'results': [cls._serialize_result(r) for r in results]}

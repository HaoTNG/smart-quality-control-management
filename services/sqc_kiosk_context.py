from odoo import fields


class SqcKioskContextService:
    """Build the read-only KCS workspace payload for one configured kiosk."""

    PLAN_STATES = {
        'draft': 'Nháp',
        'in_progress': 'Đang thực hiện',
        'done': 'Hoàn tất',
        'cancel': 'Hủy',
    }
    FACTORIES = {
        'factory_01': 'Nhà xưởng 01',
        'factory_02': 'Nhà xưởng 02',
        'factory_03': 'Nhà xưởng 03',
    }
    LINES = {
        'line_01': 'Chuyền 01',
        'line_02': 'Chuyền 02',
        'line_03': 'Chuyền 03',
        'line_04': 'Chuyền 04',
    }

    @classmethod
    def get_kiosk(cls, env, slug):
        return env['t4.sqc.kiosk.device'].sudo().search(
            [
                ('active', '=', True),
                ('display_id.slug', '=', slug),
                ('display_id.state', '=', 'public'),
            ],
            limit=1,
        )

    @classmethod
    def _serialize_plan(cls, plan):
        return {
            'id': plan.id,
            'name': plan.name,
            'factory_id': plan.factory_id,
            'line_id': plan.line_id,
            'factory_label': cls.FACTORIES.get(plan.factory_id, plan.factory_id),
            'line_label': cls.LINES.get(plan.line_id, plan.line_id),
            'product_tmpl_id': plan.product_tmpl_id.id,
            'product_tmpl_name': plan.product_tmpl_id.display_name,
            'product_id': plan.product_id.id,
            'product_name': plan.product_id.display_name if plan.product_id else False,
            'document_id': plan.document_id.id,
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
        severity = defect.severity_id
        return {
            'id': line.id,
            'sequence': line.sequence,
            'category': {
                'id': category.id,
                'name': category.display_name,
            },
            'defect': {
                'id': defect.id,
                'name': defect.display_name,
                'code': defect.code,
            },
            'severity': {
                'id': severity.id,
                'name': severity.display_name,
                'color': severity.color,
            },
            'location': line.location,
            'instruction_text': line.instruction_text,
            'video_url': line.video_url,
            'attachment_ids': line.attachment_ids.ids,
        }

    @classmethod
    def _serialize_document(cls, document):
        return {
            'id': document.id,
            'name': document.display_name,
            'product_tmpl_id': document.product_tmpl_id.id,
            'product_tmpl_name': document.product_tmpl_id.display_name,
            'product_id': document.product_id.id,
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
            'inspect_time': fields.Datetime.to_string(result.inspect_time)
            if result.inspect_time else False,
            'inspector': result.inspector_id.display_name,
            'defect_count': len(result.defect_line_ids),
        }

    @classmethod
    def build(cls, env, kiosk, operator=None):
        plan_domain = [
            ('state', '=', 'in_progress'),
            ('factory_id', '=', kiosk.factory_id),
            ('line_id', '=', kiosk.line_id),
            ('product_tmpl_id', '=', kiosk.product_tmpl_id.id),
        ]
        if kiosk.product_id:
            plan_domain += [
                '|',
                ('product_id', '=', kiosk.product_id.id),
                ('product_id', '=', False),
            ]

        now = fields.Datetime.now()
        plan_domain += [
            ('date_start', '<=', now),
            '|',
            ('date_end', '=', False),
            ('date_end', '>=', now),
        ]
        plans = env['t4.sqc.plan'].sudo().search(
            plan_domain,
            order='date_start desc, id desc',
            limit=2,
        )
        plan = plans[:1] if len(plans) == 1 else env['t4.sqc.plan']
        recent_results = env['t4.sqc.result'].sudo().search(
            [('plan_id', 'in', plans.ids)],
            order='inspect_time desc, id desc',
            limit=8,
        ) if plans else env['t4.sqc.result']

        return {
            'kiosk': {
                'id': kiosk.id,
                'name': kiosk.name,
                'device_uid': kiosk.device_uid,
                'display_id': kiosk.display_id.id,
                'display_name': kiosk.display_id.name,
                'display_slug': kiosk.display_id.slug,
                'factory_id': kiosk.factory_id,
                'line_id': kiosk.line_id,
                'factory_label': cls.FACTORIES.get(kiosk.factory_id, kiosk.factory_id),
                'line_label': cls.LINES.get(kiosk.line_id, kiosk.line_id),
                'product_tmpl_id': kiosk.product_tmpl_id.id,
                'product_tmpl_name': kiosk.product_tmpl_id.display_name,
                'product_id': kiosk.product_id.id,
                'product_name': kiosk.product_id.display_name if kiosk.product_id else False,
            },
            'operator': {
                'id': operator.id if operator and not operator._is_public() else False,
                'name': operator.name if operator and not operator._is_public() else 'Chưa đăng nhập operator',
            },
            'status': 'configuration_error' if len(plans) > 1 else ('ready' if plan else 'no_active_plan'),
            'plan': cls._serialize_plan(plan) if plan else False,
            'document': cls._serialize_document(plan.document_id)
            if plan and plan.document_id else False,
            'recent_results': [cls._serialize_result(result) for result in recent_results],
        }

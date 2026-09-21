from odoo import api, fields, models


class SqcKioskTerminalEnrollmentWizard(models.TransientModel):
    _name = 't4.sqc.kiosk.terminal.enrollment.wizard'
    _description = 'Tạo mã đăng ký SQC Terminal'

    enrollment_code = fields.Char(string='Mã đăng ký', readonly=True)
    expires_at = fields.Datetime(string='Hết hạn lúc', readonly=True)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        # Sinh sẵn một mã ngay khi wizard được mở, tránh trường hợp
        # người dùng thấy form trống và tưởng chức năng bị lỗi.
        code_record, code = self.env['t4.sqc.kiosk.enrollment.code'].create_code(minutes=10)
        res['enrollment_code'] = code
        res['expires_at'] = code_record.expires_at
        return res

    def action_generate(self):
        self.ensure_one()
        code_record, code = self.env['t4.sqc.kiosk.enrollment.code'].create_code(minutes=10)
        self.write({
            'enrollment_code': code,
            'expires_at': code_record.expires_at,
        })
        self.invalidate_recordset()
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'view_id': self.env.ref('t4_sqc_kios.view_t4_sqc_kiosk_terminal_enrollment_wizard').id,
        }
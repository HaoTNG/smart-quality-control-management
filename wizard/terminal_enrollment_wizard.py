from odoo import fields, models


class SqcKioskTerminalEnrollmentWizard(models.TransientModel):
    _name = 't4.sqc.kiosk.terminal.enrollment.wizard'
    _description = 'Tạo mã đăng ký SQC Terminal'

    category_id = fields.Many2one('t4.sqc.kiosk.device.category', string='Danh mục', required=True)
    enrollment_code = fields.Char(string='Mã đăng ký', readonly=True)
    expires_at = fields.Datetime(string='Hết hạn lúc', readonly=True)

    def action_generate(self):
        self.ensure_one()
        batch = self.env['t4.sqc.kiosk.enrollment.batch'].create({
            'category_id': self.category_id.id,
            'quantity': 1,
            'expires_at': fields.Datetime.add(fields.Datetime.now(), minutes=10),
        })
        codes = batch.action_generate_codes()
        self.write({
            'enrollment_code': codes[0],
            'expires_at': batch.expires_at,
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

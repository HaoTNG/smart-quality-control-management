from odoo import fields, models
from odoo.exceptions import UserError

ENROLL_CODE_MINUTES = 10


class SqcKioskTerminalEnrollmentWizard(models.TransientModel):
    _name = 't4.sqc.kiosk.terminal.enrollment.wizard'
    _description = 'Tạo mã đăng ký SQC Terminal'

    purpose = fields.Selection(
        [('enroll', 'Đăng ký máy mới'), ('repair', 'Cấp lại máy cũ')],
        string='Loại', default='enroll', required=True,
    )
    category_id = fields.Many2one('t4.sqc.kiosk.device.category', string='Danh mục')
    enrollment_code = fields.Char(string='Mã đăng ký', readonly=True)
    expires_at = fields.Datetime(string='Hết hạn lúc', readonly=True)
    # Chỉ máy đã tự gửi yêu cầu từ /sqc-kiosk/connect (tức là đang mất cookie).
    request_id = fields.Many2one(
        't4.sqc.kiosk.repair.request', string='Máy cần cấp lại',
        domain=[('is_open', '=', True)],
    )
    request_verify_code = fields.Char(related='request_id.verify_code')
    request_line_id = fields.Many2one(related='request_id.line_id')
    request_token_last_used_at = fields.Datetime(related='request_id.token_last_used_at')
    request_state = fields.Selection(related='request_id.state')

    def _reopen(self):
        self.invalidate_recordset()
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'view_id': self.env.ref('t4_sqc_kios.view_t4_sqc_kiosk_terminal_enrollment_wizard').id,
        }

    def action_generate(self):
        self.ensure_one()
        if not self.category_id:
            raise UserError('Chọn danh mục thiết bị.')
        batch = self.env['t4.sqc.kiosk.enrollment.batch'].create({
            'category_id': self.category_id.id,
            'quantity': 1,
            'expires_at': fields.Datetime.add(fields.Datetime.now(), minutes=ENROLL_CODE_MINUTES),
        })
        codes = batch.action_generate_codes()
        self.write({
            'enrollment_code': codes[0],
            'expires_at': batch.expires_at,
        })
        return self._reopen()

    def action_approve_request(self):
        self.ensure_one()
        if not self.request_id:
            raise UserError('Chọn máy cần cấp lại.')
        self.request_id.action_approve()
        return self._reopen()

    def action_reject_request(self):
        self.ensure_one()
        if not self.request_id:
            raise UserError('Chọn máy cần cấp lại.')
        self.request_id.action_reject()
        return self._reopen()

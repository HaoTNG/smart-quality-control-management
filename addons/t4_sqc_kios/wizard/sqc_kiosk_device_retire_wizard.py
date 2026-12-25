from odoo import fields, models, _
from odoo.exceptions import UserError


class SqcKioskDeviceRetireWizard(models.TransientModel):
    _name = 't4.sqc.kiosk.device.retire.wizard'
    _description = 'Xác nhận thanh lý thiết bị Kiosk'

    device_id = fields.Many2one(
        't4.sqc.kiosk.device',
        string='Thiết bị',
        required=True,
        readonly=True,
    )
    device_uid = fields.Char(related='device_id.device_uid', string='UUID hiện tại')
    factory_id = fields.Many2one(related='device_id.factory_id')
    line_id = fields.Many2one(related='device_id.line_id')
    reason = fields.Char(string='Lý do', help='Ghi vào Lịch sử thiết bị.')

    def action_open(self):
        self.ensure_one()
        if self.device_id.status == 'retired':
            raise UserError(_('Thiết bị này đã được thanh lý hoặc ngừng hoạt động.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Xác nhận thanh lý thiết bị'),
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(self.env.ref(
                't4_sqc_kios.view_t4_sqc_kiosk_device_retire_wizard_form',
            ).id, 'form')],
            'target': 'new',
        }

    def action_confirm_retirement(self):
        self.ensure_one()
        if self.device_id.status == 'retired':
            raise UserError(_('Thiết bị này đã được thanh lý hoặc ngừng hoạt động.'))
        self.device_id.with_context(
            sqc_kiosk_retire_reason=(self.reason or '').strip(),
        ).action_retire()
        return {'type': 'ir.actions.act_window_close'}

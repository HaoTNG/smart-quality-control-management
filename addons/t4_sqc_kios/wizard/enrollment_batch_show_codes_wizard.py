from odoo import fields, models


class SqcKioskEnrollmentBatchShowCodes(models.TransientModel):
    _name = 't4.sqc.kiosk.enrollment.batch.show.codes'
    _description = 'Hiển thị mã đăng ký vừa sinh (chỉ xem được một lần)'

    batch_id = fields.Many2one('t4.sqc.kiosk.enrollment.batch', readonly=True)
    codes_text = fields.Text(string='Danh sách mã đăng ký', readonly=True)

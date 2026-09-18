from odoo import fields, models


class SqcRepairTask(models.Model):
    _name = 't4.sqc.repair.task'
    _description = 'SQC Repair Task'
    _order = 'create_date desc, id desc'

    name = fields.Char(required=True, default='New Repair Task')
    result_id = fields.Many2one('t4.sqc.result', required=True, ondelete='cascade')
    employee_id = fields.Many2one('res.users', string='Nhân viên Repair', ondelete='restrict')
    state = fields.Selection([
        ('todo', 'Chờ sửa'),
        ('done', 'Đã sửa - Chờ Re-KCS'),
    ], default='todo', required=True)
    note = fields.Text()

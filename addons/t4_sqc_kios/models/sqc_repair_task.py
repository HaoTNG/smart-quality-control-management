from odoo import fields, models


class SqcRepairTask(models.Model):
    _name = 't4.sqc.repair.task'
    _description = 'SQC Repair Task'
    _order = 'create_date desc, id desc'

    name = fields.Char(required=True, default='New Repair Task')
    inspection_id = fields.Many2one(
        't4.sqc.inspection',
        string='Lượt KCS',
        required=True,
        ondelete='cascade',
        index=True,
    )
    result_id = fields.Many2one(
        't4.sqc.result',
        string='Kết quả KCS',
        ondelete='set null',
        index=True,
    )
    employee_id = fields.Many2one(
        'hr.employee',
        string='Nhân viên Repair',
        ondelete='restrict',
    )
    state = fields.Selection([
        ('todo', 'Chờ sửa'),
        ('done', 'Đã sửa - Chờ Re-KCS'),
    ], default='todo', required=True, index=True)
    note = fields.Text()

import hashlib
import secrets

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class SqcKioskEnrollmentCode(models.Model):
    _name = 't4.sqc.kiosk.enrollment.code'
    _description = 'Mã xác thực SQC Terminal'
    _order = 'create_date desc, id desc'

    code_hash = fields.Char(string='Hash mã xác thực', required=True, readonly=True, copy=False, index=True)
    expires_at = fields.Datetime(string='Hết hạn lúc', required=True, readonly=True, copy=False)
    used_at = fields.Datetime(string='Đã dùng lúc', readonly=True, copy=False)
    created_by = fields.Many2one('res.users', string='Người tạo', required=True, readonly=True, copy=False)
    active = fields.Boolean(string='Đang hoạt động', default=True, readonly=True, copy=False)

    @staticmethod
    def hash_code(value):
        return hashlib.sha256((value or '').encode('utf-8')).hexdigest()

    @api.model
    def create_code(self, minutes=10):
        code = secrets.token_urlsafe(12)
        record = self.sudo().create({
            'code_hash': self.hash_code(code),
            'expires_at': fields.Datetime.add(fields.Datetime.now(), minutes=minutes),
            'created_by': self.env.user.id,
        })
        return record, code

    @api.model
    def consume_code(self, code):
        if not code:
            raise ValidationError('Mã xác thực không hợp lệ hoặc đã hết hạn.')
        code_hash = self.hash_code(code.strip())
        self.env.cr.execute(
            """
            SELECT id FROM t4_sqc_kiosk_enrollment_code
            WHERE code_hash = %s AND active = TRUE AND used_at IS NULL
              AND expires_at >= (now() AT TIME ZONE 'UTC')
            FOR UPDATE
            """,
            (code_hash,),
        )
        row = self.env.cr.fetchone()
        if not row:
            raise ValidationError('Mã xác thực không hợp lệ hoặc đã hết hạn.')
        record = self.sudo().browse(row[0])
        if not secrets.compare_digest(record.code_hash, code_hash):
            raise ValidationError('Mã xác thực không hợp lệ hoặc đã hết hạn.')
        record.write({'used_at': fields.Datetime.now(), 'active': False})
        return record

import hashlib
import secrets

from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Bỏ ký tự dễ nhầm khi đọc/gõ tay: 0/O, 1/I/L.
CODE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'
CODE_GROUPS = 5
CODE_GROUP_SIZE = 5


class SqcKioskEnrollmentCode(models.Model):
    _name = 't4.sqc.kiosk.enrollment.code'
    _description = 'Mã xác thực SQC Terminal'
    _order = 'create_date desc, id desc'

    code_hash = fields.Char(string='Hash mã xác thực', required=True, readonly=True, copy=False, index=True)
    code_display = fields.Char(string='Mã', readonly=True, copy=False)
    batch_id = fields.Many2one(
        't4.sqc.kiosk.enrollment.batch', string='Đợt mã đăng ký',
        ondelete='cascade', index=True, readonly=True, copy=False,
    )
    category_id = fields.Many2one(
        't4.sqc.kiosk.device.category', string='Danh mục', required=True,
        ondelete='restrict', readonly=True, copy=False,
        help='Category chính thức lấy từ DB lúc tạo mã - không bao giờ suy ra từ chuỗi code.',
    )
    state = fields.Selection(
        [
            ('available', 'Khả dụng'),
            ('used', 'Đã dùng'),
            ('expired', 'Hết hạn'),
            ('revoked', 'Đã thu hồi'),
        ],
        string='Trạng thái', default='available', required=True, copy=False,
    )
    expires_at = fields.Datetime(string='Hết hạn lúc', required=True, readonly=True, copy=False)
    used_at = fields.Datetime(string='Đã dùng lúc', readonly=True, copy=False)
    used_device_id = fields.Many2one(
        't4.sqc.kiosk.device', string='Thiết bị đã tạo', readonly=True, copy=False,
    )
    created_by = fields.Many2one('res.users', string='Người tạo', required=True, readonly=True, copy=False)

    _enrollment_expiry_index = models.Index(
        't4_sqc_kiosk_enrollment_code_expiry_idx',
        'state', 'expires_at',
    )

    @staticmethod
    def hash_code(value):
        return hashlib.sha256((value or '').encode('utf-8')).hexdigest()

    @staticmethod
    def normalize_code(value):
        """Dạng chuẩn để hash: chữ hoa, bỏ gạch ngang/khoảng trắng.

        Người nhập có thể gõ thường, thiếu hoặc thừa dấu '-' vẫn khớp.
        """
        return ''.join(ch for ch in (value or '').upper() if ch.isalnum())

    @api.model
    def create_code(self, category, minutes=10, batch=None, expires_at=None):
        # Dạng key: KCS-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX (~124 bit ngẫu nhiên).
        groups = [
            ''.join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_GROUP_SIZE))
            for _ in range(CODE_GROUPS)
        ]
        code = '-'.join([category.code] + groups)
        masked = ['*' * CODE_GROUP_SIZE] * (CODE_GROUPS - 1) + [groups[-1]]
        record = self.sudo().create({
            'code_hash': self.hash_code(self.normalize_code(code)),
            'code_display': '-'.join([category.code] + masked),
            'category_id': category.id,
            'batch_id': batch.id if batch else False,
            'expires_at': expires_at or fields.Datetime.add(fields.Datetime.now(), minutes=minutes),
            'created_by': self.env.user.id,
            'state': 'available',
        })
        return record, code

    @api.model
    def consume_code(self, code):
        if not code:
            raise ValidationError('Mã xác thực không hợp lệ hoặc đã hết hạn.')
        # Mã dạng key mới lưu hash của dạng chuẩn hóa; mã cũ (KCS-XXXX-XXXX)
        # lưu hash của chuỗi nguyên văn, vẫn chấp nhận cho tới khi hết hạn.
        normalized = self.normalize_code(code)
        candidates = {
            self.hash_code(normalized),
            self.hash_code(code.strip().upper()),
        }
        # Cho phép nhập thiếu tiền tố danh mục (KCS/SC...): thử ghép từng tiền tố.
        # Danh mục thật vẫn lấy từ bản ghi mã trong DB, không từ chuỗi nhập.
        for prefix in self.env['t4.sqc.kiosk.device.category'].sudo().search([]).mapped('code'):
            if prefix:
                candidates.add(self.hash_code(self.normalize_code(prefix) + normalized))
        self.env.cr.execute(
            """
            SELECT id FROM t4_sqc_kiosk_enrollment_code
            WHERE code_hash IN %s AND state = 'available'
              AND expires_at >= (now() AT TIME ZONE 'UTC')
            FOR UPDATE
            """,
            (tuple(candidates),),
        )
        row = self.env.cr.fetchone()
        if not row:
            raise ValidationError('Mã xác thực không hợp lệ hoặc đã hết hạn.')
        record = self.sudo().browse(row[0])
        if not any(secrets.compare_digest(record.code_hash, h) for h in candidates):
            raise ValidationError('Mã xác thực không hợp lệ hoặc đã hết hạn.')
        record.write({'used_at': fields.Datetime.now(), 'state': 'used'})
        return record

    def action_revoke(self):
        for record in self:
            if record.state == 'available':
                record.write({'state': 'revoked'})

    @api.model
    def _cron_expire_available(self):
        """Mark stale codes as expired while keeping their audit history."""
        self.env.cr.execute(
            """
            UPDATE t4_sqc_kiosk_enrollment_code
               SET state = 'expired', write_date = NOW(), write_uid = %s
             WHERE state = 'available'
               AND expires_at < (NOW() AT TIME ZONE 'UTC')
            """,
            (self.env.uid,),
        )

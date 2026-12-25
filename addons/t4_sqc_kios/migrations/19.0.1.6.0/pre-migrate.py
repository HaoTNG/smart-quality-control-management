import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """19.0.1.5.5 -> 19.0.1.6.0: chạy trước khi ORM đồng bộ schema."""
    _clean_device_columns(cr)
    _backfill_enrollment_code_state(cr)


def _clean_device_columns(cr):
    # Kế hoạch/Sản phẩm giờ tìm theo thời gian + Xưởng/Chuyền (_find_plan);
    # mã ghép cũ và mã đăng ký plaintext không còn dùng.
    cr.execute(
        """
        ALTER TABLE t4_sqc_kiosk_device
        DROP COLUMN IF EXISTS plan_id,
        DROP COLUMN IF EXISTS product_tmpl_id,
        DROP COLUMN IF EXISTS product_id,
        DROP COLUMN IF EXISTS pairing_code_hash,
        DROP COLUMN IF EXISTS pairing_expires_at
        """
    )
    cr.execute("UPDATE t4_sqc_kiosk_device SET auth_code = NULL WHERE auth_code IS NOT NULL")
    _logger.info('[t4_sqc_kios] Cleared plaintext auth_code on %s device(s)', cr.rowcount)


def _backfill_enrollment_code_state(cr):
    # Phải chạy trước schema sync: state là field bắt buộc mới, suy ra từ
    # active/used_at của bản cũ.
    cr.execute(
        """
        SELECT 1 FROM information_schema.columns
         WHERE table_name = 't4_sqc_kiosk_enrollment_code' AND column_name = 'active'
        """
    )
    if not cr.fetchone():
        return
    cr.execute("ALTER TABLE t4_sqc_kiosk_enrollment_code ADD COLUMN IF NOT EXISTS state varchar")
    cr.execute(
        """
        UPDATE t4_sqc_kiosk_enrollment_code
           SET state = CASE
                   WHEN used_at IS NOT NULL THEN 'used'
                   WHEN active = FALSE THEN 'revoked'
                   WHEN expires_at < (now() AT TIME ZONE 'UTC') THEN 'expired'
                   ELSE 'available'
               END
         WHERE state IS NULL
        """
    )
    _logger.info('[t4_sqc_kios] Backfilled state on %s enrollment code(s)', cr.rowcount)

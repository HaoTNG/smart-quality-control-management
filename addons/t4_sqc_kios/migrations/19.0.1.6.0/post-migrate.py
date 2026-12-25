import logging

_logger = logging.getLogger(__name__)

OPERATIONAL_RANK_SQL = """
    CASE operational_status
        WHEN 'in_stock' THEN 0 WHEN 'in_use' THEN 1 WHEN 'maintenance' THEN 2
        WHEN 'broken' THEN 3 WHEN 'retired' THEN 4 WHEN 'disabled' THEN 5
    END
"""


def migrate(cr, version):
    """19.0.1.5.5 -> 19.0.1.6.0: danh mục, tình trạng, nhân viên, lịch sử.

    Chạy sau khi data (danh mục KCS/SC) đã nạp.
    """
    _assign_categories(cr)
    _set_lifecycle_status(cr)
    _fit_category_capacity(cr)
    _backfill_enrollment_code_category(cr)
    _map_last_operator(cr)
    # last_seen giờ chỉ là hoạt động trong phiên nhân viên (Online/Offline);
    # mốc của bản cũ ghi cả lúc mở trang nên không còn đúng nghĩa.
    cr.execute("UPDATE t4_sqc_kiosk_device SET last_seen = NULL WHERE last_seen IS NOT NULL")
    _backfill_registration_logs(cr)


def _assign_categories(cr):
    # Bản 1.5.5 chỉ có màn hình KCS: máy chưa có loại terminal đều là KCS.
    cr.execute("UPDATE t4_sqc_kiosk_device SET terminal_type = 'kcs' WHERE terminal_type IS NULL")
    _logger.info('[t4_sqc_kios] Defaulted terminal_type=kcs on %s device(s)', cr.rowcount)
    cr.execute(
        """
        UPDATE t4_sqc_kiosk_device d
           SET category_id = c.id
          FROM t4_sqc_kiosk_device_category c
         WHERE d.category_id IS NULL
           AND c.terminal_type = d.terminal_type
           AND c.code = CASE d.terminal_type WHEN 'repair' THEN 'SC' ELSE 'KCS' END
        """
    )
    _logger.info('[t4_sqc_kios] Assigned category on %s device(s)', cr.rowcount)


def _set_lifecycle_status(cr):
    # Máy đã cấu hình ở bản cũ đang chạy trên chuyền: coi như đã bàn giao để
    # nhân viên vẫn đăng nhập được ngay sau nâng cấp.
    cr.execute(
        """
        UPDATE t4_sqc_kiosk_device
           SET status = 'in_use',
               pairing_state_before_disable = CASE
                   WHEN pairing_state = 'disabled' THEN 'ready'
               END
         WHERE pairing_state IN ('ready', 'disabled')
           AND factory_id IS NOT NULL AND line_id IS NOT NULL
        """
    )
    _logger.info('[t4_sqc_kios] Marked %s configured device(s) as in use', cr.rowcount)
    cr.execute(
        """
        UPDATE t4_sqc_kiosk_device
           SET pairing_state_before_disable = 'unconfigured'
         WHERE pairing_state = 'disabled' AND pairing_state_before_disable IS NULL
        """
    )
    cr.execute(
        """
        UPDATE t4_sqc_kiosk_device
           SET operational_status = CASE
                   WHEN pairing_state = 'disabled' THEN 'disabled' ELSE status
               END
        """
    )
    cr.execute("UPDATE t4_sqc_kiosk_device SET operational_rank = %s" % OPERATIONAL_RANK_SQL)


def _fit_category_capacity(cr):
    # Ràng buộc max_devices >= số máy: danh mục vừa tạo có thể ít suất hơn
    # số máy cũ được gán vào.
    cr.execute(
        """
        UPDATE t4_sqc_kiosk_device_category c
           SET max_devices = sub.cnt
          FROM (SELECT category_id, COUNT(*) AS cnt
                  FROM t4_sqc_kiosk_device
                 WHERE active AND category_id IS NOT NULL
                 GROUP BY category_id) sub
         WHERE sub.category_id = c.id AND c.max_devices < sub.cnt
        """
    )
    _logger.info('[t4_sqc_kios] Raised max_devices on %s category(ies)', cr.rowcount)


def _backfill_enrollment_code_category(cr):
    cr.execute(
        """
        UPDATE t4_sqc_kiosk_enrollment_code
           SET category_id = (SELECT id FROM t4_sqc_kiosk_device_category WHERE code = 'KCS' LIMIT 1)
         WHERE category_id IS NULL
        """
    )
    _logger.info('[t4_sqc_kios] Defaulted category on %s enrollment code(s)', cr.rowcount)
    # Schema sync không đặt được NOT NULL khi cột còn NULL; đặt lại sau khi đã điền.
    cr.execute("ALTER TABLE t4_sqc_kiosk_enrollment_code ALTER COLUMN category_id SET NOT NULL")


def _map_last_operator(cr):
    cr.execute(
        """
        SELECT 1 FROM information_schema.columns
         WHERE table_name = 't4_sqc_kiosk_device' AND column_name = 'last_operator_id'
        """
    )
    if not cr.fetchone():
        return
    cr.execute(
        """
        UPDATE t4_sqc_kiosk_device d
           SET last_employee_id = (
                   SELECT e.id
                     FROM t4_sqc_kiosk_employee e
                     JOIN hr_employee h ON h.id = e.employee_id
                    WHERE h.user_id = d.last_operator_id
                    ORDER BY e.id LIMIT 1)
         WHERE d.last_operator_id IS NOT NULL AND d.last_employee_id IS NULL
        """
    )
    _logger.info('[t4_sqc_kios] Mapped last operator on %s device(s)', cr.rowcount)
    cr.execute("ALTER TABLE t4_sqc_kiosk_device DROP COLUMN last_operator_id")


def _backfill_registration_logs(cr):
    cr.execute(
        """
        INSERT INTO t4_sqc_kiosk_device_log
               (date, device_id, device_name, category_id, event, note,
                create_uid, create_date, write_uid, write_date)
        SELECT COALESCE(d.paired_at, d.create_date), d.id, d.name, d.category_id,
               'registered', 'Ghi bổ sung khi nâng cấp module',
               1, now() AT TIME ZONE 'UTC', 1, now() AT TIME ZONE 'UTC'
          FROM t4_sqc_kiosk_device d
         WHERE NOT EXISTS (
               SELECT 1 FROM t4_sqc_kiosk_device_log l
                WHERE l.device_id = d.id AND l.event = 'registered')
        """
    )
    _logger.info('[t4_sqc_kios] Backfilled %s registration log(s)', cr.rowcount)

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Terminal token dài hạn: máy đang có cookie coi như vừa dùng cookie lúc
    nâng cấp (máy còn chạy sẽ nhận cookie hạn mới 400 ngày ở heartbeat kế tiếp)."""
    cr.execute(
        """
        UPDATE t4_sqc_kiosk_device
           SET token_last_used_at = now() AT TIME ZONE 'UTC'
         WHERE terminal_token_hash IS NOT NULL
           AND token_last_used_at IS NULL
        """
    )
    _logger.info('t4_sqc_kios 19.0.1.7.0: set token_last_used_at for %s devices', cr.rowcount)

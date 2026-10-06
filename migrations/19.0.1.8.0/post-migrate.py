import logging
import uuid

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Máy đã Ngừng hoạt động / thanh lý từ trước: áp dụng quy tắc mới (thu hồi
    cookie + UUID, về chưa setup). Vị trí cũ ghi vào Lịch sử thiết bị."""
    cr.execute(
        """
        SELECT d.id, d.device_uid, f.name, l.name,
               COALESCE(
                   (SELECT max(g.date) FROM t4_sqc_kiosk_device_log g
                     WHERE g.device_id = d.id AND g.event = 'retired'),
                   d.write_date
               )
          FROM t4_sqc_kiosk_device d
          LEFT JOIN mrp_workcenter f ON f.id = d.factory_id
          LEFT JOIN mrp_workcenter l ON l.id = d.line_id
         WHERE d.status = 'retired'
           AND d.retired_at IS NULL
        """
    )
    rows = cr.fetchall()
    if not rows:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    Device = env['t4.sqc.kiosk.device'].with_context(active_test=False)
    Log = env['t4.sqc.kiosk.device.log']
    for device_id, old_uid, factory, line, retired_at in rows:
        cr.execute(
            """
            UPDATE t4_sqc_kiosk_device
               SET terminal_token_hash = NULL,
                   device_uid = %s,
                   pairing_state = 'unconfigured',
                   pairing_state_before_disable = NULL,
                   factory_id = NULL,
                   line_id = NULL,
                   location = NULL,
                   operational_status = 'retired',
                   operational_rank = 4,
                   retired_at = %s
             WHERE id = %s
            """,
            (str(uuid.uuid4()), retired_at, device_id),
        )
        place = ' › '.join(filter(None, [factory, line])) or '—'
        Log._log(
            Device.browse(device_id), 'credential_revoked',
            note='Nâng cấp 19.0.1.8.0: thanh lý thu hồi UUID %s; máy về trạng thái chưa setup '
                 '(vị trí cũ: %s).' % (old_uid, place),
        )
    env.invalidate_all()
    _logger.info('t4_sqc_kios 19.0.1.8.0: reset %s retired devices', len(rows))

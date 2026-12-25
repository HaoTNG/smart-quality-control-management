import logging


_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Remove the legacy Screen Builder relation from Kiosk Device.

    Existing kiosk data is kept; the Display relation is no longer part of
    the model because the kiosk URL is now based directly on device_uid.
    """
    cr.execute(
        """
        ALTER TABLE t4_sqc_kiosk_device
        DROP CONSTRAINT IF EXISTS t4_sqc_kiosk_device_display_uniq
        """
    )
    cr.execute(
        """
        ALTER TABLE t4_sqc_kiosk_device
        DROP COLUMN IF EXISTS display_id
        """
    )
    _logger.info('[t4_sqc_kios] Removed legacy Screen Builder display relation')

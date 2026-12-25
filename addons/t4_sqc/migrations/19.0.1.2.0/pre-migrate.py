import logging


_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Allow one Product Item / serial to have multiple KCS inspections.

    Re-KCS must preserve the original FAIL record and create a new result,
    therefore serial_number cannot remain unique.
    """
    cr.execute(
        """
        ALTER TABLE t4_sqc_result
        DROP CONSTRAINT IF EXISTS t4_sqc_result_serial_number_uniq
        """
    )
    _logger.info('[t4_sqc] Dropped legacy unique serial constraint for Re-KCS support')

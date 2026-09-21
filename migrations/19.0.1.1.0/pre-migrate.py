import logging


_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Convert legacy factory_id/line_id selection codes on
    t4.sqc.kiosk.device to mrp.workcenter references before the ORM
    changes the column type (same approach used for t4.sqc.plan)."""
    for column in ('factory_id', 'line_id'):
        _convert_workcenter_column(cr, column)


def _convert_workcenter_column(cr, column):
    cr.execute(
        """
        SELECT data_type
        FROM information_schema.columns
        WHERE table_name = 't4_sqc_kiosk_device' AND column_name = %s
        """,
        (column,),
    )
    result = cr.fetchone()
    if not result or result[0] in ('integer', 'bigint'):
        return

    # The legacy selection fields were required at database level.  Some
    # values (for example ``factory_01``) may not have a matching
    # mrp.workcenter yet, so the conversion must be allowed to produce NULL.
    # New terminals are configured after enrollment and the current ORM
    # fields are intentionally optional during that phase.
    cr.execute(
        f"ALTER TABLE t4_sqc_kiosk_device ALTER COLUMN {column} DROP NOT NULL"
    )

    cr.execute(
        f"""
        UPDATE t4_sqc_kiosk_device AS device
        SET {column} = CASE
            WHEN {column} IS NULL OR btrim({column}::text) = '' THEN NULL
            WHEN btrim({column}::text) ~ '^[0-9]+$' THEN btrim({column}::text)
            ELSE (
                SELECT workcenter.id::text
                FROM mrp_workcenter workcenter
                WHERE workcenter.code = btrim(device.{column}::text)
                   OR workcenter.name = btrim(device.{column}::text)
                ORDER BY workcenter.id
                LIMIT 1
            )
        END
        """
    )
    cr.execute(
        f"""
        ALTER TABLE t4_sqc_kiosk_device
        ALTER COLUMN {column} TYPE integer
        USING NULLIF(btrim({column}::text), '')::integer
        """
    )
    _logger.info(
        '[t4_sqc_kios] Converted legacy t4_sqc_kiosk_device.%s to a '
        'workcenter relation',
        column,
    )

import logging


_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Convert legacy workcenter codes before ORM changes the columns."""
    for column in ('factory_id', 'line_id'):
        _convert_workcenter_column(cr, column)


def _convert_workcenter_column(cr, column):
    cr.execute(
        """
        SELECT data_type
        FROM information_schema.columns
        WHERE table_name = 't4_sqc_plan' AND column_name = %s
        """,
        (column,),
    )
    result = cr.fetchone()
    if not result or result[0] in ('integer', 'bigint'):
        return

    cr.execute(
        f"""
        UPDATE t4_sqc_plan AS plan
        SET {column} = CASE
            WHEN {column} IS NULL OR btrim({column}::text) = '' THEN NULL
            WHEN btrim({column}::text) ~ '^[0-9]+$' THEN btrim({column}::text)
            ELSE (
                SELECT workcenter.id::text
                FROM mrp_workcenter workcenter
                WHERE workcenter.code = btrim(plan.{column}::text)
                   OR workcenter.name = btrim(plan.{column}::text)
                ORDER BY workcenter.id
                LIMIT 1
            )
        END
        """
    )
    cr.execute(
        f"""
        ALTER TABLE t4_sqc_plan
        ALTER COLUMN {column} TYPE integer
        USING NULLIF(btrim({column}::text), '')::integer
        """
    )
    _logger.info(
        '[t4_sqc] Converted legacy t4_sqc_plan.%s to a workcenter relation',
        column,
    )
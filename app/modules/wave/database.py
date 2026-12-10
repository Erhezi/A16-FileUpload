"""
The Wave load in PBI, and the dashboard totals around it.

Table, view and procedure names come from the target block of the wave_refresh module in
modules.yaml (table, staging_table, merge_procedure, savings_view). The columns are fixed
here, because the transformation in export.py produces exactly these.
"""
from contextlib import closing
from datetime import datetime
from decimal import Decimal

import pyodbc

from app.core.target_db import connect, quote_name, split_name
from app.modules.wave.export import STAGING_COLUMNS, WaveRefreshError, check_not_older
from app.utils.timezone import now_eastern

# Shared with the data team's refresh_wave.py, so the two never merge at the same time.
APPLOCK_RESOURCE = 'WaveL5.refresh'

_STAGING_COLUMNS_SQL = """
SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS
WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?
"""
_SAVINGS_SQL = """
SELECT [Savings Channel], SUM([Total Savings])
FROM {view}
WHERE [Supplemental Staffing Filter] = 'Include'
  AND [Saving Realization Year] = ?
GROUP BY [Savings Channel]
ORDER BY [Savings Channel]
"""
_APPLOCK_SQL = f"""
DECLARE @result int;
EXEC @result = sys.sp_getapplock @Resource = N'{APPLOCK_RESOURCE}',
     @LockMode = 'Exclusive', @LockOwner = 'Transaction', @LockTimeout = 0;
SELECT @result;
"""


def _insert_sql(staging):
    return 'INSERT INTO {} ({}) VALUES ({})'.format(
        staging,
        ', '.join(f'[{column}]' for column in STAGING_COLUMNS),
        ', '.join('?' for _ in STAGING_COLUMNS),
    )


def read_savings(cursor, target, year):
    """Dashboard savings by channel for one realization year."""
    sql = _SAVINGS_SQL.format(view=quote_name(target['savings_view']))
    return [
        {'channel': str(channel), 'total_savings': Decimal(total or 0)}
        for channel, total in cursor.execute(sql, year).fetchall()
        if channel is not None
    ]


def _staging_snapshot(cursor, target):
    staging = quote_name(target['staging_table'])
    stamp, count = cursor.execute(f'SELECT MAX([loaded stamp]), COUNT_BIG(*) FROM {staging}').fetchone()
    return (stamp.date() if isinstance(stamp, datetime) else stamp), int(count or 0)


def current_totals(target, year):
    """Read-only: current dashboard totals and the last staging load."""
    with closing(connect(target)) as connection:
        cursor = connection.cursor()
        savings = read_savings(cursor, target, year)
        stamp, rows = _staging_snapshot(cursor, target)
    return {
        'realization_year': year,
        'savings': serialize_savings(savings),
        'staging_date': _iso(stamp),
        'staging_rows': rows,
        'queried_at': now_eastern().isoformat(),
    }


def compare_with_database(target, export):
    """Read-only preview: apply the date guard and report the current load."""
    with closing(connect(target)) as connection:
        stamp, rows = _staging_snapshot(connection.cursor(), target)
    check_not_older(export, stamp)
    return {'previous_staging_date': _iso(stamp), 'previous_staging_rows': rows}


def apply_refresh(target, export, year):
    """
    Replace staging, run the merge and read totals in one transaction.

    Any failure (including an empty savings result) rolls everything back.
    Staging is cleared with DELETE rather than TRUNCATE so the service
    account needs no ALTER permission on the table.
    """
    staging = quote_name(target['staging_table'])
    merge = quote_name(target['merge_procedure'])
    with closing(connect(target)) as connection:
        cursor = connection.cursor()
        try:
            cursor.execute('SET NOCOUNT ON; SET XACT_ABORT ON; SET LOCK_TIMEOUT 30000; BEGIN TRANSACTION;')
            lock_result = cursor.execute(_APPLOCK_SQL).fetchval()
            if lock_result is None or lock_result < 0:
                raise WaveRefreshError('Another Wave refresh is running. Try again in a minute.', status_code=409)

            previous_stamp, previous_rows = _staging_snapshot(cursor, target)
            check_not_older(export, previous_stamp)
            existing_columns = {
                row[0] for row in cursor.execute(_STAGING_COLUMNS_SQL, *split_name(target['staging_table'])).fetchall()
            }
            if existing_columns != set(STAGING_COLUMNS):
                raise WaveRefreshError(
                    'The PBI staging table no longer matches this upload. Contact the procurement data team.',
                    status_code=500,
                )

            before = read_savings(cursor, target, year)
            cursor.execute(f'DELETE FROM {staging};')
            cursor.executemany(_insert_sql(staging), export.staging_rows())
            loaded = cursor.execute(f'SELECT COUNT_BIG(*) FROM {staging}').fetchval()
            if loaded != len(export.rows):
                raise WaveRefreshError('Staging row count did not match the export. Nothing was changed.', status_code=500)

            cursor.execute(f'EXEC {merge};')
            while cursor.nextset():
                pass

            after = read_savings(cursor, target, year)
            if not after:
                raise WaveRefreshError(
                    f'The merge left no included savings for {year}. Nothing was changed.',
                    status_code=500,
                )
            cursor.execute('COMMIT TRANSACTION;')
        except BaseException:
            try:
                cursor.execute('IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;')
            except pyodbc.Error:
                pass  # The connection is closed below, which also rolls back.
            raise

    return {
        'previous_staging_date': _iso(previous_stamp),
        'previous_staging_rows': previous_rows,
        'savings': compare_savings(before, after),
        'queried_at': now_eastern().isoformat(),
    }


def serialize_savings(savings):
    return [{'channel': row['channel'], 'total_savings': str(row['total_savings'])} for row in savings]


def compare_savings(before, after):
    """Per-channel before/after/change, including channels present on only one side."""
    before_map = {row['channel']: row['total_savings'] for row in before}
    after_map = {row['channel']: row['total_savings'] for row in after}
    channels = sorted(set(before_map) | set(after_map))
    return [
        {
            'channel': channel,
            'before': str(before_map.get(channel, Decimal(0))),
            'after': str(after_map.get(channel, Decimal(0))),
            'change': str(after_map.get(channel, Decimal(0)) - before_map.get(channel, Decimal(0))),
        }
        for channel in channels
    ]


def _iso(value):
    return value.isoformat() if value else None

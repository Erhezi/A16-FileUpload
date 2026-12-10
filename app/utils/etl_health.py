"""
Writes the run history of every module's loads (InternalUpload.ETLHealth).

Filled the way the Medline jobs fill MedlineReport.ETLHealth: LastRunTime is when the run
started, Duration is whole seconds, and TaskStatus is SUCCESS or FAIL. Anything that does
not apply to a run stays NULL. The process name, ID and frequency come from the module's
etl_health settings, and the table names from its target settings.
"""
import os

from flask import current_app

from app import db
from app.core.target_db import quote_name
from app.models import ETLHealth
from app.utils.timezone import now_eastern


def _error_text(receipt):
    return '\n'.join([receipt.get('message') or '', *receipt.get('details', [])]).strip()


def _full_name(database, name):
    """'[PBI].[SCSSaving].[Initiatives]', or None when the module names no such table."""
    return f'[{database}].{quote_name(name)}' if name else None


def log_run(module, receipt, started_at):
    """
    Record one Upload & Refresh attempt, whether it loaded or not.

    As with the activity log, a failed write never changes the response: a load that
    already reached the target must still report its real result.
    """
    etl = module.settings['etl_health']
    target = module.target
    succeeded = receipt['status'] == 'refreshed'
    try:
        db.session.add(ETLHealth(
            process_name=etl['process_name'],
            process_id=etl['process_id'],
            source_file_path=receipt.get('archived_path'),
            # Stored as naive Eastern, as in the activity log.
            last_run_time=started_at.replace(tzinfo=None),
            target_table_name=_full_name(target['database'], target.get('table')),
            task_status='SUCCESS' if succeeded else 'FAIL',
            # A failed load rolls back, so nothing was loaded whatever the file held.
            row_count=receipt['rows'] if succeeded else 0,
            package_path=os.path.join(os.path.dirname(current_app.root_path), 'run.py'),
            log_file_path=current_app.config['LOG_FILE'] or None,
            stg_table_name=_full_name(target['database'], target.get('staging_table')),
            process_frequency=etl.get('frequency'),
            error=None if succeeded else _error_text(receipt),
            duration=int((now_eastern() - started_at).total_seconds()),
        ))
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Could not record the %s run in ETLHealth', etl['process_name'])

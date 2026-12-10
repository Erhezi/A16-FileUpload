"""
The upload flow every module shares, from a file in hand to the receipt the page shows.

Check File Only reads and checks the file and compares it with the target, read-only.
Upload & Refresh also saves an exact copy to the module's archive folder, then hands the
file to the module's load(). Every attempt goes in the activity log, and every load
attempt also in ETL health. The module's after_upload() runs last, so its follow-up
checks can never change the result of a load that already reached the database.
"""
import pyodbc
from flask import current_app

from app.core.archive import archive_folder, save_copy
from app.core.module import UploadError
from app.utils.activity import FILE_REFRESH, FILE_VALIDATE, log_activity
from app.utils.etl_health import log_run
from app.utils.timezone import now_eastern

VALIDATE = 'validate'
REFRESH = 'refresh'
MODES = (VALIDATE, REFRESH)
PASSED = ('validated', 'refreshed')


def database_message(exc):
    """Shorten a pyodbc error to the SQL Server message for display."""
    text = str(exc.args[1] if len(exc.args) > 1 else exc)
    return text.split('[SQL Server]')[-1].split(' (SQLExecDirectW)')[0].strip()[:400]


def run_upload(module, mode, file_name, content):
    """Check, and for mode=refresh load, one uploaded file. Returns (receipt, HTTP status)."""
    started_at = now_eastern()
    receipt = {
        'mode': mode,
        'status': 'failed',
        'database_updated': False,
        'file_name': file_name,
        'file_size_bytes': len(content),
        'target': module.target_label(),
        'warnings': [],
        **module.receipt_fields(started_at),
    }
    status_code = 200
    parsed = None

    try:
        module.check_file_name(file_name)
        parsed = module.parse(file_name, content, started_at)
        receipt.update(parsed.summary())
        if mode == VALIDATE:
            try:
                receipt.update(module.compare(parsed))
            except pyodbc.Error as exc:
                receipt['warnings'].append(f'Could not compare with the data already loaded: {database_message(exc)}')
            receipt.update(status='validated', message='The file passed every check. Nothing was loaded.')
        else:
            # Read first so bad schedule settings stop the upload, not fail it after the commit.
            schedule = module.power_bi_schedule()
            receipt['archived_path'] = _archive(module, parsed, started_at)
            receipt.update(module.load(parsed, receipt, started_at))
            receipt.update(status='refreshed', database_updated=True, message=module.loaded_message)
            if schedule:
                receipt['power_bi'] = schedule.estimate(now_eastern())
    except UploadError as exc:
        receipt.update(message=str(exc), details=exc.details)
        status_code = exc.status_code
    except pyodbc.Error as exc:
        current_app.logger.exception('%s database error', module.title)
        receipt.update(
            message=f"The {module.target['database']} database rejected the refresh. Nothing was changed.",
            details=[database_message(exc)],
        )
        status_code = 502
    except Exception:
        current_app.logger.exception('Unexpected %s upload error', module.title)
        receipt.update(message='Something went wrong while processing the file. Contact the procurement data team.')
        status_code = 500

    passed = receipt['status'] in PASSED
    log_activity(FILE_REFRESH if mode == REFRESH else FILE_VALIDATE, 'success' if passed else 'failed',
                 receipt=receipt, started_at=started_at)
    if mode == REFRESH:
        log_run(module, receipt, started_at)
    if passed:
        _after_upload(module, parsed, receipt)
    return receipt, status_code


def _archive(module, parsed, started_at):
    """Save the exact upload before anything is loaded, or stop the load."""
    folder = archive_folder(module.settings['archive_path'])
    try:
        return save_copy(folder, module.archive_name(parsed, started_at), parsed.content)
    except OSError as exc:
        current_app.logger.exception('%s archive failed', module.title)
        raise UploadError(
            'Could not save a copy of the file to the shared drive, so nothing was loaded.',
            details=[str(exc)],
            status_code=500,
        ) from exc


def _after_upload(module, parsed, receipt):
    try:
        module.after_upload(parsed, receipt)
    except Exception:
        current_app.logger.exception('%s follow-up check failed', module.title)
        receipt['warnings'].append('A follow-up check on this file failed. The result above still stands.')

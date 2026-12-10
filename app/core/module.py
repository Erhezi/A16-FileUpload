"""
UploadModule: the base class for one kind of upload.

The shared pipeline (pipeline.py) runs every upload the same way:

    sign-in and module access -> session token -> file type -> parse()
      Check File Only:  compare()                        read-only
      Upload & Refresh: archive an exact copy -> load()  the module's own transaction
    -> activity log -> ETL health (loads only) -> after_upload()

A module subclasses UploadModule, writes parse() and load(), and overrides any other hook
it needs. Its settings are its block in modules.yaml, read through self.settings, so the
archive folder, target tables and the like change there rather than in code.
"""
import hashlib
import re
from dataclasses import dataclass, field
from functools import cached_property

from flask import current_app
from werkzeug.utils import secure_filename

from app.core import target_db
from app.core.power_bi import PowerBiSchedule

URL_PATTERN = r'^[a-z0-9]+(-[a-z0-9]+)*$'
UPLOAD_TYPE_LIMIT = 30  # InternalUpload.UserActivityLog.UploadType


class UploadError(RuntimeError):
    """The upload cannot go ahead. The message is shown to the user and kept in the logs."""

    def __init__(self, message, details=None, status_code=400):
        super().__init__(message)
        self.details = list(details or [])
        self.status_code = status_code


@dataclass(kw_only=True)
class ParsedUpload:
    """
    A file that passed parse(). Subclass it to carry what the module read from the file.

    `rows` is what load() writes; its length is the row count in the logs.
    """
    file_name: str
    content: bytes
    rows: list
    warnings: list = field(default_factory=list)

    @cached_property
    def sha256(self):
        return hashlib.sha256(self.content).hexdigest()

    def summary(self):
        """What the receipt and the page show about the file."""
        return {
            'file_name': self.file_name,
            'sha256': self.sha256,
            'rows': len(self.rows),
            'warnings': self.warnings,
        }


class UploadModule:
    """One kind of upload. See the module docstring for the order the hooks run in."""

    # The receipt fields the activity log keeps in DetailJson.
    detail_fields = ('mode', 'database_updated')
    # What the user is told after a load commits.
    loaded_message = 'The file was loaded into the target tables.'

    def __init__(self, key):
        self.key = key

    # --- Settings ---------------------------------------------------------------

    @property
    def settings(self):
        """This module's block from modules.yaml, as the running app holds it."""
        return current_app.config['UPLOAD_MODULES'][self.key]

    @property
    def title(self):
        return self.settings['title']

    @property
    def upload_type(self):
        return self.settings['upload_type']

    @property
    def file_label(self):
        return self.settings['file_label']

    @property
    def accept(self):
        return self.settings['accept']

    @property
    def target(self):
        return self.settings['target']

    def target_label(self):
        return target_db.label(self.target)

    def connect(self):
        return target_db.connect(self.target)

    def power_bi_schedule(self):
        """The Power BI refresh schedule, or None when the module has no power_bi block."""
        power_bi = self.settings.get('power_bi')
        return PowerBiSchedule.from_settings(power_bi) if power_bi else None

    def check_settings(self, settings):
        """
        Called once when the app starts, with this module's settings. Raise ValueError for
        anything that cannot work, so a bad modules.yaml stops the app instead of an upload.
        A module that adds settings of its own can extend this.
        """
        problems = []
        if not re.match(URL_PATTERN, str(settings['url'])):
            problems.append(f"url {settings['url']!r} must be lower-case words joined by hyphens")
        if not 0 < len(str(settings['upload_type'])) <= UPLOAD_TYPE_LIMIT:
            problems.append(f'upload_type must be 1 to {UPLOAD_TYPE_LIMIT} characters')
        if not str(settings['target'].get('database') or '').strip():
            problems.append('target.database is required')
        for name, value in target_db.object_names(settings['target']).items():
            try:
                target_db.split_name(value)
            except ValueError as exc:
                problems.append(f'target.{name}: {exc}')
        for name in ('process_name', 'process_id'):
            if not str(settings['etl_health'].get(name) or '').strip():
                problems.append(f'etl_health.{name} is required')
        if settings.get('power_bi'):
            try:
                PowerBiSchedule.from_settings(settings['power_bi'])
            except (ValueError, TypeError) as exc:
                problems.append(f'power_bi: {exc}')
        if problems:
            raise ValueError(f'modules.yaml, {self.key}: ' + '; '.join(problems) + '.')

    # --- Hooks ------------------------------------------------------------------

    def check_file_name(self, file_name):
        """Refuse a file whose extension is not in `accept`. Runs before parse()."""
        accept = [extension.lower() for extension in self.accept]
        if accept and not any((file_name or '').lower().endswith(extension) for extension in accept):
            raise UploadError(f"Upload the {self.file_label} as {' or '.join(self.accept)}.")

    def receipt_fields(self, started_at):
        """Extra fields to start every receipt with, before the file is read."""
        return {}

    def parse(self, file_name, content, started_at):
        """
        Read and check the file without touching any database. Return a ParsedUpload, or
        raise UploadError with every problem found.
        """
        raise NotImplementedError

    def compare(self, parsed):
        """
        Check File Only: a read-only look at the target, such as refusing a file older than
        the data already loaded. Return fields to add to the receipt. A database error here
        only becomes a warning.
        """
        return {}

    def load(self, parsed, receipt, started_at):
        """
        Upload & Refresh: write the file to the target, all or nothing, in one transaction.
        Runs after the archive copy is saved. Return fields to add to the receipt.
        """
        raise NotImplementedError

    def archive_name(self, parsed, uploaded_at):
        """The archived copy's file name: upload time (Eastern) and the original name."""
        safe_name = secure_filename(parsed.file_name) or f'{self.key}_upload'
        return f'{uploaded_at:%Y%m%d_%H%M%S_%f}_{safe_name}'

    def after_upload(self, parsed, receipt):
        """
        Follow-up checks after a file passes, once the upload is logged. Add to the receipt,
        or append to receipt['warnings']. Nothing raised here changes the upload's result.
        """

    def status(self):
        """Extra fields for GET /api/<url>/status, such as current totals."""
        return {}

    def page_context(self, user):
        """Extra variables for the module's page template."""
        return {}

    def register_routes(self, blueprint, api_prefix):
        """Add the module's own routes, such as an editor for a lookup table, under api_prefix."""

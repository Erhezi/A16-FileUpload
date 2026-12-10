"""
Reads and checks the weekly Wave export. Nothing here touches a database.

Ports the WaveL5 workflow's transformation (fileprocess.ipynb): the L0-L5 stage filter,
the stage mapping, the L0-L5 stage dates, the $M -> $ conversion, and the file's native
creation date as the loaded stamp and the basis of every date check. The date rule is
native_created_at in fileprocess.ipynb; keep the two matched.

The workbook is read with openpyxl rather than pandas to keep the server install small.
"""
import io
import math
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

import openpyxl
from dateutil import parser as date_parser
from openpyxl.utils.datetime import from_excel

from app.core.module import ParsedUpload, UploadError
from app.utils.timezone import now_eastern


REQUIRED_SHEET_NAME = 'initiative'
DEFAULT_MAX_EXPORT_AGE_DAYS = 10

# Export column -> staging column, in insert order (notebook COLMAP_FINAL_TO_DB).
SOURCE_TO_STAGING = [
    ('#', 'Initiative ID'),
    ('Accountable workstream', 'Accountable Workstream'),
    ('Name', 'Initiative Name'),
    ('Weekly status', 'Weekly Status'),
    ('Stage', 'Stage'),
    ('L5 actual date', 'L5 Date'),
    ('Sub. for L5 approv. date', 'SL5 Date'),
    ('L4 actual date', 'L4 Date'),
    ('Sub. for L4 approv. date', 'SL4 Date'),
    ('L3 actual date', 'L3 Date'),
    ('Sub. for L3 approv. date', 'SL3 Date'),
    ('Net recurring benefits (latest estimate, annualized)', 'Net Recurring Benefits Annualized'),
    ('One-time benefits (latest estimate, annualized)', 'Onetime Benefits Annualized'),
    ('L2 actual date', 'L2 Date'),
    ('Sub. for L2 approv. date', 'SL2 Date'),
    ('L1 actual date', 'L1 Date'),
    ('Sub. for L1 approv. date', 'SL1 Date'),
    ('L0 actual date', 'L0 Date'),
]
OPTIONAL_SOURCE_COLUMNS = {'Weekly status'}  # Defaults to 'Active' when the column is absent.
STAGING_COLUMNS = [column for _, column in SOURCE_TO_STAGING] + ['loaded stamp']

# Case-insensitive substring match on Stage, as the notebook's str.contains masks.
STAGE_LEVELS = ('l5', 'l4', 'l3', 'l2', 'l1', 'l0')
STAGE_MAP = {
    'Submitted for L5 approval': 'SL5',
    'Submitted for L4 approval': 'SL4',
    'Submitted for L3 approval': 'SL3',
    'Submitted for L2 approval': 'SL2',
    'Submitted for L1 approval': 'SL1',
}
STAGE_ORDER = ['L5', 'SL5', 'L4', 'SL4', 'L3', 'SL3', 'L2', 'SL2', 'L1', 'SL1', 'L0']

DATE_COLUMNS = {
    'L5 Date', 'SL5 Date', 'L4 Date', 'SL4 Date', 'L3 Date', 'SL3 Date',
    'L2 Date', 'SL2 Date', 'L1 Date', 'SL1 Date', 'L0 Date',
}
MONEY_COLUMNS = {'Net Recurring Benefits Annualized', 'Onetime Benefits Annualized'}
REQUIRED_TEXT_COLUMNS = ('Accountable Workstream', 'Initiative Name', 'Weekly Status')
# varchar limits on SCSSaving.Initiatives_stg; checked up front for a readable error.
TEXT_LIMITS = {'Accountable Workstream': 100, 'Initiative Name': 200, 'Weekly Status': 20, 'Stage': 10}
MONEY_MULTIPLIER = Decimal(1000000)  # Wave exports benefits in millions.
MONEY_SCALE = Decimal('0.0001')      # SQL Server money precision.
INT32_RANGE = (-2147483648, 2147483647)


class WaveRefreshError(UploadError):
    """A Wave upload cannot safely proceed. The message is shown to the user."""


@dataclass(kw_only=True)
class WaveExport(ParsedUpload):
    """A validated weekly export, transformed to rows in STAGING_COLUMNS order (no loaded stamp)."""
    created_at: datetime  # Native creation time, Eastern. See native_created_at.
    stage_counts: dict

    @property
    def workbook_date(self):
        return self.created_at.date()

    def staging_rows(self):
        """Rows in STAGING_COLUMNS order, with the native creation date as the loaded stamp."""
        return [row + (self.workbook_date,) for row in self.rows]

    def summary(self):
        return {
            **super().summary(),
            'created_at': self.created_at.isoformat(),
            'workbook_date': _iso(self.workbook_date),
            'stage_counts': self.stage_counts,
        }


# ---------------------------------------------------------------------------
# Parsing and validation (no database access)
# ---------------------------------------------------------------------------

def parse_export(file_name, content, today=None, max_age_days=DEFAULT_MAX_EXPORT_AGE_DAYS):
    """Validate and transform an uploaded export, raising WaveRefreshError with the reason."""
    today = today or now_eastern().date()

    try:
        workbook = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise WaveRefreshError('The file could not be opened as an Excel workbook.') from exc
    try:
        sheet_name, records, has_weekly_status = _read_initiative_sheet(workbook)
    finally:
        workbook.close()

    created_at = native_created_at(content)
    if created_at is None:
        raise WaveRefreshError(
            'Could not determine when this export was created. Saving a Wave download in Excel can '
            'remove that date, so download the original export from Wave again.'
        )
    _check_dates(created_at.date(), today, max_age_days)

    rows, warnings = _transform(records, has_weekly_status)
    if not rows:
        raise WaveRefreshError(f"No L0-L5 initiatives were found on the '{sheet_name}' tab.")
    _check_rows(rows)

    stage_counts = Counter(row[STAGING_COLUMNS.index('Stage')] for row in rows)
    ordered_stages = STAGE_ORDER + sorted(stage for stage in stage_counts if stage not in STAGE_ORDER)
    return WaveExport(
        file_name=file_name,
        content=content,
        created_at=created_at,
        rows=rows,
        stage_counts={stage: stage_counts[stage] for stage in ordered_stages if stage_counts[stage]},
        warnings=warnings,
    )


def _read_initiative_sheet(workbook):
    """Return the initiative tab's records keyed by export column name."""
    sheet_name = next(
        (name for name in workbook.sheetnames if name.strip().lower() == REQUIRED_SHEET_NAME),
        None,
    )
    if not sheet_name:
        raise WaveRefreshError(f"The workbook is missing the required '{REQUIRED_SHEET_NAME}' tab.")

    rows = workbook[sheet_name].iter_rows(values_only=True)
    positions = {}
    for index, name in enumerate(next(rows, None) or ()):
        if name is not None:
            positions.setdefault(str(name).strip(), index)

    missing = [
        source for source, _ in SOURCE_TO_STAGING
        if source not in positions and source not in OPTIONAL_SOURCE_COLUMNS
    ]
    if missing:
        raise WaveRefreshError(
            f"The '{sheet_name}' tab is missing required columns.",
            details=missing,
        )

    wanted = [(source, positions.get(source)) for source, _ in SOURCE_TO_STAGING]
    records = [
        {source: (row[index] if index is not None and index < len(row) else None) for source, index in wanted}
        for row in rows
    ]
    return sheet_name, records, 'Weekly status' in positions


def _transform(records, has_weekly_status):
    """Apply the notebook's filter, stage mapping and type rules to each record."""
    rows = []
    unreadable_dates = 0
    unreadable_money = 0

    for record in records:
        stage = _text(record['Stage'])
        if stage is None or not any(level in stage.lower() for level in STAGE_LEVELS):
            continue

        values = []
        for source, column in SOURCE_TO_STAGING:
            raw = record[source]
            if column == 'Initiative ID':
                value = _whole_number(raw)
            elif column == 'Stage':
                value = STAGE_MAP.get(stage, stage)
            elif column == 'Weekly Status' and not has_weekly_status:
                value = 'Active'
            elif column in DATE_COLUMNS:
                value = _to_date(raw)
                if value is None and not _is_blank(raw):
                    unreadable_dates += 1
            elif column in MONEY_COLUMNS:
                value = _to_money(raw)
                if value is None:
                    unreadable_money += 1
                    value = Decimal(0)
            else:
                value = _text(raw)
            values.append(value)
        rows.append(tuple(values))

    warnings = []
    if not has_weekly_status:
        warnings.append("No 'Weekly status' column was found; every initiative was set to Active.")
    if unreadable_dates:
        warnings.append(f'{unreadable_dates} stage date value(s) could not be read and were left blank.')
    if unreadable_money:
        warnings.append(f'{unreadable_money} benefit value(s) were not numbers and were loaded as $0.')
    return rows, warnings


def _check_rows(rows):
    """Reject rows the staging table would refuse, listing every problem at once."""
    id_index = STAGING_COLUMNS.index('Initiative ID')
    name_index = STAGING_COLUMNS.index('Initiative Name')
    problems = []

    unnamed = [row[name_index] or '(no name)' for row in rows if row[id_index] is None]
    if unnamed:
        problems.append(f'Missing or invalid Initiative ID (#): {_preview(unnamed)}')

    ids = [row[id_index] for row in rows if row[id_index] is not None]
    out_of_range = [str(value) for value in ids if not INT32_RANGE[0] <= value <= INT32_RANGE[1]]
    if out_of_range:
        problems.append(f'Initiative IDs too large for the database: {_preview(out_of_range)}')
    duplicates = sorted(value for value, count in Counter(ids).items() if count > 1)
    if duplicates:
        problems.append(f'Duplicate Initiative IDs: {_preview([str(value) for value in duplicates])}')

    for column in REQUIRED_TEXT_COLUMNS:
        index = STAGING_COLUMNS.index(column)
        blank = [str(row[id_index]) for row in rows if row[index] is None]
        if blank:
            problems.append(f'{column} is blank for initiatives: {_preview(blank)}')

    for column, limit in TEXT_LIMITS.items():
        index = STAGING_COLUMNS.index(column)
        too_long = [str(row[id_index]) for row in rows if row[index] is not None and len(row[index]) > limit]
        if too_long:
            problems.append(f'{column} is longer than {limit} characters for initiatives: {_preview(too_long)}')

    if problems:
        raise WaveRefreshError('The export has rows the dashboard tables cannot accept.', details=problems)


def _check_dates(created_date, today, max_age_days):
    if created_date > today:
        raise WaveRefreshError(
            f'Export creation date {created_date:%m/%d/%Y} is in the future. Check that this is the right file.'
        )
    age = (today - created_date).days
    if age > max_age_days:
        raise WaveRefreshError(
            f'Export creation date {created_date:%m/%d/%Y} is {age} days old (limit {max_age_days}). '
            'Download the latest export from Wave.'
        )


def check_not_older(export, previous_stamp):
    """Never replace the dashboard data with an export older than the current load."""
    if previous_stamp and export.workbook_date < previous_stamp:
        raise WaveRefreshError(
            f'This export ({export.workbook_date:%m/%d/%Y}) is older than the data already loaded '
            f'({previous_stamp:%m/%d/%Y}). Upload the newer export.'
        )


def _core_created(package):
    """The dcterms:created property, if the file has a readable one."""
    try:
        core = ET.fromstring(package.read('docProps/core.xml'))
        created = datetime.fromisoformat(core.findtext('{http://purl.org/dc/terms/}created', '').strip())
    except (KeyError, ET.ParseError, ValueError):
        return None
    return created if created.tzinfo else created.replace(tzinfo=timezone.utc)


def _newest_zip_entry(package):
    """The latest zip entry time, which is UTC in Wave's own downloads. 1980 is a placeholder."""
    stamps = [info.date_time for info in package.infolist() if info.date_time[0] > 1980]
    try:
        return datetime(*max(stamps), tzinfo=timezone.utc) if stamps else None
    except ValueError:
        return None


def native_created_at(content):
    """
    When the export was really created, in Eastern time, read from inside the file.

    Must match native_created_at in fileprocess.ipynb. Excel-saved exports carry
    the dcterms:created property. Wave's own download has no such property, so
    the time it built the file comes from its zip entries. The filename is only
    a label and is never read. openpyxl's workbook.properties.created must not
    be used: it substitutes the current time when the property is missing.
    """
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        created = _core_created(package) or _newest_zip_entry(package)
    return created.astimezone(now_eastern().tzinfo) if created else None


def _is_blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _text(value):
    if value is None:
        return None
    return str(value).strip()


def _whole_number(value):
    if isinstance(value, bool) or _is_blank(value):
        return None
    if isinstance(value, int):
        return value
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if math.isfinite(number) and number.is_integer() else None


def _to_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return from_excel(value).date()
        except (ValueError, OverflowError, AttributeError):
            return None
    if isinstance(value, str) and value.strip():
        try:
            return date_parser.parse(value.strip()).date()
        except (ValueError, OverflowError):
            return None
    return None


def _to_money(value):
    """Return dollars (export is in $M); blank is $0 and non-numeric text is None."""
    if _is_blank(value):
        return Decimal(0)
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number):
        return Decimal(0)
    if math.isinf(number):
        raise WaveRefreshError('The export contains an infinite benefit amount.')
    return (Decimal(str(number)) * MONEY_MULTIPLIER).quantize(MONEY_SCALE, ROUND_HALF_UP)


def _preview(values, limit=8):
    shown = ', '.join(values[:limit])
    return f'{shown} (+{len(values) - limit} more)' if len(values) > limit else shown


def _iso(value):
    return value.isoformat() if value else None

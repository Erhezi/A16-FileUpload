"""
SCSSaving.SpecialRules in PBI: per-initiative overrides of when savings start counting.

The SCSSaving.vw_OperationalSavings views join this table on Initiative ID and use
[Year] + '-' + [Rule Code] in place of the initiative's SL5 Date year-month. So a Rule
Code must be a two-digit month (01-12) or Full: anything else makes the views' month
arithmetic NULL. Initiative ID is the primary key, so an initiative has at most one rule,
and it is fixed once the rule exists: moving a rule means deleting it and adding a new one.
Record ID is an identity with no unique constraint, so every write checks it hit one row.

Anyone who can use the Wave File page sees the table. Only the logins listed in the module's
special_rules_editors setting (modules.yaml) can change it. The Comment column was added by
migration/add_special_rules_comment.sql. Unlike the load's tables, the names below are set in
this file rather than in modules.yaml, since these queries depend on their columns.

Year-end rule: an initiative whose SL5 Date falls in YEAR_END_WINDOW is given the rule
YEAR_END_RULE by hand. Each upload lists the file's initiatives in that window so an
editor can add it from the page.
"""
import calendar
from contextlib import closing, contextmanager
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import pyodbc

from app.core.target_db import connect
from app.modules.wave.export import STAGING_COLUMNS

TABLE = '[SCSSaving].[SpecialRules]'
FULL_YEAR = 'Full'  # How the rows already in the table spell it. The views compare case-insensitively.
RULE_CODES = {FULL_YEAR: 'Full (whole year)'}
RULE_CODES.update({f'{month:02d}': f'{month:02d} - {calendar.month_name[month]}' for month in range(1, 13)})
YEAR_RANGE = (2000, 2099)
COMMENT_LIMIT = 500
INT32_MAX = 2147483647
MONEY_LIMIT = Decimal('922337203685477.5807')  # SQL Server money
MONEY_SCALE = Decimal('0.0001')
YEAR_END_WINDOW = (date(2026, 12, 1), date(2026, 12, 31))  # SL5 Dates the year-end rule covers, both ends included.
YEAR_END_RULE = ('2026', '11')                              # (Year, Rule Code) those initiatives are given.
SQL_PARAMETER_BATCH = 1000                                  # SQL Server allows 2100 parameters per query.

# Python name -> column, in the order they are written and described.
FIELDS = [
    ('initiative_id', 'Initiative ID'),
    ('year', 'Year'),
    ('rule_code', 'Rule Code'),
    ('value_estimated', 'Value Estimated'),
    ('comment', 'Comment'),
]
_COLUMNS = ', '.join(f'[{column}]' for _, column in FIELDS)
EDITABLE = [(name, column) for name, column in FIELDS if name != 'initiative_id']  # What an update may change.

# Initiative Name is varchar holding cp1252 text, which pyodbc misreads unless it arrives as nvarchar.
_LIST_SQL = f"""
SELECT sr.[Record ID], sr.[Initiative ID], sr.[Year], sr.[Rule Code], sr.[Value Estimated], sr.[Comment],
       CAST(i.[Initiative Name] AS nvarchar(200)), sr.[create stamp], sr.[update stamp]
FROM {TABLE} sr
LEFT JOIN [SCSSaving].[Initiatives] i ON i.[Initiative ID] = sr.[Initiative ID]
ORDER BY sr.[Year] DESC, sr.[Initiative ID]
"""
_INITIATIVE_SQL = 'SELECT 1 FROM [SCSSaving].[Initiatives] WHERE [Initiative ID] = ?'
_LOADED_SQL = 'SELECT [Initiative ID] FROM [SCSSaving].[Initiatives] WHERE [Initiative ID] IN ({})'
_RULE_FOR_INITIATIVE_SQL = f'SELECT [Record ID], [Year], [Rule Code] FROM {TABLE} WHERE [Initiative ID] = ?'
_LOCK_SQL = f'SELECT {_COLUMNS} FROM {TABLE} WITH (UPDLOCK) WHERE [Record ID] = ?'
_INSERT_SQL = f'INSERT INTO {TABLE} ({_COLUMNS}) OUTPUT INSERTED.[Record ID] VALUES (?, ?, ?, ?, ?)'
_UPDATE_SQL = f"""
UPDATE {TABLE}
SET {', '.join(f'[{column}] = ?' for _, column in EDITABLE)}, [update stamp] = GETDATE()
WHERE [Record ID] = ?
"""
_DELETE_SQL = f'DELETE FROM {TABLE} WHERE [Record ID] = ?'


class SpecialRuleError(RuntimeError):
    """A rule change cannot be made. The message is shown to the user."""

    def __init__(self, message, details=None, status_code=400):
        super().__init__(message)
        self.details = list(details or [])
        self.status_code = status_code


def editors(settings):
    """The special_rules_editors setting, lower-cased: a list, or one comma-separated string."""
    value = settings.get('special_rules_editors') or []
    names = value.split(',') if isinstance(value, str) else value
    return {str(name).strip().lower() for name in names if str(name).strip()}


# ---------------------------------------------------------------------------
# Validation (no database access)
# ---------------------------------------------------------------------------

def clean_rule(data):
    """Validate a submitted rule, returning typed values or raising with every problem at once."""
    if not isinstance(data, dict):
        raise SpecialRuleError('Send the rule as JSON.')
    problems = []
    rule = {}
    for name, column in FIELDS:
        try:
            rule[name] = _CLEANERS[name](data.get(name))
        except ValueError as exc:
            problems.append(f'{column}: {exc}')
    if problems:
        raise SpecialRuleError('The rule was not saved. Fix these and try again.', details=problems)
    return rule


def _text(value):
    return '' if value is None else str(value).strip()


def _initiative_id(value):
    text = _text(value)
    if not text.isdigit() or not 0 < int(text) <= INT32_MAX:
        raise ValueError('enter the whole-number initiative ID.')
    return int(text)


def _year(value):
    text = _text(value)
    if not (len(text) == 4 and text.isdigit() and YEAR_RANGE[0] <= int(text) <= YEAR_RANGE[1]):
        raise ValueError(f'enter a 4-digit year from {YEAR_RANGE[0]} to {YEAR_RANGE[1]}.')
    return text


def _rule_code(value):
    text = _text(value)
    if text.lower() == FULL_YEAR.lower():
        return FULL_YEAR
    if text.isdigit() and 1 <= int(text) <= 12:
        return f'{int(text):02d}'  # The views read the last two characters, so 6 must be 06.
    raise ValueError('choose Full or a month from 01 to 12.')


def _value_estimated(value):
    text = _text(value).replace('$', '').replace(',', '')
    if not text:
        raise ValueError('enter an amount in dollars.')
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise ValueError(f'"{_text(value)}" is not an amount.') from None
    if not amount.is_finite() or abs(amount) > MONEY_LIMIT:
        raise ValueError('the amount is too large.')
    return amount.quantize(MONEY_SCALE, ROUND_HALF_UP)


def _comment(value):
    text = _text(value)
    if len(text) > COMMENT_LIMIT:
        raise ValueError(f'keep it to {COMMENT_LIMIT} characters (this one has {len(text)}).')
    return text or None


_CLEANERS = {
    'initiative_id': _initiative_id,
    'year': _year,
    'rule_code': _rule_code,
    'value_estimated': _value_estimated,
    'comment': _comment,
}


# ---------------------------------------------------------------------------
# Descriptions for the activity log
# ---------------------------------------------------------------------------

def _shown(name, value):
    if name == 'value_estimated':
        return f'${value:,.2f}'
    if name == 'comment':
        return f"'{value}'" if value else 'none'
    return str(value)


def describe(rule):
    return (f"initiative {rule['initiative_id']}, {rule['year']}-{rule['rule_code']}, "
            f"value {_shown('value_estimated', rule['value_estimated'])}, comment {_shown('comment', rule['comment'])}")


def changes(before, after):
    """'Rule Code 06 -> 07; Comment none -> 'x'', listing only what changed."""
    changed = [
        f'{column} {_shown(name, before[name])} -> {_shown(name, after[name])}'
        for name, column in FIELDS if before[name] != after[name]
    ]
    return '; '.join(changed) or 'nothing changed'


# ---------------------------------------------------------------------------
# PBI database
# ---------------------------------------------------------------------------

def _iso(value):
    return value.isoformat() if value else None


def list_rules(target):
    """Every rule, with the initiative's name when it is in SCSSaving.Initiatives."""
    with closing(connect(target)) as connection:
        rows = connection.cursor().execute(_LIST_SQL).fetchall()
    return [
        {
            'record_id': record_id,
            'initiative_id': initiative_id,
            'year': year,
            'rule_code': rule_code,
            'value_estimated': str(value),
            'comment': comment,
            'initiative_name': name,
            'created_at': _iso(created),
            'updated_at': _iso(updated),
        }
        for record_id, initiative_id, year, rule_code, value, comment, name, created, updated in rows
    ]


@contextmanager
def _transaction(target):
    """A cursor whose work commits together at the end, or rolls back on any error."""
    with closing(connect(target)) as connection:
        connection.autocommit = False
        try:
            yield connection.cursor()
            connection.commit()
        except BaseException:
            try:
                connection.rollback()
            except pyodbc.Error:
                pass  # Closing the connection also rolls back.
            raise


def _values(rule):
    return [rule[name] for name, _ in FIELDS]


def _locked_rule(cursor, record_id):
    rows = cursor.execute(_LOCK_SQL, record_id).fetchall()
    if not rows:
        raise SpecialRuleError(
            'That rule is no longer in the table. Reload the page to see the current rules.', status_code=404)
    if len(rows) > 1:
        raise SpecialRuleError(
            f'Record ID {record_id} is on more than one row, so nothing was changed. '
            'Contact the procurement data team.', status_code=409)
    return dict(zip([name for name, _ in FIELDS], rows[0]))


def _check_initiative(cursor, initiative_id):
    """A new rule's initiative must exist and must not have a rule yet."""
    if cursor.execute(_INITIATIVE_SQL, initiative_id).fetchone() is None:
        raise SpecialRuleError(
            f'Initiative {initiative_id} is not in SCSSaving.Initiatives, so a rule for it would change nothing. '
            'Check the ID.')
    existing = cursor.execute(_RULE_FOR_INITIATIVE_SQL, initiative_id).fetchone()
    if existing is not None:
        _, year, rule_code = existing
        raise SpecialRuleError(
            f'Initiative {initiative_id} already has a rule ({year}-{rule_code}). Change that one instead.',
            status_code=409)


def _duplicate(initiative_id):
    """The primary key refused a second rule that another change added after the check."""
    return SpecialRuleError(
        f'Initiative {initiative_id} already has a rule. Reload the page to see it.', status_code=409)


def add_rule(target, rule):
    """Insert a rule and return its Record ID."""
    try:
        with _transaction(target) as cursor:
            _check_initiative(cursor, rule['initiative_id'])
            return cursor.execute(_INSERT_SQL, *_values(rule)).fetchval()
    except pyodbc.IntegrityError as exc:
        raise _duplicate(rule['initiative_id']) from exc


def update_rule(target, record_id, rule):
    """Replace one rule's values, keeping its initiative, and return what it held before.

    The initiative is not checked against SCSSaving.Initiatives, so a rule whose initiative
    has left that table can still be changed.
    """
    with _transaction(target) as cursor:
        before = _locked_rule(cursor, record_id)
        if rule['initiative_id'] != before['initiative_id']:
            raise SpecialRuleError(
                f"A rule's Initiative ID can't be changed, and this one is for {before['initiative_id']}. "
                'To move it, delete it and add a new rule for the other initiative.')
        cursor.execute(_UPDATE_SQL, *[rule[name] for name, _ in EDITABLE], record_id)
    return before


def delete_rule(target, record_id):
    """Delete one rule and return what it held."""
    with _transaction(target) as cursor:
        before = _locked_rule(cursor, record_id)
        cursor.execute(_DELETE_SQL, record_id)
    return before


# ---------------------------------------------------------------------------
# Year-end rule
# ---------------------------------------------------------------------------

def year_end_settings():
    """The window and rule, as the page shows them."""
    start, end = YEAR_END_WINDOW
    year, rule_code = YEAR_END_RULE
    return {
        'start': start.isoformat(),
        'end': end.isoformat(),
        'label': f'{start:%m/%d/%Y} to {end:%m/%d/%Y}',
        'year': year,
        'rule_code': rule_code,
        'rule_label': RULE_CODES[rule_code],
    }


def year_end_initiatives(rows):
    """Export rows (STAGING_COLUMNS order) whose SL5 Date is in YEAR_END_WINDOW, by SL5 Date then ID."""
    id_at, name_at, stage_at, sl5_at, nbr_at = (STAGING_COLUMNS.index(column) for column in (
        'Initiative ID', 'Initiative Name', 'Stage', 'SL5 Date', 'Net Recurring Benefits Annualized'))
    start, end = YEAR_END_WINDOW
    found = sorted(
        (row for row in rows if row[sl5_at] is not None and start <= row[sl5_at] <= end),
        key=lambda row: (row[sl5_at], row[id_at]),
    )
    return [
        {
            'initiative_id': row[id_at],
            'initiative_name': row[name_at],
            'stage': row[stage_at],
            'sl5_date': row[sl5_at].isoformat(),
            'nbr': str(row[nbr_at]),
        }
        for row in found
    ]


def loaded_initiatives(target, initiative_ids):
    """Which of these IDs are in SCSSaving.Initiatives, the only ones a rule can be added for."""
    ids = sorted(set(initiative_ids))
    found = set()
    if not ids:
        return found
    with closing(connect(target)) as connection:
        cursor = connection.cursor()
        for start in range(0, len(ids), SQL_PARAMETER_BATCH):
            batch = ids[start:start + SQL_PARAMETER_BATCH]
            sql = _LOADED_SQL.format(', '.join('?' for _ in batch))
            found.update(row[0] for row in cursor.execute(sql, *batch).fetchall())
    return found

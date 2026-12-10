"""
Connections to the database a module loads, built from the target block of its settings.

A target block holds connection values (CONNECTION_KEYS) and the names of the tables, views
and procedures the module uses. Those names go into SQL as identifiers, which cannot be
query parameters, so each is checked by split_name when the app starts.
"""
import re

import pyodbc

CONNECTION_KEYS = ('server', 'database', 'driver', 'trusted_connection', 'user', 'password', 'timeout')
QUERY_TIMEOUT_SECONDS = 60
_NAME_PART = re.compile(r'^[A-Za-z_][A-Za-z0-9_ ]*$')


def object_names(target):
    """The target's table, view and procedure settings: everything but the connection."""
    return {key: value for key, value in target.items() if key not in CONNECTION_KEYS}


def split_name(name):
    """'SCSSaving.Initiatives' or '[SCSSaving].[Initiatives]' -> ('SCSSaving', 'Initiatives')."""
    parts = [part.strip().removeprefix('[').removesuffix(']') for part in str(name or '').split('.')]
    if len(parts) != 2 or not all(_NAME_PART.match(part) for part in parts):
        raise ValueError(f'{name!r} is not a schema.name database object name.')
    return parts[0], parts[1]


def quote_name(name):
    """'SCSSaving.Initiatives' -> '[SCSSaving].[Initiatives]', ready for SQL."""
    schema, table = split_name(name)
    return f'[{schema}].[{table}]'


def label(target):
    """How the target is named in the activity log and on the page: 'PBI on <server>'."""
    return f"{target.get('database')} on {target.get('server')}"


def connection_string(target):
    driver = target.get('driver') or 'ODBC Driver 17 for SQL Server'
    base = f"Driver={{{driver}}};Server={target.get('server')};Database={target.get('database')};"
    if str(target.get('trusted_connection') or 'yes').lower() == 'yes':
        return base + 'Trusted_Connection=yes;'
    return base + f"UID={target.get('user') or ''};PWD={target.get('password') or ''};"


def connect(target):
    """Open an autocommit connection. Loads manage their own explicit transaction."""
    connection = pyodbc.connect(
        connection_string(target),
        timeout=int(target.get('timeout') or 8),
        autocommit=True,
    )
    connection.timeout = QUERY_TIMEOUT_SECONDS
    return connection

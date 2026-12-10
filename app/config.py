"""
Configuration for each environment.

Two kinds of SQL Server database are involved:
  * the app's own - SCSFileIngestor, schema InternalUpload: users, roles, activity log, ETL health
  * each upload module's target, such as PBI for the Wave File refresh, reached with raw pyodbc

Every setting is read from an environment variable named FILEUPLOAD_<setting>, for example
FILEUPLOAD_DB_SERVER for DB_SERVER. The prefix keeps a variable that another app sets on the
same server, such as DB_SERVER or SECRET_KEY, from changing this one. Highest first, a value
comes from web.config <appSettings> (wfastcgi copies them into the environment), Windows
environment variables, .env (which never replaces a variable already set), then the default here.

The upload modules' settings live in modules.yaml at the app's root. Any single value there can
be replaced the same way, with FILEUPLOAD_<env_prefix>_<path>, such as FILEUPLOAD_WAVE_ARCHIVE_PATH.
"""
import copy
import os

import yaml
from sqlalchemy.engine import URL

PREFIX = 'FILEUPLOAD_'
DEFAULT_SERVER = r'YNBBSTVWP02\PROCDATASRVPROD'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULES_FILE = os.path.join(ROOT, 'modules.yaml')


def setting(name, default):
    """The FILEUPLOAD_<name> environment variable, or the default when it is not set."""
    return os.getenv(PREFIX + name, default)


def _enabled(name, default):
    return setting(name, default).strip().lower() == 'true'


def build_database_url(server, database, driver, trusted_connection, user, password):
    """SQL Server URL; URL.create handles the escaping of the instance backslash and password."""
    if trusted_connection.lower() == 'yes':
        credentials = 'Trusted_Connection=yes;'
    else:
        credentials = f'UID={user};PWD={password};'
    connection_string = f'Driver={{{driver}}};Server={server};Database={database};{credentials}'
    return URL.create('mssql+pyodbc', query={'odbc_connect': connection_string})


# ---------------------------------------------------------------------------
# Upload modules (modules.yaml)
# ---------------------------------------------------------------------------

REQUIRED_MODULE_KEYS = ('handler', 'title', 'url', 'upload_type', 'env_prefix', 'template',
                        'archive_path', 'target', 'etl_health')
MODULE_DEFAULTS = {'description': '', 'file_label': 'file', 'accept': [], 'refresh_enabled': True}
# Left out or blank in a target block: filled from the shared FILEUPLOAD_DB_* settings.
SHARED_CONNECTION_KEYS = ('server', 'driver', 'trusted_connection', 'user', 'password')
TARGET_DEFAULTS = {**dict.fromkeys(SHARED_CONNECTION_KEYS, ''), 'database': '', 'timeout': 8}
UNIQUE_MODULE_KEYS = ('url', 'upload_type', 'env_prefix')
FIXED_MODULE_KEYS = ('handler', 'env_prefix')  # Never replaced by an environment variable.


def load_upload_modules(environment, shared, path=MODULES_FILE):
    """
    Every module's block from modules.yaml, ready to use: defaults added, development's
    refresh_enabled turned off, environment variables applied, and blank connection
    values filled from `shared` (the FILEUPLOAD_DB_* settings).
    """
    with open(path, encoding='utf-8') as handle:
        blocks = yaml.safe_load(handle) or {}
    if not isinstance(blocks, dict):
        raise ValueError(f'{path} must map each module key to its settings.')

    modules = {}
    for key, block in blocks.items():
        if not isinstance(block, dict):
            raise ValueError(f'{path}: {key} must be a block of settings.')
        missing = [name for name in REQUIRED_MODULE_KEYS if block.get(name) in (None, '')]
        if missing:
            raise ValueError(f"{path}: {key} is missing {', '.join(missing)}.")
        module = {**copy.deepcopy(MODULE_DEFAULTS), **copy.deepcopy(block)}
        module['target'] = {**TARGET_DEFAULTS, **(module['target'] or {})}
        if environment == 'development':
            # The targets have no test copies, so a local run never loads unless told to.
            module['refresh_enabled'] = False
        _apply_environment(module, str(module['env_prefix']))
        for name in SHARED_CONNECTION_KEYS:
            if module['target'][name] in (None, ''):
                module['target'][name] = shared[name]
        modules[key] = module

    for name in UNIQUE_MODULE_KEYS:
        values = [str(module[name]).lower() for module in modules.values()]
        if len(values) != len(set(values)):
            raise ValueError(f'{path}: two modules share the same {name}.')
    return modules


def _apply_environment(values, prefix, path=()):
    """Replace each value that has a FILEUPLOAD_<prefix>_<path> variable set."""
    for name, value in values.items():
        if not path and name in FIXED_MODULE_KEYS:
            continue
        if isinstance(value, dict):
            _apply_environment(value, prefix, path + (name,))
            continue
        variable = '_'.join((prefix, *path, name)).upper()
        raw = setting(variable, None)
        if raw is not None:
            values[name] = _as_type_of(value, raw, PREFIX + variable)


def _as_type_of(current, raw, variable):
    """An environment value read as the type the modules.yaml value has."""
    if isinstance(current, bool):
        return raw.strip().lower() == 'true'
    if isinstance(current, int):
        try:
            return int(raw)
        except ValueError:
            raise ValueError(f'{variable} must be a whole number, got {raw!r}.') from None
    if isinstance(current, list):
        return [item.strip() for item in raw.split(',') if item.strip()]
    return raw


def _for_tests(modules):
    """The tests never reach a real target or share."""
    for module in modules.values():
        module['target']['server'] = 'test-server'
        module['archive_path'] = 'unused-in-tests'
    return modules


# ---------------------------------------------------------------------------
# Environments
# ---------------------------------------------------------------------------

class Config:
    """Production settings; the other environments override these."""

    SECRET_KEY = setting('SECRET_KEY', '')
    # Own cookie name: on the same host the tracker's session cookie must not collide with this one.
    SESSION_COOKIE_NAME = 'file_upload_session'
    SESSION_COOKIE_SAMESITE = 'Lax'

    # On the shared drive, so it can be read without signing in to the server. If the share is
    # down when a process starts, that process runs without a file log. Empty turns it off.
    LOG_FILE = setting(
        'LOG_FILE', r'\\montefiore.org\centralfiles\data\Procurement PMO\dli2\FileUpload\app_logs\app.log')

    MAX_UPLOAD_MB = int(setting('MAX_UPLOAD_MB', '50'))
    MAX_CONTENT_LENGTH = MAX_UPLOAD_MB * 1024 * 1024

    # Shared connection settings, also the default for each module's target
    DB_SERVER = setting('DB_SERVER', DEFAULT_SERVER)
    DB_DRIVER = setting('DB_DRIVER', 'ODBC Driver 17 for SQL Server')
    DB_TRUSTED_CONNECTION = setting('DB_TRUSTED_CONNECTION', 'yes')
    DB_USER = setting('DB_USER', '')
    DB_PASSWORD = setting('DB_PASSWORD', '')
    _connection = (DB_DRIVER, DB_TRUSTED_CONNECTION, DB_USER, DB_PASSWORD)
    _shared = {'server': DB_SERVER, 'driver': DB_DRIVER, 'trusted_connection': DB_TRUSTED_CONNECTION,
               'user': DB_USER, 'password': DB_PASSWORD}

    # The app's own tables
    LOG_DB_SERVER = setting('LOG_DB_SERVER', DB_SERVER)
    LOG_DB_NAME = setting('LOG_DB_NAME', 'SCSFileIngestor')
    SQLALCHEMY_DATABASE_URI = build_database_url(LOG_DB_SERVER, LOG_DB_NAME, *_connection)

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {'pool_pre_ping': True, 'pool_recycle': 1800}

    # Module key -> settings. create_app gives each app its own copy.
    UPLOAD_MODULES = load_upload_modules('production', _shared)


class ProductionConfig(Config):
    DEBUG = False


class DevelopmentConfig(Config):
    """
    Local runs. Every module's target is still the production database because there is
    no test copy, so loading stays off unless FILEUPLOAD_<env_prefix>_REFRESH_ENABLED=true.
    """
    DEBUG = True
    SECRET_KEY = Config.SECRET_KEY or 'local-development-only'
    # Kept in the app folder, so local runs never write to the production log.
    LOG_FILE = setting('LOG_FILE', os.path.join(ROOT, 'logs', 'app.log'))
    # Uses the OS login name so the app runs without IIS locally.
    DEV_BYPASS_AUTH = _enabled('DEV_BYPASS_AUTH', 'true')
    UPLOAD_MODULES = load_upload_modules('development', Config._shared)


class TestingConfig(Config):
    """Automated tests: in-memory SQLite, with the InternalUpload schema mapped away."""
    TESTING = True
    SECRET_KEY = 'testing-only'
    LOG_FILE = ''
    SQLALCHEMY_DATABASE_URI = 'sqlite://'
    SQLALCHEMY_ENGINE_OPTIONS = {'execution_options': {'schema_translate_map': {'InternalUpload': None}}}
    UPLOAD_MODULES = _for_tests(load_upload_modules('testing', Config._shared))


config = {
    'production': ProductionConfig,
    'development': DevelopmentConfig,
    'testing': TestingConfig,
}

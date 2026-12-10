"""
Fixtures shared by every test file. The app runs against in-memory SQLite.

Users: uploader (Wave User), boss (Wave Admin), outsider (a role in another module only)
and gone (Wave User, inactive).
"""
import logging

import pytest

from app import create_app, db
from app.config import TestingConfig
from app.models import User, UserRole
from support import WAVE, module_settings


@pytest.fixture
def extra_modules():
    """Modules to install beside modules.yaml's, as key -> settings. A test file overrides this."""
    return {}


@pytest.fixture
def file_log(tmp_path, monkeypatch):
    """Point the log file at a temp folder. List it before `client` so the app picks it up."""
    path = tmp_path / 'logs' / 'app.log'
    monkeypatch.setattr(TestingConfig, 'LOG_FILE', str(path))
    yield path
    logger = logging.getLogger('app')
    for handler in logger.handlers[:]:
        if isinstance(handler, logging.FileHandler):
            logger.removeHandler(handler)
            handler.close()
    logger.setLevel(logging.NOTSET)


@pytest.fixture
def app(monkeypatch, extra_modules):
    if extra_modules:
        monkeypatch.setattr(TestingConfig, 'UPLOAD_MODULES', {**TestingConfig.UPLOAD_MODULES, **extra_modules})
    app = create_app('testing')
    module_settings(app)['refresh_enabled'] = True
    with app.app_context():
        db.create_all()
        roles = {name: UserRole(name=name, module=WAVE) for name in ('Admin', 'User')}
        other_module = UserRole(name='User', module='another_module')
        db.session.add_all([*roles.values(), other_module])
        db.session.add_all([
            User(username='uploader', full_name='Una Loader', email='', roles=[roles['User']], is_active=True),
            User(username='boss', full_name='Bo Ss', email='', roles=[roles['Admin']], is_active=True),
            User(username='outsider', full_name='Out Sider', email='', roles=[other_module], is_active=True),
            User(username='gone', full_name='Gone User', email='', roles=[roles['User']], is_active=False),
        ])
        db.session.commit()
        yield app
        db.session.remove()


@pytest.fixture
def client(app):
    return app.test_client()

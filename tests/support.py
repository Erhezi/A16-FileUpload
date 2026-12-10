"""Helpers shared by the test files."""
import os
import re

from app.models import UserActivityLog

ROOT = os.path.dirname(os.path.dirname(__file__))
WAVE = 'wave_refresh'
PAGE = '/wave-refresh'


def windows_user(name):
    return {'REMOTE_USER': f'DM_MONTYNT\\{name}'}


def csrf_token(client, username='uploader', page=PAGE):
    """Open a page as this user and return the session token it carries."""
    html = client.get(page, environ_overrides=windows_user(username)).get_data(as_text=True)
    return re.search(r'<meta name="csrf-token" content="([^"]+)">', html).group(1)


def log_rows(activity_type=None):
    query = UserActivityLog.query.order_by(UserActivityLog.id)
    return (query.filter_by(activity_type=activity_type) if activity_type else query).all()


def module_settings(app, key=WAVE):
    """A module's settings as this app holds them; changing them changes the running app."""
    return app.config['UPLOAD_MODULES'][key]

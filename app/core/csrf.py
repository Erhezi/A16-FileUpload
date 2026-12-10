"""
The per-session token every change carries, so another site cannot make a signed-in
browser upload or edit. One token per session serves every module's page.

Pages put it in <meta name="csrf-token"> (base.html). An upload sends it as the
csrf_token form field; a JSON change sends it in the X-CSRF-Token header.
"""
import secrets

from flask import request, session

SESSION_KEY = 'csrf_token'
FORM_FIELD = 'csrf_token'
HEADER = 'X-CSRF-Token'


def page_token():
    """The session's token, made on first use."""
    if SESSION_KEY not in session:
        session[SESSION_KEY] = secrets.token_urlsafe(32)
    return session[SESSION_KEY]


def is_valid():
    """Whether the request carries the session's token, in the form or the header."""
    token = session.get(SESSION_KEY)
    supplied = request.form.get(FORM_FIELD) or request.headers.get(HEADER, '')
    return bool(token) and secrets.compare_digest(token.encode(), supplied.encode())

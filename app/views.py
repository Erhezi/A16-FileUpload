"""
Pages outside any module: the home page, and what every template can use.

Each module's own page is served by app/core/routes.py.
"""
from flask import Blueprint, current_app, g, redirect, render_template, url_for

from app.core.registry import modules_for
from app.utils.activity import ACCESS_DENIED, log_activity
from app.utils.decorators import login_required

main_bp = Blueprint('main', __name__)


@main_bp.app_context_processor
def inject_template_globals():
    user = g.get('current_user')
    return {
        'template_current_user': user,
        'template_environment': current_app.config['ENVIRONMENT'],
        # The modules this user can open, for the navigation bar.
        'template_modules': modules_for(user) if user else [],
    }


@main_bp.route('/')
@login_required
def index():
    """Straight to the user's module when they have one; a list when they have several."""
    modules = modules_for(g.current_user)
    if len(modules) == 1:
        return redirect(url_for(f'{modules[0].key}.page'))
    if not modules:
        log_activity(ACCESS_DENIED, 'denied', message='No upload module for this account')
        return render_template('access_denied.html', module=None), 403
    return render_template('home.html', modules=modules)

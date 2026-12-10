"""
The routes every module gets, on a blueprint named after its key:

    GET  /<url>               the page           endpoint <key>.page
    GET  /api/<url>/status    history and extras  endpoint <key>.status
    POST /api/<url>/upload    check or load       endpoint <key>.upload

Each needs a role in the module (module_required). The module adds its own routes under
/api/<url> through register_routes().
"""
from flask import Blueprint, current_app, g, jsonify, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.core import csrf
from app.core.pipeline import MODES, REFRESH, run_upload
from app.models import UserActivityLog
from app.utils.activity import ACCESS_DENIED, FILE_REFRESH, PAGE_VIEW, log_activity
from app.utils.decorators import module_required
from app.utils.timezone import now_eastern

HISTORY_LIMIT = 10


def module_blueprint(module, settings):
    """The blueprint holding one module's page, API and own routes."""
    blueprint = Blueprint(module.key, __name__)
    api = f"/api/{settings['url']}"
    guarded = module_required(module)

    blueprint.add_url_rule(f"/{settings['url']}", 'page', module_required(module, page=True)(lambda: page(module)))
    blueprint.add_url_rule(f'{api}/status', 'status', guarded(lambda: status(module)))
    blueprint.add_url_rule(f'{api}/upload', 'upload', guarded(lambda: upload(module)), methods=['POST'])
    module.register_routes(blueprint, api)
    return blueprint


def page(module):
    log_activity(PAGE_VIEW, 'success')
    settings = module.settings
    schedule = module.power_bi_schedule()
    context = {
        'module': module,
        'csrf_token': csrf.page_token(),
        'target': module.target_label(),
        'refresh_enabled': settings['refresh_enabled'],
        'urls': {'status': url_for(f'{module.key}.status'), 'upload': url_for(f'{module.key}.upload')},
        'power_bi': None if schedule is None else {
            'report_url': settings['power_bi'].get('report_url'),
            'schedule_text': schedule.describe(),
        },
    }
    context.update(module.page_context(g.current_user))
    return render_template(settings['template'], **context)


def status(module):
    """Recent loads, when Power BI shows them, and whatever the module adds."""
    schedule = module.power_bi_schedule()
    payload = {'history': [], 'last_refresh': None, 'target': module.target_label()}
    if schedule:
        payload['if_loaded_now'] = schedule.estimate(now_eastern())
    try:
        payload.update(history=history(module), last_refresh=last_refresh(module, schedule))
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception('Could not read the activity log')
        payload['history_error'] = 'Could not read the refresh history.'
    payload.update(module.status())
    return jsonify(payload)


def upload(module):
    """Validate a file (mode=validate) or validate and load it (mode=refresh)."""
    if not csrf.is_valid():
        log_activity(ACCESS_DENIED, 'denied', message='Upload refused: missing or invalid session token')
        return jsonify({'error': 'Your session expired. Reload the page and try again.'}), 400
    mode = request.form.get('mode', 'validate')
    if mode not in MODES:
        return jsonify({'error': 'Unknown upload mode.'}), 400
    if mode == REFRESH and not module.settings['refresh_enabled']:
        return jsonify({'error': 'Loading is turned off in this environment. Nothing was changed.'}), 403
    file = request.files.get('file')
    if not file or not file.filename:
        return jsonify({'error': f'Choose the {module.file_label} to upload.'}), 400
    receipt, status_code = run_upload(module, mode, file.filename, file.read())
    return jsonify(receipt), status_code


def refreshes(module):
    """
    This module's load attempts against its configured target, newest first.

    Filtered by target rather than environment: a load from a development run
    still changed that database, so it belongs in this history.
    """
    return (
        UserActivityLog.query
        .filter_by(activity_type=FILE_REFRESH, upload_type=module.upload_type,
                   target_database=module.target_label())
        .order_by(UserActivityLog.started_at.desc())
    )


def history(module):
    return [
        {
            'started_at': row.started_at.isoformat() if row.started_at else None,
            'started_by': row.full_name or row.username,
            'status': row.status,
            'file_name': row.file_name,
            'rows': row.row_count,
            'message': row.message,
        }
        for row in refreshes(module).limit(HISTORY_LIMIT).all()
    ]


def last_refresh(module, schedule):
    """The latest successful load from this page, and when it should show in Power BI."""
    latest = refreshes(module).filter_by(status='success').first()
    if not latest or not latest.ended_at:
        return None
    when = schedule.estimate(latest.ended_at) if schedule else {'finished_at': latest.ended_at.isoformat()}
    return {**when, 'started_by': latest.full_name or latest.username}

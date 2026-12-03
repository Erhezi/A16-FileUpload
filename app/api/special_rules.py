"""
Special rules API: SCSSaving.SpecialRules in PBI, shown beside the refresh history.

Anyone who can use the Wave File page can read the rules. Only the logins in
SPECIAL_RULES_EDITORS can add, change or delete one, and every attempt is recorded in
InternalUpload.UserActivityLog with what changed.

Every change is a POST, because IIS's WebDAV module, where installed, answers PUT and
DELETE itself before the request reaches the app.
"""
import pyodbc
from flask import current_app, g, jsonify, request

from app.api import wave_refresh_bp
from app.api.wave_refresh import _csrf_valid, _database_message, _forbidden
from app.models import WAVE_REFRESH
from app.utils.activity import (
    ACCESS_DENIED,
    SPECIAL_RULE_ADD,
    SPECIAL_RULE_DELETE,
    SPECIAL_RULE_UPDATE,
    log_activity,
)
from app.utils.decorators import login_required
from app.utils.special_rules import (
    SpecialRuleError,
    add_rule,
    can_edit_rules,
    changes,
    clean_rule,
    delete_rule,
    describe,
    list_rules,
    update_rule,
)
from app.utils.timezone import now_eastern
from app.utils.wave_refresh import target_label

CSRF_HEADER = 'X-CSRF-Token'


@wave_refresh_bp.route('/special-rules', methods=['GET'])
@login_required
def list_special_rules():
    if not g.current_user.can_use_module(WAVE_REFRESH):
        return _forbidden()
    try:
        rules = list_rules(current_app.config)
    except pyodbc.Error as exc:
        current_app.logger.warning('Special rules query failed: %s', exc)
        return jsonify({'error': f'Could not read the special rules: {_database_message(exc)}'}), 502
    return jsonify({'rules': rules, 'can_edit': can_edit_rules(g.current_user, current_app.config)})


@wave_refresh_bp.route('/special-rules', methods=['POST'])
@login_required
def add_special_rule():
    def add(config):
        rule = clean_rule(request.get_json(silent=True))
        record_id = add_rule(config, rule)
        return f'Added special rule {record_id}: {describe(rule)}.'
    return _change(SPECIAL_RULE_ADD, add)


@wave_refresh_bp.route('/special-rules/<int:record_id>', methods=['POST'])
@login_required
def update_special_rule(record_id):
    def update(config):
        rule = clean_rule(request.get_json(silent=True))
        before = update_rule(config, record_id, rule)
        return f"Changed special rule {record_id} (initiative {before['initiative_id']}): {changes(before, rule)}."
    return _change(SPECIAL_RULE_UPDATE, update)


@wave_refresh_bp.route('/special-rules/<int:record_id>/delete', methods=['POST'])
@login_required
def delete_special_rule(record_id):
    def delete(config):
        before = delete_rule(config, record_id)
        return f'Deleted special rule {record_id}: {describe(before)}.'
    return _change(SPECIAL_RULE_DELETE, delete)


def _change(activity_type, action):
    """Run one change for an editor, record it, and answer with what happened."""
    user = g.current_user
    config = current_app.config
    if not user.can_use_module(WAVE_REFRESH):
        return _forbidden()
    if not can_edit_rules(user, config):
        log_activity(ACCESS_DENIED, 'denied', message=f'No special rules edit permission for {request.path}')
        return jsonify({'error': 'You can view the special rules but not change them.'}), 403
    if not _csrf_valid(request.headers.get(CSRF_HEADER, '')):
        log_activity(ACCESS_DENIED, 'denied', message='Special rule change refused: missing or invalid session token')
        return jsonify({'error': 'Your session expired. Reload the page and try again.'}), 400

    started_at = now_eastern()
    try:
        message = action(config)
        status, status_code, body = 'success', 200, {'message': message}
    except SpecialRuleError as exc:
        message = '; '.join([str(exc), *exc.details])
        status, status_code, body = 'failed', exc.status_code, {'error': str(exc), 'details': exc.details}
    except pyodbc.Error as exc:
        current_app.logger.exception('Special rule change failed')
        error = 'The PBI database refused the change. Nothing was changed.'
        message = f'{error} {_database_message(exc)}'
        status, status_code, body = 'failed', 502, {'error': error, 'details': [_database_message(exc)]}
    except Exception:
        current_app.logger.exception('Unexpected special rule error')
        message = 'Something went wrong while saving the rule. Contact the procurement data team.'
        status, status_code, body = 'failed', 500, {'error': message}

    log_activity(activity_type, status, message=message, receipt={'target': target_label(config)},
                 started_at=started_at)
    return jsonify(body), status_code

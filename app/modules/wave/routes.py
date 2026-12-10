"""
Special rules API: SCSSaving.SpecialRules in PBI, shown beside the refresh history.

Anyone who can use the Wave File page can read the rules. Only the logins in the module's
special_rules_editors setting can add, change or delete one, and every attempt is recorded
in InternalUpload.UserActivityLog with what changed.

Every change is a POST, because IIS's WebDAV module, where installed, answers PUT and
DELETE itself before the request reaches the app.
"""
import pyodbc
from flask import current_app, g, jsonify, request

from app.core import csrf
from app.core.pipeline import database_message
from app.modules.wave.special_rules import (
    SpecialRuleError,
    add_rule,
    changes,
    clean_rule,
    delete_rule,
    describe,
    list_rules,
    update_rule,
)
from app.utils.activity import (
    ACCESS_DENIED,
    SPECIAL_RULE_ADD,
    SPECIAL_RULE_DELETE,
    SPECIAL_RULE_UPDATE,
    log_activity,
)
from app.utils.decorators import module_required
from app.utils.timezone import now_eastern


def register(module, blueprint, api):
    """Add the special rules routes to the Wave module's blueprint, under its API path."""
    guarded = module_required(module)
    rules = f'{api}/special-rules'
    blueprint.add_url_rule(rules, 'list_special_rules', guarded(list_special_rules), methods=['GET'])
    blueprint.add_url_rule(rules, 'add_special_rule', guarded(add_special_rule), methods=['POST'])
    blueprint.add_url_rule(f'{rules}/<int:record_id>', 'update_special_rule', guarded(update_special_rule),
                           methods=['POST'])
    blueprint.add_url_rule(f'{rules}/<int:record_id>/delete', 'delete_special_rule', guarded(delete_special_rule),
                           methods=['POST'])


def list_special_rules():
    module = g.upload_module
    try:
        rules = list_rules(module.target)
    except pyodbc.Error as exc:
        current_app.logger.warning('Special rules query failed: %s', exc)
        return jsonify({'error': f'Could not read the special rules: {database_message(exc)}'}), 502
    return jsonify({'rules': rules, 'can_edit': module.can_edit_rules(g.current_user)})


def add_special_rule():
    def add(target):
        rule = clean_rule(request.get_json(silent=True))
        record_id = add_rule(target, rule)
        return f'Added special rule {record_id}: {describe(rule)}.'
    return _change(SPECIAL_RULE_ADD, add)


def update_special_rule(record_id):
    def update(target):
        rule = clean_rule(request.get_json(silent=True))
        before = update_rule(target, record_id, rule)
        return f"Changed special rule {record_id} (initiative {before['initiative_id']}): {changes(before, rule)}."
    return _change(SPECIAL_RULE_UPDATE, update)


def delete_special_rule(record_id):
    def delete(target):
        before = delete_rule(target, record_id)
        return f'Deleted special rule {record_id}: {describe(before)}.'
    return _change(SPECIAL_RULE_DELETE, delete)


def _change(activity_type, action):
    """Run one change for an editor, record it, and answer with what happened."""
    module = g.upload_module
    if not module.can_edit_rules(g.current_user):
        log_activity(ACCESS_DENIED, 'denied', message=f'No special rules edit permission for {request.path}')
        return jsonify({'error': 'You can view the special rules but not change them.'}), 403
    if not csrf.is_valid():
        log_activity(ACCESS_DENIED, 'denied', message='Special rule change refused: missing or invalid session token')
        return jsonify({'error': 'Your session expired. Reload the page and try again.'}), 400

    started_at = now_eastern()
    try:
        message = action(module.target)
        status, status_code, body = 'success', 200, {'message': message}
    except SpecialRuleError as exc:
        message = '; '.join([str(exc), *exc.details])
        status, status_code, body = 'failed', exc.status_code, {'error': str(exc), 'details': exc.details}
    except pyodbc.Error as exc:
        current_app.logger.exception('Special rule change failed')
        error = 'The PBI database refused the change. Nothing was changed.'
        message = f'{error} {database_message(exc)}'
        status, status_code, body = 'failed', 502, {'error': error, 'details': [database_message(exc)]}
    except Exception:
        current_app.logger.exception('Unexpected special rule error')
        message = 'Something went wrong while saving the rule. Contact the procurement data team.'
        status, status_code, body = 'failed', 500, {'error': message}

    log_activity(activity_type, status, message=message, receipt={'target': module.target_label()},
                 started_at=started_at)
    return jsonify(body), status_code

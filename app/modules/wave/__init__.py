"""
Wave File Refresh: the weekly Wave export, loaded into the PBI tables behind the SCS
Savings dashboard. Settings: the wave_refresh block in modules.yaml.

  export.py         reads and checks the workbook (no database)
  database.py       the PBI load in one transaction, and the dashboard totals
  special_rules.py  SCSSaving.SpecialRules, and the year-end SL5 check
  routes.py         the special rules API, on the same page

The page is app/templates/wave_refresh.html.
"""
import pyodbc
from flask import current_app, url_for
from werkzeug.utils import secure_filename

from app.core.module import UploadModule
from app.core.pipeline import database_message
from app.modules.wave import routes
from app.modules.wave.database import apply_refresh, compare_with_database, current_totals
from app.modules.wave.export import parse_export
from app.modules.wave.special_rules import (
    COMMENT_LIMIT,
    RULE_CODES,
    YEAR_RANGE,
    editors,
    loaded_initiatives,
    year_end_initiatives,
    year_end_settings,
)
from app.utils.timezone import now_eastern

REQUIRED_TARGET_NAMES = ('table', 'staging_table', 'merge_procedure', 'savings_view')


class WaveModule(UploadModule):
    detail_fields = ('mode', 'database_updated', 'realization_year')
    loaded_message = 'The export was loaded and merged into the dashboard tables.'

    def check_settings(self, settings):
        super().check_settings(settings)
        missing = [f'target.{name}' for name in REQUIRED_TARGET_NAMES if not settings['target'].get(name)]
        try:
            if int(settings.get('max_export_age_days')) < 0:
                missing.append('max_export_age_days (0 or more)')
        except (TypeError, ValueError):
            missing.append('max_export_age_days (a whole number)')
        if missing:
            raise ValueError(f"modules.yaml, {self.key}: needs {', '.join(missing)}.")

    def can_edit_rules(self, user):
        """Whether this user may change special rules: Wave access and on the editors list."""
        return bool(user and user.can_use_module(self.key) and user.username.lower() in editors(self.settings))

    # --- Upload hooks -------------------------------------------------------

    def receipt_fields(self, started_at):
        return {'realization_year': started_at.year}

    def parse(self, file_name, content, started_at):
        return parse_export(file_name, content, today=started_at.date(),
                            max_age_days=int(self.settings['max_export_age_days']))

    def compare(self, export):
        return compare_with_database(self.target, export)

    def load(self, export, receipt, started_at):
        return apply_refresh(self.target, export, receipt['realization_year'])

    def archive_name(self, export, uploaded_at):
        """<upload time>_created_<native creation time>_<original name>, both Eastern."""
        safe_name = secure_filename(export.file_name) or 'wave_export.xlsx'
        return f'{uploaded_at:%Y%m%d_%H%M%S_%f}_created_{export.created_at:%Y%m%d_%H%M%S}_{safe_name}'

    def after_upload(self, export, receipt):
        """
        List the file's initiatives with an SL5 Date in the year-end window, and whether each is
        loaded (a rule can only be added for a loaded one). A failure here only adds a warning.
        """
        try:
            found = year_end_initiatives(export.rows)
            if found:
                try:
                    loaded = loaded_initiatives(self.target, [item['initiative_id'] for item in found])
                except pyodbc.Error as exc:
                    loaded = None
                    receipt['warnings'].append(
                        f'Could not check which year-end initiatives are loaded: {database_message(exc)}')
                for item in found:
                    item['loaded'] = None if loaded is None else item['initiative_id'] in loaded
            receipt['year_end_initiatives'] = found
        except Exception:
            current_app.logger.exception('Year-end SL5 check failed')
            receipt['warnings'].append('Could not check the file for initiatives with a year-end SL5 Date.')

    # --- Page ---------------------------------------------------------------

    def status(self):
        """Current dashboard totals from PBI."""
        try:
            return {'totals': current_totals(self.target, now_eastern().year)}
        except pyodbc.Error as exc:
            current_app.logger.warning('Wave totals query failed: %s', exc)
            return {'totals_error': f'Could not read the dashboard totals: {database_message(exc)}'}

    def page_context(self, user):
        return {
            'max_age_days': self.settings['max_export_age_days'],
            'can_edit_rules': self.can_edit_rules(user),
            'rules_url': url_for(f'{self.key}.list_special_rules'),
            'rule_codes': RULE_CODES,
            'rule_year_range': YEAR_RANGE,
            'rule_comment_limit': COMMENT_LIMIT,
            'year_end': year_end_settings(),
        }

    def register_routes(self, blueprint, api_prefix):
        routes.register(self, blueprint, api_prefix)

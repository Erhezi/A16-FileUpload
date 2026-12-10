"""
The upload framework: modules.yaml, and a second module beside Wave.

XyzModule below is the smallest real module: a CSV of IDs, loaded with one fake call.
It uses the generic page (upload.html) and no code outside this file, which is the
point: a new upload needs a class and a modules.yaml block, nothing else.
"""
import io
import json
import os

import pytest
import yaml

import app.modules.wave as wave_module
from app import create_app, db
from app.config import MODULES_FILE, load_upload_modules
from app.core import pipeline
from app.core.module import ParsedUpload, UploadError, UploadModule
from app.models import ETLHealth, User, UserRole
from support import PAGE, WAVE, csrf_token, log_rows, module_settings, windows_user

SHARED = {'server': 'shared-server', 'driver': 'Shared Driver', 'trusted_connection': 'yes',
          'user': '', 'password': ''}
XYZ_PAGE = '/xyz-refresh'
XYZ_UPLOAD = '/api/xyz-refresh/upload'
XYZ_STATUS = '/api/xyz-refresh/status'


class XyzModule(UploadModule):
    """A CSV with an 'id' header and one whole number per line."""
    loaded = []      # What load() was given, across the test.
    follow_up = None  # Set to a function to run as after_upload.

    def parse(self, file_name, content, started_at):
        lines = content.decode('utf-8').split()
        if not lines or lines[0] != 'id':
            raise UploadError("The file needs an 'id' header.")
        bad = [line for line in lines[1:] if not line.isdigit()]
        if bad:
            raise UploadError('Some IDs are not whole numbers.', details=bad)
        return ParsedUpload(file_name=file_name, content=content, rows=[int(line) for line in lines[1:]])

    def load(self, parsed, receipt, started_at):
        XyzModule.loaded.append(parsed.rows)
        return {'loaded_ids': parsed.rows}

    def after_upload(self, parsed, receipt):
        if XyzModule.follow_up:
            XyzModule.follow_up(parsed, receipt)


def xyz_settings(**changes):
    settings = {
        'handler': XyzModule,
        'title': 'XYZ Refresh',
        'description': 'Load the XYZ list.',
        'url': 'xyz-refresh',
        'upload_type': 'XYZ',
        'env_prefix': 'XYZ',
        'template': 'upload.html',
        'file_label': 'XYZ file',
        'accept': ['.csv'],
        'refresh_enabled': True,
        'archive_path': 'unused-in-tests',
        'target': {**SHARED, 'server': 'test-server', 'database': 'PBI', 'timeout': 8,
                   'table': 'XYZ.Items', 'staging_table': 'XYZ.Items_stg'},
        'etl_health': {'process_name': 'XYZ Refresh', 'process_id': 'XYZREFRESH_D_DL', 'frequency': 'Daily'},
    }
    settings.update(changes)
    return settings


@pytest.fixture
def extra_modules():
    return {'xyz_refresh': xyz_settings()}


@pytest.fixture
def xyz(app, monkeypatch):
    """Archive copies are recorded, not written. Adds xyzuser (XYZ only) and both (Wave and XYZ)."""
    XyzModule.loaded = []
    XyzModule.follow_up = None
    archived = []

    def fake_save_copy(folder, name, content):
        archived.append(name)
        return f'archive/{name}'
    monkeypatch.setattr(pipeline, 'save_copy', fake_save_copy)
    monkeypatch.setattr(wave_module, 'current_totals', lambda *args: {'realization_year': 2026, 'savings': []})

    xyz_role = UserRole(name='User', module='xyz_refresh')
    wave_role = UserRole.query.filter_by(module=WAVE, name='User').one()
    db.session.add_all([
        xyz_role,
        User(username='xyzuser', full_name='Xi Zed', email='', roles=[xyz_role], is_active=True),
        User(username='both', full_name='Bo Th', email='', roles=[wave_role, xyz_role], is_active=True),
    ])
    db.session.commit()
    return archived


def post_xyz(client, mode, token, content=b'id\n7\n8\n', file_name='items.csv', username='xyzuser'):
    return client.post(
        XYZ_UPLOAD,
        data={'mode': mode, 'csrf_token': token, 'file': (io.BytesIO(content), file_name)},
        content_type='multipart/form-data',
        environ_overrides=windows_user(username),
    )


# --- modules.yaml ---------------------------------------------------------------

def test_modules_file_defines_wave():
    modules = load_upload_modules('production', SHARED)
    wave = modules[WAVE]
    assert wave['handler'] == 'app.modules.wave:WaveModule'
    assert (wave['url'], wave['upload_type'], wave['template']) == ('wave-refresh', 'WAVE', 'wave_refresh.html')
    assert wave['target']['database'] == 'PBI'
    assert wave['target']['staging_table'] == 'SCSSaving.Initiatives_stg'
    assert wave['archive_path'] == r'\\montefiore.org\centralfiles\data\Procurement PMO\dli2\FileUpload\WaveExport'
    assert wave['etl_health'] == {'process_name': 'Wave Refresh', 'process_id': 'WAVEREFRESH_W_DL', 'frequency': 'Weekly'}


def test_blank_connection_values_come_from_the_shared_settings():
    target = load_upload_modules('production', SHARED)[WAVE]['target']
    assert (target['server'], target['driver'], target['trusted_connection']) == (
        'shared-server', 'Shared Driver', 'yes')


def test_any_value_can_be_replaced_by_a_prefixed_variable(monkeypatch):
    monkeypatch.setenv('FILEUPLOAD_WAVE_ARCHIVE_PATH', r'D:\archive')
    monkeypatch.setenv('FILEUPLOAD_WAVE_TARGET_SERVER', 'other-server')
    monkeypatch.setenv('FILEUPLOAD_WAVE_TARGET_PASSWORD', 'secret')       # Not in the file at all.
    monkeypatch.setenv('FILEUPLOAD_WAVE_POWER_BI_LEAD_MINUTES', '20')      # Read as a number.
    monkeypatch.setenv('FILEUPLOAD_WAVE_SPECIAL_RULES_EDITORS', 'a, b')    # Read as a list.
    monkeypatch.setenv('FILEUPLOAD_WAVE_REFRESH_ENABLED', 'false')         # Read as true/false.
    monkeypatch.setenv('WAVE_ARCHIVE_PATH', r'C:\not-ours')                # No prefix: ignored.
    wave = load_upload_modules('production', SHARED)[WAVE]
    assert wave['archive_path'] == r'D:\archive'
    assert (wave['target']['server'], wave['target']['password']) == ('other-server', 'secret')
    assert wave['power_bi']['lead_minutes'] == 20
    assert wave['special_rules_editors'] == ['a', 'b']
    assert wave['refresh_enabled'] is False


def test_development_turns_loading_off_unless_its_variable_says_true(monkeypatch):
    monkeypatch.delenv('FILEUPLOAD_WAVE_REFRESH_ENABLED', raising=False)  # A local .env may set it.
    assert load_upload_modules('development', SHARED)[WAVE]['refresh_enabled'] is False
    monkeypatch.setenv('FILEUPLOAD_WAVE_REFRESH_ENABLED', 'true')
    assert load_upload_modules('development', SHARED)[WAVE]['refresh_enabled'] is True


def test_a_number_setting_refuses_text(monkeypatch):
    monkeypatch.setenv('FILEUPLOAD_WAVE_MAX_EXPORT_AGE_DAYS', 'ten')
    with pytest.raises(ValueError, match='FILEUPLOAD_WAVE_MAX_EXPORT_AGE_DAYS must be a whole number'):
        load_upload_modules('production', SHARED)


def write_modules(tmp_path, blocks):
    path = tmp_path / 'modules.yaml'
    path.write_text(yaml.safe_dump(blocks), encoding='utf-8')
    return str(path)


def test_a_module_missing_a_required_key_stops_loading(tmp_path):
    block = {key: value for key, value in xyz_settings(handler='x:Y').items() if key != 'etl_health'}
    with pytest.raises(ValueError, match='xyz is missing etl_health'):
        load_upload_modules('production', SHARED, write_modules(tmp_path, {'xyz': block}))


@pytest.mark.parametrize('field', ['url', 'upload_type', 'env_prefix'])
def test_two_modules_cannot_share_a_url_upload_type_or_prefix(tmp_path, field):
    first = xyz_settings(handler='x:Y')
    second = xyz_settings(handler='x:Y', url='other', upload_type='OTHER', env_prefix='OTHER')
    second[field] = first[field]
    with pytest.raises(ValueError, match=f'share the same {field}'):
        load_upload_modules('production', SHARED, write_modules(tmp_path, {'one': first, 'two': second}))


@pytest.mark.parametrize('change, message', [
    ({'url': 'XYZ Refresh'}, 'url'),
    ({'upload_type': 'X' * 31}, 'upload_type'),
    ({'target': {**xyz_settings()['target'], 'table': 'Items; DROP TABLE x'}}, 'target.table'),
    ({'target': {**xyz_settings()['target'], 'staging_table': 'Items_stg'}}, 'target.staging_table'),
    ({'etl_health': {'process_name': 'XYZ'}}, 'etl_health.process_id'),
    ({'power_bi': {'first_refresh': '9am'}}, 'power_bi'),
])
def test_unusable_settings_stop_the_app_at_startup(monkeypatch, change, message):
    from app.config import TestingConfig
    monkeypatch.setattr(TestingConfig, 'UPLOAD_MODULES',
                        {**TestingConfig.UPLOAD_MODULES, 'xyz_refresh': xyz_settings(**change)})
    with pytest.raises(ValueError, match=message):
        create_app('testing')


def test_handler_must_be_an_upload_module(monkeypatch):
    from app.config import TestingConfig
    monkeypatch.setattr(TestingConfig, 'UPLOAD_MODULES',
                        {**TestingConfig.UPLOAD_MODULES, 'xyz_refresh': xyz_settings(handler='json:JSONDecoder')})
    with pytest.raises(TypeError, match='not an UploadModule'):
        create_app('testing')


def test_modules_file_is_found_from_any_working_folder():
    assert os.path.isabs(MODULES_FILE) and os.path.exists(MODULES_FILE)


# --- A second module --------------------------------------------------------------

def test_second_module_gets_a_page_api_and_its_own_routes(app):
    rules = {rule.rule: rule.endpoint for rule in app.url_map.iter_rules()}
    assert rules[XYZ_PAGE] == 'xyz_refresh.page'
    assert rules[XYZ_UPLOAD] == 'xyz_refresh.upload'
    assert rules[XYZ_STATUS] == 'xyz_refresh.status'
    assert '/api/xyz-refresh/special-rules' not in rules  # Wave's own routes stay Wave's.


def test_generic_page_renders_for_the_module(client, xyz):
    html = client.get(XYZ_PAGE, environ_overrides=windows_user('xyzuser')).get_data(as_text=True)
    assert '<h2><i class="fas fa-upload"></i> XYZ Refresh</h2>' in html
    assert 'accept=".csv"' in html
    assert 'Loads into <strong>PBI on test-server</strong>' in html
    assert '"/api/xyz-refresh/upload"' in html
    assert 'name="csrf-token"' in html
    assert 'id="pbiEta"' not in html  # No power_bi block, no Power BI box.


def test_each_module_admits_only_its_own_users(client, xyz):
    assert client.get(XYZ_PAGE, environ_overrides=windows_user('uploader')).status_code == 403
    assert client.get(PAGE, environ_overrides=windows_user('xyzuser')).status_code == 403
    assert client.get(XYZ_PAGE, environ_overrides=windows_user('both')).status_code == 200
    assert client.get(PAGE, environ_overrides=windows_user('both')).status_code == 200
    denied = log_rows('ACCESS_DENIED')
    assert [(row.username, row.upload_type) for row in denied] == [('uploader', 'XYZ'), ('xyzuser', 'WAVE')]


def test_refused_page_names_the_module_and_what_the_user_can_use(client, xyz):
    html = client.get(XYZ_PAGE, environ_overrides=windows_user('uploader')).get_data(as_text=True)
    assert 'access to the XYZ Refresh yet' in html
    assert 'You can use:' in html and 'Wave File Refresh' in html
    assert 'subject=XYZ%20Refresh%20Access%20Request' in html


def test_home_lists_every_module_of_a_user_with_several(client, xyz):
    response = client.get('/', environ_overrides=windows_user('both'))
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'Wave File Refresh' in html and 'XYZ Refresh' in html and 'Load the XYZ list.' in html
    assert html.count('class="nav-link') == 2  # The navigation bar offers both.


def test_home_sends_a_one_module_user_straight_there(client, xyz):
    response = client.get('/', environ_overrides=windows_user('xyzuser'))
    assert response.status_code == 302 and response.location.endswith(XYZ_PAGE)


def test_home_refuses_someone_with_no_module(client, xyz):
    response = client.get('/', environ_overrides=windows_user('newperson'))
    assert response.status_code == 403
    assert 'access to the File Upload app yet' in response.get_data(as_text=True)
    row = log_rows('ACCESS_DENIED')[0]
    assert (row.username, row.upload_type, row.role_name) == ('newperson', 'APP', None)


def test_check_file_only_runs_the_shared_flow(client, xyz):
    response = post_xyz(client, 'validate', csrf_token(client, 'xyzuser', XYZ_PAGE))
    assert response.status_code == 200
    assert response.json['status'] == 'validated' and response.json['rows'] == 2
    assert XyzModule.loaded == [] and xyz == []
    row = log_rows('FILE_VALIDATE')[0]
    assert (row.upload_type, row.role_name, row.row_count, row.target_database) == ('XYZ', 'User', 2, 'PBI on test-server')
    assert json.loads(row.detail_json) == {'mode': 'validate', 'database_updated': False}
    assert ETLHealth.query.count() == 0


def test_upload_and_refresh_archives_loads_and_records_the_run(client, xyz):
    response = post_xyz(client, 'refresh', csrf_token(client, 'xyzuser', XYZ_PAGE))
    assert response.status_code == 200
    assert response.json['status'] == 'refreshed'
    assert response.json['loaded_ids'] == [7, 8]
    assert response.json['message'] == 'The file was loaded into the target tables.'
    assert 'power_bi' not in response.json
    assert XyzModule.loaded == [[7, 8]]
    assert len(xyz) == 1 and xyz[0].endswith('_items.csv')
    (run,) = ETLHealth.query.all()
    assert (run.process_name, run.process_id, run.process_frequency) == ('XYZ Refresh', 'XYZREFRESH_D_DL', 'Daily')
    assert (run.target_table_name, run.stg_table_name) == ('[PBI].[XYZ].[Items]', '[PBI].[XYZ].[Items_stg]')
    assert (run.task_status, run.row_count, run.source_file_path) == ('SUCCESS', 2, f'archive/{xyz[0]}')


def test_histories_stay_apart_even_on_the_same_target(client, xyz):
    post_xyz(client, 'refresh', csrf_token(client, 'both', XYZ_PAGE), username='both')
    wave_status = client.get('/api/wave-refresh/status', environ_overrides=windows_user('both'))
    xyz_status = client.get(XYZ_STATUS, environ_overrides=windows_user('both')).json
    assert wave_status.json['history'] == []
    assert [item['file_name'] for item in xyz_status['history']] == ['items.csv']
    assert xyz_status['last_refresh']['started_by'] == 'Bo Th'
    assert 'if_loaded_now' not in xyz_status


def test_file_type_comes_from_accept(client, xyz):
    response = post_xyz(client, 'validate', csrf_token(client, 'xyzuser', XYZ_PAGE), file_name='items.xlsx')
    assert response.status_code == 400
    assert response.json['message'] == 'Upload the XYZ file as .csv.'
    assert log_rows('FILE_VALIDATE')[0].status == 'failed'


def test_module_errors_reach_the_user_with_their_details(client, xyz):
    response = post_xyz(client, 'refresh', csrf_token(client, 'xyzuser', XYZ_PAGE), content=b'id\n7\nx\n')
    assert response.status_code == 400
    assert response.json['details'] == ['x']
    assert XyzModule.loaded == [] and xyz == []
    assert ETLHealth.query.one().task_status == 'FAIL'


def test_loading_switch_is_per_module(app, client, xyz):
    module_settings(app, 'xyz_refresh')['refresh_enabled'] = False
    token = csrf_token(client, 'both', XYZ_PAGE)
    assert post_xyz(client, 'refresh', token, username='both').status_code == 403
    page = client.get(XYZ_PAGE, environ_overrides=windows_user('both')).get_data(as_text=True)
    assert 'Loading is turned off in this environment' in page
    assert client.get(PAGE, environ_overrides=windows_user('both')).get_data(as_text=True).count(
        'Loading is turned off') == 0


def test_one_session_token_serves_every_module(client, xyz):
    token = csrf_token(client, 'both', PAGE)
    assert post_xyz(client, 'validate', token, username='both').status_code == 200


def test_a_failing_follow_up_check_only_warns(client, xyz):
    XyzModule.follow_up = lambda parsed, receipt: 1 / 0
    response = post_xyz(client, 'refresh', csrf_token(client, 'xyzuser', XYZ_PAGE))
    assert response.status_code == 200 and response.json['status'] == 'refreshed'
    assert any('follow-up check' in warning for warning in response.json['warnings'])
    assert log_rows('FILE_REFRESH')[0].status == 'success'


def test_user_roles_are_per_module(xyz):
    both = User.query.filter_by(username='both').one()
    assert [role.module for role in both.roles] == [WAVE, 'xyz_refresh']
    assert both.role_for('xyz_refresh').name == 'User'
    assert both.role_for('nothing') is None

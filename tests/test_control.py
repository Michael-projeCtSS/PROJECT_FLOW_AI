import re
import sqlite3
from datetime import date

import pytest

from test_web import PASSWORD, csrf_of, login, make_client  # shared web test helpers (same tests/ directory)
from project_flow import core, demo
from project_flow.store import connect, ingest_project
from project_flow.web import auth
from project_flow.web.demo_setup import prepare_demo


@pytest.fixture
def ws(tmp_path):
    return prepare_demo(tmp_path, password=PASSWORD)


def client_for(ws, username, password=PASSWORD):
    client = make_client(ws)
    assert login(client, username, password).status_code == 303
    return client


def csrf(client, url='/admin'):
    return re.search(r'name="csrf" value="([^"]+)"', client.get(url).text).group(1)


def user_id(ws, username):
    conn = sqlite3.connect(ws['auth_db'])
    try:
        return conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()[0]
    finally:
        conn.close()


def audit_rows(ws, action=None):
    conn = sqlite3.connect(ws['auth_db'])
    try:
        sql = 'SELECT action, actor, target, old_json, new_json, result FROM audit_log'
        return conn.execute(sql + (' WHERE action = ?' if action else ''), (action,) if action else ()).fetchall()
    finally:
        conn.close()


# --- migrations / single source of truth ---

def test_pre_control_auth_database_migrates_without_losing_users(tmp_path):
    path = tmp_path / 'old.sqlite'
    raw = sqlite3.connect(path)
    raw.executescript(auth.SCHEMA)  # P04 layout, unversioned
    raw.execute("INSERT INTO users (username, display_name, password_hash, system_role) VALUES ('old', 'Old', ?, 'USER')",
                (auth.hash_password(PASSWORD),))
    raw.commit()
    raw.close()
    conn = auth.connect(path)
    assert conn.execute('PRAGMA user_version').fetchone()[0] == 23  # v1..v17 + v18 operators (PF-002) + v19 mail ingress (PF-003) + v20 duties (A01) + v21 status order (A02) + v22 workspace (Sprint 09) + v23 organisation (Sprint 10)
    assert conn.execute('SELECT count(*) FROM mapping_templates').fetchone()[0] == 0
    assert conn.execute("SELECT username, must_change_password FROM users").fetchall() == [('old', 0)]
    assert auth.authenticate(conn, 'old', PASSWORD) is not None
    conn.close()


def test_registry_is_migrated_once_and_served_from_control_db(ws):
    before = (ws['root'] / 'registry.json').read_bytes()
    make_client(ws)
    assert (ws['root'] / 'registry.json').read_bytes() == before  # legacy file untouched
    entry = core.registered(ws['root'], 'DEMO-C')[0]
    assert entry['workbook'] == demo.SOURCE and entry['workflow']['coordinator'] == 'PROJECT_MANAGER'
    assert [r[0] for r in audit_rows(ws, 'REGISTRY_MIGRATED')] == ['REGISTRY_MIGRATED']
    make_client(ws)
    assert len(audit_rows(ws, 'REGISTRY_MIGRATED')) == 1


# --- authorisation ---

def test_admin_views_require_admin_and_denials_are_audited(ws):
    admin = client_for(ws, 'admin')
    for url in ('/admin', '/admin/users', '/admin/organization', '/admin/projects', '/admin/projects/new', '/admin/audit',
                f"/admin/users/{user_id(ws, 'automatyk')}", '/admin/projects/DEMO-C'):
        page = admin.get(url)
        assert page.status_code == 200 and 'scrypt$' not in page.text, url
    pm = client_for(ws, 'kierownik')
    for url in ('/admin', '/admin/users', '/admin/audit'):
        assert pm.get(url).status_code == 403
    assert pm.post(f"/admin/users/{user_id(ws, 'kierownik')}", data={'csrf': csrf_of(pm), 'action': 'update',
                   'display_name': 'X', 'system_role': 'ADMIN'}).status_code == 403  # no self-escalation
    assert any(r[0] == 'ADMIN_ACCESS_DENIED' and r[1] == 'kierownik' and r[5] == 'DENIED' for r in audit_rows(ws))
    assert admin.post('/admin/users', data={'csrf': 'forged', 'username': 'x1', 'display_name': 'X'}).status_code == 403


# --- user manager ---

def test_new_user_gets_one_time_password_and_must_change_it(ws):
    admin = client_for(ws, 'admin')
    page = admin.post('/admin/users', data={'csrf': csrf(admin), 'username': 'nowy.monter', 'display_name': 'Nowy monter',
                                            'system_role': 'USER'}).text
    temporary = re.search(r'jednorazowo\): <code>([^<]+)</code>', page).group(1)
    assert temporary not in admin.get('/admin/users').text
    assert all(temporary not in str(row) for row in audit_rows(ws))
    user = make_client(ws)
    assert login(user, 'nowy.monter', temporary).status_code == 303
    assert user.get('/settings').headers['location'] == '/account/password'
    token = re.search(r'name="csrf" value="([^"]+)"', user.get('/account/password').text).group(1)
    assert user.post('/account/password', data={'csrf': token, 'current': temporary, 'new': 'short', 'confirm': 'short'}).status_code == 400
    assert user.post('/account/password', data={'csrf': token, 'current': temporary, 'new': PASSWORD + 'x',
                                                'confirm': PASSWORD + 'x'}).status_code == 303
    assert user.get('/settings').status_code == 200


def test_deactivation_ends_sessions_and_last_admin_is_protected(ws):
    admin = client_for(ws, 'admin')
    auto = client_for(ws, 'automatyk')
    assert auto.get('/p/DEMO-C/dashboard').status_code == 200
    admin.post(f"/admin/users/{user_id(ws, 'automatyk')}", data={'csrf': csrf(admin), 'action': 'deactivate'})
    assert auto.get('/p/DEMO-C/dashboard').status_code == 303
    r = admin.post(f"/admin/users/{user_id(ws, 'admin')}", data={'csrf': csrf(admin), 'action': 'deactivate'})
    assert r.status_code == 400 and 'ostatniego aktywnego administratora' in r.text
    r = admin.post(f"/admin/users/{user_id(ws, 'admin')}", data={'csrf': csrf(admin), 'action': 'update',
                                                                 'display_name': 'Admin', 'system_role': 'USER'})
    assert r.status_code == 400


def test_access_changes_apply_to_existing_sessions(ws):
    admin = client_for(ws, 'admin')
    auto = client_for(ws, 'automatyk')
    uid = user_id(ws, 'automatyk')
    assert auto.get('/p/DEMO-A/dashboard').status_code == 403
    admin.post(f'/admin/users/{uid}', data={'csrf': csrf(admin), 'action': 'grant', 'project_id': 'DEMO-A', 'role': 'AUTOMATION_ENGINEERING'})
    assert auto.get('/p/DEMO-A/dashboard').status_code == 200
    admin.post(f'/admin/users/{uid}', data={'csrf': csrf(admin), 'action': 'revoke', 'project_id': 'DEMO-C'})
    assert auto.get('/p/DEMO-C/dashboard').status_code == 403
    assert {r[0] for r in audit_rows(ws)} >= {'PROJECT_ACCESS_GRANTED', 'PROJECT_ACCESS_REVOKED'}


def test_password_reset_invalidates_old_password_and_sessions(ws):
    admin = client_for(ws, 'admin')
    auto = client_for(ws, 'automatyk')
    page = admin.post(f"/admin/users/{user_id(ws, 'automatyk')}", data={'csrf': csrf(admin), 'action': 'reset'}).text
    assert 'jednorazowo' in page
    assert auto.get('/p/DEMO-C/dashboard').status_code == 303
    assert login(make_client(ws), 'automatyk').status_code == 401


# --- project manager ---

def project_form(admin, **overrides):
    base = {'csrf': csrf(admin, '/admin/projects/new'), 'project_id': 'DEMO-D', 'name': 'Projekt demonstracyjny D',
            'status': 'PLANNED', 'planned_start': '2026-12-01', 'planned_end': '2027-03-31',
            'departments': ['1', '2', '3'], 'source_path': 'projects/DEMO-D/harmonogram.xlsx',
            'manager_user_id': str(user_id_from(admin, 'kierownik'))}
    base.update(overrides)
    return base


def user_id_from(_client, username):
    return _USER_IDS[username]


_USER_IDS: dict = {}


def test_project_wizard_validation_lifecycle_and_archive(ws):
    _USER_IDS['kierownik'] = user_id(ws, 'kierownik')
    admin = client_for(ws, 'admin')
    for bad, message in (({'source_path': '../secret.xlsx'}, 'katalogu projects/'), ({'project_id': 'demo d'}, 'Kod projektu'),
                         ({'project_id': 'DEMO-C'}, 'już istnieje'), ({'departments': []}, 'co najmniej jeden'),
                         ({'planned_end': '2026-01-01'}, 'wcześniejszy')):
        r = admin.post('/admin/projects', data=project_form(admin, **bad))
        assert r.status_code == 400 and message in r.text, bad
    r = admin.post('/admin/projects', data=project_form(admin))
    assert r.status_code == 303 and r.headers['location'] == '/admin/projects/DEMO-D'
    assert 'DEMO-D' in admin.get('/admin/projects').text
    assert core.registered(ws['root'], 'DEMO-D')[0]['workbook'] == 'projects/DEMO-D/harmonogram.xlsx'
    pm = client_for(ws, 'kierownik')
    assert 'DEMO-D' in pm.get('/projects').text  # manager assigned by the wizard
    assert admin.post('/admin/projects/DEMO-D/status', data={'csrf': csrf(admin), 'status': 'COMPLETED'}).status_code == 400
    assert admin.post('/admin/projects/DEMO-D/status', data={'csrf': csrf(admin), 'status': 'ACTIVE'}).status_code == 200
    assert admin.post('/admin/projects/DEMO-D/status', data={'csrf': csrf(admin), 'status': 'ARCHIVED'}).status_code == 200
    assert core.registered(ws['root'], 'DEMO-D') == [] and 'DEMO-D' not in pm.get('/projects').text
    assert 'ARCHIVED' in admin.get('/admin/projects').text  # archived, not deleted
    actions = [r[0] for r in audit_rows(ws)]
    assert 'PROJECT_CREATED' in actions and 'PROJECT_ARCHIVED' in actions


def test_departments_are_configurable_and_audited(ws):
    admin = client_for(ws, 'admin')
    page = admin.get('/admin/organization').text
    for name in ('Kierownictwo projektu', 'Elektryka', 'Automatyka', 'AKPiA', 'Zaopatrzenie', 'Magazyn', 'Montaż', 'Rozruch'):
        assert name in page
    r = admin.post('/admin/organization', data={'csrf': csrf(admin), 'action': 'department', 'name': 'Serwis', 'role': 'COMMISSIONING'})
    assert r.status_code == 200 and 'Serwis' in r.text
    assert admin.post('/admin/organization', data={'csrf': csrf(admin), 'action': 'department', 'name': 'Serwis',
                                                   'role': 'COMMISSIONING'}).status_code == 400
    assert admin.post('/admin/organization', data={'csrf': csrf(admin), 'action': 'department', 'name': 'X', 'role': 'CEO'}).status_code == 400
    assert 'DEPARTMENT_CREATED' in [r[0] for r in audit_rows(ws)]


# --- organisation dashboard & audit centre ---

def test_organization_dashboard_only_managed_projects_and_no_false_zeros(ws):
    (ws['root'] / 'projects' / 'DEMO-A.xlsx').unlink()
    conn = connect(ws['data_db'])
    ingest_project(conn, ws['root'], 'DEMO-A', date(2026, 11, 28), demo.REPORT_NOW)
    conn.close()
    pm = client_for(ws, 'kierownik')
    page = pm.get('/organization').text
    assert 'DEMO-C' in page and 'DEMO-A' in page and 'brak danych' in page and 'Część projektów nie ma aktualnych danych' in page
    assert client_for(ws, 'automatyk').get('/organization').status_code == 403
    assert client_for(ws, 'admin').get('/organization').status_code == 403  # technical admin: no project content


def test_audit_center_filters(ws):
    admin = client_for(ws, 'admin')
    admin.post('/admin/organization', data={'csrf': csrf(admin), 'action': 'rename', 'name': 'Biuro projektowe (demo)'})
    page = admin.get('/admin/audit?action=ORGANIZATION_RENAMED').text
    assert 'ORGANIZATION_RENAMED' in page and 'Biuro projektowe (demo)' in page and 'REGISTRY_MIGRATED</td>' not in page
    assert '<td>ORGANIZATION_RENAMED</td>' not in admin.get('/admin/audit?actor=nobody').text
    assert '<td>ORGANIZATION_RENAMED</td>' in page
    with pytest.raises(sqlite3.IntegrityError):
        raw = sqlite3.connect(ws['auth_db'])
        try:
            raw.execute('DELETE FROM audit_log')
        finally:
            raw.close()

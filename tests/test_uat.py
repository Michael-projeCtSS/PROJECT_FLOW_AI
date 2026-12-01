"""Sprint 08 / ETAP C: user acceptance test of the synthetic plant project ZK-L3 THROUGH THE WEB FORMS (HTTP, CSRF,
sessions — exactly what a browser submits), in a persistent LOCAL environment, from the perspective of every role:
administrator, project manager, electrical, automation, instrumentation (AKPiA), purchasing, assembly, commissioning.
External events that have no form by design (a user saving a workbook in Excel, a message arriving from the mail
provider) are simulated as file writes / provider delivery. Results are recorded in UAT.md."""
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from test_connect_web import run_wizard
from project_flow import mailcenter, ops, uat_project
from project_flow.web import auth
from project_flow.web.app import WebConfig, create_app

PID = uat_project.PROJECT
ADMIN_PASSWORD = 'Admin-UAT-Haslo-2026'
USER_PASSWORD = 'Uzytkownik-UAT-2026'
OPERATOR = 'uat-operator'  # data operator of ZK-L3 (PF-002)


def csrf(page: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', page).group(1)


class Browser:
    def __init__(self, app):
        self.c = TestClient(app, base_url='http://127.0.0.1')

    def login(self, username, password):
        page = self.c.get('/login').text
        r = self.c.post('/login', data={'csrf': re.search(r'name="csrf" value="([^"]+)"', page).group(1), 'username': username,
                                        'password': password}, follow_redirects=False)
        assert r.status_code == 303, r.text[:300]
        return r

    def get(self, url):
        return self.c.get(url)

    def post(self, url, data, page_url=None, **kw):
        token = csrf(self.c.get(page_url or url).text)
        return self.c.post(url, data={'csrf': token, **data}, **kw)


@pytest.fixture(scope='module')
def plant(tmp_path_factory):
    """Administrator part of the UAT, all through forms: first run, users, project, roles, seven sources via the import
    wizard, relations, refresh. Returns the app, the home and logged-in browsers per role."""
    keep = os.environ.get('PROJECT_FLOW_AI_UAT_HOME')  # optional: keep the prepared environment for a manual/browser UAT
    lay, _ = ops.prepare(Path(keep) if keep else tmp_path_factory.mktemp('uat') / 'home', 'LOCAL')
    uat_project.write_files(lay.root)
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, mode='LOCAL', home=lay.home, setup_token='uat-kod'))
    admin = Browser(app)
    assert admin.get('/').status_code == 200 and 'Pierwsze uruchomienie' in admin.get('/setup').text  # redirected to the wizard
    r = admin.c.post('/setup', data={'token': 'uat-kod', 'organization': 'Zakład Kompresorów (syntetyczny)', 'username': 'admin',
                                     'display_name': 'Administrator UAT', 'password': ADMIN_PASSWORD, 'confirm': ADMIN_PASSWORD},
                     follow_redirects=False)
    assert r.status_code == 303
    admin.login('admin', ADMIN_PASSWORD)
    conn = auth.connect(lay.auth_db)
    depts = dict(conn.execute('SELECT name, id FROM departments').fetchall())
    temporary = {}
    for username, (display, dept, _) in uat_project.USERS.items():
        page = admin.post('/admin/users', {'username': username, 'display_name': display, 'system_role': 'USER', 'department_id': str(depts[dept])}).text
        temporary[username] = re.search(r'Hasło tymczasowe \(pokazywane jednorazowo\): <code>([^<]+)</code>', page).group(1)
    uid = dict(conn.execute('SELECT username, id FROM users').fetchall())
    r = admin.post('/admin/projects', {'project_id': PID, 'name': uat_project.NAME, 'customer': 'Klient syntetyczny', 'status': 'ACTIVE',
                                       'manager_user_id': str(uid['uat-kierownik']), 'planned_start': '2026-11-02', 'planned_end': '2026-12-31',
                                       'source_path': uat_project.PRIMARY, 'departments': [str(depts[d]) for d in sorted({u[1] for u in uat_project.USERS.values()})]},
                   page_url='/admin/projects/new', follow_redirects=False)
    assert r.status_code == 303, r.text[:500]
    for username, (_, _, role) in uat_project.USERS.items():
        r = admin.post(f"/admin/users/{uid[username]}", {'action': 'grant', 'project_id': PID, 'role': role})
        assert r.status_code == 200 and 'Zmieniono dostęp' in r.text
    # PF-002: the source content (import wizard) is handled by a data operator designated by ANOTHER administrator
    created = admin.post('/admin/users', {'username': OPERATOR, 'display_name': 'Operator danych L3', 'system_role': 'ADMIN',
                                          'department_id': str(depts['Kierownictwo projektu'])}).text
    op_temporary = re.search(r'Hasło tymczasowe \(pokazywane jednorazowo\): <code>([^<]+)</code>', created).group(1)
    op_id = conn.execute('SELECT id FROM users WHERE username = ?', (OPERATOR,)).fetchone()[0]
    r = admin.post(f'/admin/users/{op_id}', {'action': 'operator_on', 'project_id': PID})
    assert r.status_code == 200 and 'operatora danych' in r.text
    operator = Browser(app)
    operator.login(OPERATOR, op_temporary)
    r = operator.post('/account/password', {'current': op_temporary, 'new': ADMIN_PASSWORD, 'confirm': ADMIN_PASSWORD}, follow_redirects=False)
    assert r.status_code in (200, 303), r.text[:300]
    sids = {}
    for key, spec in uat_project.WORKBOOKS.items():
        r = admin.post('/admin/sources', {'project_id': PID, 'type': spec['type'], 'name': spec['name'], 'owner': spec['owner'], 'path': spec['path'],
                                          'priority': '100', 'location_kind': 'LOCAL', 'refresh_minutes': '0'}, page_url=f'/admin/sources?project={PID}',
                       follow_redirects=False)
        assert r.status_code == 303, r.text[:500]
        sids[key] = r.headers['location'].rsplit('/', 1)[1].replace('%3A', ':')
        token = csrf(operator.get(f'/admin/sources?project={PID}').text)
        run_wizard(operator.c, token, sids[key], uat_project.workbook_bytes(spec), spec['sheet'], spec['config'])
        assert f"wersja v1 · arkusz „{spec['sheet']}”" in admin.get(f"/admin/sources/{sids[key]}").text  # mapping approved in step 10
    for rel in uat_project.RELATIONS:
        r = admin.post(f'/admin/projects/{PID}/relations', {'name': rel['name'], 'cardinality': rel['cardinality'], 'from_source': sids[rel['from']],
                                                           'from_field': rel['from_field'], 'to_source': sids[rel['to']], 'to_field': rel['to_field']},
                       page_url=f'/admin/sources?project={PID}')
        assert r.status_code == 200 and rel['name'] in r.text
    r = admin.post(f'/admin/projects/{PID}/refresh', {}, page_url=f'/admin/sources?project={PID}')
    assert 'Odświeżono' in r.text
    users = {}
    for username in uat_project.USERS:
        b = Browser(app)
        b.login(username, temporary[username])
        assert b.get('/').status_code in (200, 303)
        r = b.post('/account/password', {'current': temporary[username], 'new': USER_PASSWORD, 'confirm': USER_PASSWORD}, follow_redirects=False)
        assert r.status_code in (200, 303), r.text[:300]
        users[username] = b
    conn.close()
    return {'app': app, 'lay': lay, 'admin': admin, 'operator': operator, 'users': users, 'sids': sids}


def page(plant, user, view):
    r = plant['users'][user].get(f'/p/{PID}/{view}')
    assert r.status_code == 200, (user, view, r.status_code)
    return r.text


def test_uat_01_administrator_setup_and_sources(plant):
    admin = plant['admin']
    sources = admin.get(f'/admin/sources?project={PID}').text
    for spec in uat_project.WORKBOOKS.values():
        assert spec['name'] in sources
    assert 'Urządzenie → testy FAT/SAT' in sources and 'Urządzenie → zmiany' in sources
    states = dict(re.findall(r'id="state-([a-z]+)">([^<]+)<', admin.get('/admin/integrations').text))
    assert states['excel'] == 'ostatni odczyt poprawny' and states['ai'] == 'tryb lokalny (bez modelu)' and 'połączona' not in states.values()
    assert 'LOCAL' in admin.get('/admin/operations').text


def test_uat_02_project_manager_overview(plant):
    dash = page(plant, 'uat-kierownik', 'dashboard')
    assert 'ZK-AS-01' in dash or 'Montaż' in dash
    for view in ('project', 'flow', 'documents', 'cards', 'reports', 'history', 'notifications', 'reminders'):
        page(plant, 'uat-kierownik', view)
    answer = plant['users']['uat-kierownik'].post(f'/p/{PID}/assistant', {'question': 'Co blokuje montaż?'}, follow_redirects=True).text
    assert 'Źródła informacji' in answer and 'ZK-AS-01' in answer


def test_uat_03_electrical_publishes_and_automation_confirms_the_handoff(plant):
    assert 'ZK-EL-01' in page(plant, 'uat-elektryk', 'my-tasks')
    assert 'E-101' in page(plant, 'uat-elektryk', 'documents')
    uat_project.write_files(plant['lay'].root, electrical_done=True, doc_revision='B')  # the engineer saves the workbooks in Excel
    r = plant['admin'].post(f'/admin/projects/{PID}/refresh', {}, page_url=f'/admin/sources?project={PID}')  # also runs case maintenance
    assert 'Harmonogram' in r.text and 'NEW' in r.text
    approvals = plant['users']['uat-automatyk'].get('/approvals').text
    key = re.search(r'/approvals/(AC-\d+)', approvals).group(1)
    case = plant['users']['uat-automatyk'].get(f'/approvals/{key}').text
    version, binding = re.search(r'name="version" value="(\d+)"', case).group(1), re.search(r'name="binding_hash" value="([^"]+)"', case).group(1)
    r = plant['users']['uat-automatyk'].post(f'/approvals/{key}/decide', {'action': 'APPROVE', 'version': version, 'binding_hash': binding},
                                             page_url=f'/approvals/{key}', follow_redirects=True)
    assert r.status_code == 200 and ('Zatwierdzon' in r.text or 'APPROVED' in r.text)
    assert 'ZK-AU-01' in page(plant, 'uat-automatyk', 'my-tasks')


def test_uat_04_instrumentation_sees_instruments_and_tests(plant):
    cards = page(plant, 'uat-akpia', 'cards')
    assert 'PT-1201' in cards and 'AI-1201' in cards
    assert 'ZK-AK-01' in page(plant, 'uat-akpia', 'my-tasks')


def test_uat_05_purchasing_delay_becomes_an_assembly_risk(plant):
    assert 'ZK-PU-01' in page(plant, 'uat-zakupy', 'my-tasks')
    uat_project.write_files(plant['lay'].root, electrical_done=True, doc_revision='B', eta_falownik='15.12.2026')  # delivery moved
    plant['admin'].post(f'/admin/projects/{PID}/refresh', {}, page_url=f'/admin/sources?project={PID}')
    montaz = page(plant, 'uat-montaz', 'my-tasks')
    row = re.search(r'<tr id="task-ZK-AS-01".*?</tr>', montaz, re.S)  # PF-011: the readiness itself, not only presence
    assert row and 'data-value="AT_RISK"' in row.group(0) and 'Zagrożone' in row.group(0)
    answer = plant['users']['uat-kierownik'].post(f'/p/{PID}/assistant', {'question': 'Jakich materiałów brakuje?'}, follow_redirects=True).text
    assert '007101' in answer


def test_uat_06_commissioning_sees_fat_sat_tests_on_device_cards(plant):
    cards = page(plant, 'uat-rozruch', 'cards')
    assert 'T-FAT-01' in cards and 'T-SAT-01' in cards
    assert 'ZK-CO-01' in page(plant, 'uat-rozruch', 'my-tasks')


def test_uat_07_client_message_draft_and_approval(plant):
    admin = plant['admin']
    conn = auth.connect(plant['lay'].auth_db)
    from project_flow import control
    control.set_authorized_senders(conn, {'id': None, 'username': 'admin', 'system_role': 'ADMIN'}, PID, [uat_project.CLIENT])
    mailcenter.receive(conn, {'message_key': 'SYN-UAT-001', 'sender': uat_project.CLIENT, 'subject': f'[{PID}] status montażu', 'language': 'pl',
                              # complete result of the (mock) trusted receiving server — PF-003 refuses incomplete ones
                              'auth': 'mx.example.com; spf=pass smtp.mailfrom=example.com; dkim=pass header.d=example.com; dmarc=pass header.from=example.com',
                              'body': 'Dzień dobry, proszę o status montażu linii L3.'},
                       datetime.now(timezone.utc))  # delivered by the mail provider (no form by design)
    conn.close()
    pm = plant['users']['uat-kierownik']
    inbox = pm.get('/mail-center').text
    assert 'SYN-UAT-001' in inbox
    message = pm.get('/mail-center/SYN-UAT-001').text
    assert 'uwierzytelniony' in message and 'Wyślij' not in message
    r = pm.post('/mail-center/SYN-UAT-001/draft', {}, page_url='/mail-center/SYN-UAT-001', follow_redirects=False)
    assert r.status_code == 303 and '/approvals/AC-' in r.headers['location']
    key = r.headers['location'].rsplit('/', 1)[1]
    case = pm.get(f'/approvals/{key}').text
    version, binding = re.search(r'name="version" value="(\d+)"', case).group(1), re.search(r'name="binding_hash" value="([^"]+)"', case).group(1)
    r = pm.post(f'/approvals/{key}/decide', {'action': 'APPROVE', 'version': version, 'binding_hash': binding}, page_url=f'/approvals/{key}',
                follow_redirects=True)
    assert r.status_code == 200 and re.search(r'Zatwierdzon|APPROVED', r.text)
    assert 'nie wysłano' in pm.get('/mail-center/SYN-UAT-001').text  # approved, never sent
    assert admin.get('/admin/integrations').status_code == 200


def test_uat_08_role_isolation(plant):
    montaz, elektryk = plant['users']['uat-montaz'], plant['users']['uat-elektryk']
    assert montaz.get('/admin').status_code == 403 and montaz.get('/admin/integrations').status_code == 403
    assert elektryk.get('/mail-center').status_code == 403
    assert montaz.get('/p/DEMO-A/dashboard').status_code in (403, 404)

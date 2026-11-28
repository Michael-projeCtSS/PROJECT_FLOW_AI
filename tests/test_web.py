import re
import secrets
import sqlite3
from datetime import date

import pytest
from starlette.testclient import TestClient

from project_flow import demo
from project_flow.store import connect, ingest_project
from project_flow.web.__main__ import build_parser
from project_flow.web.app import WebConfig, create_app
from project_flow.web.demo_setup import prepare_demo

PASSWORD = secrets.token_urlsafe(12)  # generated per test run, never a default
VIEWS = ('dashboard', 'project', 'my-tasks', 'flow', 'documents', 'notifications', 'reports', 'history')


@pytest.fixture(scope='module')
def workspace(tmp_path_factory):
    return prepare_demo(tmp_path_factory.mktemp('web'), password=PASSWORD)


def make_client(ws, **overrides):
    cfg = WebConfig(data_db=ws['data_db'], auth_db=ws['auth_db'], root=ws['root'], clock=lambda: demo.REPORT_NOW,
                    allowed_hosts=('testserver',), demo=True, **overrides)
    return TestClient(create_app(cfg), follow_redirects=False)


def login(client, username, password=PASSWORD):
    page = client.get('/login')
    token = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    return client.post('/login', data={'username': username, 'password': password, 'csrf': token})


@pytest.fixture
def as_user(workspace):
    def _make(username):
        client = make_client(workspace)
        assert login(client, username).status_code == 303
        return client
    return _make


def csrf_of(client, url='/p/DEMO-C/dashboard'):
    return re.search(r'name="csrf" value="([^"]+)"', client.get(url).text).group(1)


# --- authentication ---

def test_pages_require_login(workspace):
    client = make_client(workspace)
    for url in ('/', '/projects', '/p/DEMO-C/dashboard', '/settings', '/search?q=C-'):
        r = client.get(url)
        assert r.status_code == 303 and r.headers['location'] == '/login', url
    assert client.get('/api/p/DEMO-C/flow').status_code == 401


def test_login_csrf_wrong_password_and_session_cookie(workspace):
    client = make_client(workspace)
    assert client.post('/login', data={'username': 'kierownik', 'password': PASSWORD, 'csrf': 'forged'}).status_code == 403
    bad = login(client, 'kierownik', 'not-the-password')
    assert bad.status_code == 401 and 'Nieprawidłowy login lub hasło' in bad.text
    ok = login(client, 'kierownik')
    cookie = ok.headers['set-cookie']
    assert ok.status_code == 303 and 'pf_session=' in cookie and 'HttpOnly' in cookie and 'SameSite=strict' in cookie.replace('Strict', 'strict')
    assert client.get('/').headers['location'] == '/p/DEMO-A/dashboard' or client.get('/').status_code == 303


def test_passwords_are_stored_only_as_scrypt_hashes(workspace):
    conn = sqlite3.connect(workspace['auth_db'])
    hashes = [h for (h,) in conn.execute('SELECT password_hash FROM users')]
    conn.close()
    assert hashes and all(h.startswith('scrypt$') and PASSWORD not in h for h in hashes)
    assert PASSWORD not in workspace['auth_db'].read_bytes().decode('latin-1')


def test_logout_requires_csrf_and_ends_session(as_user):
    client = as_user('automatyk')
    assert client.post('/logout', data={'csrf': 'forged'}).status_code == 403
    assert client.post('/logout', data={'csrf': csrf_of(client)}).status_code == 303
    assert client.get('/p/DEMO-C/dashboard').status_code == 303


def test_tampered_session_cookie_is_rejected(workspace):
    client = make_client(workspace)
    client.cookies.set('pf_session', 'x' * 43)
    assert client.get('/p/DEMO-C/dashboard').status_code == 303


# --- views ---

@pytest.mark.parametrize('username', ['kierownik', 'automatyk', 'zakupy', 'monter'])
def test_all_views_render_for_assigned_users(as_user, username):
    client = as_user(username)
    for view in VIEWS:
        r = client.get(f'/p/DEMO-C/{view}')
        assert r.status_code == 200 and 'ProjectFlow AI' in r.text, (username, view)
    for url in ('/projects', '/settings', '/mail-center', '/approvals', '/search?q=C-AU'):
        assert client.get(url).status_code == 200, url


def test_role_based_dashboards(as_user):
    pm = as_user('kierownik').get('/p/DEMO-C/dashboard').text
    assert 'Decyzje do podjęcia' in pm and 'C-WH-01' in pm and 'Braki materiałowe' in pm
    auto = as_user('automatyk').get('/p/DEMO-C/dashboard').text
    assert 'Moje otwarte zadania' in auto and 'C-AU-01' in auto and 'Decyzje do podjęcia' not in auto
    purch = as_user('zakupy').get('/p/DEMO-C/dashboard').text
    assert 'Materiały' in purch and 'M-01' in purch
    assembly = as_user('monter').get('/p/DEMO-C/dashboard').text
    assert 'Brakujące lub niepotwierdzone dokumenty' in assembly and 'H-02' in assembly


def test_department_user_does_not_see_unrelated_tasks(as_user):
    page = as_user('automatyk').get('/p/DEMO-C/project').text
    assert 'C-AU-01' in page and 'C-EL-01' in page  # own task and its predecessor
    assert 'C-WH-01' not in page and 'C-PM-01' not in page


# --- authorization / IDOR ---

def test_other_project_is_forbidden(as_user):
    client = as_user('automatyk')
    for view in VIEWS:
        assert client.get(f'/p/DEMO-A/{view}').status_code == 403, view
    assert client.get('/api/p/DEMO-A/flow').status_code == 403
    assert client.get('/p/NOPE/dashboard').status_code == 403  # unknown projects are not enumerable
    assert client.get('/switch?project=DEMO-A').status_code == 403


def test_role_cannot_be_changed_through_url_parameters(as_user):
    client = as_user('automatyk')
    page = client.get('/p/DEMO-C/dashboard?role=PROJECT_MANAGER&user_id=1').text
    assert 'Decyzje do podjęcia' not in page and 'Moje otwarte zadania' in page
    assert client.get('/p/DEMO-C/reports?type=daily').status_code == 403
    assert client.get('/p/DEMO-C/reports?type=department&role=PURCHASING').status_code == 403
    assert client.get('/p/DEMO-C/reports?type=external').status_code == 403
    own = client.get('/p/DEMO-C/reports?type=department')
    assert own.status_code == 200 and 'AUTOMATION_ENGINEERING' in own.text


def test_admin_sees_system_settings_but_no_project_data(as_user):
    client = as_user('admin')
    settings = client.get('/settings').text
    assert 'Konfiguracja systemu' in settings and '127.0.0.1' in settings
    assert client.get('/p/DEMO-C/dashboard').status_code == 403


def test_search_respects_acl(as_user):
    auto = as_user('automatyk').get('/search?q=A-00').text
    assert 'DEMO-A' not in auto
    pm = as_user('kierownik').get('/search?q=A-00').text
    assert 'A-001' in pm


def test_flow_api_comes_from_backend_state(as_user):
    data = as_user('kierownik').get('/api/p/DEMO-C/flow').json()
    nodes = {n['id'] for n in data['nodes']}
    assert {'Elektryka', 'Automatyka', 'Montaż', 'Zaopatrzenie', 'Magazyn'} <= nodes
    handoffs = {e['id']: e['status'] for e in data['edges'] if e['kind'] == 'handoff'}
    assert handoffs['handoff:H-01'] == 'READY' and handoffs['handoff:H-03'] == 'ACCEPTED'
    auto = as_user('automatyk').get('/api/p/DEMO-C/flow').json()
    assert [e['id'] for e in auto['waits_on']] and all(e['target'] == 'Automatyka' for e in auto['waits_on'])


# --- data safety ---

def test_unavailable_source_is_shown_without_stale_data(tmp_path):
    ws = prepare_demo(tmp_path, password=PASSWORD)
    (ws['root'] / demo.SOURCE).unlink()
    conn = connect(ws['data_db'])
    ingest_project(conn, ws['root'], demo.PROJECT, date(2026, 11, 28), demo.REPORT_NOW)
    conn.close()
    client = make_client(ws)
    login(client, 'kierownik')
    page = client.get('/p/DEMO-C/dashboard').text
    assert 'Źródło danych niedostępne' in page and 'C-WH-01' not in page


def test_excel_content_is_escaped(tmp_path):
    ws = prepare_demo(tmp_path, password=PASSWORD)
    data = demo.base_data()
    data['Tasks'][5][2] = '<script>alert(1)</script><img src=x onerror=alert(2)>'
    demo.write_workbook(ws['root'] / demo.SOURCE, data)
    conn = connect(ws['data_db'])
    ingest_project(conn, ws['root'], demo.PROJECT, date(2026, 11, 28), demo.REPORT_NOW)
    conn.close()
    client = make_client(ws)
    login(client, 'automatyk')
    for view in ('dashboard', 'project', 'my-tasks'):
        page = client.get(f'/p/DEMO-C/{view}').text
        assert '<script>alert' not in page and '<img src=x' not in page and '&lt;script&gt;' in page, view


def test_no_message_can_be_sent(as_user, workspace):
    client = as_user('kierownik')
    token = csrf_of(client)
    for url in ('/p/DEMO-C/notifications/send', '/send', '/api/send', '/p/DEMO-C/notifications'):
        assert client.post(url, data={'csrf': token}).status_code in (404, 405), url
    app_paths = [r.path for r in create_app(WebConfig(data_db=workspace['data_db'], auth_db=workspace['auth_db'],
                                                      root=workspace['root'])).routes]
    assert not any('send' in p or 'approve' in p for p in app_paths)
    page = client.get('/p/DEMO-C/notifications').text
    assert 'Zaplanowane (bez wysyłki)' in page


def test_security_headers_and_static_boundaries(as_user):
    client = as_user('kierownik')
    r = client.get('/p/DEMO-C/dashboard')
    assert "script-src 'self'" in r.headers['content-security-policy'] and r.headers['x-frame-options'] == 'DENY'
    assert r.headers['x-content-type-options'] == 'nosniff' and r.headers['cache-control'] == 'no-store'
    assert '<script>' not in r.text  # no inline scripts (CSP)
    assert client.get('/static/app.css').status_code == 200
    for url in ('/static/../demo.sqlite', '/static/%2e%2e/demo.sqlite', '/demo.sqlite', '/runtime/', '/private/x',
                '/fixtures/registry.json', '/docs', '/openapi.json'):
        assert client.get(url).status_code == 404, url


def test_untrusted_host_header_rejected(workspace):
    client = make_client(workspace)
    assert client.get('/login', headers={'host': 'evil.example'}).status_code == 400


def test_server_binds_localhost_by_default():
    args = build_parser().parse_args([])
    assert args.host == '127.0.0.1'


def test_report_download_formats(as_user):
    client = as_user('kierownik')
    md = client.get('/p/DEMO-C/reports?type=weekly&format=md')
    assert md.status_code == 200 and md.text.startswith('# ') and 'attachment' in md.headers['content-disposition']
    js = client.get('/p/DEMO-C/reports?type=analytics&format=json')
    assert js.status_code == 200 and js.json()['report_type'] == 'analytics'


def test_views_have_no_inline_styles_or_scripts_blocked_by_csp(as_user):
    client = as_user('kierownik')
    pages = [client.get(f'/p/DEMO-C/{view}').text for view in VIEWS] + [client.get('/settings').text, client.get('/projects').text]
    pages.append(make_client_login_page(client))
    for page in pages:
        assert 'style="' not in page and not re.search(r'<script(?![^>]*\bsrc=)(?![^>]*application/json)', page)
    js = (__import__('pathlib').Path(__file__).resolve().parents[1] / 'project_flow/web/static/app.js').read_text(encoding='utf-8')
    assert "setAttribute('style'" not in js and 'innerHTML' not in js


def make_client_login_page(client):
    client.cookies.clear()
    return client.get('/login').text

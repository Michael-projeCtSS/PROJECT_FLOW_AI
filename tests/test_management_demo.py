"""Sprint 10 / ETAP I: the management demo (DEMO-F as a presentation) — isolated directory with a marker, DEMO banner
and synthetic accounts, the key screens for a 5-minute walkthrough, and a reset that refuses anything that is not
that demo directory (LOCAL data can never be touched)."""
import json
import re

import pytest
from fastapi.testclient import TestClient

from project_flow import demo_f, ops, runtime_control
from project_flow.web.app import WebConfig, create_app
from project_flow.web.i18n import t


@pytest.fixture(scope='module')
def demo_home(tmp_path_factory):
    home = tmp_path_factory.mktemp('mgmt') / 'ProjectFlowAI-Demo'
    steps = demo_f.prepare_home(home)
    assert len(steps) == 11 and demo_f.is_demo_home(home) and (home / 'demo-report.md').exists()
    return home


def client_for(home):
    lay, conf = ops.prepare(home, 'LOCAL')
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, clock=lambda: demo_f.NOW, demo=True, mode='DEMO',
                               home=lay.home, demo_accounts={u: demo_f.USER_PASSWORD for u in demo_f.USERS}))
    return TestClient(app, base_url='http://127.0.0.1')


def login(client, username):
    page = client.get('/login').text
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    assert client.post('/login', data={'csrf': token, 'username': username, 'password': demo_f.USER_PASSWORD}, follow_redirects=False).status_code == 303


def test_walkthrough_screens_for_management(demo_home):
    client = client_for(demo_home)
    page = client.get('/login').text
    assert 'Demonstracja — dane syntetyczne' in page and 'f-kierownik' in page
    login(client, 'f-kierownik')
    pid = demo_f.PROJECT
    dash = client.get(f'/p/{pid}/dashboard').text
    assert 'Tryb demonstracyjny' in dash and 'dane syntetyczne' in dash
    for marker in ('Wymaga reakcji', 'Blokady między działami', 'Zadania dodatkowe', 'Decyzje do podjęcia'):
        assert marker in dash, marker
    assert 'P1-AS-01' in client.get(f'/p/{pid}/project').text  # assembly at risk after the delayed VFD
    assert 'T-FAT-02' in client.get(f'/p/{pid}/tests').text and 'ZM-P1-02' in client.get(f'/p/{pid}/changes').text
    assert 'Centrum informacji' in client.get(f'/p/{pid}/notifications').text
    assert '009101' in client.get(f'/p/{pid}/materials').text


def demo_client(home):
    lay, conf = ops.prepare(home, 'LOCAL')
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, clock=lambda: demo_f.NOW, demo=True, mode='DEMO',
                               home=lay.home, demo_accounts=demo_f.accounts()))
    return app


def logins_of_every_account(home):
    """Sprint 10 (P0 login): administrator, seven role accounts and the data operator through the real login form, with
    the password listed on the login page; role, own project, no administration for roles, logout."""
    app = demo_client(home)
    page = TestClient(app, base_url='http://127.0.0.1').get('/login').text
    listed = dict(re.findall(r'data-demo-fill data-username="([^"]+)" data-password="([^"]+)"', page))
    assert listed == demo_f.accounts(), sorted(listed)
    results = {}
    for username, password in listed.items():
        c = TestClient(app, base_url='http://127.0.0.1')
        token = re.search(r'name="csrf" value="([^"]+)"', c.get('/login').text).group(1)
        r = c.post('/login', data={'csrf': token, 'username': username, 'password': password}, follow_redirects=False)
        assert r.status_code == 303, username
        home_page = c.get('/')
        assert home_page.status_code == 200
        if username in demo_f.USERS:
            role = demo_f.USERS[username][2]
            dash = c.get(f'/p/{demo_f.PROJECT}/dashboard')
            assert dash.status_code == 200 and t(role) in dash.text and c.get('/admin').status_code == 403, username
            results[username] = role
        else:  # administrator and data operator: administration, never a project role
            assert c.get('/admin').status_code == 200, username
            results[username] = 'ADMIN'
        token = re.search(r'name="csrf" value="([^"]+)"', home_page.text).group(1)
        assert c.post('/logout', data={'csrf': token}, follow_redirects=False).headers['location'] == '/login'
    return results


def test_every_management_demo_account_logs_in_with_its_role(demo_home):
    roles = logins_of_every_account(demo_home)
    assert roles == {'admin': 'ADMIN', **{u: spec[2] for u, spec in demo_f.USERS.items()}, demo_f.OPERATOR: 'ADMIN'}
    assert len(set(roles.values()) - {'ADMIN'}) == 7  # PM, electrical, automation, instrumentation, purchasing, assembly, commissioning


def test_accounts_still_log_in_after_an_upgrade_of_the_program(demo_home):
    version_file = demo_home / 'app_version.json'
    data = json.loads(version_file.read_text(encoding='utf-8'))
    version_file.write_text(json.dumps({**data, 'version': '0.1.0-alpha.2'}), encoding='utf-8')  # the demo was made by the previous version
    roles = logins_of_every_account(demo_home)  # the new program opens it (PRE_UPGRADE backup, migrations) and every account works
    assert len(roles) == 9 and list((demo_home / 'backups').glob('*-pre_upgrade.zip'))


def test_prepare_refuses_a_directory_with_other_data(tmp_path):
    local, _ = ops.prepare(tmp_path / 'LOCAL', 'LOCAL')  # a real LOCAL data directory
    before = sorted(p.name for p in local.home.iterdir())
    with pytest.raises(demo_f.DemoError, match='nie jest pustym katalogiem demonstracji'):
        demo_f.prepare_home(local.home)
    with pytest.raises(demo_f.DemoError, match='brak znacznika'):
        demo_f.reset_home(local.home)
    assert sorted(p.name for p in local.home.iterdir()) == before


def test_a_directory_with_only_the_launcher_console_log_is_still_empty_for_the_demo(tmp_path):
    # Sprint 10: the launcher opens logs\server-console.log before the demo server prepares its directory
    new = tmp_path / 'Demo'
    (new / 'logs').mkdir(parents=True)
    (new / 'logs' / 'server-console.log').write_text('start\n', encoding='utf-8')
    assert demo_f._only_launcher_logs(new)
    (new / 'logs' / 'projectflow.log').write_text('aplikacja\n', encoding='utf-8')  # an application log: real data was here
    assert not demo_f._only_launcher_logs(new)
    local, _ = ops.prepare(tmp_path / 'LOCAL', 'LOCAL')
    assert not demo_f._only_launcher_logs(local.home)
    with pytest.raises(demo_f.DemoError, match='nie jest pustym katalogiem demonstracji'):
        demo_f.prepare_home(local.home)


def test_reset_rebuilds_only_the_demo_and_refuses_while_running(demo_home, tmp_path):
    local, _ = ops.prepare(tmp_path / 'LOCAL', 'LOCAL')
    config_before = local.config.read_bytes()
    (demo_home / 'runtime.json').write_text('{}', encoding='utf-8')
    with pytest.raises(demo_f.DemoError, match='działa'):
        demo_f.reset_home(demo_home)
    (demo_home / 'runtime.json').unlink()
    (demo_home / 'projects' / demo_f.PROJECT / 'notatka-uzytkownika.txt').write_text('zmiana w demo', encoding='utf-8')
    assert demo_f.main(['--reset-home', str(demo_home)]) == 0
    assert not (demo_home / 'projects' / demo_f.PROJECT / 'notatka-uzytkownika.txt').exists() and demo_f.is_demo_home(demo_home)
    assert local.config.read_bytes() == config_before  # LOCAL data untouched
    assert len(logins_of_every_account(demo_home)) == 9  # Sprint 10 (P0 login): every account works after the reset


def test_management_demo_server_entry(tmp_path, monkeypatch):
    import uvicorn
    from project_flow.web.__main__ import main as web_main
    seen = {}

    def fake_run(server, *a, **k):
        seen['runtime'] = runtime_control.read_runtime(tmp_path / 'demo')
    monkeypatch.setattr(uvicorn.Server, 'run', fake_run)
    assert web_main(['--demo-management', '--home', str(tmp_path / 'demo')]) == 0
    assert seen['runtime']['mode'] == 'DEMO' and seen['runtime']['host'] == '127.0.0.1' and demo_f.is_demo_home(tmp_path / 'demo')
    local, _ = ops.prepare(tmp_path / 'local', 'LOCAL')
    assert web_main(['--demo-management', '--home', str(local.home)]) == 2  # never a LOCAL directory

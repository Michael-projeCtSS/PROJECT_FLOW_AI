"""Sprint 10 / ETAP C: launcher control channel — instance identity on /healthz, token-protected shutdown, safe port
choice (a busy port is never taken over), runtime.json lifecycle, first-run code supplied by the launcher, PRE_UPGRADE
backup when another program version opens the data, downgrade refusal and rollback to the PRE_UPGRADE backup."""
import json
import socket
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from project_flow import ops, runtime_control
from project_flow.web.app import WebConfig, create_app
from test_operations import home, seed  # noqa: F401


def app_for(home, token='T0ken-for-tests-123456', instance='abc'):
    app = create_app(WebConfig(data_db=home.data_db, auth_db=home.auth_db, root=home.root, mode='LOCAL', home=home.home,
                               control_token=token, instance=runtime_control.fingerprint(instance)))
    return app, TestClient(app, base_url='http://127.0.0.1')


def test_healthz_answers_identity_without_login_or_data(home):
    seed(home)
    _, client = app_for(home)
    r = client.get('/healthz')
    body = r.json()
    assert r.status_code == 200 and body == {'status': 'ok', 'app': 'ProjectFlow AI', 'version': body['version'], 'mode': 'LOCAL',
                                             'instance': runtime_control.fingerprint('abc')}
    assert 'abc' not in r.text and 'control' not in r.text  # a fingerprint, never the identity or the token


def test_shutdown_requires_the_token_header(home):
    seed(home)
    app, client = app_for(home)
    stopped = []
    app.state.request_shutdown = lambda: stopped.append(True)
    assert client.post('/__ops/shutdown', headers={'content-length': '0'}).status_code == 403
    assert client.post('/__ops/shutdown', data={'x-pf-control': 'T0ken-for-tests-123456'}).status_code == 403  # a form cannot set it
    assert client.post('/__ops/shutdown', headers={'x-pf-control': 'wrong', 'content-length': '0'}).status_code == 403
    assert not stopped
    r = client.post('/__ops/shutdown', headers={'x-pf-control': 'T0ken-for-tests-123456', 'content-length': '0'})
    assert r.status_code == 202 and stopped == [True]
    _, plain = app_for(home, token=None)
    assert plain.post('/__ops/shutdown', headers={'x-pf-control': 'x', 'content-length': '0'}).status_code == 404


def test_busy_port_is_skipped_never_taken_over():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        busy = s.getsockname()[1]
        s.listen(1)
        assert not runtime_control.port_free('127.0.0.1', busy)
        assert runtime_control.choose_port('127.0.0.1', busy, span=5) != busy
        with pytest.raises(runtime_control.ControlError, match='zajęte'):
            runtime_control.choose_port('127.0.0.1', busy, span=1)


def test_runtime_file_belongs_to_its_server(tmp_path):
    data = runtime_control.write_runtime(tmp_path, port=8765, host='127.0.0.1', version='v', mode='LOCAL', instance_id='i', token='aaa')
    assert runtime_control.read_runtime(tmp_path) == data and data['instance'] == runtime_control.fingerprint('i')
    runtime_control.clear_runtime(tmp_path, 'someone-else')
    assert runtime_control.runtime_path(tmp_path).exists()  # a second start never deletes the first one's file
    runtime_control.clear_runtime(tmp_path, 'aaa')
    assert not runtime_control.runtime_path(tmp_path).exists()


def test_setup_code_from_the_launcher_is_validated():
    assert runtime_control.setup_token('Launcher_Code-1234') == 'Launcher_Code-1234'
    assert runtime_control.setup_token('bad code; drop') != 'bad code; drop' and len(runtime_control.setup_token(None)) >= 12


def test_local_start_publishes_and_removes_runtime_json(tmp_path, monkeypatch):
    import uvicorn
    from project_flow.web.__main__ import main as web_main
    seen = {}

    def fake_run(server, *a, **k):
        seen['runtime'] = runtime_control.read_runtime(tmp_path / 'pf')
        seen['port'] = server.config.port
    monkeypatch.setattr(uvicorn.Server, 'run', fake_run)
    monkeypatch.setenv('PROJECTFLOW_SETUP_TOKEN', 'Launcher_Code-1234')
    assert web_main(['--local', '--home', str(tmp_path / 'pf'), '--port', '8797']) == 0
    rt = seen['runtime']
    assert rt['port'] == seen['port'] and rt['mode'] == 'LOCAL' and len(rt['control_token']) >= 24
    cfg = json.loads((tmp_path / 'pf' / 'config.json').read_text(encoding='utf-8'))
    assert rt['instance'] == runtime_control.fingerprint(cfg['instance_id'])
    assert not runtime_control.runtime_path(tmp_path / 'pf').exists()  # removed after the server stopped


def test_new_program_version_takes_pre_upgrade_backup_and_old_one_is_refused(home, monkeypatch):
    seed(home)
    ops.prepare(home.home, 'LOCAL')
    (home.home / 'app_version.json').write_text(json.dumps({'version': '0.0.9-test'}), encoding='utf-8')
    ops.prepare(home.home, 'LOCAL')  # "the new program" opens the data
    assert list(home.backups.glob('*-pre_upgrade.zip'))
    assert json.loads((home.home / 'app_version.json').read_text(encoding='utf-8'))['previous'] == '0.0.9-test'
    status = ops.check_upgrade(home)
    assert status['compatible'] and not status['migration_needed']
    monkeypatch.setattr(ops, 'expected_versions', lambda: {'data': 11, 'control': 21})  # an older program
    old = ops.check_upgrade(home)
    assert not old['compatible'] and 'nowszej wersji' in old['reason']
    with pytest.raises(ops.OpsError, match='nowszej wersji'):
        ops.prepare(home.home, 'LOCAL')
    assert ops.main(['check-upgrade', '--home', str(home.home)]) == 3


def test_rollback_restores_the_pre_upgrade_backup_only_with_a_matching_schema(home, monkeypatch):
    seed(home)
    ops.prepare(home.home, 'LOCAL')
    (home.home / 'app_version.json').write_text(json.dumps({'version': '0.0.9-test'}), encoding='utf-8')
    ops.prepare(home.home, 'LOCAL')
    result = ops.rollback_upgrade(home)
    assert result['restored'].endswith('-pre_upgrade.zip')
    monkeypatch.setattr(ops, 'expected_versions', lambda: {'data': 11, 'control': 21})
    with pytest.raises(ops.OpsError, match='nowszej wersji|zgodność'):  # verification already refuses a newer backup
        ops.rollback_upgrade(home)


def test_control_endpoints_work_before_the_first_administrator(tmp_path):
    """Sprint 10 / installer test finding: the first-run redirect sent /healthz to /setup, so a fresh installation never
    looked ready to the launcher."""
    lay, _ = ops.prepare(tmp_path / 'fresh', 'LOCAL')
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, mode='LOCAL', home=lay.home, setup_token='code-1234',
                               control_token='T0ken-for-tests-123456', instance=runtime_control.fingerprint('x')))
    client = TestClient(app, base_url='http://127.0.0.1')
    assert client.get('/', follow_redirects=False).headers['location'] == '/setup'  # pages still lead to the wizard
    assert client.get('/healthz').json()['status'] == 'ok'
    app.state.request_shutdown = lambda: None
    assert client.post('/__ops/shutdown', headers={'x-pf-control': 'T0ken-for-tests-123456', 'content-length': '0'}).status_code == 202


def test_launcher_started_server_writes_its_console_to_its_own_log(tmp_path):
    # Sprint 10: the launcher may exit while the application keeps running, so the server must not depend on its pipes.
    import subprocess
    import sys
    log = tmp_path / 'logs' / 'server-console.log'
    p = subprocess.run([sys.executable, '-m', 'project_flow.web', '--host', '0.0.0.0', '--stdio-log', str(log)],  # refused before start
                       capture_output=True, timeout=120, cwd=Path(__file__).resolve().parent.parent)
    assert p.returncode == 2 and p.stdout == b'' and p.stderr == b''
    assert 'Odmowa: aplikacja nasłuchuje domyślnie tylko na 127.0.0.1' in log.read_text(encoding='utf-8')


def test_first_steps_after_the_first_run_explain_bootstrap_and_enforced(tmp_path):
    """Sprint 10 / ETAP D: after the first administrator the dashboard says, in plain language, what is still missing
    (departments, backups, a first project or the demo, a second administrator) — counts only, no project content."""
    from project_flow import control
    from project_flow.web import auth
    lay, _ = ops.prepare(tmp_path / 'fresh', 'LOCAL')
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, mode='LOCAL', home=lay.home, setup_token='code-1234'))
    client = TestClient(app, base_url='http://127.0.0.1')
    setup = client.get('/setup').text
    assert 'BOOTSTRAP' in setup and 'ENFORCED' in setup and 'launcher' in setup
    password = 'Pierwszy-Admin-2026'
    assert client.post('/setup', data={'token': 'code-1234', 'organization': 'Biuro (syntetyczne)', 'username': 'admin', 'display_name': 'Admin',
                                       'password': password, 'confirm': password}, follow_redirects=False).status_code == 303
    login = client.get('/login').text
    token = __import__('re').search(r'name="csrf" value="([^"]+)"', login).group(1)
    assert client.post('/login', data={'csrf': token, 'username': 'admin', 'password': password}, follow_redirects=False).status_code == 303
    page = client.get('/admin').text
    assert 'id="first-steps"' in page and 'teraz: BOOTSTRAP' in page and 'href="/admin/projects/new"' in page
    assert 'href="/admin/organization"' in page and 'href="/admin/settings#backup"' in page and 'Demonstracja dla kierownictwa' in page
    conn = auth.connect(lay.auth_db)
    control.console_create_user(conn, 'admin2', 'Drugi administrator', 'Drugi-Admin-2026', 'ADMIN', {})
    conn.close()
    page = client.get('/admin').text
    assert 'teraz: ENFORCED' in page and 'id="first-steps"' in page  # still no project

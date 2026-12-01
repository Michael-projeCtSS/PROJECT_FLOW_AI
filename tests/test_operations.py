"""Sprint 08 / ETAP F: ProjectFlow Operations — persistent LOCAL home, validated config without secrets, first-run wizard
(atomic, closed afterwards), consistent backup of both databases + config + source files, verified restore with journal
and recovery after an interrupted swap, running-instance lock, retention, log rotation, diagnostics, UI and CLI."""
import json
import logging
import os
import re
import sqlite3
import threading
import zipfile
from datetime import timedelta
from pathlib import Path

import pytest

from test_web import PASSWORD, login
from project_flow import ops
from project_flow.web import auth
from project_flow.web.app import WebConfig, create_app


@pytest.fixture
def home(tmp_path):
    lay, _ = ops.prepare(tmp_path / 'pf', 'LOCAL')
    return lay


def ctl(lay):
    return auth.connect(lay.auth_db)


def test_config_is_validated_and_never_holds_secrets(tmp_path):
    lay = ops.init_home(tmp_path / 'h')
    cfg = ops.load_config(lay)
    assert cfg['mode'] == 'LOCAL' and cfg['host'] == '127.0.0.1' and cfg['scheduler_thread'] is False
    for bad, why in (({'mode': 'PRODUCTION'}, 'audytu'), ({'host': '0.0.0.0'}, '127.0.0.1'), ({'mode': 'DEMO'}, 'LOCAL'),
                     ({'graph': {'client_secret': 'x'}}, 'sekretów'), ({'port': 80}, 'port'), ({'scheduler_thread': 'yes'}, 'scheduler_thread')):
        with pytest.raises(ops.OpsError, match=why):
            ops.validate_config(bad)


def test_prepare_creates_home_migrates_and_backs_up_before_migration(tmp_path):
    lay, _ = ops.prepare(tmp_path / 'fresh', 'LOCAL')
    expected = ops.expected_versions()
    assert ops.db_version(lay.data_db) == expected['data'] and ops.db_version(lay.auth_db) == expected['control']
    assert all(d.is_dir() for d in (lay.projects, lay.backups, lay.logs)) and not ops.backups(lay)  # nothing to protect yet
    old = ops.Layout(tmp_path / 'old')
    ops.init_home(old.home)
    conn = sqlite3.connect(old.auth_db)
    conn.executescript(auth.SCHEMA)  # a v1 control database from an early release
    conn.execute('PRAGMA user_version = 1')
    conn.close()
    lay, _ = ops.prepare(old.home, 'LOCAL')
    assert [b['name'] for b in ops.backups(lay)][0].endswith('-pre_migration.zip') and ops.db_version(lay.auth_db) == expected['control']
    conn = sqlite3.connect(lay.auth_db)
    conn.execute(f"PRAGMA user_version = {expected['control'] + 5}")
    conn.close()
    with pytest.raises(ops.OpsError, match='nowszej wersji'):
        ops.prepare(lay.home, 'LOCAL')


def test_first_admin_is_created_once_atomically(home):
    conn = ctl(home)
    assert ops.setup_needed(conn)
    with pytest.raises(ops.OpsError, match='12'):
        ops.create_first_admin(conn, 'Zakład', 'admin', 'Admin', 'krotkie', 'krotkie')
    results = []

    def worker(name):
        c = ctl(home)
        try:
            ops.create_first_admin(c, 'Zakład Testowy', name, name, 'Bardzo-Dlugie-Haslo-1', 'Bardzo-Dlugie-Haslo-1')
            results.append('OK')
        except (ops.OpsError, sqlite3.OperationalError):
            results.append('REFUSED')
        finally:
            c.close()
    threads = [threading.Thread(target=worker, args=(f'admin{i}',)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ['OK', 'REFUSED'] and not ops.setup_needed(conn)
    assert conn.execute("SELECT count(*) FROM users WHERE system_role = 'ADMIN'").fetchone()[0] == 1
    assert conn.execute("SELECT name FROM organization WHERE id = 1").fetchone()[0] == 'Zakład Testowy'
    assert conn.execute("SELECT count(*) FROM audit_log WHERE action = 'FIRST_ADMIN_CREATED'").fetchone()[0] == 1


def seed(lay):
    conn = ctl(lay)
    ops.create_first_admin(conn, 'Zakład', 'admin', 'Admin', PASSWORD + 'x1', PASSWORD + 'x1')
    auth.create_user(conn, 'marker', 'Przed kopią', PASSWORD, 'USER', {})
    auth.new_session(conn, conn.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()[0], ops.clock(), 8)  # in the backup
    conn.close()
    (lay.projects / 'P1').mkdir(parents=True, exist_ok=True)
    (lay.projects / 'P1' / 'harmonogram.xlsx').write_bytes(b'PK-synthetic-workbook')


def users(lay):
    conn = sqlite3.connect(lay.auth_db)
    try:
        return {u for (u,) in conn.execute('SELECT username FROM users')}
    finally:
        conn.close()


def test_backup_and_restore_round_trip(home):
    seed(home)
    archive = ops.backup(home, 'MANUAL')
    with zipfile.ZipFile(archive) as z:
        names = set(z.namelist())
    assert names == {'data/data.sqlite', 'data/control.sqlite', 'config.json', 'projects/P1/harmonogram.xlsx', 'manifest.json'}
    manifest = ops.verify_backup(archive)
    assert manifest['schema'] == ops.expected_versions() and 'Menedżer poświadczeń' in ' '.join(manifest['excluded'])
    conn = ctl(home)
    auth.create_user(conn, 'after', 'Po kopii', PASSWORD, 'USER', {})
    token = auth.new_session(conn, conn.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()[0], ops.clock(), 8)
    conn.close()
    (home.projects / 'P1' / 'harmonogram.xlsx').unlink()
    result = ops.restore(home, archive)
    assert users(home) == {'admin', 'marker'} and (home.projects / 'P1' / 'harmonogram.xlsx').read_bytes() == b'PK-synthetic-workbook'
    assert result['pre_restore_backup'] and (home.backups / result['pre_restore_backup']).exists()
    conn = ctl(home)
    assert conn.execute('SELECT count(*) FROM sessions').fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM audit_log WHERE action = 'BACKUP_RESTORED'").fetchone()[0] == 1
    assert auth.session_user(conn, token, ops.clock()) is None and not home.journal.exists()  # sessions in the backup are gone too


@pytest.mark.parametrize('stop_at', ['data', 'projects', 'config.json'])
def test_interrupted_restore_is_completed_consistently(home, stop_at):
    seed(home)
    archive = ops.backup(home, 'MANUAL')
    conn = ctl(home)
    auth.create_user(conn, 'after', 'Po kopii', PASSWORD, 'USER', {})
    conn.close()

    def crash(item):
        if item == stop_at:
            raise KeyboardInterrupt('power loss')
    with pytest.raises(KeyboardInterrupt):
        ops.restore(home, archive, hook=crash)
    assert home.journal.exists()
    assert not ops.diagnostics(home)['ok']  # the operations page shows the interrupted restore
    lay, _ = ops.prepare(home.home, 'LOCAL')  # the next start completes the restore before opening the databases
    assert users(lay) == {'admin', 'marker'} and (lay.projects / 'P1' / 'harmonogram.xlsx').exists() and lay.config.exists()
    assert not lay.journal.exists() and ops.diagnostics(lay)['ok']


def test_tampered_or_unsafe_archives_are_rejected(home, tmp_path):
    seed(home)
    archive = ops.backup(home, 'MANUAL')
    tampered = tmp_path / 'tampered.zip'
    with zipfile.ZipFile(archive) as src, zipfile.ZipFile(tampered, 'w') as dst:
        for name in src.namelist():
            data = src.read(name)
            dst.writestr(name, data + b'x' if name == 'projects/P1/harmonogram.xlsx' else data)
    with pytest.raises(ops.OpsError, match='Suma kontrolna'):
        ops.verify_backup(tampered)
    slip = tmp_path / 'slip.zip'
    with zipfile.ZipFile(slip, 'w') as z:
        z.writestr('manifest.json', '{}')
        z.writestr('../../evil.txt', 'x')
    with pytest.raises(ops.OpsError, match='niedozwolone'):
        ops.verify_backup(slip)
    newer = tmp_path / 'newer.zip'
    with zipfile.ZipFile(archive) as src, zipfile.ZipFile(newer, 'w') as dst:
        for name in src.namelist():
            data = src.read(name)
            if name == 'manifest.json':
                m = json.loads(data)
                m['schema']['control'] += 1
                data = json.dumps(m).encode()
            dst.writestr(name, data)
    with pytest.raises(ops.OpsError, match='nowszej'):
        ops.verify_backup(newer)
    (tmp_path / 'junk.zip').write_bytes(b'not a zip')
    with pytest.raises(ops.OpsError, match='ZIP'):
        ops.verify_backup(tmp_path / 'junk.zip')


def test_restore_refused_while_running_and_config_secret_blocks_backup(home):
    seed(home)
    archive = ops.backup(home, 'MANUAL')
    ops.mark_running(home)  # this process is alive
    with pytest.raises(ops.OpsError, match='Zatrzymaj'):
        ops.restore(home, archive)
    with pytest.raises(ops.OpsError, match='już działa'):
        ops.mark_running(home)
    home.lock.unlink()
    cfg = json.loads(home.config.read_text(encoding='utf-8'))
    home.config.write_text(json.dumps({**cfg, 'api_key': 'sk-should-never-be-here'}), encoding='utf-8')
    with pytest.raises(ops.OpsError, match='sekretów'):
        ops.backup(home, 'MANUAL')


def test_backup_retention_keeps_pre_restore_copies(home, monkeypatch):
    seed(home)
    base = ops.clock()
    for i in range(4):
        monkeypatch.setattr(ops, 'clock', lambda i=i: base + timedelta(minutes=i))
        ops.backup(home, 'MANUAL', keep=2)
    assert len(ops.backups(home)) == 2


def test_operational_retention_never_touches_business_history_or_audit(home):
    seed(home)
    conn = ctl(home)
    old, new = '2020-01-01T00:00:00Z', ops.clock().strftime('%Y-%m-%dT%H:%M:%SZ')
    for at in (old, new):
        conn.execute("INSERT INTO ai_calls (at, provider, model, purpose, outcome) VALUES (?, 'anthropic', 'm', 'COPILOT', 'OK')", (at,))
    audit = conn.execute('SELECT count(*) FROM audit_log').fetchone()[0]
    conn.close()
    out = ops.apply_retention(home, days=365)
    conn = ctl(home)
    assert out['ai_calls'] == 1 and conn.execute('SELECT count(*) FROM ai_calls').fetchone()[0] == 1
    assert conn.execute('SELECT count(*) FROM audit_log').fetchone()[0] == audit


def test_log_rotation(home):
    cfg = {**ops.load_config(home), 'log_max_bytes': 100_000, 'log_backups': 2}
    logger = ops.setup_logging(home, cfg)
    for i in range(3000):
        logging.getLogger('project_flow.ops').info('wiersz kontrolny %05d %s', i, 'x' * 60)
    for h in logger.handlers:
        h.flush()
    files = sorted(p.name for p in home.logs.iterdir())
    assert 'projectflow.log' in files and 'projectflow.log.1' in files and len(files) <= 3
    for h in list(logger.handlers):
        if getattr(h, 'baseFilename', '').startswith(str(home.logs)):
            logger.removeHandler(h)
            h.close()


def make_local_client(lay, token='kod-pierwszego-startu'):
    from fastapi.testclient import TestClient
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, mode='LOCAL', home=lay.home, setup_token=token))
    return TestClient(app, base_url='http://127.0.0.1')


def test_first_run_wizard_and_operations_page(home):
    client = make_local_client(home)
    r = client.get('/dashboard', follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'] == '/setup'
    form = {'token': 'zly', 'organization': 'Zakład', 'username': 'admin', 'display_name': 'Admin', 'password': 'Bardzo-Dlugie-1', 'confirm': 'Bardzo-Dlugie-1'}
    assert client.post('/setup', data=form).status_code == 403
    r = client.post('/setup', data={**form, 'token': 'kod-pierwszego-startu'}, follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'] == '/login'
    assert client.get('/setup').status_code == 403  # closed for good
    login_page = client.get('/login').text
    csrf = re.search(r'name="csrf" value="([^"]+)"', login_page).group(1)
    client.post('/login', data={'csrf': csrf, 'username': 'admin', 'password': 'Bardzo-Dlugie-1'})
    page = client.get('/admin/operations').text
    assert re.search(r'id="ops-mode">([^<]+)<', page).group(1) == 'LOCAL' and 'Diagnostyka' in page
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    assert client.post('/admin/operations/backup', data={'csrf': 'forged'}).status_code == 403
    r = client.post('/admin/operations/backup', data={'csrf': token}, follow_redirects=True)
    assert 'Utworzono kopię zapasową' in r.text and len(ops.backups(home)) == 1


def test_wizard_locks_after_failed_codes(home):
    client = make_local_client(home)
    for _ in range(5):
        client.post('/setup', data={'token': 'zly'})
    assert client.post('/setup', data={'token': 'kod-pierwszego-startu'}).status_code == 429


def test_cli(home, capsys):
    seed(home)
    assert ops.main(['diagnose', '--home', str(home.home)]) == 0 and '"checks"' in capsys.readouterr().out
    assert ops.main(['backup', '--home', str(home.home)]) == 0
    assert ops.main(['restore', str(home.home / 'missing.zip'), '--home', str(home.home)]) == 2


def test_local_root_contains_projects_like_the_demo_workspace(home):
    """Regression (found while building DEMO-E): source paths are projects/<code>/..., relative to the root that
    CONTAINS projects/ — files must not land in projects/projects/."""
    from project_flow import control
    assert home.root == home.home and home.projects == home.home / 'projects'
    (home.projects / 'P1').mkdir(parents=True, exist_ok=True)
    (home.projects / 'P1' / 'lista.xlsx').write_bytes(b'PK')
    assert control.validate_source_path(home.root, 'projects/P1/lista.xlsx') == 'projects/P1/lista.xlsx'
    assert not (home.home / 'projects' / 'projects').exists()


def test_explicit_port_wins_over_the_configuration_in_local_mode(tmp_path, monkeypatch):
    """Sprint 09 / UX audit: `--local --port N` was silently ignored (config.json port used) — the message and the
    listener disagreed with what the operator asked for."""
    import uvicorn
    from project_flow.web.__main__ import main as web_main
    started = []  # Sprint 10: the launcher-controlled server (uvicorn.Server) replaced uvicorn.run
    monkeypatch.setattr(uvicorn.Server, 'run', lambda self, *a, **k: started.append((self.config.host, self.config.port)))
    assert web_main(['--local', '--home', str(tmp_path / 'pf'), '--port', '8799']) == 0
    assert started == [('127.0.0.1', 8799)]

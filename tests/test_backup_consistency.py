"""A05 (Alpha 2 final hardening): a backup is accepted for its CONTENT, not only for matching hashes, and every backup
taken while the application works restores into a consistent, startable installation.

- a corrupted database or a schema version different from the manifest is rejected although the hashes match;
- backups taken DURING imports (preview + commit saga across both databases) restore into a fresh home where the saga
  completes: no import left COMMITTING, every import the control database marks USED has its snapshot in the data base;
- backups taken while config.json is being rewritten contain one complete version of it;
- a real restore followed by a restart serves the restored accounts over HTTP; a backup during a restore is refused.
"""
import hashlib
import json
import re
import threading
import time
import zipfile
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from project_flow import connect, ops, store
from project_flow.web import auth
from project_flow.web.app import WebConfig, create_app
from test_connect import ADMIN, AS_OF, EQ_CFG, NOW, env, eq_file  # noqa: F401
from test_operations import ctl, home, seed, users  # noqa: F401
from test_web import PASSWORD


def rewrite(archive, out, change):
    with zipfile.ZipFile(archive) as src, zipfile.ZipFile(out, 'w') as dst:
        files = {n: src.read(n) for n in src.namelist()}
        manifest = json.loads(files.pop('manifest.json'))
        change(files, manifest)
        manifest['files'] = {n: hashlib.sha256(b).hexdigest() for n, b in files.items()}  # hashes consistent again
        for n, b in files.items():
            dst.writestr(n, b)
        dst.writestr('manifest.json', json.dumps(manifest))
    return out


def test_matching_hashes_are_not_enough(home, tmp_path):
    seed(home)
    archive = ops.backup(home, 'MANUAL')

    def corrupt(files, manifest):
        db = bytearray(files['data/control.sqlite'])
        db[4096:4196] = b'\xff' * 100
        files['data/control.sqlite'] = bytes(db)
    with pytest.raises(ops.OpsError, match='kopia odrzucona'):
        ops.verify_backup(rewrite(archive, tmp_path / 'corrupt.zip', corrupt))
    with pytest.raises(ops.OpsError, match='Wersja schematu'):
        ops.verify_backup(rewrite(archive, tmp_path / 'schema.zip', lambda f, m: m['schema'].update(data=1)))
    ops.verify_backup(archive)


def env_layout(env, tmp_path):
    data_path = Path(env['data'].execute('PRAGMA database_list').fetchone()[2])
    auth_path = Path(env['ctl'].execute('PRAGMA database_list').fetchone()[2])
    return SimpleNamespace(home=tmp_path / 'envhome', data_db=data_path, auth_db=auth_path, config=tmp_path / 'no-config.json',
                           projects=env['root'] / 'projects', backups=tmp_path / 'backups', journal=tmp_path / 'no-journal')


def test_backups_taken_during_imports_restore_into_a_consistent_installation(env, tmp_path):
    layout = env_layout(env, tmp_path)
    src_id = env['ids']['Equipment']
    stop, errors = threading.Event(), []

    def imports():
        data, ctl_conn = store.connect(layout.data_db), auth.connect(layout.auth_db)
        try:
            n = 0
            while not stop.is_set() and n < 12:
                n += 1
                src = connect.source(ctl_conn, src_id)
                raw = eq_file([['M-01', f'Wersja {n}', '007', 'tak', '']])
                p = connect.preview(data, ctl_conn, src, raw, EQ_CFG, NOW, actor=ADMIN, security_now=NOW)
                connect.commit(data, ctl_conn, env['root'], src, p['token'], raw, ADMIN, AS_OF, NOW + timedelta(minutes=n), None,
                               security_now=NOW)
        except Exception as exc:  # noqa: BLE001 - reported by the assertion below
            errors.append(exc)
        finally:
            data.close()
            ctl_conn.close()

    worker = threading.Thread(target=imports)
    worker.start()
    archives = [ops.backup(layout, 'MANUAL', keep=50) for _ in range(4)]
    stop.set()
    worker.join(60)
    assert not errors, errors
    for i, archive in enumerate(archives):
        ops.verify_backup(archive)
        target, _ = ops.prepare(tmp_path / f'restored-{i}', 'LOCAL')
        ops.restore(target, archive)
        target, _ = ops.prepare(target.home, 'LOCAL')  # the restart after a restore
        data, ctl_conn = store.connect(target.data_db), auth.connect(target.auth_db)
        try:
            connect.recover_imports(data, ctl_conn)  # what the application does before serving source pages
            assert not ctl_conn.execute("SELECT 1 FROM import_previews WHERE state = 'COMMITTING'").fetchone()
            for (identity,) in ctl_conn.execute("SELECT identity FROM import_previews WHERE state = 'USED'"):
                assert data.execute('SELECT 1 FROM snapshots WHERE sha256 = ?', (identity,)).fetchone(), (i, identity)
        finally:
            data.close()
            ctl_conn.close()


def test_backup_while_the_configuration_changes_holds_one_complete_version(home):
    """Configuration saves (atomic replace, far more often than an administrator saves settings) run during backups.
    Each backup either stores one complete version of config.json and verifies, or is refused with the clear 'retry'
    message — never a torn archive, never a raw OS error (Windows refuses to open a file while it is being replaced),
    and a save never fails."""
    seed(home)
    base = json.loads(home.config.read_text(encoding='utf-8'))
    versions = [json.dumps({**base, 'backup_keep': k}, indent=2) for k in (7, 9)]
    ops._atomic_write(home.config, versions[0])
    stop, errors, saves = threading.Event(), [], {'n': 0}

    def rewrite_config():
        try:
            while not stop.is_set():
                ops._atomic_write(home.config, versions[saves['n'] % 2])
                saves['n'] += 1
                time.sleep(0.01)  # an administrator saving settings, not a busy loop
        except Exception as exc:  # noqa: BLE001 - a config save must not fail because a backup reads the file
            errors.append(exc)
    writer = threading.Thread(target=rewrite_config)
    writer.start()
    archives, refused = [], []
    try:
        for _ in range(5):
            try:
                archives.append(ops.backup(home, 'MANUAL', keep=50))
            except ops.OpsError as exc:
                assert 'zmieniał się podczas tworzenia kopii' in str(exc), exc
                refused.append(exc)
    finally:
        stop.set()
        writer.join(10)
    assert not errors, errors
    assert saves['n'] >= 5 and archives, (saves, refused)  # the file really changed during the backups
    for archive in archives:
        with zipfile.ZipFile(archive) as z:
            stored = z.read('config.json').decode('utf-8').replace('\r\n', '\n')  # the platform's line endings
            assert stored in versions  # one complete version, never a torn mix
        ops.verify_backup(archive)


def test_a_file_locked_while_it_is_read_is_retried_then_refused_cleanly(home, monkeypatch):
    """Windows: opening a file that another process is replacing raises PermissionError. The read is retried (the
    backup succeeds once the save is done); a file that stays locked gives the clear error, earlier backups survive."""
    seed(home)
    earlier = ops.backup(home, 'MANUAL')
    real_open, state = Path.open, {'n': 0, 'locked_for': 1}

    def locked(self, mode='r', *args, **kwargs):
        if self == home.config and mode == 'rb':
            state['n'] += 1
            if state['n'] <= state['locked_for']:
                raise PermissionError(13, 'Permission denied', str(self))
        return real_open(self, mode, *args, **kwargs)

    monkeypatch.setattr(Path, 'open', locked)
    archive = ops.backup(home, 'MANUAL', keep=50)  # locked for the first read only
    ops.verify_backup(archive)
    assert state['n'] == 2
    state.update(n=0, locked_for=10 ** 6)
    with pytest.raises(ops.OpsError, match='zablokowany przez inny program'):
        ops.backup(home, 'MANUAL', keep=50)
    assert state['n'] == ops.STABLE_READ_ATTEMPTS
    assert sorted(home.backups.glob('pf-backup-*.zip')) == sorted([earlier, archive])
    assert not list(home.backups.glob('*.part')) and not list(home.backups.glob('.work-*'))

def test_real_restore_and_restart_serve_the_restored_installation(home):
    seed(home)
    conn = ctl(home)
    conn.execute("UPDATE users SET password_hash = ?, must_change_password = 0 WHERE username = 'admin'", (auth.hash_password(PASSWORD),))
    conn.close()
    archive = ops.backup(home, 'MANUAL')
    conn = ctl(home)
    auth.create_user(conn, 'po-kopii', 'Po kopii', PASSWORD, 'USER', {})
    conn.close()
    (home.journal).write_text('{}', encoding='utf-8')
    with pytest.raises(ops.OpsError, match='Trwa odtwarzanie'):
        ops.backup(home, 'MANUAL')  # no backup from another process while a restore journal exists
    home.journal.unlink()
    ops.restore(home, archive)
    lay, cfg = ops.prepare(home.home, 'LOCAL')  # restart
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, mode='LOCAL', home=lay.home))
    client = TestClient(app, base_url='http://127.0.0.1')
    token = re.search(r'name="csrf" value="([^"]+)"', client.get('/login').text).group(1)
    assert client.post('/login', data={'csrf': token, 'username': 'admin', 'password': PASSWORD}, follow_redirects=False).status_code == 303
    page = client.get('/admin/users').text
    assert 'marker' in page and 'po-kopii' not in page and users(lay) == {'admin', 'marker'}

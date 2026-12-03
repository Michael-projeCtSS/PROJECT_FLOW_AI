"""Sprint 06 / ETAP A: Connect & Control hardening (audit findings C01-C09). Each test reproduces a finding."""
import json
import os
import re
import sqlite3
import threading
from datetime import timedelta

import pytest

from test_connect import ADMIN, AS_OF, DOC_CFG, EQ_CFG, NOW, PID, count, do_import, docs_file, env, eq_file  # noqa: F401
from test_web import PASSWORD, login, make_client
from project_flow import connect, control, demo, reports, store
from project_flow.web import auth
from project_flow.web.demo_setup import prepare_demo


# --- C01: snapshot identity = file + mapping + interpretation parameters ------------------------------------

def test_same_file_with_changed_mapping_is_a_new_snapshot(env):
    do_import(env, 'Documents', docs_file(), DOC_CFG)
    cfg = {**DOC_CFG, 'columns': {**DOC_CFG['columns'], 'Szafa': {'field': 'cabinet_id', 'type': 'text'}}}
    result = do_import(env, 'Documents', docs_file(), cfg, NOW + timedelta(hours=1))
    assert result['outcome'] == 'NEW'
    state = store.raw_state_at(env['data'], PID, env['ids']['Documents'], store.utc_stamp(NOW + timedelta(hours=1)))[0]
    assert state[('Document', 'D-001')].get('cabinet_id') == 'S1' and 'cabinet' not in state[('Document', 'D-001')]
    row = env['data'].execute('SELECT file_sha256, mapping_hash, mapping_version FROM snapshots WHERE source_id = ? ORDER BY id DESC',
                              (env['ids']['Documents'],)).fetchone()
    assert row[0] == connect.file_sha(docs_file()) and len(row[1]) == 64 and row[2] == 2


def test_owner_change_reinterprets_the_same_monitored_file(env):
    do_import(env, 'Equipment', eq_file(), EQ_CFG)
    src = connect.source(env['ctl'], env['ids']['Equipment'])
    (env['root'] / src['path']).parent.mkdir(parents=True, exist_ok=True)
    (env['root'] / src['path']).write_bytes(eq_file())
    connect.update_source(env['ctl'], ADMIN, env['root'], src['source_id'], {'name': src['name'], 'owner': 'Elektryka', 'path': src['path'],
                                                                            'priority': '100', 'active': '1'})
    result = connect.ingest(env['data'], env['root'], connect.source(env['ctl'], src['source_id']), AS_OF, NOW + timedelta(hours=1), None)
    assert result['outcome'] == 'NEW'
    state = store.raw_state_at(env['data'], PID, src['source_id'], store.utc_stamp(NOW + timedelta(hours=1)))[0]
    assert state[('Equipment', 'M-01')]['department'] == 'Elektryka'


def test_data_migration_v6_keeps_history_and_fills_file_hash(tmp_path):
    path = tmp_path / 'old.sqlite'
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute('PRAGMA foreign_keys = ON')
    for number, script in enumerate(store.MIGRATIONS[:5], 1):
        conn.executescript(f'BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;')
    conn.execute("INSERT INTO projects (project_id) VALUES ('P')")
    conn.execute("INSERT INTO snapshots (project_id, source_id, sha256, schema_version, business_updated_at, fetched_at) "
                 "VALUES ('P', 's', ?, 2, '', '2026-11-01T00:00:00Z')", ('a' * 64,))
    conn.close()
    conn = store.connect(path)
    assert conn.execute('PRAGMA user_version').fetchone()[0] == len(store.MIGRATIONS)
    assert conn.execute('SELECT sha256, file_sha256 FROM snapshots').fetchall() == [('a' * 64, 'a' * 64)]
    conn.close()


# --- C02: import consistency across the control and data databases ------------------------------------------

def _preview(env, raw=None, cfg=DOC_CFG):
    src = connect.source(env['ctl'], env['ids']['Documents'])
    return src, connect.preview(env['data'], env['ctl'], src, raw or docs_file(), cfg, NOW, actor=ADMIN, security_now=NOW)


def _commit(env, src, p, raw=None, now=NOW, actor=ADMIN, security_now=NOW):
    return connect.commit(env['data'], env['ctl'], env['root'], src, p['token'], raw or docs_file(), actor, AS_OF, now, None,
                          security_now=security_now)


def _state_of(env, token):
    return env['ctl'].execute('SELECT state FROM import_previews WHERE token = ?', (token,)).fetchone()[0]


def test_failure_storing_the_file_changes_nothing(env, monkeypatch):
    src, p = _preview(env)
    monkeypatch.setattr(connect, 'store_upload', lambda *a, **k: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(connect.ConnectError, match='nie został zapisany'):
        _commit(env, src, p)
    assert _state_of(env, p['token']) == 'PENDING' and connect.source(env['ctl'], src['source_id'])['config'] == {}
    assert count(env['data'], 'snapshots', 'source_id = ?', (src['source_id'],)) == 0


def test_failure_writing_the_snapshot_keeps_token_usable_and_config_unchanged(env):
    src, p = _preview(env)
    env['data'].execute("CREATE TEMP TRIGGER fail_snapshot BEFORE INSERT ON snapshots BEGIN SELECT RAISE(ABORT, 'boom'); END")
    with pytest.raises(connect.ConnectError, match='nie został zapisany'):
        _commit(env, src, p)
    assert _state_of(env, p['token']) == 'PENDING' and connect.source(env['ctl'], src['source_id'])['config'] == {}
    assert [a for (a,) in env['ctl'].execute("SELECT action FROM audit_log WHERE action LIKE 'SOURCE_IMPORT%'")] == ['SOURCE_IMPORT_FAILED']
    env['data'].execute('DROP TRIGGER fail_snapshot')
    assert _commit(env, src, p)['outcome'] == 'NEW'  # the same approved preview can be retried


@pytest.mark.parametrize('failing', ['config', 'token', 'audit'])
def test_failure_after_the_snapshot_is_recovered_not_reported_as_success(env, failing):
    src, p = _preview(env)
    trigger = {'config': "CREATE TEMP TRIGGER f BEFORE UPDATE OF config_json ON data_sources BEGIN SELECT RAISE(ABORT, 'boom'); END",
               'token': "CREATE TEMP TRIGGER f BEFORE UPDATE OF state ON import_previews WHEN NEW.state = 'USED' "
                        "BEGIN SELECT RAISE(ABORT, 'boom'); END",
               'audit': "CREATE TEMP TRIGGER f BEFORE INSERT ON audit_log WHEN NEW.action = 'SOURCE_IMPORTED' "
                        "BEGIN SELECT RAISE(ABORT, 'boom'); END"}[failing]
    env['ctl'].execute(trigger)
    with pytest.raises(connect.ConnectError, match='niedokończony'):
        _commit(env, src, p)
    assert _state_of(env, p['token']) == 'COMMITTING' and connect.source(env['ctl'], src['source_id'])['config'] == {}
    env['ctl'].execute('DROP TRIGGER f')
    assert connect.recover_imports(env['data'], env['ctl']) == 1
    assert _state_of(env, p['token']) == 'USED' and connect.source(env['ctl'], src['source_id'])['config']['key'] == 'doc_id'
    recovered = env['ctl'].execute("SELECT new_json FROM audit_log WHERE action = 'SOURCE_IMPORTED'").fetchone()[0]
    assert json.loads(recovered)['recovered'] is True
    assert connect.recover_imports(env['data'], env['ctl']) == 0


def test_interrupted_import_without_snapshot_is_released_on_recovery(env):
    src, p = _preview(env)
    env['ctl'].execute("UPDATE import_previews SET state = 'COMMITTING' WHERE token = ?", (p['token'],))
    assert connect.recover_imports(env['data'], env['ctl']) == 1
    assert _state_of(env, p['token']) == 'PENDING'


# --- C03: preview binding and retention ---------------------------------------------------------------------

def test_preview_is_bound_to_user_source_version_state_and_expiry(env):
    do_import(env, 'Documents', docs_file(), DOC_CFG)  # mapping approved; later previews keep it
    src, p = _preview(env, docs_file('B'))
    with pytest.raises(connect.ConnectError, match='inny użytkownik'):
        _commit(env, src, p, docs_file('B'), actor={**ADMIN, 'username': 'admin-2'})
    connect.update_source(env['ctl'], ADMIN, env['root'], src['source_id'], {'name': 'Nowa nazwa', 'owner': 'Automatyka', 'path': src['path'],
                                                                            'priority': '50', 'active': '1'})
    with pytest.raises(connect.ConnectError, match='ustawienia źródła'):
        _commit(env, connect.source(env['ctl'], src['source_id']), p, docs_file('B'))
    src, p = _preview(env, docs_file('B'))
    do_import(env, 'Documents', docs_file('C'), DOC_CFG)  # the source state used for the impact changed meanwhile
    with pytest.raises(connect.ConnectError, match='stan źródła'):
        _commit(env, src, p, docs_file('B'))
    src, p = _preview(env, docs_file('D'))
    with pytest.raises(connect.ConnectError, match='wygasł'):
        _commit(env, src, p, docs_file('D'), security_now=NOW + connect.PREVIEW_TTL + timedelta(seconds=1))
    assert _commit(env, src, p, docs_file('D'))['outcome'] == 'NEW'


def test_expired_previews_and_orphan_uploads_are_cleaned(env):
    src, p = _preview(env)
    orphan = connect.upload_path(env['root'], PID, connect.store_upload(env['root'], PID, docs_file('Z')))  # no preview
    old = orphan.stat().st_mtime - 2 * connect.UPLOAD_GRACE_SECONDS
    os.utime(orphan, (old, old))
    later = NOW + connect.PREVIEW_TTL + timedelta(days=2)
    removed = connect.cleanup(env['ctl'], env['root'], later)
    assert removed == {'previews': 1, 'files': 1}
    assert env['ctl'].execute('SELECT count(*) FROM import_previews').fetchone()[0] == 0


# --- C04/C05/C06: one consolidated model, freshness everywhere ----------------------------------------------

@pytest.fixture(scope='module')
def dws(tmp_path_factory):
    return prepare_demo(tmp_path_factory.mktemp('hard'), password=PASSWORD, include_demo_d=True)


def _entry(ws, pid='DEMO-D'):
    return next(e for e in control.registry(auth.connect(ws['auth_db'])) if e['project_id'] == pid)


def test_reports_and_views_use_the_consolidated_model(dws):
    conn = store.connect(dws['data_db'])
    report = reports.build(conn, dws['root'], 'DEMO-D', 'daily', demo.REPORT_NOW)
    conn.close()
    assert report['completeness'] == 'FULL' and len(report['sources']) == 5
    assert '004712' in json.dumps(report, ensure_ascii=False)  # material risk from the BOM workbook reaches the report
    pm = make_client(dws)
    login(pm, 'kierownik')
    assert '004712' in pm.get('/p/DEMO-D/reports').text


def test_stale_or_disabled_sources_are_never_used_as_current(tmp_path):
    ws = prepare_demo(tmp_path, password=PASSWORD, include_demo_d=True)
    data = store.connect(ws['data_db'])
    ctl = auth.connect(ws['auth_db'])
    entry = _entry(ws)
    io = connect.source(ctl, 'DEMO-D:io-list')  # a successful read validated for a date long ago -> STALE
    connect.ingest(data, ws['root'], io, demo.AS_OF - timedelta(days=30), demo.REPORT_NOW - timedelta(minutes=5), entry['workflow'], entry)
    moment = reports.utc_text(demo.REPORT_NOW)
    model = connect.project_state(data, entry, moment)
    assert model['status'] == 'PARTIAL' and not any(k == 'IOPoint' for k, _ in model['state'])
    assert not any(k == 'IOPoint' for k, _ in connect.consolidated_state(data, entry, moment)[0])
    assert not any(k == 'IOPoint' for k, _ in connect.routing_context(data, entry, 'DEMO-D:documents', moment))
    cards = connect.device_cards(data, ctl, entry, moment)
    assert all(not link['matches'] for c in cards['cards'] for link in c['links'].values() if link['source'] == 'DEMO-D:io-list')
    report = reports.build(data, ws['root'], 'DEMO-D', 'daily', demo.REPORT_NOW)
    assert report['completeness'] == 'PARTIAL'
    connect.update_source(ctl, ADMIN, ws['root'], 'DEMO-D:equipment', {'name': 'Lista urządzeń', 'owner': 'Automatyka', 'priority': '100',
                                                                      'path': 'projects/DEMO-D/lista-urzadzen.xlsx', 'active': '0'})
    entry = _entry(ws)
    assert not any(k == 'Equipment' for k, _ in connect.project_state(data, entry, moment)['state'])
    assert not [c for c in connect.device_cards(data, ctl, entry, moment)['cards'] if c['key'] == 'M-101']


# --- C07: last administrator and current authorisation ------------------------------------------------------

def test_concurrent_deactivation_never_removes_the_last_admin(tmp_path):
    db = tmp_path / 'auth.db'
    conn = auth.connect(db)
    ids = [auth.create_user(conn, f'admin{i}', f'Admin {i}', PASSWORD, 'ADMIN', {}) for i in (1, 2)]
    conn.close()
    for _ in range(5):
        barrier, errors = threading.Barrier(2), []

        def deactivate(me, other):
            c = auth.connect(db)
            try:
                actor = {'id': me, 'username': f'admin-{me}', 'system_role': 'ADMIN'}
                barrier.wait()
                control.set_active(c, actor, other, False)
            except control.ControlError as exc:
                errors.append(str(exc))
            finally:
                c.close()
        threads = [threading.Thread(target=deactivate, args=(ids[0], ids[1])), threading.Thread(target=deactivate, args=(ids[1], ids[0]))]
        [t.start() for t in threads]
        [t.join() for t in threads]
        c = auth.connect(db)
        assert c.execute("SELECT count(*) FROM users WHERE system_role = 'ADMIN' AND active = 1").fetchone()[0] >= 1
        c.execute('UPDATE users SET active = 1')
        c.close()


def test_admin_operation_uses_current_authorisation(tmp_path):
    conn = auth.connect(tmp_path / 'auth.db')
    control.ensure_defaults(conn)
    a = auth.create_user(conn, 'admin-a', 'Admin A', PASSWORD, 'ADMIN', {})
    b = auth.create_user(conn, 'admin-b', 'Admin B', PASSWORD, 'ADMIN', {})
    stale_actor = {'id': a, 'username': 'admin-a', 'system_role': 'ADMIN'}  # loaded at the start of a request
    control.update_user(conn, {'id': b, 'username': 'admin-b', 'system_role': 'ADMIN'}, a, 'Admin A', 'USER', None)
    with pytest.raises(control.ControlError, match='uprawnień administratora'):
        control.create_user(conn, stale_actor, 'nowy', 'Nowy użytkownik')
    assert conn.execute("SELECT count(*) FROM sessions WHERE user_id = ?", (a,)).fetchone()[0] == 0
    conn.close()


# --- C08: simulator and ACL ---------------------------------------------------------------------------------

def test_simulation_on_real_data_requires_project_access(dws):
    admin = make_client(dws)
    login(admin, 'admin')
    token = re.search(r'name="csrf" value="([^"]+)"', admin.get('/admin/automation/simulate').text).group(1)
    r = admin.post('/admin/automation/simulate', data={'csrf': token, 'project_id': 'DEMO-D', 'source': 'history', 'limit': '20'})
    assert r.status_code == 403
    synthetic = admin.post('/admin/automation/simulate', data={
        'csrf': token, 'project_id': 'DEMO-D', 'source': 'test', 'event_type': 'MATERIAL_ETA_CHANGED', 'entity_kind': 'Material',
        'entity_key': '004712', 'field': 'eta', 'old': '2026-12-05', 'new': '2026-12-11', 'entity_fields': ''})
    assert synthetic.status_code == 200 and 'Falownik' not in synthetic.text and 'D-AS-01' not in synthetic.text
    assert 'dane syntetyczne' in synthetic.text
    pm = make_client(dws)
    login(pm, 'kierownik')
    token = re.search(r'name="csrf" value="([^"]+)"', pm.get('/admin/automation/simulate').text).group(1)
    ok = pm.post('/admin/automation/simulate', data={'csrf': token, 'project_id': 'DEMO-D', 'source': 'history', 'limit': '20'})
    assert ok.status_code == 200 and 'MATERIAL_ETA_CHANGED' in ok.text
    assert pm.get('/admin/automation').status_code == 403  # editing rules stays administrative
    el = make_client(dws)
    login(el, 'elektryk')
    token = re.search(r'name="csrf" value="([^"]+)"', el.get('/p/DEMO-C/dashboard').text).group(1)
    assert el.post('/admin/automation/simulate', data={'csrf': token, 'project_id': 'DEMO-D', 'source': 'history'}).status_code == 403


# --- C09: consolidated readiness and risk events ------------------------------------------------------------

def test_cross_source_risk_becomes_one_event_with_provenance(dws):
    conn = store.connect(dws['data_db'])
    rows = conn.execute("SELECT id, old_value, new_value FROM change_events WHERE project_id = 'DEMO-D' AND "
                        "event_type = 'TASK_READINESS_CHANGED' AND entity_key = 'D-AS-01'").fetchall()
    assert [(o, n) for _, o, n in rows] == [('WAITING', 'AT_RISK')]
    source = json.loads(conn.execute('SELECT source_json FROM notifications WHERE change_event_id = ?', (rows[0][0],)).fetchone()[0])
    assert source['consolidated'] is True and 'DEMO-D:materials' in json.dumps(source['sources'])
    assert 'material:004712' in source['waiting_on']
    conn.close()


def test_source_failure_and_recovery_create_no_false_readiness_events(tmp_path):
    ws = prepare_demo(tmp_path, password=PASSWORD, include_demo_d=True)
    data, ctl = store.connect(ws['data_db']), auth.connect(ws['auth_db'])
    entry = _entry(ws)
    before = data.execute("SELECT count(*) FROM change_events WHERE event_type = 'TASK_READINESS_CHANGED'").fetchone()[0]
    bom = connect.source(ctl, 'DEMO-D:materials')
    saved = (ws['root'] / bom['path']).read_bytes()
    (ws['root'] / bom['path']).unlink()
    now = demo.REPORT_NOW - timedelta(minutes=20)
    assert connect.ingest(data, ws['root'], bom, demo.AS_OF, now, entry['workflow'], entry)['outcome'] == 'FAILED'
    (ws['root'] / bom['path']).write_bytes(saved)
    connect.ingest(data, ws['root'], bom, demo.AS_OF, now + timedelta(minutes=5), entry['workflow'], entry)
    after = data.execute("SELECT count(*) FROM change_events WHERE event_type = 'TASK_READINESS_CHANGED'").fetchone()[0]
    assert after == before


# --- C10: narrow screens --------------------------------------------------------------------------------------

def test_forms_cannot_widen_the_page_on_phones():
    import re
    static = __import__('pathlib').Path(connect.__file__).parent / 'web' / 'static' / 'css'
    css = ''.join(p.read_text(encoding='utf-8') for p in sorted(static.glob('*.css')))
    for selector in ('.grid > *', '.field'):  # Sprint 12: the merged modules may write them in one rule or in two
        rules = [body for sel, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css) if selector in [x.strip() for x in sel.split(',')]]
        assert any('min-width: 0' in body for body in rules), selector
    assert 'max-width: 100%' in css

"""A03 (Alpha 2 final hardening): approving an import cannot roll back newer data, change a newer mapping or emit
phantom events when something else writes the source between the preview check and the record.

The preview's freshness (state_ref = the source's latest activation) is now checked INSIDE the data transaction that
records the snapshot, the settings version inside the control transaction that reserves the approval, settings
cannot change while an import is being committed, and the finalisation never overwrites a newer configuration.
Two database connections; the "other process" writes at the moment the commit is parsing the file.
"""
from datetime import timedelta
from pathlib import Path

import pytest

from project_flow import connect, control, store
from test_connect import ADMIN, AS_OF, EQ_CFG, NOW, PID, do_import, env, eq_file  # noqa: F401


def other_connection(env):
    return store.connect(Path(env['data'].execute('PRAGMA database_list').fetchone()[2]))


def active_description(env, src):
    return store.current_state(env['data'], PID, src['source_id'])[('Equipment', 'M-01')]['description']


def preview(env, src, description, cfg=EQ_CFG):
    raw = eq_file([['M-01', description, '007', 'tak', '']])
    return raw, connect.preview(env['data'], env['ctl'], src, raw, cfg, NOW, actor=ADMIN, security_now=NOW)


def during_commit_parse(monkeypatch, action):
    """Run `action` once, while commit() parses the file — after its preview freshness pre-check."""
    original, done = connect.parse, []

    def parse(raw, cfg, owner=''):
        result = original(raw, cfg, owner)
        if not done and _inside_commit():
            done.append(True)
            action()
        return result
    monkeypatch.setattr(connect, 'parse', parse)


def _inside_commit():
    import inspect
    return any(f.function == 'commit' for f in inspect.stack()[2:6])


def monitored_import(env, src, description, minutes):
    (env['root'] / src['path']).write_bytes(eq_file([['M-01', description, '007', 'tak', '']]))
    other = other_connection(env)
    try:
        return connect.ingest(other, env['root'], connect.source(env['ctl'], src['source_id']), AS_OF, NOW + timedelta(minutes=minutes), None)
    finally:
        other.close()


def test_stale_preview_cannot_replace_data_recorded_during_its_commit(env, monkeypatch):
    do_import(env, 'Equipment', eq_file([['M-01', 'A', '007', 'tak', '']]), EQ_CFG)
    src = connect.source(env['ctl'], env['ids']['Equipment'])
    raw, p = preview(env, src, 'B (podgląd)')
    during_commit_parse(monkeypatch, lambda: monitored_import(env, src, 'C (nowszy odczyt)', 1))
    events = env['data'].execute('SELECT count(*) FROM change_events').fetchone()[0]
    with pytest.raises(connect.ConnectError, match='Zmienił się stan źródła'):
        connect.commit(env['data'], env['ctl'], env['root'], src, p['token'], raw, ADMIN, AS_OF, NOW + timedelta(minutes=2), None,
                       security_now=NOW)
    assert active_description(env, src) == 'C (nowszy odczyt)'  # the newer data stays active
    assert env['data'].execute('SELECT count(*) FROM change_events').fetchone()[0] - events <= 1  # only the real change (A -> C)
    assert env['ctl'].execute('SELECT state FROM import_previews WHERE token = ?', (p['token'],)).fetchone()[0] == 'PENDING'


def test_return_to_earlier_content_during_the_commit_is_detected(env, monkeypatch):
    do_import(env, 'Equipment', eq_file([['M-01', 'A', '007', 'tak', '']]), EQ_CFG)
    src = connect.source(env['ctl'], env['ids']['Equipment'])
    raw, p = preview(env, src, 'B (podgląd)')

    def b_c_b():  # A -> C -> A: same content as at the preview, but new activations
        monitored_import(env, src, 'C', 1)
        monitored_import(env, src, 'A', 2)
    during_commit_parse(monkeypatch, b_c_b)
    with pytest.raises(connect.ConnectError, match='Zmienił się stan źródła'):
        connect.commit(env['data'], env['ctl'], env['root'], src, p['token'], raw, ADMIN, AS_OF, NOW + timedelta(minutes=3), None,
                       security_now=NOW)
    assert active_description(env, src) == 'A'


def test_second_preview_of_the_same_source_cannot_overwrite_the_first_import(env, monkeypatch):
    do_import(env, 'Equipment', eq_file([['M-01', 'A', '007', 'tak', '']]), EQ_CFG)
    src = connect.source(env['ctl'], env['ids']['Equipment'])
    raw1, p1 = preview(env, src, 'pierwszy podgląd')
    raw2, p2 = preview(env, src, 'drugi podgląd')
    during_commit_parse(monkeypatch, lambda: connect.commit(other_connection(env), env['ctl'], env['root'], src, p1['token'], raw1, ADMIN,
                                                            AS_OF, NOW + timedelta(minutes=1), None, security_now=NOW))
    with pytest.raises(connect.ConnectError, match='Zmienił się stan źródła'):
        connect.commit(env['data'], env['ctl'], env['root'], src, p2['token'], raw2, ADMIN, AS_OF, NOW + timedelta(minutes=2), None,
                       security_now=NOW)
    assert active_description(env, src) == 'pierwszy podgląd'


def test_settings_cannot_change_while_an_import_is_committed_and_mapping_is_never_rolled_back(env, monkeypatch):
    do_import(env, 'Equipment', eq_file([['M-01', 'A', '007', 'tak', '']]), EQ_CFG)
    src = connect.source(env['ctl'], env['ids']['Equipment'])
    raw, p = preview(env, src, 'B')
    original, refused = store.record_source, []

    def record(*args, **kwargs):
        with pytest.raises(connect.ConnectError, match='import'):
            connect.update_source(env['ctl'], ADMIN, env['root'], src['source_id'], {'name': 'Zmiana w trakcie', 'owner': src['owner'] or '',
                                                                                    'path': src['path'], 'priority': '100', 'active': '1'})
        refused.append(True)
        return original(*args, **kwargs)
    monkeypatch.setattr(connect, 'record_source', record)
    connect.commit(env['data'], env['ctl'], env['root'], src, p['token'], raw, ADMIN, AS_OF, NOW + timedelta(minutes=1), None, security_now=NOW)
    assert refused and connect.source(env['ctl'], src['source_id'])['name'] != 'Zmiana w trakcie'


def test_interrupted_finalisation_is_recovered_once(env, monkeypatch):
    do_import(env, 'Equipment', eq_file([['M-01', 'A', '007', 'tak', '']]), EQ_CFG)
    src = connect.source(env['ctl'], env['ids']['Equipment'])
    raw, p = preview(env, src, 'B')
    original = connect._finalize
    monkeypatch.setattr(connect, '_finalize', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('restart')))
    with pytest.raises(connect.ConnectError, match='niedokończony'):
        connect.commit(env['data'], env['ctl'], env['root'], src, p['token'], raw, ADMIN, AS_OF, NOW + timedelta(minutes=1), None, security_now=NOW)
    monkeypatch.setattr(connect, '_finalize', original)
    assert connect.recover_imports(env['data'], env['ctl']) == 1
    assert env['ctl'].execute('SELECT state FROM import_previews WHERE token = ?', (p['token'],)).fetchone()[0] == 'USED'
    assert active_description(env, src) == 'B' and connect.recover_imports(env['data'], env['ctl']) == 0


def test_settings_changed_while_the_file_is_parsed_block_the_reservation(env, monkeypatch):
    do_import(env, 'Equipment', eq_file([['M-01', 'A', '007', 'tak', '']]), EQ_CFG)
    src = connect.source(env['ctl'], env['ids']['Equipment'])
    raw, p = preview(env, src, 'B')
    during_commit_parse(monkeypatch, lambda: connect.update_source(env['ctl'], ADMIN, env['root'], src['source_id'], {
        'name': 'Nowa nazwa', 'owner': src['owner'] or '', 'path': src['path'], 'priority': '50', 'active': '1'}))
    with pytest.raises(connect.ConnectError, match='ustawienia'):
        connect.commit(env['data'], env['ctl'], env['root'], src, p['token'], raw, ADMIN, AS_OF, NOW + timedelta(minutes=1), None, security_now=NOW)
    assert active_description(env, src) == 'A'
    assert env['ctl'].execute('SELECT state FROM import_previews WHERE token = ?', (p['token'],)).fetchone()[0] == 'PENDING'

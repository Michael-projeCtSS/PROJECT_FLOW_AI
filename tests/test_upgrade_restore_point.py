"""Sprint 12 / ETAP M: the restore point of an upgrade and the administrator's decision.

Hypotheses from the Product Owner, each reproduced before the fix (docs/PRODUCT_POLISH_AUDIT.md, M-01…M-05): the copy
used by a rollback is exactly the one belonging to THIS upgrade, a later PRE_UPGRADE copy never replaces a requested
restore point, confirmation and rollback exclude each other, a confirmation of an earlier upgrade does not confirm a
later one, and an interrupted rollback can be repeated without losing the data saved as PRE_ROLLBACK."""
import json
import sqlite3
import threading

import pytest

from project_flow import ops, store
from project_flow.web.admin import APP_VERSION

PREVIOUS = '0.2.0-beta.1'


def note(lay, text=None):
    """A row the test can recognise in the data (control database, untouched by migrations)."""
    conn = sqlite3.connect(lay.auth_db)
    conn.execute('CREATE TABLE IF NOT EXISTS s12_marker (text TEXT)')
    if text is not None:
        conn.execute('INSERT INTO s12_marker VALUES (?)', (text,))
        conn.commit()
    rows = [r[0] for r in conn.execute('SELECT text FROM s12_marker')]
    conn.close()
    return rows


def age(lay, name, stamp):
    """The same archive under an earlier creation stamp (backups of one test are made within the same second)."""
    parts = name.split('-')
    target = lay.backups / '-'.join([*parts[:2], stamp, parts[-1]])
    (lay.backups / name).rename(target)
    return target.name


@pytest.fixture(params=['v12 → v13', 'same schema'])
def upgraded(request, tmp_path, monkeypatch):
    """The installer's copy, then the first start of the new program with its own copy — exactly the sequence of a real
    upgrade; once with a migration, once between versions of the same schema."""
    home = tmp_path / 'Dane ąę'
    if request.param != 'same schema':
        monkeypatch.setattr(store, 'MIGRATIONS', store.MIGRATIONS[:12])
    lay, _ = ops.prepare(home, 'LOCAL')
    old_schema = {'data': ops.db_version(lay.data_db), 'control': ops.db_version(lay.auth_db)}
    (lay.home / 'app_version.json').write_text(json.dumps({'version': PREVIOUS, 'schema': old_schema, 'previous': None}), encoding='utf-8')
    monkeypatch.undo()
    note(lay, 'przed aktualizacją')
    age(lay, ops.backup(lay, 'PRE_UPGRADE').name, '20260101T000000Z')  # Setup.cs, before the program directories are swapped
    lay, _ = ops.prepare(home, 'LOCAL')  # the first start of the new program
    app = json.loads((lay.home / 'app_version.json').read_text(encoding='utf-8'))
    own = age(lay, app['pre_upgrade'], '20260101T000100Z') if app.get('pre_upgrade') else None
    if own:
        (lay.home / 'app_version.json').write_text(json.dumps({**app, 'pre_upgrade': own}), encoding='utf-8')
    else:  # before the fix the copy is not recorded anywhere
        own = age(lay, next(p.name for p in lay.backups.glob('*-pre_upgrade.zip') if '20260101T' not in p.name), '20260101T000100Z')
    note(lay, 'po aktualizacji')
    install = tmp_path / 'Programy' / 'ProjectFlow AI'
    install.mkdir(parents=True)
    (install / 'Maintenance.exe').write_bytes(b'MZ')
    (install / 'release.json').write_text(json.dumps({'version': APP_VERSION, 'schema': ops.expected_versions()}), encoding='utf-8')
    prev = ops.previous_program(install)
    prev.mkdir()
    (prev / 'release.json').write_text(json.dumps({'version': PREVIOUS, 'schema': old_schema}), encoding='utf-8')
    return {'lay': lay, 'install': install, 'prev': prev, 'old_schema': old_schema, 'copy': own}


def restored(u):
    ops.rollback_prepare(u['lay'], u['prev'])
    return note(u['lay'])


def test_the_copy_of_this_upgrade_is_recorded_and_offered(upgraded):
    app = json.loads((upgraded['lay'].home / 'app_version.json').read_text(encoding='utf-8'))
    assert app['pre_upgrade'] == upgraded['copy']
    ops.prepare(upgraded['lay'].home, 'LOCAL')  # later starts of the same version keep the record
    app = json.loads((upgraded['lay'].home / 'app_version.json').read_text(encoding='utf-8'))
    assert app['pre_upgrade'] == upgraded['copy']
    st = ops.upgrade_status(upgraded['lay'], upgraded['install'])
    assert st['can_rollback'] and any(upgraded['copy'] in c['detail'] for c in st['checks'])


def test_a_pre_upgrade_copy_made_after_the_upgrade_is_not_its_restore_point(upgraded):
    ops.backup(upgraded['lay'], 'PRE_UPGRADE')  # e.g. ops backup --reason PRE_UPGRADE by IT, after the upgrade
    assert ops.upgrade_status(upgraded['lay'], upgraded['install'])['can_rollback']
    request = ops.request_rollback(upgraded['lay'], upgraded['install'], 'admin', spawn=lambda a: None)
    assert request['pre_upgrade'] == upgraded['copy']
    assert restored(upgraded) == ['przed aktualizacją']


def test_a_later_copy_never_replaces_the_requested_restore_point(upgraded):
    lay = upgraded['lay']
    request = ops.request_rollback(lay, upgraded['install'], 'admin', spawn=lambda a: None)
    ops.backup(lay, 'PRE_UPGRADE')  # between the request and the tool
    result = ops.rollback_prepare(lay, upgraded['prev'])
    assert result['restored'] == request['pre_upgrade'] == upgraded['copy'] and note(lay) == ['przed aktualizacją']


def test_a_request_without_a_named_copy_uses_the_restore_point_of_this_upgrade(upgraded):
    """Found by the package test (Sprint 12 / Q): a request that names no copy (the 0.3.0-beta.1 format, or one recorded by
    hand after a crash) was refused by rollback_prepare, while Maintenance.exe had verified the copy recorded for this
    upgrade — the two must take the same copy, and never a later one."""
    lay = upgraded['lay']
    ops.backup(lay, 'PRE_UPGRADE')  # a later copy: never the restore point
    (lay.home / ops.ROLLBACK_REQUEST).write_text(json.dumps({'from': APP_VERSION, 'to': PREVIOUS, 'by': 'admin', 'at': '2026-12-02T08:00:00Z'}),
                                                 encoding='utf-8')
    result = ops.rollback_prepare(lay, upgraded['prev'], expected_archive=upgraded['copy'])
    assert result['restored'] == upgraded['copy'] and note(lay) == ['przed aktualizacją']


def test_a_replaced_or_missing_restore_point_stops_the_rollback(upgraded):
    lay = upgraded['lay']
    request = ops.request_rollback(lay, upgraded['install'], 'admin', spawn=lambda a: None)
    other = ops.backup(lay, 'PRE_UPGRADE')
    (lay.backups / request['pre_upgrade']).write_bytes(other.read_bytes())  # another valid archive under the requested name
    with pytest.raises(ops.OpsError, match='nic nie zmieniono'):
        ops.rollback_prepare(lay, upgraded['prev'])
    (lay.backups / request['pre_upgrade']).unlink()
    with pytest.raises(ops.OpsError, match='nic nie zmieniono'):
        ops.rollback_prepare(lay, upgraded['prev'])
    assert note(lay) == ['przed aktualizacją', 'po aktualizacji'] and not list(lay.backups.glob('*-pre_rollback.zip'))


@pytest.mark.parametrize('name', ['..\\..\\obcy.zip', '../pf-backup-20260101T000000Z-pre_upgrade.zip', 'pf-backup-20260101T000000Z-manual.zip'])
def test_a_tampered_request_never_points_outside_the_backups(upgraded, name):
    lay = upgraded['lay']
    (lay.home / ops.ROLLBACK_REQUEST).write_text(json.dumps({'from': APP_VERSION, 'to': PREVIOUS, 'pre_upgrade': name}), encoding='utf-8')
    with pytest.raises(ops.OpsError, match='nic nie zmieniono'):
        ops.rollback_prepare(lay, upgraded['prev'])
    assert note(lay) == ['przed aktualizacją', 'po aktualizacji']


def test_confirmation_and_rollback_exclude_each_other(upgraded, monkeypatch):
    """A confirmation arriving while a rollback request is being checked (two tabs, two administrators)."""
    lay, install, outcome = upgraded['lay'], upgraded['install'], {}

    def confirm():
        try:
            ops.confirm_upgrade(lay, install, 'admin-2')
            outcome['confirm'] = 'ok'
        except ops.OpsError as exc:
            outcome['confirm'] = str(exc)
    verify, started = ops.verify_backup, []

    def verify_slowly(path):
        if not started:
            started.append(threading.Thread(target=confirm))
            started[0].start()
            started[0].join(1.5)  # without mutual exclusion the confirmation finishes here
        return verify(path)
    monkeypatch.setattr(ops, 'verify_backup', verify_slowly)
    ops.request_rollback(lay, install, 'admin', spawn=lambda a: None)
    started[0].join(30)
    assert outcome['confirm'] != 'ok' and 'trwa wycofywanie' in outcome['confirm']
    assert upgraded['prev'].exists() and (lay.home / ops.ROLLBACK_REQUEST).exists()
    history = json.loads((lay.home / ops.DECISION_FILE).read_text(encoding='utf-8'))['history']
    assert [h['decision'] for h in history] == ['ROLLBACK_REQUESTED']


def test_a_confirmation_of_an_earlier_upgrade_does_not_confirm_this_one(upgraded):
    """The same version installed again later (after a return to the previous one): the old confirmation must not remove
    the possibility of a rollback of the new upgrade."""
    lay = upgraded['lay']
    (lay.home / ops.DECISION_FILE).write_text(json.dumps({'decision': 'CONFIRMED', 'version': APP_VERSION, 'previous': PREVIOUS, 'by': 'admin',
                                                          'at': '2025-12-01T10:00:00Z', 'pre_upgrade': 'pf-backup-20251201T090000Z-pre_upgrade.zip',
                                                          'history': []}), encoding='utf-8')
    st = ops.upgrade_status(lay, upgraded['install'])
    assert st['pending'] and st['can_rollback'] and not st['confirmed']
    entry = ops.confirm_upgrade(lay, upgraded['install'], 'admin')
    assert entry['pre_upgrade'] == upgraded['copy'] and ops.upgrade_status(lay, upgraded['install'])['confirmed']


def test_an_interrupted_rollback_is_repeated_with_the_same_restore_point(upgraded, monkeypatch):
    lay = upgraded['lay']
    request = ops.request_rollback(lay, upgraded['install'], 'admin', spawn=lambda a: None)
    swap, calls = ops._swap, []

    def crash(lay_, journal, hook=None):
        if not calls:
            calls.append(1)

            def interrupt(item):
                raise RuntimeError('awaria zasilania')
            return swap(lay_, journal, interrupt)
        return swap(lay_, journal, hook)
    monkeypatch.setattr(ops, '_swap', crash)
    with pytest.raises(RuntimeError):
        ops.rollback_prepare(lay, upgraded['prev'])
    assert lay.journal.exists()
    for _ in range(2):  # resumed after the restart, and once more (crash after the data, before the program directories)
        result = ops.rollback_prepare(lay, upgraded['prev'])
        assert result['restored'] == request['pre_upgrade'] and note(lay) == ['przed aktualizacją']
    assert {'data': ops.db_version(lay.data_db), 'control': ops.db_version(lay.auth_db)} == upgraded['old_schema']
    saved = sorted(lay.backups.glob('*-pre_rollback.zip'))
    assert saved and any(ops.verify_backup(p)['schema']['data'] == ops.expected_versions()['data'] for p in saved)
    ops.backup(lay, 'MANUAL', keep=1)
    assert all(p.exists() for p in saved)


def test_after_the_rollback_the_data_belongs_to_the_previous_version(upgraded):
    """Otherwise a repeated upgrade would not take its own copy at the first start and would keep the old restore point."""
    lay = upgraded['lay']
    ops.request_rollback(lay, upgraded['install'], 'admin', spawn=lambda a: None)
    ops.rollback_prepare(lay, upgraded['prev'])
    (lay.home / ops.ROLLBACK_REQUEST).unlink()
    assert json.loads((lay.home / 'app_version.json').read_text(encoding='utf-8'))['version'] == PREVIOUS
    note(lay, 'praca w poprzedniej wersji')
    ops.prepare(lay.home, 'LOCAL')  # upgraded again
    app = json.loads((lay.home / 'app_version.json').read_text(encoding='utf-8'))
    assert app['version'] == APP_VERSION and app['pre_upgrade'] != upgraded['copy']
    assert restored(upgraded) == ['przed aktualizacją', 'praca w poprzedniej wersji']


# --- the diagnostic package (Sprint 12 / M-06) ---

@pytest.mark.parametrize('text', [r'C:\Users\Jan Kowalski\AppData\Local\ProjectFlowAI\logs\projectflow.log (12 KB)',
                                  r"[WinError 5] Odmowa dostępu: 'C:\\Users\\Jan Kowalski\\dane x.txt'",
                                  r'\\serwer\udział Kowalski\Projekt X\plik.xlsx nie istnieje', '/home/jan/dane Kowalski/y.sqlite'])
def test_paths_with_spaces_are_removed_whole(text):
    from project_flow.diagnostics import scrub
    out = scrub(text)
    assert '<ścieżka>' in out and 'Kowalski' not in out and 'Projekt X' not in out, out
    assert scrub('stan OK: 3/4 źródeł, wersja 0.3.0') == 'stan OK: 3/4 źródeł, wersja 0.3.0'  # ordinary text stays


def test_decisions_leave_no_login_in_the_log(upgraded, caplog):
    caplog.set_level('INFO', logger='project_flow.ops')
    ops.request_rollback(upgraded['lay'], upgraded['install'], 'jan.kowalski', spawn=lambda a: None)
    (upgraded['lay'].home / ops.ROLLBACK_REQUEST).unlink()
    ops.confirm_upgrade(upgraded['lay'], upgraded['install'], 'jan.kowalski')
    assert 'requested' in caplog.text and 'confirmed' in caplog.text and 'jan.kowalski' not in caplog.text

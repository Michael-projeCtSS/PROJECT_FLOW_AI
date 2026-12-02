"""0.3.0-beta.1 (PO decision before the pilot): manual confirmation of an upgrade.

The first successful start no longer removes the previous program: an administrator decides in the Diagnostics Center —
confirm (previous program removed), roll back (Maintenance.exe after the launcher closes; current data saved as
PRE_ROLLBACK, the PRE_UPGRADE copy restored by the CURRENT program), or decide later. Versions and schemas are checked;
the state lives in files of the data directory (survives a crash or a restart); engineers see nothing of it.
The built-package part (launcher, Maintenance.exe) is covered by tests/test_windows_upgrade_previous.py."""
import json
import re
import sqlite3
import threading
import time

import pytest
from starlette.testclient import TestClient

from project_flow import ops, store
from project_flow.web.admin import APP_VERSION
from project_flow.web.app import WebConfig, create_app

PREVIOUS = '0.2.0-beta.1'
ADMIN_PASSWORD, USER_PASSWORD = 'Aktualizacja-Admin-2026', 'Aktualizacja-Uzytkownik-2026'


@pytest.fixture
def upgraded(tmp_path, monkeypatch):
    """A data directory as a real upgrade leaves it: data v12 + PRE_UPGRADE copy, then migrated to the current schema by
    the new program; the installed program and the previous one (<install>.prev) next to it."""
    home = tmp_path / 'Dane ąę'
    monkeypatch.setattr(store, 'MIGRATIONS', store.MIGRATIONS[:12])
    lay, _ = ops.prepare(home, 'LOCAL')
    old_schema = {'data': ops.db_version(lay.data_db), 'control': ops.db_version(lay.auth_db)}
    ops.backup(lay, 'PRE_UPGRADE')
    monkeypatch.undo()
    lay, _ = ops.prepare(home, 'LOCAL')
    (lay.home / 'app_version.json').write_text(json.dumps({'version': APP_VERSION, 'schema': ops.expected_versions(), 'previous': PREVIOUS}),
                                               encoding='utf-8')
    install = tmp_path / 'Programy ść' / 'ProjectFlow AI'
    install.mkdir(parents=True)
    (install / 'Maintenance.exe').write_bytes(b'MZ')
    (install / 'release.json').write_text(json.dumps({'version': APP_VERSION, 'schema': ops.expected_versions()}), encoding='utf-8')
    prev = ops.previous_program(install)
    prev.mkdir()
    (prev / 'release.json').write_text(json.dumps({'version': PREVIOUS, 'schema': old_schema}), encoding='utf-8')
    return {'lay': lay, 'install': install, 'prev': prev, 'old_schema': old_schema}


def schema(lay):
    return {'data': ops.db_version(lay.data_db), 'control': ops.db_version(lay.auth_db)}


def test_first_start_confirms_nothing_and_every_check_passes(upgraded):
    st = ops.upgrade_status(upgraded['lay'], upgraded['install'])
    assert st['available'] and st['pending'] and not st['confirmed']
    assert (st['current'], st['previous'], st['opened_by']) == (APP_VERSION, PREVIOUS, APP_VERSION)
    assert all(c['ok'] for c in st['checks']) and st['can_confirm'] and st['can_rollback']
    assert ops.upgrade_status(upgraded['lay'], None) == {'available': False, 'pending': False}  # run from the source code


def test_confirm_removes_the_previous_program_and_keeps_recovery_points(upgraded):
    lay = upgraded['lay']
    entry = ops.confirm_upgrade(lay, upgraded['install'], 'admin')
    assert entry['decision'] == 'CONFIRMED' and entry['version'] == APP_VERSION and entry['by'] == 'admin'
    assert not upgraded['prev'].exists()
    decision = json.loads((lay.home / ops.DECISION_FILE).read_text(encoding='utf-8'))
    assert decision['decision'] == 'CONFIRMED' and decision['history'][-1]['by'] == 'admin'
    assert list(lay.backups.glob('*-pre_upgrade.zip'))  # the copy stays
    st = ops.upgrade_status(lay, upgraded['install'])
    assert not st['pending'] and not st['can_rollback']
    with pytest.raises(ops.OpsError, match='Brak aktualizacji'):
        ops.confirm_upgrade(lay, upgraded['install'], 'admin')


def test_confirm_refused_when_program_and_data_disagree(upgraded):
    lay = upgraded['lay']
    (lay.home / 'app_version.json').write_text(json.dumps({'version': '9.9.9', 'previous': PREVIOUS}), encoding='utf-8')
    assert not ops.upgrade_status(lay, upgraded['install'])['can_confirm']
    with pytest.raises(ops.OpsError, match='Program i dane w tej samej wersji'):
        ops.confirm_upgrade(lay, upgraded['install'], 'admin')
    assert upgraded['prev'].exists()


def test_rollback_request_checks_then_starts_the_maintenance_tool(upgraded):
    lay, calls = upgraded['lay'], []
    req = ops.request_rollback(lay, upgraded['install'], 'admin', spawn=calls.append)
    assert (req['from'], req['to'], req['by']) == (APP_VERSION, PREVIOUS, 'admin') and req['pre_upgrade'].endswith('-pre_upgrade.zip')
    args = calls[0]
    assert args[0].endswith('Maintenance.exe') and args[1:4] == ['/rollback', '/S', '/WAITLAUNCHER'] and f'/DATA={lay.home}' in args
    assert json.loads((lay.home / ops.ROLLBACK_REQUEST).read_text(encoding='utf-8'))['to'] == PREVIOUS  # survives a crash or restart
    assert json.loads((lay.home / ops.DECISION_FILE).read_text(encoding='utf-8'))['decision'] == 'ROLLBACK_REQUESTED'
    st = ops.upgrade_status(lay, upgraded['install'])
    assert st['request'] and not st['can_confirm'] and not st['can_rollback']
    with pytest.raises(ops.OpsError, match='już zlecone'):
        ops.request_rollback(lay, upgraded['install'], 'admin', spawn=calls.append)
    with pytest.raises(ops.OpsError, match='trwa wycofywanie'):
        ops.confirm_upgrade(lay, upgraded['install'], 'admin')
    assert len(calls) == 1 and schema(lay) == ops.expected_versions()  # nothing changed in the data by the request itself


def test_rollback_refused_when_the_copy_does_not_match_the_previous_program(upgraded):
    lay, calls = upgraded['lay'], []
    (upgraded['prev'] / 'release.json').write_text(json.dumps({'version': PREVIOUS, 'schema': {'data': 11, 'control': 23}}), encoding='utf-8')
    assert not ops.upgrade_status(lay, upgraded['install'])['can_rollback']
    with pytest.raises(ops.OpsError, match='Kopia PRE_UPGRADE zgodna'):
        ops.request_rollback(lay, upgraded['install'], 'admin', spawn=calls.append)
    assert not calls and not (lay.home / ops.ROLLBACK_REQUEST).exists()


def test_rollback_refused_without_a_pre_upgrade_copy_or_previous_program(upgraded):
    lay = upgraded['lay']
    for copy in lay.backups.glob('*-pre_upgrade.zip'):
        copy.unlink()
    with pytest.raises(ops.OpsError):
        ops.request_rollback(lay, upgraded['install'], 'admin', spawn=lambda a: None)
    with pytest.raises(ops.OpsError, match='Brak kopii PRE_UPGRADE'):
        ops.rollback_prepare(lay, upgraded['prev'])


def test_a_failed_start_of_the_tool_leaves_nothing_behind(upgraded):
    def broken(args):
        raise OSError('brak pliku')
    with pytest.raises(ops.OpsError, match='nic nie zmieniono'):
        ops.request_rollback(upgraded['lay'], upgraded['install'], 'admin', spawn=broken)
    assert not (upgraded['lay'].home / ops.ROLLBACK_REQUEST).exists() and ops.upgrade_status(upgraded['lay'], upgraded['install'])['can_rollback']


def test_a_slow_start_of_the_tool_does_not_hold_the_answer_and_a_late_failure_is_recorded(upgraded, monkeypatch):
    """Windows held the first start of the freshly installed Maintenance.exe for 26 s; the administrator's answer waited with it."""
    lay, release = upgraded['lay'], threading.Event()
    monkeypatch.setattr(ops, 'START_WAIT', 0.2)

    def slow_then_broken(args):
        assert release.wait(30)
        raise OSError('brak pliku')
    started = time.monotonic()
    ops.request_rollback(lay, upgraded['install'], 'admin', spawn=slow_then_broken)
    assert time.monotonic() - started < 5 and (lay.home / ops.ROLLBACK_REQUEST).exists()
    release.set()
    for thread in threading.enumerate():
        if thread.name == 'rollback-start':
            thread.join(30)
    st = ops.upgrade_status(lay, upgraded['install'])
    assert st['request'] is None and st['pending'] and st['can_rollback'] and st['can_confirm']
    assert st['result']['result'] == 'FAILED' and 'brak pliku' in st['result']['detail']


def test_rollback_prepare_saves_current_data_and_restores_the_previous_schema(upgraded):
    lay = upgraded['lay']
    result = ops.rollback_prepare(lay, upgraded['prev'])
    assert schema(lay) == upgraded['old_schema'] and result['previous_version'] == PREVIOUS
    pre = result['pre_rollback_backup']
    assert pre and pre.endswith('-pre_rollback.zip')
    assert ops.verify_backup(lay.backups / pre)['schema']['data'] == ops.expected_versions()['data']  # the data changed after the upgrade
    ops.backup(lay, 'MANUAL', keep=1)  # rotation never removes recovery points
    assert (lay.backups / pre).exists() and list(lay.backups.glob('*-pre_upgrade.zip'))


def test_rollback_prepare_refuses_a_schema_mismatch_without_touching_the_data(upgraded):
    lay = upgraded['lay']
    (upgraded['prev'] / 'release.json').write_text(json.dumps({'version': PREVIOUS, 'schema': {'data': 11, 'control': 23}}), encoding='utf-8')
    with pytest.raises(ops.OpsError, match='wycofanie przerwane, nic nie zmieniono'):
        ops.rollback_prepare(lay, upgraded['prev'])
    assert schema(lay) == ops.expected_versions() and not list(lay.backups.glob('*-pre_rollback.zip'))


def test_console_confirmation_needs_an_active_administrator(upgraded, monkeypatch):
    lay = upgraded['lay']
    monkeypatch.setattr(ops, 'install_dir', lambda: upgraded['install'])
    assert ops.main(['confirm-upgrade', '--home', str(lay.home), '--username', 'nikt']) == 2 and upgraded['prev'].exists()


# --- Diagnostics Center: administrator only ---

def client_for(upgraded):
    lay = upgraded['lay']
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, mode='LOCAL', home=lay.home, setup_token='kod-upgrade',
                               install_dir=upgraded['install'], allowed_hosts=('testserver',)))
    return TestClient(app, follow_redirects=False)


def login(client, username, password):
    token = re.search(r'name="csrf" value="([^"]+)"', client.get('/login').text).group(1)
    assert client.post('/login', data={'csrf': token, 'username': username, 'password': password}).status_code == 303


def csrf(client, url):
    return re.search(r'name="csrf" value="([^"]+)"', client.get(url).text).group(1)


@pytest.fixture
def admin(upgraded):
    c = client_for(upgraded)
    c.post('/setup', data={'token': 'kod-upgrade', 'organization': 'Biuro testowe', 'username': 'admin', 'display_name': 'Administrator',
                           'password': ADMIN_PASSWORD, 'confirm': ADMIN_PASSWORD})
    login(c, 'admin', ADMIN_PASSWORD)
    return c


def test_diagnostics_center_offers_three_choices_to_the_administrator(admin, upgraded):
    page = admin.get('/admin/diagnostics').text
    for text in ('Zatwierdź aktualizację', 'Wycofaj aktualizację', 'Zdecyduj później', 'pierwsze uruchomienie niczego nie zatwierdza',
                 'kopii PRE_ROLLBACK'):
        assert text in page, text
    assert 'czeka na Twoją decyzję' in admin.get('/admin').text  # a short notice on the administration dashboard
    r = admin.post('/admin/diagnostics/upgrade', data={'csrf': csrf(admin, '/admin/diagnostics'), 'action': 'later'})
    assert r.status_code == 200 and 'Decyzję odłożono' in r.text and upgraded['prev'].exists()


def test_a_failed_rollback_is_explained_while_the_upgrade_still_waits(admin, upgraded):
    result = upgraded['lay'].home / ops.ROLLBACK_RESULT
    result.write_text(json.dumps({'result': 'FAILED', 'from': APP_VERSION, 'to': None, 'detail': 'brak miejsca', 'at': '2026-12-02T08:00:00Z'}),
                      encoding='utf-8')
    page = admin.get('/admin/diagnostics').text
    assert 'Wycofanie nie powiodło się' in page and 'brak miejsca' in page and 'Zdecyduj później' in page
    # an outcome of an earlier rollback (another version, or a successful one) says nothing about this upgrade
    result.write_text(json.dumps({'result': 'OK', 'from': APP_VERSION, 'to': PREVIOUS, 'detail': '', 'at': '2026-12-02T08:00:00Z'}), encoding='utf-8')
    assert 'Wycofanie nie powiodło się' not in admin.get('/admin/diagnostics').text


def test_rollback_needs_the_acknowledgement_and_confirm_is_audited(admin, upgraded):
    lay = upgraded['lay']
    r = admin.post('/admin/diagnostics/upgrade', data={'csrf': csrf(admin, '/admin/diagnostics'), 'action': 'rollback'})
    assert r.status_code == 400 and 'Zaznacz, że rozumiesz' in r.text and not (lay.home / ops.ROLLBACK_REQUEST).exists()
    r = admin.post('/admin/diagnostics/upgrade', data={'csrf': csrf(admin, '/admin/diagnostics'), 'action': 'confirm'})
    assert r.status_code == 200 and 'zatwierdzona' in r.text and not upgraded['prev'].exists()
    conn = sqlite3.connect(lay.auth_db)
    actions = [a for (a,) in conn.execute('SELECT action FROM audit_log ORDER BY id')]
    conn.close()
    assert 'UPGRADE_CONFIRMED' in actions and 'UPGRADE_DECISION_REFUSED' in actions
    assert admin.post('/admin/diagnostics/upgrade', data={'csrf': 'forged', 'action': 'confirm'}).status_code == 403


def test_engineers_see_nothing_and_cannot_decide(admin, upgraded):
    page = admin.post('/admin/users', data={'csrf': csrf(admin, '/admin/users'), 'username': 'inzynier', 'display_name': 'Inżynier',
                                            'system_role': 'USER'}).text
    temporary = re.search(r'<code>([^<]+)</code>', page).group(1)
    user = client_for(upgraded)
    login(user, 'inzynier', temporary)
    user.post('/account/password', data={'csrf': csrf(user, '/account/password'), 'current': temporary, 'new': USER_PASSWORD,
                                         'confirm': USER_PASSWORD})
    home = user.get('/home').text
    assert 'aktualizac' not in home.lower()
    assert user.post('/admin/diagnostics/upgrade', data={'csrf': csrf(user, '/home'), 'action': 'confirm'}).status_code == 403
    assert upgraded['prev'].exists()

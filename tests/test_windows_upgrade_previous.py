"""0.3.0-beta.1: upgrade from the PREVIOUS release with a data schema migration, on built packages, with the manual
confirmation decided by the administrator (PO decision before the pilot).

Runs only on Windows with PF_INSTALLER_TESTS=1, the current package (PF_INSTALLER, default dist/) and the package of the
previous release (PF_INSTALLER_PREVIOUS, e.g. 0.2.0-beta.1 built from its release branch). Scenario: previous release ->
first administrator (data v12) -> upgrade and start (migration, the same account; the start confirms NOTHING) ->
rollback requested in the Diagnostics Center (Maintenance.exe: PRE_ROLLBACK of the current data, PRE_UPGRADE restored by
the current program, previous program back) -> upgrade again -> a rollback request interrupted by a "crash" is finished
(the headless launcher refuses to start meanwhile) -> upgrade again -> confirmation in the Diagnostics Center (previous
program removed, later rollback refused, the verified PRE_UPGRADE copy kept) -> the previous release refused on the newer
data (exit code 3). PF_INSTALLER_GUI=1 adds the windowed launcher: it closes on a request and resumes an interrupted one.
"""
import http.cookiejar
import json
import os
import re
import shutil
import sqlite3
import time
import uuid
from pathlib import Path

import pytest

from test_windows_installer import SETUP, call, install, launcher, registry, run, version_of

PREVIOUS = Path(os.environ['PF_INSTALLER_PREVIOUS']) if os.environ.get('PF_INSTALLER_PREVIOUS') else None
PASSWORD = 'Aktualizacja-Haslo-2026'

pytestmark = pytest.mark.skipif(os.name != 'nt' or os.environ.get('PF_INSTALLER_TESTS') != '1' or not SETUP.exists()
                                or PREVIOUS is None or not PREVIOUS.exists(),
                                reason='upgrade from the previous release: Windows, PF_INSTALLER_TESTS=1, PF_INSTALLER and PF_INSTALLER_PREVIOUS')


@pytest.fixture(scope='module')
def env():
    existing = registry()
    if existing and 'pf ąę' not in existing['InstallLocation']:
        pytest.skip(f'a real ProjectFlow AI installation exists ({existing["InstallLocation"]}) — not touched by tests')
    base = Path(os.environ.get('TEMP', r'C:\Temp')) / f'pf ąę up {uuid.uuid4().hex[:4]}'
    e = {'base': base, 'target': base / 'Programy ść' / 'ProjectFlow AI', 'data': base / 'Dane Użytkownika', 'logs': base / 'logi'}
    e['logs'].mkdir(parents=True)
    yield e
    if (e['target'] / 'ProjectFlow AI.exe').exists():
        run(e['target'] / 'ProjectFlow AI.exe', '--stop', '--data', str(e['data']))
    if (e['target'] / 'Maintenance.exe').exists():
        run(e['target'] / 'Maintenance.exe', '/uninstall', '/S', f'/DATA={e["data"]}')
    shutil.rmtree(base, ignore_errors=True)


def schema(e) -> dict:
    out = {}
    for key, name in (('data', 'data.sqlite'), ('control', 'control.sqlite')):
        conn = sqlite3.connect(e['data'] / 'data' / name)
        try:
            out[key] = conn.execute('PRAGMA user_version').fetchone()[0]
        finally:
            conn.close()
    return out


def session(url: str):
    jar = http.cookiejar.CookieJar()
    token = re.search(r'name="csrf" value="([^"]+)"', call(url + 'login', jar=jar)[1]).group(1)
    status = call(url + 'login', {'csrf': token, 'username': 'admin', 'password': PASSWORD}, jar=jar)[0]
    return jar if status == 303 else None


def logs_in(url: str) -> bool:
    return session(url) is not None


def decide(url: str, action: str, **extra):
    """The administrator's choice in the Diagnostics Center (real form, CSRF, session)."""
    jar = session(url)
    page = call(url + 'admin/diagnostics', jar=jar)[1]
    assert 'Zatwierdź aktualizację' in page and 'Wycofaj aktualizację' in page and 'Zdecyduj później' in page
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    return call(url + 'admin/diagnostics/upgrade', {'csrf': token, 'action': action, **extra}, jar=jar)


def wait_for(predicate, seconds=300):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(2)
    return False


def upgrade_and_start(env, log):
    assert install(env, SETUP, log=log).returncode == 0, (env['logs'] / log).read_text(encoding='utf-8')
    code, result = launcher(env, '--start')
    assert code == 0 and result['server_version'] == version_of(env), result
    return result['url']


def test_upgrade_from_previous_release_migrates_rolls_back_and_refuses_the_older_program(env):
    assert install(env, PREVIOUS, log='previous.log').returncode == 0
    previous = version_of(env)
    code, result = launcher(env, '--start', '--setup-code', 'POPRZEDNIA2026')
    assert code == 0 and result['ok'], result
    status, _, headers = call(result['url'] + 'setup', {'token': 'POPRZEDNIA2026', 'organization': 'Biuro testowe (syntetyczne)', 'username': 'admin',
                                                        'display_name': 'Administrator testowy', 'password': PASSWORD, 'confirm': PASSWORD})
    assert status == 303 and logs_in(result['url'])
    old_schema = schema(env)
    launcher(env, '--stop')
    prev_dir = env['target'].parent / 'ProjectFlow AI.prev'

    # 1. upgrade and start: migration, the same administrator — and the start confirms NOTHING
    url = upgrade_and_start(env, 'upgrade.log')
    current = version_of(env)
    new_schema = schema(env)
    assert current != previous and new_schema['data'] > old_schema['data'] and logs_in(url), (old_schema, new_schema)
    assert prev_dir.exists() and list((env['data'] / 'backups').glob('*-pre_upgrade.zip'))
    assert json.loads((env['data'] / 'app_version.json').read_text(encoding='utf-8'))['previous'] == previous

    # 2. rollback requested by the administrator in the Diagnostics Center (after the migration, while the app runs)
    status, page, _ = decide(url, 'rollback')  # without the acknowledgement: refused, nothing changed
    assert status == 400 and 'Zaznacz, że rozumiesz' in page and not (env['data'] / 'upgrade_rollback.request').exists()
    status, page, _ = decide(url, 'rollback', acknowledge='1')
    assert status == 200 and 'Wycofanie do ' + previous + ' rozpoczęte' in page, page[-800:]
    assert wait_for(lambda: version_of(env) == previous and not (env['data'] / 'upgrade_rollback.request').exists()), \
        [p.read_text(encoding='utf-8', errors='replace')[-1500:] for p in (env['data'] / 'logs').glob('rollback-*.log')]
    result = json.loads((env['data'] / 'upgrade_rollback.result.json').read_text(encoding='utf-8'))
    assert result['result'] == 'OK' and (result['from'], result['to']) == (current, previous)
    assert schema(env) == old_schema and registry()['DisplayVersion'] == previous
    assert list((env['data'] / 'backups').glob('*-pre_rollback.zip'))  # the data changed after the upgrade is kept
    code, result = launcher(env, '--start')
    assert code == 0 and result['server_version'] == previous and logs_in(result['url']), result
    launcher(env, '--stop')

    # 3. a rollback request interrupted by a "crash" (recorded, tool never ran): the headless launcher refuses to start the
    #    application until it is finished; the maintenance tool finishes it
    url = upgrade_and_start(env, 'upgrade-2.log')
    launcher(env, '--stop')
    (env['data'] / 'upgrade_rollback.request').write_text(json.dumps({'from': current, 'to': previous, 'by': 'admin', 'at': '2026-12-02T08:00:00Z'}),
                                                          encoding='utf-8')
    code, result = launcher(env, '--start')
    assert code != 0 and 'Wycofanie aktualizacji zostało zlecone' in (result.get('error') or ''), result
    p = run(env['target'] / 'Maintenance.exe', '/rollback', '/S', f'/DATA={env["data"]}', f'/LOG={env["logs"] / "rollback-resume.log"}')
    assert p.returncode == 0 and version_of(env) == previous and schema(env) == old_schema, (env['logs'] / 'rollback-resume.log').read_text(encoding='utf-8')
    assert not (env['data'] / 'upgrade_rollback.request').exists()

    # 4. upgrade again and confirm in the Diagnostics Center: the previous program goes, a later rollback is refused,
    #    the verified PRE_UPGRADE copy with the old schema stays for an IT recovery
    url = upgrade_and_start(env, 'upgrade-3.log')
    status, page, _ = decide(url, 'later')
    assert status == 200 and 'Decyzję odłożono' in page and prev_dir.exists()
    status, page, _ = decide(url, 'confirm')
    assert status == 200 and 'zatwierdzona' in page and not prev_dir.exists()
    launcher(env, '--stop')
    p = run(env['target'] / 'Maintenance.exe', '/rollback', '/S', f'/DATA={env["data"]}', f'/LOG={env["logs"] / "rollback-late.log"}')
    assert p.returncode != 0 and version_of(env) == current and schema(env) == new_schema
    py = env['target'] / 'runtime' / 'python.exe'
    verified = [json.loads(run(py, '-I', '-X', 'utf8', '-m', 'project_flow.ops', 'verify', str(c)).stdout.decode('utf-8'))
                for c in sorted((env['data'] / 'backups').glob('*-pre_upgrade.zip'))]
    assert any(v['schema'] == {'data': old_schema['data'], 'control': old_schema['control']} for v in verified), verified

    # 5. the previous release on the newer data: refused by the installer (exit code 3), nothing changed
    p = install(env, PREVIOUS, log='older-on-newer.log')
    assert p.returncode == 3 and version_of(env) == current, (env['logs'] / 'older-on-newer.log').read_text(encoding='utf-8')
    assert schema(env) == new_schema


NEXT = Path(os.environ['PF_INSTALLER_NEXT']) if os.environ.get('PF_INSTALLER_NEXT') else None


@pytest.fixture
def launcher_settings():
    """The launcher reads its settings with GetFolderPath, which ignores a changed APPDATA, so the file can only be the
    current user's. An existing one is never touched (the test is skipped); the temporary one is removed."""
    path = Path(os.environ['APPDATA']) / 'ProjectFlowAI' / 'launcher.ini'
    if path.exists():
        pytest.skip(f'launcher settings exist ({path}) — not touched by tests')
    created_dir = not path.parent.exists()
    path.parent.mkdir(exist_ok=True)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)
        if created_dir:
            path.parent.rmdir()


@pytest.mark.skipif(os.environ.get('PF_INSTALLER_GUI') != '1' or NEXT is None,
                    reason='windowed launcher on the desktop: PF_INSTALLER_GUI=1 and PF_INSTALLER_NEXT (an upgrade package)')
def test_windowed_launcher_closes_on_a_request_and_resumes_an_interrupted_rollback(env, launcher_settings):
    """The current version installed (by the scenario above, confirmed, or here): an upgrade to the test package is pending;
    the windowed launcher (settings file of the fixture, so no questions) closes by itself when a rollback is requested and,
    started again with the request still pending, starts the maintenance tool and closes — the rollback finishes."""
    import subprocess
    from test_windows_installer import clean_env
    if not (env['target'] / 'release.json').exists():  # run alone
        upgrade_and_start(env, 'gui-install.log')
        launcher(env, '--stop')
    before = version_of(env)
    assert install(env, NEXT, log='gui-upgrade.log').returncode == 0
    assert version_of(env) != before and (env['target'].parent / 'ProjectFlow AI.prev').exists()
    launcher_settings.write_text(f'DataDir={env["data"]}' + chr(10), encoding='utf-8')
    gui_env = clean_env()
    request = env['data'] / 'upgrade_rollback.request'
    proc = subprocess.Popen([str(env['target'] / 'ProjectFlow AI.exe')], env=gui_env)
    try:
        time.sleep(5)
        assert proc.poll() is None  # the window is open (holds the program files)
        request.write_text(json.dumps({'from': version_of(env), 'to': before, 'by': 'admin', 'at': '2026-12-02T08:00:00Z'}), encoding='utf-8')
        assert wait_for(lambda: proc.poll() is not None, 30)  # closed by itself
    finally:
        if proc.poll() is None:
            proc.kill()
    proc = subprocess.Popen([str(env['target'] / 'ProjectFlow AI.exe')], env=gui_env)  # started again: resumes the rollback and closes
    try:
        assert wait_for(lambda: proc.poll() is not None, 60)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert wait_for(lambda: not request.exists() and version_of(env) == before, 300)
    assert json.loads((env['data'] / 'upgrade_rollback.result.json').read_text(encoding='utf-8'))['result'] == 'OK'

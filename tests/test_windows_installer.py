"""Sprint 10 / ETAP M: the BUILT Windows installer (not the source tree), end to end.

Runs only on Windows with PF_INSTALLER_TESTS=1 and the packages built by tools/build_windows.py:
PF_INSTALLER (default dist/ProjectFlowAI-Setup-x64.exe) and, for upgrade/rollback, PF_INSTALLER_NEXT (a labelled
build, e.g. --version 9.9.9-upgrade-test). Paths contain spaces and Polish letters; the installed launcher and runtime
run with a scrubbed environment (no PYTHONPATH/PYTHONHOME/VIRTUAL_ENV, PATH without any Python).

Scenarios: long path refused · fresh install (files, uninstall entry, integrity) · runtime loads modules only from the
installation · launcher start (readiness, identity) · first-run setup with the launcher's code · backup + verify ·
stop and restart (data kept) · locked program files during an upgrade (refused, old version intact) · interrupted
installation (old version intact, next run cleans up) · upgrade while running (stopped by token, PRE_UPGRADE backup,
previous kept, new version serves the data) · rollback (previous program + PRE_UPGRADE data) · downgrade on newer data
refused · uninstall keeps data · reinstall serves the old data · uninstall with explicit purge.
Sprint 10 (P0 login): the management demo started by the installed launcher — every account listed on its login page
logs in through the real form, before and after the upgrade; the LOCAL login page never lists accounts.
"""
import http.cookiejar
import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SETUP = Path(os.environ.get('PF_INSTALLER', ROOT / 'dist' / 'ProjectFlowAI-Setup-x64.exe'))
NEXT = Path(os.environ['PF_INSTALLER_NEXT']) if os.environ.get('PF_INSTALLER_NEXT') else None
REG = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectFlowAI'

pytestmark = pytest.mark.skipif(os.name != 'nt' or os.environ.get('PF_INSTALLER_TESTS') != '1' or not SETUP.exists(),
                                reason='built-installer test: Windows, PF_INSTALLER_TESTS=1 and dist/ProjectFlowAI-Setup-x64.exe')


def clean_env() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('PYTHON', 'VIRTUAL_ENV', 'PF_', 'PROJECTFLOW'))}
    system = os.environ.get('SystemRoot', r'C:\Windows')
    env['PATH'] = os.pathsep.join([str(Path(system) / 'System32'), system])  # no Python, no Git, no developer tools
    return env


def run(exe: Path, *args, timeout=600) -> subprocess.CompletedProcess:
    return subprocess.run([str(exe), *args], env=clean_env(), capture_output=True, timeout=timeout)


def registry():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG) as k:
            return {n: winreg.QueryValueEx(k, n)[0] for n in ('DisplayVersion', 'InstallLocation', 'UninstallString')}
    except OSError:
        return None


@pytest.fixture(scope='module')
def env():
    existing = registry()
    if existing and 'pf ąę' not in existing['InstallLocation']:
        pytest.skip(f'a real ProjectFlow AI installation exists ({existing["InstallLocation"]}) — not touched by tests')
    base = Path(os.environ.get('TEMP', r'C:\Temp')) / f'pf ąę {uuid.uuid4().hex[:4]}'
    e = {'base': base, 'target': base / 'Programy ść' / 'ProjectFlow AI', 'data': base / 'Dane Użytkownika', 'logs': base / 'logi',
         'demo': base / 'Demonstracja ąę'}
    e['logs'].mkdir(parents=True)
    yield e
    launcher = e['target'] / 'ProjectFlow AI.exe'
    if launcher.exists():
        run(launcher, '--stop', '--data', str(e['data']))
        run(launcher, '--stop', '--demo', '--data', str(e['demo']))
    if (e['target'] / 'Maintenance.exe').exists():
        run(e['target'] / 'Maintenance.exe', '/uninstall', '/S', f'/DATA={e["data"]}')
    shutil.rmtree(base, ignore_errors=True)


def install(e, setup=SETUP, *extra, log='install.log'):
    return run(setup, '/S', f'/D={e["target"]}', f'/DATA={e["data"]}', '/NODESKTOP', '/NOSTARTMENU', f'/LOG={e["logs"] / log}', *extra)


def launcher(e, mode, *extra, data=None):
    result = e['logs'] / f'launcher-{mode.strip("-")}-{uuid.uuid4().hex[:6]}.json'
    p = run(e['target'] / 'ProjectFlow AI.exe', mode, '--data', str(data or e['data']), '--result', str(result), *extra, timeout=300)
    return p.returncode, json.loads(result.read_text(encoding='utf-8')) if result.exists() else {}


def call(url, data=None, jar=None, headers=None):
    # `jar if ... is not None`: an EMPTY CookieJar is falsy (len 0) — `jar or CookieJar()` silently dropped the login cookie
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar if jar is not None else http.cookiejar.CookieJar()), NoRedirect())
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data is not None else None, headers=headers or {})
    try:
        with opener.open(req, timeout=10) as r:
            return r.status, r.read().decode('utf-8'), dict(r.headers)
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode('utf-8', 'replace'), dict(err.headers)
    except urllib.error.URLError:
        return 0, '', {}  # nothing listens (stopped)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def demo_logins(e):
    """Sprint 10 (P0 login): the management demo started by the INSTALLED launcher (--demo, its own data directory);
    every account listed on its login page logs in through the real form and reaches its project or the administration."""
    code, result = launcher(e, '--start', '--demo', data=e['demo'])
    assert code == 0 and result['ok'], result
    url = result['url']
    assert json.loads(call(url + 'healthz')[1])['mode'] == 'DEMO'
    page = call(url + 'login')[1]
    listed = dict(re.findall(r'data-demo-fill data-username="([^"]+)" data-password="([^"]+)"', page))
    assert len(listed) == 9 and {'admin', 'f-kierownik', 'f-akpia', 'f-rozruch', 'f-operator'} <= set(listed), sorted(listed)
    for username, password in listed.items():
        jar = http.cookiejar.CookieJar()
        token = re.search(r'name="csrf" value="([^"]+)"', call(url + 'login', jar=jar)[1]).group(1)
        status, _, headers = call(url + 'login', {'csrf': token, 'username': username, 'password': password}, jar=jar)
        assert status == 303 and headers['location'] == '/', username
        where = 'admin' if username in ('admin', 'f-operator') else 'p/WTP-P1/dashboard'
        assert call(url + where, jar=jar)[0] == 200, (username, where)
    code, result = launcher(e, '--stop', '--demo', data=e['demo'])
    assert code == 0 and result['ok'], result
    return listed


def version_of(e):
    return json.loads((e['target'] / 'release.json').read_text(encoding='utf-8'))['version']


def test_01_long_program_path_is_refused_before_any_change(env):
    deep = env['base'] / ('d' * 60) / 'ProjectFlow AI'
    p = run(SETUP, '/S', f'/D={deep}', f'/DATA={env["data"]}', '/NODESKTOP', '/NOSTARTMENU', f'/LOG={env["logs"] / "long.log"}')
    assert p.returncode == 8 and not deep.exists()
    assert 'limit ścieżek Windows' in (env['logs'] / 'long.log').read_text(encoding='utf-8')


def test_02_fresh_install_per_user_with_spaces_and_polish_letters(env):
    p = install(env)
    assert p.returncode == 0, (env['logs'] / 'install.log').read_text(encoding='utf-8')
    for rel in ('ProjectFlow AI.exe', 'Maintenance.exe', 'release.json', 'files.sha256', 'runtime/python.exe', 'runtime/python312._pth',
                'runtime/sp/project_flow/web/app.py', 'Dokumentacja', 'LICENSES/Python-LICENSE.txt'):
        assert (env['target'] / rel).exists(), rel
    reg = registry()
    # the same directory (CI temp paths use 8.3 short names such as RUNNER~1, the installer stores the long form)
    assert os.path.samefile(reg['InstallLocation'], env['target']) and reg['DisplayVersion'] == version_of(env) and 'Maintenance.exe' in reg['UninstallString']
    assert not env['data'].exists() or not any(env['data'].iterdir())  # the program never writes into the data directory itself


def test_03_runtime_uses_only_the_installation(env):
    probe = ('import json, sys, fastapi, openpyxl, project_flow, uvicorn; '
             'print(json.dumps({"prefix": sys.prefix, "path": sys.path, "mods": [m.__file__ for m in (fastapi, openpyxl, project_flow, uvicorn)]}))')
    p = run(env['target'] / 'runtime' / 'python.exe', '-I', '-c', probe)
    assert p.returncode == 0, p.stderr.decode('utf-8', 'replace')
    info = json.loads(p.stdout.decode('utf-8'))
    target = str(env['target']).lower()
    assert all(m.lower().startswith(target) for m in info['mods']), info['mods']
    assert all(entry.lower().startswith(target) for entry in info['path'] if entry), info['path']
    assert str(ROOT).lower() not in json.dumps(info).lower()  # nothing from the developer checkout or its virtual environment


def test_04_launcher_starts_first_run_and_setup_uses_its_code(env):
    code, result = launcher(env, '--start', '--setup-code', 'LAUNCHERCODE2026')
    assert code == 0 and result['ok'] and result['url'].startswith('http://127.0.0.1:'), result
    env['url'] = result['url']
    env['pid'] = json.loads((env['data'] / 'runtime.json').read_text(encoding='utf-8'))['pid']
    status, body, _ = call(env['url'] + 'healthz')
    health = json.loads(body)
    assert status == 200 and health['version'] == version_of(env) and health['mode'] == 'LOCAL'
    status, page, _ = call(env['url'] + 'setup')
    assert status == 200 and 'Pierwsze uruchomienie' in page
    status, _, headers = call(env['url'] + 'setup', {'token': 'LAUNCHERCODE2026', 'organization': 'Biuro testowe (syntetyczne)', 'username': 'admin',
                                                     'display_name': 'Administrator testowy', 'password': 'Instalator-Haslo-2026',
                                                     'confirm': 'Instalator-Haslo-2026'})
    assert status == 303 and headers['location'] == '/login'
    jar = http.cookiejar.CookieJar()
    _, login, _ = call(env['url'] + 'login', jar=jar)
    token = re.search(r'name="csrf" value="([^"]+)"', login).group(1)
    status, _, _ = call(env['url'] + 'login', {'csrf': token, 'username': 'admin', 'password': 'Instalator-Haslo-2026'}, jar=jar)
    assert status == 303


def test_05_backup_and_verify_with_the_installed_runtime(env):
    assert (env['data'] / 'runtime.json').exists(), server_state(env)  # the server of test 04 still runs
    py = env['target'] / 'runtime' / 'python.exe'
    p = run(py, '-I', '-m', 'project_flow.ops', 'backup', '--home', str(env['data']))
    assert p.returncode == 0, p.stderr.decode('utf-8', 'replace')
    archive = sorted((env['data'] / 'backups').glob('pf-backup-*.zip'))[-1]
    assert run(py, '-I', '-m', 'project_flow.ops', 'verify', str(archive)).returncode == 0


def console_log(data):
    log = data / 'logs' / 'server-console.log'
    return log.read_text(encoding='utf-8', errors='replace')[-1500:] if log.exists() else '(no server-console.log)'


def server_state(e):
    """Diagnosis for a failed stop: is the server of test 04 still alive, is runtime.json there, does /healthz answer?"""
    alive = None
    if e.get('pid'):
        out = subprocess.run(['tasklist', '/FI', f'PID eq {e["pid"]}', '/NH'], capture_output=True, text=True, errors='replace').stdout
        alive = str(e['pid']) in out
    return {'pid': e.get('pid'), 'alive': alive, 'runtime.json': (e['data'] / 'runtime.json').exists(),
            'healthz': call(e['url'] + 'healthz')[:2] if e.get('url') else None, 'console': console_log(e['data'])}


def test_06_stop_and_restart_keep_the_data(env):
    code, result = launcher(env, '--stop')
    assert code == 0 and result['ok'] and not (env['data'] / 'runtime.json').exists(), (result, server_state(env))
    assert call(env['url'] + 'healthz')[0] == 0  # nothing listens any more
    code, result = launcher(env, '--start')
    assert code == 0 and result['ok']
    env['url'] = result['url']
    assert call(env['url'] + 'setup')[0] == 403  # the administrator exists: the first-run wizard stays closed


def test_06b_management_demo_from_the_launcher_every_account_logs_in(env):
    page = call(env['url'] + 'login')[1]
    assert 'data-demo-fill' not in page and 'Konta demonstracyjne' not in page  # LOCAL: never a list of accounts
    demo_logins(env)
    assert (env['demo'] / '.pf-demo').exists() and call(env['url'] + 'setup')[0] == 403  # LOCAL untouched by the demo


def test_07_locked_program_files_block_the_upgrade_and_keep_the_old_version(env):
    if NEXT is None:
        pytest.skip('PF_INSTALLER_NEXT not built')
    launcher(env, '--stop')
    before = version_of(env)
    lock = open(env['target'] / 'runtime' / 'python312.dll', 'rb')  # noqa: SIM115 - held to simulate a file in use
    try:
        p = install(env, NEXT, log='locked.log')
    finally:
        lock.close()
    assert p.returncode == 4 and version_of(env) == before, (env['logs'] / 'locked.log').read_text(encoding='utf-8')
    assert not list(env['target'].parent.glob('~pfnew-*')) and not (env['target'].parent / 'ProjectFlow AI.prev').exists()


def test_08_interrupted_installation_leaves_the_old_version_working(env):
    if NEXT is None:
        pytest.skip('PF_INSTALLER_NEXT not built')
    before = version_of(env)
    proc = subprocess.Popen([str(NEXT), '/S', f'/D={env["target"]}', f'/DATA={env["data"]}', '/NODESKTOP', '/NOSTARTMENU'], env=clean_env())
    time.sleep(4)  # inside extraction to the staging directory
    proc.kill()
    proc.wait()
    assert version_of(env) == before
    code, result = launcher(env, '--start')
    assert code == 0 and result['server_version'] == before
    env['url'] = result['url']


def test_09_upgrade_while_running_keeps_data_and_previous_version(env):
    if NEXT is None:
        pytest.skip('PF_INSTALLER_NEXT not built')
    old = version_of(env)
    p = install(env, NEXT, log='upgrade.log')  # the application is running: the installer stops it with the control token
    log = (env['logs'] / 'upgrade.log').read_text(encoding='utf-8')
    assert p.returncode == 0, log
    new = version_of(env)
    assert new != old and 'Zatrzymywanie działającej aplikacji' in log and 'pozostałość przerwanej instalacji' in log
    assert list((env['data'] / 'backups').glob('*-pre_upgrade.zip')) and (env['target'].parent / 'ProjectFlow AI.prev' / 'release.json').exists()
    code, result = launcher(env, '--start')
    assert code == 0 and result['server_version'] == new
    env['url'] = result['url']
    assert call(env['url'] + 'setup')[0] == 403  # same accounts after the upgrade
    assert json.loads((env['data'] / 'app_version.json').read_text(encoding='utf-8'))['previous'] == old
    env['old'], env['new'] = old, new
    demo_logins(env)  # the demo made by the previous version: opened by the new one (PRE_UPGRADE), every account still logs in
    assert list((env['demo'] / 'backups').glob('*-pre_upgrade.zip'))
    # 0.3.0: the successful start confirmed nothing — the previous program waits for the administrator's decision
    assert (env['target'].parent / 'ProjectFlow AI.prev' / 'release.json').exists()


def confirm_upgrade(env):
    """The administrator's confirmation (the console variant of the Diagnostics Center button): the previous program goes."""
    p = run(env['target'] / 'runtime' / 'python.exe', '-I', '-X', 'utf8', '-m', 'project_flow.ops', 'confirm-upgrade', '--home', str(env['data']),
            '--username', 'admin')
    assert p.returncode == 0, p.stderr.decode('utf-8', 'replace')
    assert not (env['target'].parent / 'ProjectFlow AI.prev').exists()


def test_10_rollback_restores_previous_program_and_pre_upgrade_data(env):
    if NEXT is None:
        pytest.skip('PF_INSTALLER_NEXT not built')
    # the upgrade of test 09 waits for a decision: an installation on top of it is refused until it is confirmed
    launcher(env, '--stop')
    p = install(env, SETUP, log='refused-while-pending.log')
    assert p.returncode == 4 and 'czeka na decyzję administratora' in (env['logs'] / 'refused-while-pending.log').read_text(encoding='utf-8')
    confirm_upgrade(env)
    install(env, SETUP, log='downgrade-reinstall.log')  # same schema: allowed; becomes the "previous" of the next upgrade
    launcher(env, '--start')
    launcher(env, '--stop')
    confirm_upgrade(env)
    assert install(env, NEXT, log='upgrade2.log').returncode == 0
    p = run(env['target'] / 'Maintenance.exe', '/rollback', '/S', f'/DATA={env["data"]}', f'/LOG={env["logs"] / "rollback.log"}')
    log = (env['logs'] / 'rollback.log').read_text(encoding='utf-8')
    assert p.returncode == 0 and 'Przywrócono wersję' in log and 'rollback-prepare' in log, log  # data restored by the CURRENT program
    assert list((env['data'] / 'backups').glob('*-pre_rollback.zip'))  # the current data saved before the rollback
    assert version_of(env) == env['old'] and registry()['DisplayVersion'] == env['old']
    code, result = launcher(env, '--start')
    assert code == 0 and result['server_version'] == env['old']
    launcher(env, '--stop')


def test_11_older_program_on_newer_data_is_refused(env):
    copy = env['base'] / 'Dane nowsze'
    shutil.copytree(env['data'], copy)
    conn = sqlite3.connect(copy / 'data' / 'control.sqlite')
    conn.execute('PRAGMA user_version = 999')
    conn.commit()
    conn.close()
    before = version_of(env)
    p = run(SETUP, '/S', f'/D={env["target"]}', f'/DATA={copy}', '/NODESKTOP', '/NOSTARTMENU', f'/LOG={env["logs"] / "newer.log"}')
    assert p.returncode == 3 and version_of(env) == before, (env['logs'] / 'newer.log').read_text(encoding='utf-8')


def test_12_uninstall_keeps_data_and_reinstall_serves_it(env):
    p = run(env['target'] / 'Maintenance.exe', '/uninstall', '/S', f'/DATA={env["data"]}', f'/LOG={env["logs"] / "uninstall.log"}')
    assert p.returncode == 0 and not env['target'].exists() and registry() is None
    assert (env['data'] / 'data' / 'control.sqlite').exists() and list((env['data'] / 'backups').glob('*.zip'))
    assert install(env, log='reinstall.log').returncode == 0
    code, result = launcher(env, '--start')
    assert code == 0 and call(result['url'] + 'setup')[0] == 403  # the old accounts are back
    launcher(env, '--stop')


def test_13_uninstall_with_explicit_purge_removes_the_data(env):
    p = run(env['target'] / 'Maintenance.exe', '/uninstall', '/S', '/PURGE-DATA', f'/DATA={env["data"]}', f'/LOG={env["logs"] / "purge.log"}')
    assert p.returncode == 0 and not env['target'].exists() and not env['data'].exists()

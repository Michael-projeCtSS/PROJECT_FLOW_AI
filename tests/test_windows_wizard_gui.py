"""Product Experience Rebuild, gate 1: the REAL windows of the built installer, launcher and uninstaller, end to end.

Runs only on Windows with PF_INSTALLER_TESTS=1 and PF_INSTALLER_GUI=1 (windows appear on the desktop) and the package
PF_INSTALLER (default dist/ProjectFlowAI-Setup-x64.exe). The windows are driven by tools/windows_ui.ps1: buttons are
pressed through their accessibility default action, nothing moves the mouse or types on the keyboard; PF_UI_SHOTS=<dir>
keeps the screenshots.

Scenario: installation wizard (Powitanie → Katalog with a path with spaces and Polish letters, shortcuts unticked →
Instalacja → Zakończenie) · launcher window: start with the first-run code shown in the window · first-run setup and
login through the real pages with that code · stop in the window · uninstall window: program removed, data kept.
The current user's launcher.ini is used only if absent (removed afterwards) — the launcher reads its settings through
GetFolderPath, which ignores a changed APPDATA. PROJECTFLOW_NO_BROWSER=1: the launcher opens no browser.
"""
import http.cookiejar
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest

from test_windows_installer import SETUP, call, registry

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / 'tools' / 'windows_ui.ps1'

pytestmark = pytest.mark.skipif(os.name != 'nt' or os.environ.get('PF_INSTALLER_TESTS') != '1' or os.environ.get('PF_INSTALLER_GUI') != '1'
                                or not SETUP.exists(),
                                reason='windows on the desktop: Windows, PF_INSTALLER_TESTS=1, PF_INSTALLER_GUI=1 and a built package')


def drive(exe, actions, shots: Path, arguments='', keep=True):
    args = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(DRIVER), '-OutDir', str(shots), '-Actions', '~'.join(actions)]
    if exe is not None:  # None: attach to a running program (the first action)
        args += ['-Exe', str(exe)]
    if arguments:
        args += ['-Arguments', arguments]
    if keep:
        args.append('-Keep')
    env = {**os.environ, 'PROJECTFLOW_NO_BROWSER': '1'}
    p = subprocess.run(args, capture_output=True, timeout=1800, env=env)
    out = p.stdout.decode('utf-8', 'replace') + p.stderr.decode('utf-8', 'replace')
    assert p.returncode == 0, out
    return out


@pytest.fixture
def place():
    existing = registry()
    if existing:
        pytest.skip(f'a ProjectFlow AI installation is registered ({existing["InstallLocation"]}) — not touched by tests')
    ini = Path(os.environ['APPDATA']) / 'ProjectFlowAI' / 'launcher.ini'
    if ini.exists():
        pytest.skip(f'launcher settings exist ({ini}) — not touched by tests')
    base = Path(os.environ.get('TEMP', r'C:\Temp')) / f'pf ąę gui {uuid.uuid4().hex[:4]}'
    e = {'base': base, 'target': base / 'Programy ść' / 'ProjectFlow AI', 'data': base / 'Dane Użytkownika',
         'shots': Path(os.environ['PF_UI_SHOTS']) if os.environ.get('PF_UI_SHOTS') else base / 'zrzuty'}
    base.mkdir(parents=True)
    created_dir = not ini.parent.exists()
    ini.parent.mkdir(exist_ok=True)
    ini.write_text(f'DataDir={e["data"]}\r\n', encoding='utf-8')  # the data folder answer given in advance (no real profile)
    try:
        yield e
    finally:
        subprocess.run(['taskkill', '/F', '/IM', 'ProjectFlow AI.exe'], capture_output=True)
        subprocess.run(['taskkill', '/F', '/IM', 'ProjectFlowAI-Setup-x64.exe'], capture_output=True)
        launcher = e['target'] / 'ProjectFlow AI.exe'
        if launcher.exists():
            subprocess.run([str(launcher), '--stop', '--data', str(e['data'])], capture_output=True, timeout=300)
            subprocess.run([str(e['target'] / 'Maintenance.exe'), '/uninstall', '/S', f'/DATA={e["data"]}'], capture_output=True, timeout=600)
        ini.unlink(missing_ok=True)
        if created_dir and not any(ini.parent.iterdir()):
            ini.parent.rmdir()
        shutil.rmtree(base, ignore_errors=True)


def test_install_start_set_up_log_in_stop_and_uninstall_through_the_windows(place):
    e = place
    desktop = Path(os.path.expandvars(r'%USERPROFILE%\Desktop')) / 'ProjectFlow AI.lnk'
    desktop_before = desktop.exists()
    # 1. the wizard: four steps, real stages, the launch at the end unticked (the launcher is opened in step 2)
    out = drive(SETUP, ['shot:01-powitanie', 'click:Dalej', f'type:{e["target"]}', 'check:Na pulpicie', 'check:W menu Start', 'shot:02-katalog',
                        'click:Zainstaluj', 'wait:1000', 'shot:03-instalacja', 'until:Instalacja zakończona|900', 'shot:04-zakonczenie',
                        'check:Uruchom ProjectFlow AI teraz', 'click:Zakończ', 'gone:120'], e['shots'])
    assert (e['target'] / 'release.json').exists() and (e['target'] / 'ProjectFlow AI.exe').exists(), out
    reg = registry()
    assert reg and Path(reg['InstallLocation']) == e['target'], reg
    assert desktop.exists() == desktop_before  # unticked: no shortcut created
    # The first start of a new, unsigned program may be held (and run once more in a sandbox) by an antivirus — seen with
    # Norton 360. A headless status query takes that first start, so the window steps below exercise the program itself.
    query = subprocess.run([str(e['target'] / 'ProjectFlow AI.exe'), '--status', '--data', str(e['data'])], capture_output=True, timeout=600)
    assert query.returncode == 1 and not (e['data'] / 'runtime.json').exists()  # not running yet
    # 2. the launcher window: one main action; the first-run code in the window
    drive(e['target'] / 'ProjectFlow AI.exe', ['shot:05-launcher', 'click:Uruchom i skonfiguruj', 'until:OK|300', 'shot:06-kod',
                                               'click:OK', 'wait:1500', 'shot:07-dziala', r'read:^[A-Z2-9]{10}$'], e['shots'])
    code = (e['shots'] / 'read.txt').read_text(encoding='ascii').strip()
    url = 'http://127.0.0.1:{}/'.format(json.loads((e['data'] / 'runtime.json').read_text(encoding='utf-8'))['port'])
    # 3. first-run setup and the first login through the real pages, with the code read from the window
    status, page, _ = call(url + 'setup')
    assert status == 200 and 'Pierwsze uruchomienie' in page
    password = 'Haslo-Testowe-' + uuid.uuid4().hex[:8]  # test value of this temporary installation only
    status, body, headers = call(url + 'setup', {'token': code, 'organization': 'Firma Testowa (syntetyczna)', 'username': 'admin-gui',
                                                 'display_name': 'Administrator Testowy', 'password': password, 'confirm': password})
    assert status == 303 and headers['location'] == '/login', body[:500]
    jar = http.cookiejar.CookieJar()
    token = re.search(r'name="csrf" value="([^"]+)"', call(url + 'login', jar=jar)[1]).group(1)
    status, _, headers = call(url + 'login', {'csrf': token, 'username': 'admin-gui', 'password': password}, jar=jar)
    assert status == 303 and headers['location'] == '/', status
    status, _, headers = call(url, jar=jar)  # an administrator without project roles starts in the administration
    assert status == 303 and headers['location'] == '/admin', status
    status, page, _ = call(url + 'admin', jar=jar)
    assert status == 200 and 'action="/logout"' in page, status  # logged in: the application, not the login form
    # 4. stop in the window, close it
    drive(None, ['attach:ProjectFlow AI', 'click:Zatrzymaj', 'until:Aplikacja jest zatrzymana|120', 'shot:08-zatrzymana', 'close'], e['shots'])
    assert not (e['data'] / 'runtime.json').exists()
    # 5. the uninstall window: confirmation → stages → result in the same window; program removed, data kept
    drive(e['target'] / 'Maintenance.exe', ['attach:ProjectFlowAI-Maintenance-*', 'shot:09-odinstalowanie', 'click:Odinstaluj', 'wait:400',
                                            'shot:10-odinstalowywanie', 'until:ProjectFlow AI został odinstalowany|600', 'shot:11-odinstalowano',
                                            'click:Zamknij', 'gone:60'], e['shots'], arguments='/uninstall')
    for _ in range(30):  # the program directory's own Maintenance.exe ends after its copy
        if not e['target'].exists() and registry() is None:
            break
        time.sleep(1)
    assert not e['target'].exists() and registry() is None
    assert (e['data'] / 'data' / 'control.sqlite').exists()  # data kept

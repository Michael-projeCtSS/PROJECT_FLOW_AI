"""Sprint 11 / release 0.3.0-beta.1: upgrade from the PREVIOUS release with a data schema migration, on built packages.

Runs only on Windows with PF_INSTALLER_TESTS=1, the current package (PF_INSTALLER, default dist/) and the package of the
previous release (PF_INSTALLER_PREVIOUS, e.g. 0.2.0-beta.1 built from its release branch). Scenario: install the previous
release -> first administrator (data v12) -> upgrade -> rollback before the first start (previous program, PRE_UPGRADE
data) -> upgrade again and start (migration to the current schema, same account, upgrade confirmed) -> a later rollback
is refused (no previous program after the confirmation) while the verified PRE_UPGRADE copy with the old schema stays for
a manual recovery -> the previous release is refused on the newer data (installer exit code 3). Real packages and data.
"""
import http.cookiejar
import json
import os
import re
import shutil
import sqlite3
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


def logs_in(url: str) -> bool:
    jar = http.cookiejar.CookieJar()
    token = re.search(r'name="csrf" value="([^"]+)"', call(url + 'login', jar=jar)[1]).group(1)
    return call(url + 'login', {'csrf': token, 'username': 'admin', 'password': PASSWORD}, jar=jar)[0] == 303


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

    # 1. upgrade, then rollback BEFORE the first start of the new version (the documented rollback window)
    p = install(env, SETUP, log='upgrade.log')
    assert p.returncode == 0, (env['logs'] / 'upgrade.log').read_text(encoding='utf-8')
    current = version_of(env)
    assert current != previous and list((env['data'] / 'backups').glob('*-pre_upgrade.zip'))
    p = run(env['target'] / 'Maintenance.exe', '/rollback', '/S', f'/DATA={env["data"]}', f'/LOG={env["logs"] / "rollback.log"}')
    log = (env['logs'] / 'rollback.log').read_text(encoding='utf-8')
    assert p.returncode == 0 and 'Przywrócono wersję' in log and 'rollback-upgrade' in log, log
    assert version_of(env) == previous and registry()['DisplayVersion'] == previous and schema(env) == old_schema
    code, result = launcher(env, '--start')
    assert code == 0 and result['server_version'] == previous and logs_in(result['url']), result
    launcher(env, '--stop')

    # 2. upgrade again and start: migration to the current schema, the same administrator, the upgrade is confirmed
    assert install(env, SETUP, log='upgrade-again.log').returncode == 0
    code, result = launcher(env, '--start')
    assert code == 0 and result['server_version'] == current, result
    new_schema = schema(env)
    assert new_schema['data'] > old_schema['data'] and new_schema['control'] >= old_schema['control'], (old_schema, new_schema)
    assert call(result['url'] + 'setup')[0] == 403 and logs_in(result['url'])
    app_version = json.loads((env['data'] / 'app_version.json').read_text(encoding='utf-8'))
    assert app_version['version'] == current and app_version['previous'] == previous
    launcher(env, '--stop')
    assert not (env['target'].parent / 'ProjectFlow AI.prev').exists()  # confirmed by the successful start

    # 3. after the confirmation the installer has no previous program to restore — refused, nothing changed
    p = run(env['target'] / 'Maintenance.exe', '/rollback', '/S', f'/DATA={env["data"]}', f'/LOG={env["logs"] / "rollback-late.log"}')
    assert p.returncode != 0 and version_of(env) == current and schema(env) == new_schema
    # ... but the PRE_UPGRADE copy with the previous schema stays for a manual recovery (docs/BACKUP_RESTORE_ROLLBACK.md)
    py = env['target'] / 'runtime' / 'python.exe'
    copies = sorted((env['data'] / 'backups').glob('*-pre_upgrade.zip'))
    verified = [json.loads(run(py, '-I', '-X', 'utf8', '-m', 'project_flow.ops', 'verify', str(c)).stdout.decode('utf-8')) for c in copies]
    assert any(v['schema'] == {'data': old_schema['data'], 'control': old_schema['control']} for v in verified), verified

    # 4. the previous release on the newer data: refused by the installer (exit code 3), nothing changed
    p = install(env, PREVIOUS, log='older-on-newer.log')
    assert p.returncode == 3 and version_of(env) == current, (env['logs'] / 'older-on-newer.log').read_text(encoding='utf-8')
    assert schema(env) == new_schema

"""Sprint 12 / M (P0): the upgrade from the previous CANDIDATE with the same data schema (0.3.0-beta.1 -> 0.3.0-beta.2),
on built packages, rolled back from the Diagnostics Center.

Before 0.3.0-beta.2 the rollback restored the NEWEST PRE_UPGRADE copy: with the same schema a copy made after the upgrade
was restored silently, so the data were not the data from before the upgrade. Scenario: previous candidate -> first
administrator -> upgrade and start (no migration; the copy of THIS upgrade recorded; nothing confirmed) -> work after the
upgrade (a new account) and a LATER PRE_UPGRADE copy that contains it -> rollback in the Diagnostics Center: the previous
program, the copy of this upgrade (the account made after the upgrade is gone), the current data in PRE_ROLLBACK -> upgrade
again (its own copy) -> confirmation: the previous program removed, a later rollback refused.

Runs only on Windows with PF_INSTALLER_TESTS=1, the current package (PF_INSTALLER) and the previous candidate of the same
data schema (PF_INSTALLER_CANDIDATE, e.g. dist/ProjectFlowAI-Setup-x64.exe of 0.3.0-beta.1).
"""
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

import pytest

from test_windows_installer import SETUP, call, install, launcher, registry, run, version_of
from test_windows_upgrade_previous import PASSWORD, decide, schema, session, upgrade_and_start, wait_for

CANDIDATE = Path(os.environ['PF_INSTALLER_CANDIDATE']) if os.environ.get('PF_INSTALLER_CANDIDATE') else None
LATER_USER = 'po-aktualizacji'

pytestmark = pytest.mark.skipif(os.name != 'nt' or os.environ.get('PF_INSTALLER_TESTS') != '1' or not SETUP.exists()
                                or CANDIDATE is None or not CANDIDATE.exists(),
                                reason='upgrade from the previous candidate: Windows, PF_INSTALLER_TESTS=1, PF_INSTALLER and PF_INSTALLER_CANDIDATE')


@pytest.fixture(scope='module')
def env():
    existing = registry()
    if existing and 'pf ąę' not in existing['InstallLocation']:
        pytest.skip(f'a real ProjectFlow AI installation exists ({existing["InstallLocation"]}) — not touched by tests')
    base = Path(os.environ.get('TEMP', r'C:\Temp')) / f'pf ąę cand {uuid.uuid4().hex[:4]}'
    e = {'base': base, 'target': base / 'Programy ść' / 'ProjectFlow AI', 'data': base / 'Dane Użytkownika', 'logs': base / 'logi'}
    e['logs'].mkdir(parents=True)
    yield e
    if (e['target'] / 'ProjectFlow AI.exe').exists():
        run(e['target'] / 'ProjectFlow AI.exe', '--stop', '--data', str(e['data']))
    if (e['target'] / 'Maintenance.exe').exists():
        run(e['target'] / 'Maintenance.exe', '/uninstall', '/S', f'/DATA={e["data"]}')
    shutil.rmtree(base, ignore_errors=True)


def users_page(url: str) -> str:
    return call(url + 'admin/users', jar=session(url))[1]


def add_user(url: str, username: str) -> None:
    jar = session(url)
    token = re.search(r'name="csrf" value="([^"]+)"', call(url + 'admin/users', jar=jar)[1]).group(1)
    status, page, _ = call(url + 'admin/users', {'csrf': token, 'username': username, 'display_name': 'Konto po aktualizacji', 'system_role': 'USER'},
                           jar=jar)
    assert status == 200 and username in page, page[-800:]


def app_version(env) -> dict:
    return json.loads((env['data'] / 'app_version.json').read_text(encoding='utf-8'))


def test_same_schema_upgrade_rolls_back_to_the_copy_of_this_upgrade(env):
    assert install(env, CANDIDATE, log='candidate.log').returncode == 0
    previous = version_of(env)
    code, result = launcher(env, '--start', '--setup-code', 'KANDYDAT2026')
    assert code == 0 and result['ok'], result
    status, _, _ = call(result['url'] + 'setup', {'token': 'KANDYDAT2026', 'organization': 'Biuro testowe (syntetyczne)', 'username': 'admin',
                                                  'display_name': 'Administrator testowy', 'password': PASSWORD, 'confirm': PASSWORD})
    assert status == 303 and session(result['url'])
    old_schema = schema(env)
    launcher(env, '--stop')
    prev_dir = env['target'].parent / 'ProjectFlow AI.prev'

    # 1. upgrade and start: the same schema, the copy of THIS upgrade recorded, nothing confirmed
    url = upgrade_and_start(env, 'upgrade.log')
    current = version_of(env)
    first = app_version(env)
    assert current != previous and schema(env) == old_schema, (previous, current)
    assert first['previous'] == previous and (env['data'] / 'backups' / first['pre_upgrade']).exists(), first
    assert prev_dir.exists()

    # 2. work after the upgrade, then a LATER PRE_UPGRADE copy that contains it (the newest copy is not the restore point)
    add_user(url, LATER_USER)
    launcher(env, '--stop')
    time.sleep(2)  # backup names carry the time in seconds: the later copy is also the newest by name
    py = env['target'] / 'runtime' / 'python.exe'
    p = run(py, '-I', '-X', 'utf8', '-m', 'project_flow.ops', 'backup', '--home', str(env['data']), '--reason', 'PRE_UPGRADE')
    assert p.returncode == 0, p.stderr.decode('utf-8', 'replace')
    copies = sorted(c.name for c in (env['data'] / 'backups').glob('*-pre_upgrade.zip'))
    assert copies[-1] != first['pre_upgrade'], copies
    code, result = launcher(env, '--start')
    assert code == 0 and LATER_USER in users_page(result['url']), result
    url = result['url']

    # 3. rollback requested in the Diagnostics Center: the previous program and the copy of THIS upgrade
    status, page, _ = decide(url, 'rollback', acknowledge='1')
    assert status == 200 and 'Wycofanie do ' + previous + ' rozpoczęte' in page, page[-800:]
    assert wait_for(lambda: version_of(env) == previous and not (env['data'] / 'upgrade_rollback.request').exists()), \
        [p.read_text(encoding='utf-8', errors='replace')[-1500:] for p in (env['data'] / 'logs').glob('rollback-*.log')]
    outcome = json.loads((env['data'] / 'upgrade_rollback.result.json').read_text(encoding='utf-8'))
    assert outcome['result'] == 'OK' and (outcome['from'], outcome['to']) == (current, previous), outcome
    assert registry()['DisplayVersion'] == previous and schema(env) == old_schema
    assert list((env['data'] / 'backups').glob('*-pre_rollback.zip'))  # the data changed after the upgrade are kept there
    code, result = launcher(env, '--start')
    assert code == 0 and result['server_version'] == previous, result
    page = users_page(result['url'])
    assert 'Administrator testowy' in page and LATER_USER not in page  # the data from before the upgrade, not the later copy
    launcher(env, '--stop')

    # 4. upgrade again (its own copy) and confirm: the previous program goes, a later rollback is refused
    url = upgrade_and_start(env, 'upgrade-2.log')
    second = app_version(env)
    assert second['previous'] == previous and second['pre_upgrade'] not in (first['pre_upgrade'], copies[-1]), second
    status, page, _ = decide(url, 'confirm')
    assert status == 200 and 'zatwierdzona' in page and not prev_dir.exists()
    launcher(env, '--stop')
    p = run(env['target'] / 'Maintenance.exe', '/rollback', '/S', f'/DATA={env["data"]}', f'/LOG={env["logs"] / "rollback-late.log"}')
    assert p.returncode != 0 and version_of(env) == current and schema(env) == old_schema

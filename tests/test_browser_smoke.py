"""Sprint 09 / ETAP L: real-browser smoke test (system Chrome/Edge over the DevTools protocol, tools/browser_smoke.py).

Runs only when a browser is installed AND PF_BROWSER_TESTS=1 (CI runs it in a dedicated Linux step; the regular
test run skips it). A real uvicorn server serves the 7-role plant ZK-L3; the project manager, a department role and
the administrator are checked at a laptop and a 390 px phone viewport, in light and dark mode: HTTP 200, no JavaScript
or CSP errors, no horizontal overflow, the requested theme applied, the skip link first in the focus order and a
visible focus ring on every focused element."""
import importlib.util
import os
import socket
import threading
import time
from pathlib import Path

import pytest

from test_uat import ADMIN_PASSWORD, PID, USER_PASSWORD, plant  # noqa: F401

TOOL = Path(__file__).resolve().parents[1] / 'tools' / 'browser_smoke.py'
spec = importlib.util.spec_from_file_location('browser_smoke', TOOL)
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)

pytestmark = pytest.mark.skipif(os.environ.get('PF_BROWSER_TESTS') != '1' or not smoke.find_browser(),
                                reason='real-browser test: set PF_BROWSER_TESTS=1 and install Chrome or Edge')


@pytest.fixture(scope='module')
def server(plant):
    import uvicorn
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(plant['app'], host='127.0.0.1', port=port, log_level='warning'))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(200):
        if srv.started:
            break
        time.sleep(0.05)
    yield f'http://127.0.0.1:{port}'
    srv.should_exit = True
    thread.join(10)


def test_workspace_in_a_real_browser(server, tmp_path):
    views = [f'/p/{PID}/{v}' for v in ('dashboard', 'my-tasks', 'tests', 'changes', 'materials', 'notifications')]
    users = {'uat-kierownik': {'password': USER_PASSWORD, 'pages': views}, 'uat-rozruch': {'password': USER_PASSWORD, 'pages': views},
             'admin': {'password': ADMIN_PASSWORD, 'pages': ['/admin', '/admin/projects/wizard?template=automation']}}
    report = smoke.run(server, users, ['laptop', 'phone'], ['light', 'dark'], tmp_path / 'shots', keyboard=True, shot_filter='dashboard_phone')
    rows = report['results']
    assert len(rows) == 2 * len(views) * 4 + 2 * 4 and all(r['logged_in'] for r in rows)
    bad = [(r['user'], r['page'], r['viewport'], r['theme'], r['status'], r['errors'], r['overflow']) for r in rows
           if r['status'] != 200 or r['errors'] or r['overflow'] > 1 or r['theme_applied'] != r['theme']]
    assert not bad, bad
    for r in rows:
        if r.get('tab_order'):
            assert r['tab_order'][0].startswith('a:Przejdź do treści'), r['tab_order'][:2]
            assert not any('[focus niewidoczny]' in t for t in r['tab_order']), r['tab_order']
    assert len(list((tmp_path / 'shots').glob('*.png'))) == 4  # two dashboards × two themes at 390 px

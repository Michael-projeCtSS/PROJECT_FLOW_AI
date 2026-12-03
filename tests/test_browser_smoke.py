"""Sprint 09 / ETAP L: real-browser smoke test (system Chrome/Edge over the DevTools protocol, tools/browser_smoke.py).

Runs only when a browser is installed AND PF_BROWSER_TESTS=1 (CI runs it in a dedicated Linux step; the regular
test run skips it). A real uvicorn server serves the 7-role plant ZK-L3; the project manager, a department role and
the administrator are checked at a laptop and a 390 px phone viewport, in light and dark mode: HTTP 200, no JavaScript
or CSP errors, no horizontal overflow, the requested theme applied, the skip link first in the focus order and a
visible focus ring on every focused element.

Sprint 10 (P0 login): every account of both demos (start_demo and the management demo) logs in through the login page
in the browser — "Wypełnij" from the demo accounts panel, "Zaloguj się", page of the account, logout, login again — and a
wrong password is rejected."""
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
    views = [f'/p/{PID}/{v}' for v in ('dashboard', 'my-tasks', 'tests', 'changes', 'materials', 'notifications', 'schedule', 'flow',
                                        'flow?view=tasks&focus=Automatyka', 'impact')] + ['/home', '/tasks', '/info', '/help']  # + Sprint 11
    users = {'uat-kierownik': {'password': USER_PASSWORD, 'pages': views + ['/stats']}, 'uat-rozruch': {'password': USER_PASSWORD, 'pages': views},
             'admin': {'password': ADMIN_PASSWORD, 'pages': ['/admin', '/admin/projects/wizard?template=automation']}}
    report = smoke.run(server, users, ['laptop', 'phone'], ['light', 'dark'], tmp_path / 'shots', keyboard=True, shot_filter='dashboard_phone')
    rows = report['results']
    assert len(rows) == (2 * len(views) + 1) * 4 + 2 * 4 and all(r['logged_in'] for r in rows)
    bad = [(r['user'], r['page'], r['viewport'], r['theme'], r['status'], r['errors'], r['overflow']) for r in rows
           if r['status'] != 200 or r['errors'] or r['overflow'] > 1 or r['theme_applied'] != r['theme']]
    assert not bad, bad
    for r in rows:
        if r.get('tab_order'):
            assert r['tab_order'][0].startswith('a:Przejdź do treści'), r['tab_order'][:2]
            assert not any('[focus niewidoczny]' in t for t in r['tab_order']), r['tab_order']
    assert len(list((tmp_path / 'shots').glob('*.png'))) == 4  # two dashboards × two themes at 390 px


def serve(app):
    import uvicorn
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning'))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(200):
        if srv.started:
            break
        time.sleep(0.05)
    return srv, thread, f'http://127.0.0.1:{port}'


def check_demo_logins(report, expected):
    """Sprint 10 (P0 login): every account of the demo panel, in a real browser, through the real form."""
    rows = report['accounts']
    assert rows[0] == {'user': rows[0]['user'], 'wrong_password_rejected': True}, rows[0]
    accounts = rows[1:]
    assert [r['user'] for r in accounts] == list(expected)
    for r in accounts:
        assert r['first_filled'] and r['first_logged_in'] and r['first_logged_out'], (r['user'], r['first_path'])
        assert r['again_filled'] and r['again_logged_in'] and r['again_logged_out'], r['user']
        assert expected[r['user']] in r['first_text'], (r['user'], expected[r['user']])
        assert not r['first_errors'] and not r['again_errors'], (r['user'], r['first_errors'], r['again_errors'])


def test_start_demo_accounts_log_in_in_a_real_browser(tmp_path):
    from project_flow.web.app import WebConfig, create_app
    from project_flow.web.demo_setup import DEMO_USERS, prepare_demo
    ws = prepare_demo(tmp_path / 'demo', include_demo_d=True)
    app = create_app(WebConfig(data_db=ws['data_db'], auth_db=ws['auth_db'], root=ws['root'], demo=True, demo_accounts=dict(ws['users'])))
    srv, thread, base = serve(app)
    try:
        report = smoke.demo_logins(base, wrong_password_for='kierownik')
    finally:
        srv.should_exit = True
        thread.join(10)
    check_demo_logins(report, {u: spec[0] for u, spec in DEMO_USERS.items()})


def test_management_demo_accounts_log_in_in_a_real_browser(tmp_path):
    from project_flow import demo_f, ops
    from project_flow.web.app import WebConfig, create_app
    home = tmp_path / 'ProjectFlowAI-Demo'
    demo_f.prepare_home(home)
    lay, _ = ops.prepare(home, 'LOCAL')
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, clock=lambda: demo_f.NOW, demo=True, mode='DEMO',
                               home=lay.home, demo_accounts=demo_f.accounts()))
    srv, thread, base = serve(app)
    try:
        report = smoke.demo_logins(base, wrong_password_for='f-kierownik')
    finally:
        srv.should_exit = True
        thread.join(10)
    check_demo_logins(report, {'admin': 'Administrator', **{u: spec[0] for u, spec in demo_f.USERS.items()}, demo_f.OPERATOR: 'Operator danych'})


def test_sprint12_screens_schedule_devices_and_dialogs_in_a_real_browser(tmp_path):
    """Sprint 12 (DEMO-F): the main screens at 1366, 1280, 1366 at 150% and 390 px in both themes without errors, overflow or
    clipped labels; schedule arrows enter their successor from the left; hidden relations are counted; the device list
    filters; Esc in the confirmation dialog never confirms (logout stays undone)."""
    from project_flow import demo_f, ops
    from project_flow.web.app import WebConfig, create_app
    home = tmp_path / 'demo'
    demo_f.prepare_home(home)
    lay, _ = ops.prepare(home, 'LOCAL')
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, clock=lambda: demo_f.NOW, demo=True, mode='DEMO', home=lay.home,
                               demo_accounts=demo_f.accounts()))
    srv, thread, base = serve(app)
    pages = ['/home', '/tasks', '/projects', '/stats'] + [f'/p/{demo_f.PROJECT}/{v}' for v in ('dashboard', 'schedule', 'documents', 'cards', 'materials', 'tests',
                                                                                                'flow', 'impact', 'assistant')]
    try:
        report = smoke.run(base, {'f-kierownik': {'password': demo_f.accounts()['f-kierownik'], 'pages': pages}}, ['laptop', 'hd', 'laptop150', 'phone'],
                           ['light', 'dark'], None, keyboard=False)
        bad = [(r['page'], r['viewport'], r['theme'], r['status'], r['errors'], r['overflow']) for r in report['results']
               if r['status'] != 200 or r['errors'] or r['overflow'] > 1 or r['theme_applied'] != r['theme']]
        assert len(report['results']) == len(pages) * 8 and not bad, bad
        b = smoke.Browser(smoke.find_browser())
        try:
            b.viewport(1366, 768, False)
            assert smoke.login(b, base, 'f-kierownik', demo_f.accounts()['f-kierownik'])
            b.goto(base + f'/p/{demo_f.PROJECT}/schedule')
            b.js("new Promise(r => setTimeout(r, 300))")
            ends = b.js("[...document.querySelectorAll('.g-link[marker-end]')].map(p => { const n = p.getAttribute('d').match(/-?[\d.]+/g).map(Number); "
                        "const h = p.getAttribute('d').split(/(?=[MHV])/).filter(s => s[0] === 'H').map(s => +s.slice(1)); return h[h.length - 1] - h[h.length - 2]; })")
            assert ends and all(step > 0 for step in ends), ends  # the last segment goes right: the arrow enters the bar from the left
            b.js("document.querySelector('[data-collapse-all]').click()")
            note = b.js("(() => { const n = document.querySelector('[data-hidden-links]'); return n.hidden ? '' : n.textContent; })()")
            assert 'do ukrytych wierszy' in note, note
            b.goto(base + f'/p/{demo_f.PROJECT}/cards')
            total = b.js("document.querySelectorAll('[data-list-item]').length")
            b.js("const i = document.querySelector('[data-list-filter]'); i.value = 'FT-201'; i.dispatchEvent(new Event('input'))")
            assert b.js("document.querySelectorAll('[data-list-item]:not([hidden])').length") == 1 < total
            b.goto(base + '/home')
            b.js("document.querySelector('.profile summary').click(); document.querySelector('form[action=\"/logout\"] button').click()")
            assert b.js("document.getElementById('confirm').open")
            for kind in ('keyDown', 'keyUp'):
                b.call('Input.dispatchKeyEvent', type=kind, key='Escape', code='Escape', windowsVirtualKeyCode=27)
            b.js("new Promise(r => setTimeout(r, 300))")
            assert not b.js("document.getElementById('confirm').open") and b.js('location.pathname') == '/home'
            assert b.goto(base + '/tasks') == 200 and b.js('location.pathname') == '/tasks'  # still logged in
            assert not b.errors()
        finally:
            b.close()
    finally:
        srv.should_exit = True
        thread.join(10)

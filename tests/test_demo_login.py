"""Sprint 10 (P0 reported by the Product Owner): demo accounts could not log in.

Root causes found and covered here:
- a second demo started on a busy port printed NEW passwords and the URL, then failed to bind — the browser kept talking
  to the previous session (or to another installation on 8765) with other passwords. The demo now takes a free port and
  prints the address it really uses;
- a login copied from the console with leading spaces (or typed with a capital letter) did not match the lowercase login.

Every account of the start_demo workspace logs in through the real login form (CSRF cookie, throttle, authentication —
no session is injected), sees its own role and projects and nothing else, logs out and logs in again. The login page of
an isolated demo lists the accounts of THIS session with passwords checked against the account database; LOCAL never
shows the panel. The management demo (DEMO-F) accounts are covered in test_management_demo.py."""
import re
import socket

import pytest
from fastapi.testclient import TestClient

from project_flow import ops
from project_flow.web import auth
from project_flow.web.app import WebConfig, create_app
from project_flow.web.demo_setup import DEMO_USERS, prepare_demo
from project_flow.web.i18n import t


@pytest.fixture(scope='module')
def session(tmp_path_factory):
    ws = prepare_demo(tmp_path_factory.mktemp('demo'), include_demo_d=True)
    return ws


def demo_app(ws, accounts=None):
    return create_app(WebConfig(data_db=ws['data_db'], auth_db=ws['auth_db'], root=ws['root'], demo=True,
                                demo_accounts=dict(ws['users'] if accounts is None else accounts)))


def client(app):
    return TestClient(app, base_url='http://127.0.0.1')


def csrf(page: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', page).group(1)


def form_login(c, username, password):
    page = c.get('/login').text
    return c.post('/login', data={'csrf': csrf(page), 'username': username, 'password': password}, follow_redirects=False)


def logout(c, page_text):
    return c.post('/logout', data={'csrf': csrf(page_text)}, follow_redirects=False)


def panel(page: str) -> dict[str, str]:
    return dict(re.findall(r'data-demo-fill data-username="([^"]+)" data-password="([^"]+)"', page))


def test_every_start_demo_account_logs_in_through_the_form_with_its_role(session):
    app = demo_app(session)
    listed = panel(client(app).get('/login').text)
    assert listed == session['users'] and set(listed) == set(DEMO_USERS)  # the panel IS the current session
    for username, (display, system_role, projects) in DEMO_USERS.items():
        c = client(app)
        r = form_login(c, username, listed[username])
        assert r.status_code == 303 and r.headers['location'] == '/', (username, r.status_code)
        home = c.get('/')
        assert home.status_code == 200 and display in home.text, username
        if system_role == 'ADMIN':
            assert c.get('/admin').status_code == 200
            assert c.get('/p/DEMO-C/dashboard').status_code in (403, 404)  # technical administrator: no project content
        else:
            assert c.get('/admin').status_code == 403, username
            for pid, role in projects.items():
                dash = c.get(f'/p/{pid}/dashboard')
                assert dash.status_code == 200 and t(role) in dash.text, (username, pid)
            if 'DEMO-A' not in projects:
                assert c.get('/p/DEMO-A/dashboard').status_code in (403, 404), username  # not assigned: no data
        r = logout(c, home.text)
        assert r.status_code == 303 and r.headers['location'] == '/login'
        assert c.get('/', follow_redirects=False).status_code in (302, 303, 307)  # session ended
        assert form_login(c, username, listed[username]).status_code == 303  # and again


def test_wrong_password_switching_accounts_and_copied_login(session):
    app = demo_app(session)
    users = session['users']
    c = client(app)
    r = form_login(c, 'kierownik', 'zle-haslo-1234567')
    assert r.status_code == 401 and 'Nieprawidłowy login lub hasło' in r.text
    assert form_login(c, '  Kierownik ', users['kierownik']).status_code == 303  # spaces and a capital from copying
    page = c.get('/').text
    assert 'Kierownik projektu' in page
    logout(c, page)
    assert form_login(c, 'zakupy', users['zakupy']).status_code == 303  # another account in the same browser
    page = c.get('/').text
    assert DEMO_USERS['zakupy'][0] in page and 'Kierownik projektu</' not in page


def test_panel_lists_only_verified_accounts_and_marks_a_changed_password(session):
    users = session['users']
    app = demo_app(session, {**users, 'monter': 'nie-to-haslo-123', 'duch': 'jakies-haslo-123'})
    listed = panel(client(app).get('/login').text)
    assert 'monter' not in listed and 'duch' not in listed and listed['zakupy'] == users['zakupy']  # never a password that fails
    c = client(app)
    form_login(c, 'automatyk', users['automatyk'])
    page = c.get('/account/password').text
    new = 'Automatyk-Nowe-Haslo-2026'
    r = c.post('/account/password', data={'csrf': csrf(page), 'current': users['automatyk'], 'new': new, 'confirm': new}, follow_redirects=False)
    assert r.status_code in (200, 303)
    login_page = client(app).get('/login').text
    assert 'automatyk' not in panel(login_page) and 'hasło zmienione w tej demonstracji' in login_page
    assert form_login(client(app), 'automatyk', new).status_code == 303
    conn = auth.connect(session['auth_db'])  # restore for the other tests of this module
    conn.execute('UPDATE users SET password_hash = ? WHERE username = ?', (auth.hash_password(users['automatyk']), 'automatyk'))
    conn.commit()
    conn.close()


def test_restart_keeps_the_session_and_a_new_session_has_its_own_accounts(session, tmp_path):
    again = demo_app(session)  # restart of the same demo session
    assert panel(client(again).get('/login').text) == session['users']
    assert form_login(client(again), 'monter', session['users']['monter']).status_code == 303
    other = prepare_demo(tmp_path / 'next')  # the next start_demo: a NEW session with NEW passwords
    assert other['workdir'] != session['workdir'] and other['users'] != session['users']
    new_app = demo_app(other)
    assert panel(client(new_app).get('/login').text) == other['users']
    assert form_login(client(new_app), 'monter', session['users']['monter']).status_code == 401  # old passwords do not work here
    assert form_login(client(new_app), 'monter', other['users']['monter']).status_code == 303


def test_local_never_shows_or_accepts_demo_accounts(tmp_path):
    lay, _ = ops.prepare(tmp_path / 'local', 'LOCAL')
    conn = auth.connect(lay.auth_db)
    ops.create_first_admin(conn, 'Biuro', 'admin', 'Admin', 'Lokalne-Haslo-2026', 'Lokalne-Haslo-2026')
    conn.close()
    page = client(create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, mode='LOCAL', home=lay.home))).get('/login').text
    assert 'Konta demonstracyjne' not in page and 'data-demo-fill' not in page and 'Lokalne-Haslo-2026' not in page
    for kwargs in ({'mode': 'LOCAL'}, {'mode': 'TEST'}, {'demo': False}, {'demo': True, 'mode': 'LOCAL'}):
        with pytest.raises(ValueError, match='isolated demo'):
            WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, demo_accounts={'admin': 'Lokalne-Haslo-2026'}, **kwargs)


def test_a_busy_port_is_never_shared_by_a_new_demo(tmp_path, monkeypatch, capsys):
    import uvicorn

    from project_flow.web import __main__ as web_main
    seen = {}

    def fake_prepare(base, password=None, include_demo_d=False):  # a smaller workspace: one listed account is enough here
        ws = prepare_demo(tmp_path / 'ws')
        return {**ws, 'users': {'kierownik': ws['users']['kierownik']}}
    monkeypatch.setattr(web_main, 'prepare_demo', fake_prepare)
    monkeypatch.setattr(uvicorn, 'run', lambda app, host, port, **kw: seen.update(port=port, app=app))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as busy:  # e.g. the previous demo or a LOCAL installation
        busy.bind(('127.0.0.1', 0))
        busy.listen(1)
        taken = busy.getsockname()[1]
        assert web_main.main(['--demo', '--port', str(taken)]) == 0
    out = capsys.readouterr().out
    assert seen['port'] != taken and f'Port {taken} jest zajęty' in out and f'http://127.0.0.1:{seen["port"]}/' in out
    assert out.index(f'http://127.0.0.1:{seen["port"]}/') > out.index('Konta demo')  # the address printed is the one really used
    listed = panel(client(seen['app']).get('/login').text)
    assert list(listed) == ['kierownik']  # the panel of THIS session (verified against its database)

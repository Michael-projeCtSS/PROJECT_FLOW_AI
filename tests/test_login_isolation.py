"""Gate 1 / P0 (Product Owner's manual test): logging in must work in a normal browser, with several tabs and several
instances of the application open at the same time.

Reproduced in a real browser before the fix (one profile): the login page open in two tabs — the first form ended with
"Sesja formularza wygasła"; logging in to a second instance on another port logged the first one out; that error page
showed the application shell and "Wróć do pulpitu" to someone who was not logged in. Browsers share cookies between
the ports of one host, and every view of /login replaced the token of the forms opened earlier.

ONE client (one cookie jar, like one browser) talks to both instances; they are told apart by the port, as in a browser."""
import re

import pytest
from fastapi.testclient import TestClient

from project_flow import ops
from project_flow.web.app import WebConfig, create_app

PASSWORD = 'Izolacja-Sesji-2026'
TOKEN = re.compile(r'name="csrf" value="([^"]+)"')


class Ports:
    """127.0.0.1 with one application per port."""

    def __init__(self, apps: dict):
        self.apps = apps

    async def __call__(self, scope, receive, send):
        await self.apps[scope['server'][1]](scope, receive, send)


class Site:
    """One instance seen from the shared browser: absolute URLs on its own port."""

    def __init__(self, browser: TestClient, port: int, app):
        self.browser, self.base, self.app = browser, f'http://127.0.0.1:{port}', app

    def get(self, path, **kw):
        return self.browser.get(self.base + path, **kw)

    def post(self, path, **kw):
        return self.browser.post(self.base + path, **kw)

    @property
    def cookies(self):
        return self.browser.cookies


def instance(tmp_path, name):
    lay, _ = ops.prepare(tmp_path / name, 'LOCAL')
    return create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, mode='LOCAL', home=lay.home, setup_token='kod'))


@pytest.fixture
def two(tmp_path):
    """Two installations (e.g. LOCAL and the management demo from the launcher) on two ports of 127.0.0.1, one browser."""
    apps = {8791: instance(tmp_path, 'Dane A'), 8792: instance(tmp_path, 'Dane B')}
    browser = TestClient(Ports(apps), follow_redirects=False)
    sites = [Site(browser, port, app) for port, app in apps.items()]
    for site, name in zip(sites, ('Dane A', 'Dane B')):
        assert site.post('/setup', data={'token': 'kod', 'organization': 'Biuro testowe', 'username': 'admin', 'display_name': f'Administrator {name}',
                                         'password': PASSWORD, 'confirm': PASSWORD}).status_code == 303
    browser.cookies.clear()
    return sites


def form_token(client) -> str:
    return TOKEN.search(client.get('/login').text).group(1)


def submit(client, token, username='admin', password=PASSWORD):
    return client.post('/login', data={'csrf': token, 'username': username, 'password': password})


def logged_in(client) -> bool:
    return client.get('/settings').status_code == 200


def test_r1_the_login_page_open_in_two_tabs_both_forms_work(two):
    a, _ = two
    first = form_token(a)
    form_token(a)  # the second tab
    r = submit(a, first)
    assert r.status_code == 303 and r.headers['location'] == '/' and logged_in(a)


def test_r3_logging_in_to_another_instance_keeps_the_first_session(two):
    a, b = two
    assert submit(a, form_token(a)).status_code == 303 and logged_in(a)
    assert submit(b, form_token(b)).status_code == 303 and logged_in(b)
    assert logged_in(a), 'the session of instance A was replaced by the login on instance B'
    assert 'Administrator Dane A' in a.get('/settings').text and 'Administrator Dane B' in b.get('/settings').text


def test_r4_login_forms_of_two_instances_open_at_the_same_time(two):
    a, b = two
    token_a = form_token(a)
    form_token(b)
    assert submit(a, token_a).status_code == 303 and logged_in(a)


def test_logging_out_of_one_instance_keeps_the_other(two):
    a, b = two
    submit(a, form_token(a))
    submit(b, form_token(b))
    csrf = re.search(r'name="csrf" value="([^"]+)"', a.get('/settings').text).group(1)
    assert a.post('/logout', data={'csrf': csrf}).headers['location'] == '/login'
    assert not logged_in(a) and logged_in(b)


def test_cookie_names_are_per_instance_and_opaque(two, tmp_path):
    a, b = two
    names_a, names_b = a.app.state.cookie_names, b.app.state.cookie_names
    assert names_a != names_b and all(re.fullmatch(r'pf_(session|login)_[0-9a-f]{12}', n) for n in (*names_a, *names_b))
    assert not any(part in ''.join(names_a) for part in ('Dane', str(tmp_path.name)))
    cookie = submit(a, form_token(a)).headers['set-cookie']
    assert names_a[0] + '=' in cookie and 'HttpOnly' in cookie and 'samesite=strict' in cookie.lower()


def test_a_stale_login_form_returns_the_login_page_with_a_fresh_token(two):
    """The form really expired (e.g. the application was restarted): the login page again, a clear message, a new token
    — never an error page in the application shell. The CSRF check is not relaxed: nothing is authenticated."""
    a, _ = two
    r = submit(a, 'nieaktualny-token-formularza-logowania-0000000')
    assert r.status_code == 403 and 'set-cookie' not in r.headers or a.app.state.cookie_names[0] not in r.headers.get('set-cookie', '')
    page = r.text
    assert 'action="/login"' in page and 'Strona logowania była nieaktualna' in page and 'value="admin"' in page
    assert 'class="sidebar"' not in page and 'Wróć do pulpitu' not in page and not logged_in(a)
    fresh = TOKEN.search(page).group(1)
    assert submit(a, fresh).status_code == 303 and logged_in(a)


def test_a_stale_login_form_while_already_logged_in_opens_the_application(two):
    """Another tab already logged in: the old form just leads into the application, the session is not replaced."""
    a, _ = two
    old = form_token(a)
    submit(a, form_token(a))
    session = a.cookies.get(a.app.state.cookie_names[0])
    r = submit(a, old + 'x', username='ktos-inny', password='zle-haslo-12345')
    assert r.status_code == 303 and r.headers['location'] == '/' and a.cookies.get(a.app.state.cookie_names[0]) == session


def test_a_wrong_password_still_fails_and_the_form_keeps_working(two):
    a, _ = two
    token = form_token(a)
    r = submit(a, token, password='to-nie-jest-haslo')
    assert r.status_code == 401 and 'Nieprawidłowy login lub hasło' in r.text and not logged_in(a)
    assert submit(a, TOKEN.search(r.text).group(1)).status_code == 303 and logged_in(a)


def test_the_cookie_of_the_previous_version_is_ignored(two):
    a, _ = two
    a.cookies.set('pf_session', 'x' * 43)
    a.cookies.set('pf_login_csrf', 'y' * 43)
    assert a.get('/home').headers['location'] == '/login'
    assert submit(a, form_token(a)).status_code == 303 and logged_in(a)


def test_an_error_page_for_someone_not_logged_in_offers_the_login_not_the_dashboard(two):
    a, _ = two
    page = a.get('/to-nie-istnieje').text
    assert 'href="/login"' in page and 'Wróć do pulpitu' not in page and 'class="sidebar"' not in page
    submit(a, form_token(a))
    page = a.get('/to-nie-istnieje').text
    assert 'Wróć do pulpitu' in page and 'class="sidebar"' in page


def test_changing_the_password_keeps_the_current_session(two):
    """admin.py read the session cookie by its former name: with per-instance names the current session would have
    been ended together with the others."""
    a, _ = two
    submit(a, form_token(a))
    csrf = TOKEN.search(a.get('/account/password').text).group(1)
    new = 'Nowe-Haslo-Izolacji-2026'
    a.post('/account/password', data={'csrf': csrf, 'current': PASSWORD, 'new': new, 'confirm': new})
    assert logged_in(a)

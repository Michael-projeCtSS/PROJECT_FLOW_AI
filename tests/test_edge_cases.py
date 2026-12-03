"""Sprint 12 / ETAP L: edge cases of the product — empty installation, long and Polish names, zero values, repeated forms,
changed permissions during work, expired sessions, many projects — every one through the real pages."""
import html
import re
import sqlite3

import pytest
from fastapi.testclient import TestClient

from project_flow import local_tasks, ops
from project_flow.web import auth
from project_flow.web.app import WebConfig, create_app
from test_web import PASSWORD, csrf_of, login, make_client, workspace  # noqa: F401  (module fixture)

ADMIN_PASSWORD = 'Puste-Administrator-2026'
USER_PASSWORD = 'Puste-Uzytkownik-2026'
PAGES = ('/home', '/projects', '/tasks', '/info', '/help', '/settings', '/search?q=nic', '/approvals', '/mail-center')


@pytest.fixture
def as_user(workspace):  # noqa: F811
    def _make(username):
        client = make_client(workspace)
        assert login(client, username).status_code == 303
        return client
    return _make


@pytest.fixture
def empty(tmp_path):
    """A fresh LOCAL installation: one administrator, no projects, no sources, no tasks."""
    lay, _ = ops.prepare(tmp_path / 'Dane ąę', 'LOCAL')
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, mode='LOCAL', home=lay.home, setup_token='kod-pusty'))
    client = TestClient(app, base_url='http://127.0.0.1', follow_redirects=False)
    assert client.post('/setup', data={'token': 'kod-pusty', 'organization': 'Biuro Żółć', 'username': 'admin', 'display_name': 'Administrator',
                                       'password': ADMIN_PASSWORD, 'confirm': ADMIN_PASSWORD}).status_code == 303
    token = re.search(r'name="csrf" value="([^"]+)"', client.get('/login').text).group(1)
    assert client.post('/login', data={'csrf': token, 'username': 'admin', 'password': ADMIN_PASSWORD}).status_code == 303
    return {'client': client, 'app': app, 'lay': lay}


def test_l01_every_page_of_an_empty_installation_works(empty):
    c = empty['client']
    seen, queue = set(), ['/admin', *PAGES]
    while queue:
        url = queue.pop()
        if url in seen:
            continue
        seen.add(url)
        r = c.get(url)
        assert r.status_code in (200, 303, 403), (url, r.status_code)
        assert 'Traceback' not in r.text and '/p//' not in r.text, url
        if r.status_code == 200:
            queue += [h for h in (html.unescape(x).split('#')[0] for x in re.findall(r'href="(/(?:admin|help|projects|tasks|info|settings)[^"]*)"', r.text))
                      if h not in seen and '/diagnostics/package' not in h]
    assert len([u for u in seen if u.startswith('/admin')]) > 15


def test_l02_a_user_without_projects_has_a_useful_dashboard(empty):
    c, lay = empty['client'], empty['lay']
    page = c.post('/admin/users', data={'csrf': csrf_of(c, '/admin/users'), 'username': 'nowy', 'display_name': 'Nowy Pracownik ' + 'Ż' * 60, 'system_role': 'USER'}).text
    temporary = re.search(r'<code>([^<]+)</code>', page).group(1)
    user = TestClient(empty['app'], base_url='http://127.0.0.1', follow_redirects=False)
    assert login(user, 'nowy', temporary).status_code == 303
    user.post('/account/password', data={'csrf': csrf_of(user, '/account/password'), 'current': temporary, 'new': USER_PASSWORD, 'confirm': USER_PASSWORD})
    home = user.get('/home').text
    assert 'Nie masz przydzielonych projektów' in home and 'id="quick-task"' in home
    for url in PAGES[1:-1]:
        assert user.get(url).status_code == 200, url
    r = user.post('/tasks/new', data={'csrf': csrf_of(user, '/home'), 'title': 'Pierwsze zadanie', 'project': '', 'assignee': 'nowy', 'next': '/tasks'})
    assert 'created=LT-' in r.headers['location'] and 'Pierwsze zadanie' in user.get('/tasks').text
    conn = auth.connect(lay.auth_db)
    conn.close()


def test_l03_the_same_form_sent_twice_is_one_task(as_user):
    c = as_user('automatyk')
    form = {'csrf': csrf_of(c, '/home'), 'title': 'Zamówić przewody do szafy S1', 'project': 'DEMO-C', 'assignee': 'automatyk', 'due_date': '2026-12-20', 'next': '/home'}
    first, second = (c.post('/tasks/new', data=form).headers['location'] for _ in range(2))
    assert first == second
    other = c.post('/tasks/new', data={**form, 'due_date': '2026-12-21'}).headers['location']
    assert other != first  # another date is another task


@pytest.mark.parametrize('title', ['Ż' * 200, 'x' * 60 + ' ' + 'y' * 100, '<b>„cudzysłów” & <script>alert(1)</script>', 'TAG ' + 'A-B_C.' * 25])
def test_l04_long_and_unusual_titles_are_shown_as_text(as_user, title):
    c = as_user('automatyk')
    r = c.post('/tasks/new', data={'csrf': csrf_of(c, '/home'), 'title': title, 'project': '', 'assignee': 'automatyk', 'next': '/tasks'})
    assert 'created=LT-' in r.headers['location']
    page = c.get('/tasks').text
    assert html.escape(title[:40], quote=False) in html.unescape(page) or title[:40] in html.unescape(page)
    assert '<script>alert(1)' not in page


@pytest.mark.parametrize('field,value', [('title', 'ab'), ('title', 'z' * 201), ('due_date', '31.12.2026'), ('due_date', 'jutro'), ('priority', 'URGENT'),
                                         ('project', 'NIE-MA'), ('assignee', 'nikt')])
def test_l05_wrong_values_give_a_message_never_an_error_page(as_user, field, value):
    c = as_user('automatyk')
    form = {'csrf': csrf_of(c, '/home'), 'title': 'Poprawne zadanie', 'project': 'DEMO-C', 'assignee': 'automatyk', 'next': '/home', field: value}
    r = c.post('/tasks/new', data=form)
    assert r.status_code in (303, 403, 404)
    if r.status_code == 303:
        assert 'error=' in r.headers['location'] and 'qt-msg danger' in c.get(r.headers['location'].split('#')[0]).text


def test_l06_an_expired_session_leads_to_the_login_page(workspace, as_user):  # noqa: F811
    c = as_user('automatyk')
    token = csrf_of(c, '/home')
    conn = sqlite3.connect(workspace['auth_db'])
    conn.execute('DELETE FROM sessions')
    conn.commit()
    conn.close()
    assert c.get('/home').headers['location'] == '/login' and c.get('/p/DEMO-C/schedule').headers['location'] == '/login'
    r = c.post('/tasks/new', data={'csrf': token, 'title': 'Po wygaśnięciu', 'project': '', 'next': '/home'})
    assert r.status_code == 303 and r.headers['location'] == '/login'


@pytest.mark.parametrize('count', [0, 1, 5, 15, 30])
def test_l07_the_dashboard_stays_short_whatever_the_number_of_projects(workspace, as_user, count):  # noqa: F811
    """Shortcuts of many projects never push the questions of the day off the screen: at most six chips, the rest one click away."""
    from project_flow.web import home_views
    from project_flow.web.app import create_app as app_factory  # noqa: F401
    import jinja2
    env = make_client(workspace).app
    templates = jinja2.Environment(loader=jinja2.FileSystemLoader(str(home_views.STATIC.parent / 'templates')), autoescape=True)
    page = as_user('automatyk').get('/home').text
    assert page.index('id="todo"') < page.index('id="quick-task"')  # the questions first
    source = (home_views.STATIC.parent / 'templates' / 'home.html').read_text(encoding='utf-8')
    block = source[source.index('{% if quick_projects %}'):source.index('</nav>{% endif %}') + len('</nav>{% endif %}')]
    out = templates.from_string(block).render(quick_projects=[(f'P-{i:03}', f'Projekt {i}') for i in range(count)])
    shown = len(re.findall(r'<details class="proj-chip"(?![^>]*hidden)', out)) + len(re.findall('class="proj-row"', out))
    assert shown == min(count, 6)
    if count > 2:
        assert f'Wszystkie ({count})' in out and 'href="/projects"' in out
    assert env is not None


def test_l08_the_task_groups_have_every_task_exactly_once():
    from datetime import date

    from project_flow.web.home_views import task_groups
    today = date(2026, 12, 2)
    base = {'title': 't', 'href': '#', 'project': 'P', 'department': 'D', 'status': 'TODO', 'readiness': 'READY', 'due_date': '', 'why': '', 'impact': ''}
    rows = [{**base, 'task_id': f'T{i}', **extra} for i, extra in enumerate((
        {'due_date': '2026-12-01'}, {'due_date': '2026-12-02'}, {'due_date': '2026-12-09'}, {'due_date': '2026-12-10'}, {}, {'readiness': 'WAITING'},
        {'status': 'BLOCKED', 'due_date': '2026-11-01'}, {'status': 'DONE', 'due_date': '2026-11-01'}))]
    extra = [{'task_key': 'LT-1', 'title': 'x', 'project_id': '', 'status': 'OPEN', 'assignee': 'ja', 'due_date': None, 'priority': 'HIGH'},
             {'task_key': 'LT-2', 'title': 'y', 'project_id': 'P', 'status': 'CANCELLED', 'assignee': 'ja', 'due_date': '2026-11-01', 'priority': 'LOW'}]
    groups = {g['key']: [i['id'] for i in g['items']] for g in task_groups(rows, extra, today, 'ja')}
    assert groups == {'overdue': ['T6', 'T0'], 'today': ['T1'], 'week': ['T2'], 'blocked': ['T5'], 'rest': ['T3', 'LT-1', 'T4'], 'closed': ['LT-2', 'T7']}
    assert [g['key'] for g in task_groups(rows, extra, today, 'ja', 'app')] == ['rest', 'closed']


def test_l09_a_confirmation_never_reuses_an_earlier_answer():
    """Esc keeps the returnValue of a dialog: without clearing it, an earlier "ok" would confirm the next question."""
    js = (__import__('pathlib').Path(local_tasks.__file__).parent / 'web/static/app.js').read_text(encoding='utf-8')
    assert js.index("dlg.returnValue = ''") < js.index('dlg.showModal()') and 'requestSubmit(button' in js and 'dataset.sent' in js


@pytest.mark.parametrize('url', ['/projects', '/search?q=C-', '/home', '/tasks', '/p/DEMO-C/schedule'])
def test_o01_pages_built_from_project_projections_wait_in_the_view_queue(workspace, url):  # noqa: F811
    """PF-008 / Sprint 12: parallel projections convoy on the GIL — /projects and /search did not use the queue (p95 500 ms)."""
    import threading
    client = make_client(workspace)
    assert login(client, 'kierownik').status_code == 303
    gate = client.app.state.view_gate
    done = []
    with gate:
        worker = threading.Thread(target=lambda: done.append(client.get(url).status_code))
        worker.start()
        worker.join(0.5)
        assert not done, url  # waiting for the queue
    worker.join(30)
    assert done == [200]

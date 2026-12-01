"""Sprint 11 (docs/SPRINT_11.md): main menu, project tabs, Pulpit, quick tasks (with and without a project), Moje zadania,
Informacje, Statystyki with drill-down, schedule (Gantt), relation map, delay impact, help, global search, Excel schedule
source (TaskPlan), data migration v13 and the console encoding fix found in CI — all over the demo workspace (DEMO-C/A)."""
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from project_flow import acl, connect, store
from project_flow.web import help_content
from test_web import PASSWORD, csrf_of, login, make_client, workspace  # noqa: F401  (module fixture)

ROOT = Path(__file__).resolve().parents[1]
NEW_PAGES = ('/home', '/tasks', '/info', '/help', '/help/read-schedule', '/help?q=harmonogram')
PROJECT_PAGES = ('schedule', 'flow', 'flow?view=tasks&focus=Automatyka', 'flow?view=documents', 'flow?view=impact', 'impact')


@pytest.fixture
def as_user(workspace):  # noqa: F811
    def _make(username):
        client = make_client(workspace)
        assert login(client, username).status_code == 303
        return client
    return _make


def schedule_json(page: str) -> dict:
    import html
    return json.loads(html.unescape(re.search(r'<script type="application/json" id="schedule-data">(.*?)</script>', page, re.S).group(1)))


# --- navigation ---

def test_start_page_and_main_menu(as_user):
    pm = as_user('kierownik')
    assert pm.get('/').headers['location'] == '/home'
    sidebar = pm.get('/home').text.split('<aside class="sidebar"', 1)[1].split('</aside>', 1)[0]
    labels = re.findall(r'<span class="label">([^<]+)</span>', sidebar)
    assert labels[:4] == ['Pulpit', 'Projekty', 'Moje zadania', 'Informacje'] and 'Statystyki' in labels and 'Pomoc' in labels
    assert 'Asystent' not in labels and 'Zatwierdzenia' not in labels  # secondary features moved into the project / Informacje
    eng = as_user('automatyk').get('/home').text.split('<aside class="sidebar"', 1)[1].split('</aside>', 1)[0]
    assert 'Statystyki' not in eng and 'Administracja' not in eng


def test_project_tabs_follow_sources_and_role(as_user):
    page = as_user('automatyk').get('/p/DEMO-C/dashboard').text
    tabs = page.split('<nav class="ptabs"', 1)[1].split('</nav>', 1)[0]
    for label in ('Przegląd', 'Harmonogram', 'Zadania', 'Dokumentacja', 'Materiały', 'Zmiany', 'Powiązania', 'Więcej'):
        assert f'>{label}' in tabs, label
    assert '>Urządzenia<' not in tabs and '>FAT/SAT<' not in tabs  # the demo project has no device or test list: no empty tabs
    assert '/p/DEMO-C/assistant' in tabs  # the assistant stays available, one click away under "Więcej"
    for href in set(re.findall(r'href="(/p/DEMO-C/[^"#]+)"', tabs)):
        assert as_user('automatyk').get(href).status_code == 200, href


def test_admin_without_projects_goes_to_administration(as_user):
    admin = as_user('admin')
    assert admin.get('/').headers['location'] == '/admin'
    assert admin.get('/stats').status_code == 403 and admin.get('/p/DEMO-C/schedule').status_code == 403


def test_new_pages_render_without_inline_styles_or_scripts(as_user):
    for user in ('kierownik', 'automatyk', 'zakupy', 'monter'):
        client = as_user(user)
        urls = list(NEW_PAGES) + [f'/p/DEMO-C/{v}' for v in PROJECT_PAGES] + (['/stats'] if user == 'kierownik' else [])
        for url in urls:
            r = client.get(url)
            assert r.status_code == 200, (user, url)
            assert 'style="' not in r.text and not re.search(r'<script(?![^>]*\bsrc=)(?![^>]*application/json)', r.text), (user, url)


# --- Pulpit and tasks ---

def test_pulpit_answers_three_questions_on_one_screen(as_user):
    page = as_user('automatyk').get('/home').text
    for q in ('Co mam zrobić?', 'Co mnie blokuje?', 'Co się zmieniło?'):
        assert q in page
    assert 'id="quick-task"' in page and 'name="title"' in page and re.search(r'<option value=""[^>]*>bez projektu</option>', page)
    assert page.count('<details class="qt-more">') == 1  # optional fields folded


def test_quick_task_in_a_project_and_without_project(as_user, workspace):  # noqa: F811
    me = as_user('automatyk')
    token = csrf_of(me, '/home')
    r = me.post('/tasks/new', data={'csrf': token, 'title': 'Sprawdzić adresy Profinet', 'project': 'DEMO-C', 'assignee': 'automatyk', 'next': '/home'})
    assert r.status_code == 303 and 'created=LT-' in r.headers['location']
    r = me.post('/tasks/new', data={'csrf': token, 'title': 'Zamówić kalibrator pętli 4–20 mA', 'project': '', 'assignee': 'automatyk', 'due_date': '2027-01-15',
                                    'next': '/tasks'})
    key = re.search(r'created=(LT-\d+)', r.headers['location']).group(1)
    assert key in me.get('/tasks').text and 'bez projektu' in me.get('/tasks').text
    assert key in me.get('/home').text  # assigned to me: listed under "Co mam zrobić?"
    assert me.get(f'/tasks/{key}').status_code == 200
    for other in ('kierownik', 'elektryk'):  # a task without a project: author and person responsible only
        assert as_user(other).get(f'/tasks/{key}').status_code == 404, other
    # assignment follows the project rule: a department member cannot hand a personal task to another department
    bad = me.post('/tasks/new', data={'csrf': token, 'title': 'Zadanie dla elektryka', 'project': '', 'assignee': 'elektryk', 'next': '/home'})
    assert 'error=' in bad.headers['location']
    pm = as_user('kierownik')
    ok = pm.post('/tasks/new', data={'csrf': csrf_of(pm, '/home'), 'title': 'Przegląd stanu dostaw', 'project': '', 'assignee': 'zakupy', 'next': '/home'})
    assert 'created=LT-' in ok.headers['location']  # the coordinator may assign to people of their projects
    assert me.post('/tasks/new', data={'csrf': 'forged', 'title': 'x' * 10, 'project': ''}).status_code == 403


def test_quick_task_form_reveals_only_assignable_people(as_user):
    page = as_user('zakupy').get('/home').text
    form = page.split('id="quick-task"', 1)[1].split('</form>', 1)[0]
    assert 'Kierownik projektu' not in form and 'Programista automatyk' not in form  # nobody outside the purchasing department


def test_my_tasks_lists_department_tasks_across_projects(as_user):
    page = as_user('automatyk').get('/tasks').text
    assert 'Zadania z harmonogramów projektów' in page and 'Zadania dodatkowe' in page
    assert re.search(r'href="/p/DEMO-C/project#task-[^"]+"', page)


def test_information_merges_projects_with_tabs(as_user):
    page = as_user('kierownik').get('/info').text
    assert 'href="/approvals"' in page and 'href="/mail-center"' in page
    assert 'href="/mail-center"' not in as_user('automatyk').get('/info').text


# --- statistics ---

def test_statistics_only_for_coordinators_and_every_number_has_records(as_user):
    assert as_user('automatyk').get('/stats').status_code == 403
    pm = as_user('kierownik')
    page = pm.get('/stats').text
    assert 'Liczba przypisanych otwartych zadań' in page and 'nie godziny pracy' in page and 'nie jest zaawansowanie fizyczne' in page
    kpis = dict(re.findall(r'<a class="kpi-tile \w+" href="/stats/records\?([^"]+)"><span class="kpi-label">[^<]+</span><strong>(\d+)</strong>', page))
    assert len(kpis) == 7  # PO decision: projects in realisation and planned projects apart
    for query, value in kpis.items():
        import html
        records = pm.get('/stats/records?' + html.unescape(query))
        assert records.status_code == 200
        count = int(re.search(r'<span class="faint">(\d+)</span></h1>', records.text).group(1))
        assert count == int(value), (query, count, value)  # every number = its list of records
    for href in set(re.findall(r'href="(/stats/records\?[^"]+)"', page)):
        import html
        assert pm.get(html.unescape(href)).status_code == 200, href
    assert pm.get('/stats/records?metric=unknown').status_code == 404


def test_statistics_history_is_honest(as_user):
    page = as_user('kierownik').get('/stats?period=7').text
    assert 'Brak danych historycznych' in page or 'zadań po terminie</title>' in page  # a chart only from real activations


# --- schedule, map, impact ---

def test_schedule_is_escaped_and_limited_to_the_projection(as_user):
    pm = schedule_json(as_user('kierownik').get('/p/DEMO-C/schedule').text)
    eng = schedule_json(as_user('monter').get('/p/DEMO-C/schedule').text)
    assert {r['id'] for r in eng['rows']} < {r['id'] for r in pm['rows']}
    assert not eng['critical']['available'] and 'koordynatora' in eng['critical']['reason']
    assert all(r['k'] in ('bar', 'point', 'none') for r in pm['rows'])
    assert not pm['has_plan'] and all(r['k'] != 'bar' for r in pm['rows'])  # no Schedule source: points, never invented starts


def test_map_api_respects_acl(as_user):
    pm = as_user('kierownik').get('/api/p/DEMO-C/map').json()
    eng = as_user('monter').get('/api/p/DEMO-C/map').json()
    assert pm['nodes'] and all(n['detail'] for n in pm['nodes'])
    hidden = [n for n in eng['nodes'] if n['id'] != 'Montaż' and not n['mine']]
    assert all(n['detail'] == {} for n in hidden)  # other departments' workload is not shown to a department role
    assert as_user('monter').get('/api/p/DEMO-A/map').status_code == 403
    tasks = as_user('kierownik').get('/api/p/DEMO-C/map?view=tasks&focus=Montaż').json()
    assert len(tasks['nodes']) <= 120


def test_impact_page_separates_facts_and_inferences(as_user):
    pm = as_user('kierownik')
    page = pm.get('/p/DEMO-C/impact').text
    options = re.findall(r'<option value="(task|material|handoff):([^"]+)"', page)
    assert options, 'the demo has current problems to analyse'
    kind, key = options[0]
    result = pm.get(f'/p/DEMO-C/impact?kind={kind}&key={key}').text
    assert 'fakt ze źródła' in result and 'wniosek systemu' in result and 'nie prognozuje liczby dni' in result
    assert 'Nie znaleziono rekordu' in pm.get('/p/DEMO-C/impact?kind=task&key=NIE-MA').text


# --- help and search ---

def test_help_search_ignores_case_and_polish_letters(as_user):
    assert [t['id'] for t in help_content.search('ZALEZNOSCI')] and help_content.search('kopia zapasowa')
    page = as_user('monter').get('/help?q=zablokowane').text
    assert 'Jak zrozumieć ostrzeżenia' in page
    assert as_user('monter').get('/help/nie-ma').status_code == 404
    assert all(href.startswith('/') for t in help_content.topics() for _, href in t['links'])


def test_contextual_help_on_advanced_screens(as_user):
    pm = as_user('kierownik')
    for url in ('/p/DEMO-C/schedule', '/p/DEMO-C/flow', '/p/DEMO-C/impact', '/stats', '/home'):
        assert '<details class="help-tip">' in pm.get(url).text, url


def test_search_finds_projects_tasks_and_documents_within_acl(as_user):
    page = as_user('automatyk').get('/search?q=DEMO').text
    assert 'DEMO-C' in page and 'DEMO-A' not in page  # a project of another team is not even named


# --- Excel schedule source (TaskPlan), migration v13, CLI encoding ---

def test_schedule_source_maps_plan_dates_and_rejects_end_before_start():
    from openpyxl import Workbook
    import io
    wb = Workbook()
    ws = wb.active
    ws.title = 'Plan'
    ws.append(['Zadanie', 'Nazwa zadania', 'Start', 'Koniec', 'Kamień milowy'])
    ws.append(['T-1', 'Schematy', '2026-12-01', '2026-12-10', 'nie'])
    ws.append(['T-2', 'Montaż', '2026-12-20', '2026-12-12', 'tak'])
    buf = io.BytesIO()
    wb.save(buf)
    proposal = connect.propose(buf.getvalue(), 'Schedule')
    fields = {c['header']: c['field'] for c in proposal['columns']}
    assert fields == {'Zadanie': 'task_id', 'Nazwa zadania': 'title', 'Start': 'planned_start', 'Koniec': 'planned_finish', 'Kamień milowy': 'milestone'}
    config = connect.validate_config({'sheet': 'Plan', 'header_row': 1, 'key': 'task_id',
                                      'columns': {c['header']: {'field': c['field'], 'type': c['type']} for c in proposal['columns']}}, 'Schedule')
    entities, errors = connect.parse(buf.getvalue(), config)
    assert [e[1] for e in entities] == ['T-1'] and entities[0][3]['milestone'] == 'false'
    assert errors and errors[0]['key'] == 'T-2' and 'wcześniejsza niż' in errors[0]['errors'][0]


def test_task_plan_is_visible_only_with_its_task():
    entry = {'project_id': 'P', 'workflow': {'departments': {'Elektryka': 'ELECTRICAL_ENGINEERING', 'Montaż': 'ASSEMBLY'}}}
    state = {('Task', 'A'): {'department': 'Elektryka'}, ('Task', 'B'): {'department': 'Montaż'},
             ('TaskPlan', 'A'): {'planned_start': '2026-12-01'}, ('TaskPlan', 'B'): {'planned_start': '2026-12-05'}}
    view = acl.filter_state(state, acl.scope_for(entry, 'ELECTRICAL_ENGINEERING'))
    assert ('TaskPlan', 'A') in view and ('TaskPlan', 'B') not in view
    assert not acl.visible(state, 'TaskPlan', 'A', acl.scope_for(entry, None))


def test_migration_v13_keeps_entity_history_and_accepts_task_plans(tmp_path, monkeypatch):
    import shutil
    from datetime import date, datetime, timezone
    from project_flow import demo
    root = Path(shutil.copytree(ROOT / 'fixtures', tmp_path / 'fixtures'))
    task = lambda tid, due: ['DEMO-A', tid, f'Zadanie {tid}', 'Elektryka', 'Lider', 'TODO', due, '2026-11-27', None, None, None, 'NO']  # noqa: E731
    demo.write_workbook(root / 'projects/DEMO-A.xlsx', {'Tasks': [task('A-1', '2026-12-01'), task('A-2', '2026-12-05')], 'Dependencies': [['A-2', 'A-1']]})
    db = tmp_path / 'data.sqlite'
    monkeypatch.setattr(store, 'MIGRATIONS', store.MIGRATIONS[:12])  # the database as Beta 1 (data v12) left it
    conn = store.connect(db)
    store.ingest_project(conn, root, 'DEMO-A', date(2026, 11, 28), datetime(2026, 11, 28, 12, tzinfo=timezone.utc))
    before = conn.execute('SELECT * FROM entities ORDER BY 1, 2, 3, 4, 5, 6').fetchall()
    assert before and conn.execute('PRAGMA user_version').fetchone()[0] == 12
    conn.close()
    monkeypatch.undo()
    conn = store.connect(db)  # Sprint 11 program: migrates to v13
    assert conn.execute('PRAGMA user_version').fetchone()[0] == len(store.MIGRATIONS) == 13
    assert conn.execute('SELECT * FROM entities ORDER BY 1, 2, 3, 4, 5, 6').fetchall() == before
    sid = before[0][0]
    conn.execute("INSERT INTO entities VALUES (?, 'DEMO-A', 'TaskPlan', 'A-1', 2, 'planned_start', '2026-12-01')", (sid,))
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute('DELETE FROM entities')  # still append-only
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO entities VALUES (?, 'DEMO-A', 'Unknown', 'X', 2, 'f', 'v')", (sid,))


def test_ops_cli_does_not_fail_on_a_legacy_console_code_page(tmp_path):
    """CI Windows (cp1252): `ops backup` crashed printing „Utworzono kopię”, which blocked the PRE_UPGRADE backup."""
    env = {**os.environ, 'PYTHONIOENCODING': 'cp1252', 'PYTHONUTF8': '0'}
    home = tmp_path / 'dom ąę'
    run = lambda *a: subprocess.run([sys.executable, '-m', 'project_flow.ops', *a, '--home', str(home)], cwd=ROOT, env=env,  # noqa: E731
                                    capture_output=True, timeout=120)
    assert run('init').returncode == 0
    p = run('backup', '--reason', 'PRE_UPGRADE')
    assert p.returncode == 0, p.stderr.decode('utf-8', 'replace')
    assert list((home / 'backups').glob('*-pre_upgrade.zip'))

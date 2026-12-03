"""Sprint 12: regressions of the findings of the product audit (docs/PRODUCT_POLISH_AUDIT.md), each reproduced first."""
import html
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from project_flow import demo_f, manager_stats, ops
from project_flow.web.app import WebConfig, create_app
from test_web import login, make_client, workspace  # noqa: F401  (module fixture)
from test_management_demo import demo_home  # noqa: F401  (module fixture)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def as_user(workspace):  # noqa: F811
    def _make(username):
        client = make_client(workspace)
        assert login(client, username).status_code == 303
        return client
    return _make


@pytest.fixture
def demo_user(demo_home):  # noqa: F811
    lay, _ = ops.prepare(demo_home, 'LOCAL')
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, clock=lambda: demo_f.NOW, demo=True, mode='DEMO',
                               home=lay.home, demo_accounts=demo_f.accounts()))

    def _make(username):
        client = TestClient(app, base_url='http://127.0.0.1', follow_redirects=False)
        assert login(client, username, demo_f.accounts()[username]).status_code == 303
        return client
    return _make


def record_count(client, href: str) -> int:
    r = client.get(html.unescape(href))
    assert r.status_code == 200, href
    return int(re.search(r'<span class="faint">(\d+)</span></h1>', r.text).group(1))


# --- A: dead ends and errors found by the crawl ---

@pytest.mark.parametrize('query', ['type=department&role=', 'type=department&role=NIEZNANA', 'type=department&role=KLIENT&format=json'])
def test_a01_department_report_with_an_unknown_role_is_not_a_server_error(as_user, query):
    assert as_user('kierownik').get(f'/p/DEMO-C/reports?{query}').status_code in (200, 403)  # 403: the application's answer to a view one may not open


def test_a02_source_page_of_the_administrator_has_no_project_tabs_without_a_project(demo_user):
    page = demo_user('admin').get('/admin/sources/WTP-P1%3Achanges').text
    assert 'href="/p//' not in page and '<nav class="ptabs"' not in page


def test_a03_help_links_only_to_places_the_reader_may_open(demo_user):
    for username, allowed_admin in (('f-elektryk', False), ('f-kierownik', False), ('admin', True)):
        client = demo_user(username)
        for topic in re.findall(r'href="(/help/[\w-]+)"', client.get('/help').text):
            page = client.get(topic).text
            for href in re.findall(r'<p class="help-links">(.*?)</p>', page, re.S):
                for link in re.findall(r'href="([^"]+)"', href):
                    assert client.get(link).status_code == 200, (username, topic, link)


def test_a04_no_link_to_a_view_the_administrator_may_not_open(demo_user):
    admin = demo_user('admin')
    page = admin.get('/admin/sources?project=WTP-P1').text
    for href in set(re.findall(r'href="(/p/[^"#]+)"', page)):
        assert admin.get(href).status_code == 200, href
    source = admin.get('/admin/sources/WTP-P1%3Achanges').text
    assert '/admin/sources/WTP-P1%3Achanges/import"' not in source and 'operator danych' in source  # said instead of a dead end
    operator = demo_user('f-operator').get('/admin/sources/WTP-P1%3Achanges').text
    assert '/admin/sources/WTP-P1%3Achanges/import"' in operator


def test_a05_operation_history_is_paged(demo_user):
    admin = demo_user('admin')
    first = admin.get('/admin/audit').text
    rows = len(re.findall(r'<tr id="audit-', first))
    assert 0 < rows <= 50
    if 'rel="next"' in first:
        href = html.unescape(re.search(r'<a[^>]*rel="next"[^>]*href="([^"]+)"|<a[^>]*href="([^"]+)"[^>]*rel="next"', first).group(1) or
                             re.search(r'<a[^>]*href="([^"]+)"[^>]*rel="next"', first).group(1))
        second = admin.get(href).text
        assert set(re.findall(r'<tr id="(audit-\d+)"', first)).isdisjoint(re.findall(r'<tr id="(audit-\d+)"', second))
    assert admin.get('/admin/audit?page=abc').status_code == 200 and admin.get('/admin/audit?page=999').status_code == 200


# --- S: statistics ---

def chart_links(page: str) -> list[tuple[int, str]]:
    """(number shown, link) of every KPI tile, bar segment, table cell and row total of the statistics page."""
    out = [(int(n), h) for h, n in re.findall(r'<a class="kpi-tile[^"]*" href="([^"]+)">.*?<strong>(\d+)</strong>', page, re.S)]
    out += [(int(n), h) for h, n in re.findall(r'<a href="([^"]+)"><rect class="ch-bar[^>]*><title>[^<]*: (\d+) ', page)]
    for row in re.findall(r'<tr><th scope="row"><a href="([^"]+)">[^<]*</a></th>(.*?)<td>(?:<a[^>]*>)?(\d+)(?:</a>)?</td></tr>', page, re.S):
        out.append((int(row[2]), row[0]))
        out += [(int(n), h) for h, n in re.findall(r'<td><a href="([^"]+)">(\d+)</a></td>', row[1])]
    return out


def test_s01_every_number_of_the_statistics_equals_its_records(as_user, demo_user):
    for client in (as_user('kierownik'), demo_user('f-kierownik')):
        for query in ('', '?period=365'):
            found = chart_links(client.get('/stats' + query).text)
            assert len(found) > 20
            wrong = [(n, h, record_count(client, h)) for n, h in found if record_count(client, h) != n]
            assert not wrong, wrong


class Ws:
    """The smallest projection the statistics need."""
    is_pm, cases, test_words, extra = True, [], {}, []

    def __init__(self, pid, **kinds):
        self.project_id = pid
        self.state = {(k, key): f for k, recs in kinds.items() for key, f in recs.items()}

    def of(self, kind):
        return {k: f for (kd, k), f in self.state.items() if kd == kind}

    def href(self, view, anchor=''):
        return f'/p/{self.project_id}/{view}' + (f'#{anchor}' if anchor else '')

    def source_of(self, kind, key):
        return 'test'

    @property
    def today(self):
        from datetime import date
        return date(2026, 12, 2)


def data(pid, status, tasks=None, **kinds):
    return manager_stats.ProjectData(Ws(pid, Task=tasks or {}, **kinds), {'name': pid, 'status': status}, [], {}, [])


LATE = {'T1': {'title': 'Zaległe', 'status': 'TODO', 'due_date': '2026-11-01', 'owner': 'Anna', 'department': 'Montaż'}}


def kpis(model):
    return {k['key']: k['value'] for k in model['kpis']}


@pytest.mark.parametrize('status', ['COMPLETED', 'ARCHIVED', 'ON_HOLD'])
def test_s02_a_closed_or_suspended_project_is_not_current_backlog(status):
    """The risk list counted only projects in realisation or planned, the number of overdue tasks — every project."""
    projects = [data('A', 'ACTIVE', LATE), data('Z', status, LATE)]
    from datetime import date
    today, f = date(2026, 12, 2), manager_stats.Filters()
    model = manager_stats.build(projects, f, today)
    assert kpis(model)['overdue'] == 1
    assert [r['id'] for r in manager_stats.records(projects, f, 'overdue', '', today)['rows']] == ['T1']
    assert [p['name'] for p in model['people']] == ['Anna'] and model['people'][0]['source'] == 1
    assert {r['project'] for r in model['progress']} == {'A', 'Z'}  # progress still shows every managed project


def test_s03_a_failed_test_without_a_planned_date_is_a_risk():
    from datetime import date
    p = data('A', 'ACTIVE', {}, Commissioning={'FAT-1': {'test_type': 'FAT', 'test_result': 'NOK', 'planned_date': '', 'device': 'M1'}})
    reasons = manager_stats.risk_reasons(p, manager_stats.Filters(), date(2026, 12, 2))
    assert any('FAT/SAT' in r for r in reasons), reasons


def test_s04_statistics_say_which_project_has_no_current_data(as_user, workspace):  # noqa: F811
    """A project whose source is unavailable contributes nothing — zero must not look like "nothing overdue"."""
    from datetime import timedelta

    from project_flow import demo
    assert 'id="stats-sources"' not in as_user('kierownik').get('/stats').text  # all sources current
    app = create_app(WebConfig(data_db=workspace['data_db'], auth_db=workspace['auth_db'], root=workspace['root'],
                               clock=lambda: demo.REPORT_NOW + timedelta(days=40)))
    stale = TestClient(app, base_url='http://127.0.0.1', follow_redirects=False)
    assert login(stale, 'kierownik').status_code == 303
    page = stale.get('/stats').text
    assert 'id="stats-sources"' in page and 'DEMO-C' in page.split('id="stats-sources"', 1)[1][:600]


def test_s05_decisions_are_marked_as_not_filtered_by_department_or_person():
    from datetime import date
    model = manager_stats.build([data('A', 'ACTIVE', LATE)], manager_stats.Filters(department='Montaż'), date(2026, 12, 2))
    note = next(k['note'] for k in model['kpis'] if k['key'] == 'decisions')
    assert 'bez filtra działu i osoby' in note


def test_s06_the_bar_of_a_person_leads_only_to_its_own_segment():
    from datetime import date
    p = data('A', 'ACTIVE', LATE)
    p.extra = [{'task_key': 'LT-1', 'title': 'Dodatkowe', 'status': 'OPEN', 'due_date': None, 'department': 'Montaż', 'assignee': 'anna',
                'assignee_name': 'Anna', 'project_id': 'A'}]
    f, today = manager_stats.Filters(), date(2026, 12, 2)
    person = manager_stats.build([p], f, today)['people'][0]
    assert (person['source'], person['app']) == (1, 1)
    count = lambda part: manager_stats.records([p], f, 'person', 'Anna', today, part)['count']
    assert (count('source'), count('app'), count('')) == (1, 1, 2)


def test_s07_a_closed_project_is_shown_when_it_is_chosen():
    from datetime import date
    projects = [data('A', 'ACTIVE', {}), data('Z', 'COMPLETED', LATE)]
    today = date(2026, 12, 2)
    assert kpis(manager_stats.build(projects, manager_stats.Filters(), today))['overdue'] == 0
    f = manager_stats.Filters(project='Z')
    assert kpis(manager_stats.build([projects[1]], f, today))['overdue'] == 1
    assert manager_stats.records([projects[1]], f, 'overdue', '', today)['count'] == 1


@pytest.mark.parametrize('n,form', [(0, 'zadań'), (1, 'zadanie'), (2, 'zadania'), (4, 'zadania'), (5, 'zadań'), (12, 'zadań'), (14, 'zadań'),
                                    (21, 'zadań'), (22, 'zadania'), (112, 'zadań'), (124, 'zadania')])
def test_k01_polish_plural_forms(n, form):
    from project_flow.web.i18n import plural
    assert plural(n, 'zadanie', 'zadania', 'zadań') == form

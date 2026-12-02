"""Sprint 11 review (PO, 2026-12-01): manager statistics — timeliness without invented data, overdue history never summed
from an incomplete set of projects, projects in realisation vs planned. The chart and its list of records use one rule."""
from datetime import date

from project_flow import acl, manager_stats, workspace
from project_flow.manager_stats import Filters, ProjectData
from project_flow.workflow import derive

TODAY = date(2026, 12, 2)
ENTRY = {'project_id': 'P', 'workflow': {'departments': {'Kierownictwo': 'PROJECT_MANAGER', 'Elektryka': 'ELECTRICAL_ENGINEERING'}}}


def ws(pid, tasks):
    raw = {('Task', tid): {'task_id': tid, 'title': tid, 'department': 'Elektryka', 'owner': 'Lider', **f} for tid, f in tasks.items()}
    ps = {'state': derive(raw), 'primary': {'source_id': 'wb'}, 'sources': [], 'origin': {}}
    return workspace.build(pid, 'PROJECT_MANAGER', acl.scope_for({**ENTRY, 'project_id': pid}, 'PROJECT_MANAGER'), TODAY, ps)


TASKS = {
    'ON-TIME': {'status': 'DONE', 'due_date': '2026-11-30'},      # detected 2026-11-29: completion proven before the due date
    'DETECTED-LATE': {'status': 'DONE', 'due_date': '2026-11-20'},  # detected 2026-11-25: may have been done on time
    'NO-DUE': {'status': 'DONE'},                                  # finished, no due date: nothing to compare with
    'NO-DATE': {'status': 'DONE', 'due_date': '2026-11-10'},       # finished before the first import: no date at all
    'OLD': {'status': 'DONE', 'due_date': '2026-09-01'},           # detected before the period
    'OPEN': {'status': 'IN_PROGRESS', 'due_date': '2026-12-20'},
}
DETECTED = {'ON-TIME': '2026-11-29', 'DETECTED-LATE': '2026-11-25', 'NO-DUE': '2026-11-28', 'OLD': '2026-09-15'}


def project(pid='P', status='ACTIVE', series=None):
    return ProjectData(ws(pid, TASKS), {'project_id': pid, 'name': pid, 'status': status}, [], dict(DETECTED), series)


def test_task_without_due_date_or_detection_is_never_on_time():
    model = manager_stats.build([project()], Filters(period=30), TODAY)
    assert model['timeliness'] == {'on_time': 1, 'detected_late': 1, 'no_due': 1, 'no_date': 1}  # OLD is outside the period
    cls = manager_stats.timeliness_class
    assert cls({'status': 'DONE'}, '2026-11-28', '2026-11-01') == 'no_due'
    assert cls({'status': 'DONE', 'due_date': '2026-11-30'}, None, '2026-11-01') == 'no_date'
    assert cls({'status': 'DONE', 'due_date': '2026-11-30'}, '2026-11-30', '2026-11-01') == 'on_time'
    assert cls({'status': 'DONE', 'due_date': '2026-11-30'}, '2026-12-01', '2026-11-01') == 'detected_late'
    assert cls({'status': 'IN_PROGRESS', 'due_date': '2026-11-30'}, None, '2026-11-01') is None


def test_timeliness_chart_and_records_agree():
    projects, f = [project()], Filters(period=30)
    model = manager_stats.build(projects, f, TODAY)
    for value, count in model['timeliness'].items():
        rows = manager_stats.records(projects, f, 'timeliness', value, TODAY)['rows']
        assert len(rows) == count, value
    rows = {r['id']: r for r in manager_stats.records(projects, f, 'timeliness', 'no_date', TODAY)['rows']}
    assert set(rows) == {'NO-DATE'} and rows['NO-DATE']['done_at'] == ''  # never an invented completion date


def test_detection_date_is_labelled_as_detection_not_completion():
    assert manager_stats.TIMELINESS['detected_late'] == 'Wykryte po terminie'
    assert all('wykonan' not in label.lower() for label in manager_stats.TIMELINESS.values())


def test_history_is_not_summed_from_an_incomplete_set_of_projects():
    with_history = project('A', series=[('2026-11-20', 3), ('2026-11-27', 2), ('2026-12-02', 1)])
    without = project('B', series=[])
    model = manager_stats.build([with_history, without], Filters(period=30), TODAY)
    assert model['backlog'] == [] and 'Niepełne dane historyczne' in model['backlog_reason'] and 'B' in model['backlog_reason']
    alone = manager_stats.build([with_history], Filters(project='A', period=30), TODAY)
    assert alone['backlog'] == [('2026-11-20', 3), ('2026-11-27', 2), ('2026-12-02', 1)]
    assert 'od 2026-11-20 do 2026-12-02' in alone['backlog_note'] and 'pokryty częściowo' in alone['backlog_note']  # period starts 2026-11-02


def test_history_uses_only_days_every_project_has():
    a = project('A', series=[('2026-11-20', 3), ('2026-11-27', 2), ('2026-12-02', 1)])
    b = project('B', series=[('2026-11-27', 5), ('2026-12-02', 4)])  # B was connected later
    model = manager_stats.build([a, b], Filters(period=30), TODAY)
    assert model['backlog'] == [('2026-11-27', 7), ('2026-12-02', 5)]
    assert 'we wszystkich wybranych projektach' in model['backlog_note']
    single_day = manager_stats.build([project('C', series=[('2026-12-02', 1)])], Filters(period=30), TODAY)
    assert single_day['backlog'] == [] and 'co najmniej dwa dni' in single_day['backlog_reason']


def test_projects_in_realisation_and_planned_are_counted_apart():
    projects = [project('A', 'ACTIVE'), project('B', 'PLANNED'), project('C', 'ON_HOLD')]
    model = manager_stats.build(projects, Filters(period=30), TODAY)
    kpis = {k['key']: k['value'] for k in model['kpis']}
    assert kpis['active'] == 1 and kpis['planned'] == 1
    assert [r['project'] for r in manager_stats.records(projects, Filters(), 'active', '', TODAY)['rows']] == ['A']
    assert [r['project'] for r in manager_stats.records(projects, Filters(), 'planned', '', TODAY)['rows']] == ['B']
    assert {r['project'] for r in model['risky']} <= {'A', 'B'}  # a project on hold is not reported as at risk

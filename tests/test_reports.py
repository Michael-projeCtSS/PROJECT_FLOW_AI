import copy
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from project_flow import demo, reports
from project_flow.store import connect, ingest_project

UTC = timezone.utc
NOW = datetime(2026, 11, 28, 16, 0, tzinfo=UTC)  # 17:00 Europe/Warsaw
FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures'


@pytest.fixture(scope='module')
def demo_run(tmp_path_factory):
    workdir = tmp_path_factory.mktemp('demo')
    demo.run_demo(workdir)
    return workdir


@pytest.fixture
def dconn(demo_run):
    conn = connect(demo_run / 'demo.sqlite')
    yield demo_run / 'fixtures', conn
    conn.close()


def ids(items, key='task_id'):
    return sorted(i[key] for i in items)


# --- B6 time rules ---

@pytest.mark.parametrize('utc,offset,local_date', [
    (datetime(2026, 1, 15, 12, 0, tzinfo=UTC), 1, date(2026, 1, 15)),
    (datetime(2026, 7, 1, 12, 0, tzinfo=UTC), 2, date(2026, 7, 1)),
    (datetime(2026, 3, 29, 0, 59, tzinfo=UTC), 1, date(2026, 3, 29)),
    (datetime(2026, 3, 29, 1, 0, tzinfo=UTC), 2, date(2026, 3, 29)),
    (datetime(2026, 10, 25, 0, 59, tzinfo=UTC), 2, date(2026, 10, 25)),
    (datetime(2026, 10, 25, 1, 0, tzinfo=UTC), 1, date(2026, 10, 25)),
    (datetime(2026, 11, 27, 23, 30, tzinfo=UTC), 1, date(2026, 11, 28)),
])
def test_europe_warsaw_presentation(utc, offset, local_date):
    local = reports.warsaw(utc)
    assert local.utcoffset().total_seconds() == offset * 3600 and local.date() == local_date


def test_naive_clock_rejected():
    with pytest.raises(ValueError):
        reports.warsaw(datetime(2026, 11, 28, 12, 0))


@pytest.mark.parametrize('due,cls', [('2026-11-27', 'OVERDUE'), ('2026-11-28', 'TODAY'), ('2026-12-01', 'FUTURE'), (None, 'UNKNOWN')])
def test_date_classes(due, cls):
    assert reports.date_class(due, date(2026, 11, 28)) == cls


# --- B1 daily manager briefing ---

def test_daily_manager_briefing(dconn):
    root, conn = dconn
    r = reports.build(conn, root, demo.PROJECT, 'daily', NOW)
    s = r['sections']
    assert r['audience'] == 'internal' and r['report_date_local'] == '2026-11-28' and r['timezone'] == 'Europe/Warsaw'
    assert r['sources'][0]['status'] == 'AVAILABLE'
    assert ids(s['overdue']) == ['C-WH-01'] and ids(s['due_today']) == ['C-PU-01'] and ids(s['no_due_date']) == ['C-PM-01']
    assert 'C-WH-01' in ids(s['at_risk_dependencies'])
    assert {'H-01', 'H-02'} <= set(ids(s['unconfirmed_handoffs'], 'handoff_id'))
    assert [(d['doc_id'], d['revision']) for d in s['new_document_revisions']][-1] == ('D-EL-01', 'C')
    assert ids(s['material_shortages'], 'material_id') == ['M-01']
    assert 'CH-01' in [d['id'] for d in s['decisions_required']]


def test_unavailable_or_stale_source_is_never_reported_as_current(tmp_path):
    root = tmp_path / 'fixtures'
    demo.prepare(root)
    conn = connect(tmp_path / 'r.sqlite')
    ingest_project(conn, root, demo.PROJECT, date(2026, 11, 27), NOW)
    stale = reports.build(conn, root, demo.PROJECT, 'daily', NOW)  # validated yesterday only
    assert stale['sources'][0]['status'] == 'STALE' and stale['data_status'] == 'UNKNOWN'
    assert all(v is None for v in stale['sections'].values())
    (root / demo.SOURCE).unlink()
    ingest_project(conn, root, demo.PROJECT, date(2026, 11, 28), NOW)
    gone = reports.build(conn, root, demo.PROJECT, 'daily', NOW)
    assert gone['sources'][0]['status'] == 'UNAVAILABLE' and gone['sources'][0]['error_code'] == 'SOURCE_UNAVAILABLE'
    assert all(v is None for v in gone['sections'].values())
    conn.close()


def test_escalation_thresholds_are_configurable(dconn):
    root, conn = dconn
    lenient = reports.build(conn, root, demo.PROJECT, 'daily', NOW, thresholds={'handoff_ack_days': 30})
    strict = reports.build(conn, root, demo.PROJECT, 'daily', NOW, thresholds={'handoff_ack_days': 0})
    assert not any(h['escalated'] for h in lenient['sections']['unconfirmed_handoffs'])
    assert any(h['escalated'] for h in strict['sections']['unconfirmed_handoffs'])
    with pytest.raises(ValueError):
        reports.build(conn, root, demo.PROJECT, 'daily', NOW, thresholds={'handoff_ack_days': -1})


# --- B2 department briefing ---

def test_department_briefings(dconn):
    root, conn = dconn
    auto = reports.build(conn, root, demo.PROJECT, 'department', NOW, role='AUTOMATION_ENGINEERING')['sections']
    assert ids(auto['tasks_to_do']) == ['C-AU-01']
    assert ids(auto['pending_handoffs_to_accept'], 'handoff_id') == ['H-01']
    assert auto['pending_handoffs_to_accept'][0]['document_locator'] == 'DMS/EL/D-EL-01'
    assert {n['event_type'] for n in auto['news_from_other_departments']} >= {'HANDOFF_REACCEPTANCE_REQUIRED'}
    elec = reports.build(conn, root, demo.PROJECT, 'department', NOW, role='ELECTRICAL_ENGINEERING')['sections']
    assert {'H-01', 'H-02'} <= set(ids(elec['awaited_by_others'], 'handoff_id'))
    purch = reports.build(conn, root, demo.PROJECT, 'department', NOW, role='PURCHASING')['sections']
    assert ids(purch['tasks_to_do']) == ['C-PU-01'] and ids(purch['startable']) == []
    assert ids(purch['blocked_or_waiting']) == []
    with pytest.raises(ValueError):
        reports.build(conn, root, demo.PROJECT, 'department', NOW, role='CEO')


def test_department_sees_schedule_and_responsibility_changes(tmp_path):
    root = tmp_path / 'fixtures'
    demo.prepare(root)
    conn = connect(tmp_path / 'c.sqlite')
    ingest_project(conn, root, demo.PROJECT, date(2026, 11, 28), NOW)
    data = demo.base_data()
    data['Tasks'][5][6] = '2026-12-12'  # C-AU-01 due date moved
    data['Tasks'][5][4] = 'Automation deputy'
    demo.write_workbook(root / demo.SOURCE, data)
    ingest_project(conn, root, demo.PROJECT, date(2026, 11, 28), NOW)
    s = reports.build(conn, root, demo.PROJECT, 'department', NOW, role='AUTOMATION_ENGINEERING')['sections']
    assert {(c['event_type'], c['old'], c['new']) for c in s['schedule_and_responsibility_changes']} == {
        ('TASK_DUE_DATE_CHANGED', '2026-12-10', '2026-12-12'), ('TASK_OWNER_CHANGED', 'Automation lead', 'Automation deputy')}
    conn.close()


# --- B3 weekly report ---

def test_weekly_project_report(dconn):
    root, conn = dconn
    s = reports.build(conn, root, demo.PROJECT, 'weekly', NOW)['sections']
    assert ids(s['completed_tasks']) == ['C-EL-01']
    assert 'CH-01' in [c['change_id'] for c in s['project_changes']]
    assert 'CH-01' in [d['id'] for d in s['open_decisions']]
    assert 'C-AS-01' in ids(s['next_week_risks'])
    assert {'H-01', 'H-02'} <= set(ids(s['handoff_delays'], 'handoff_id'))
    assert s['new_tasks'] == []  # baseline import is not reported as new work


# --- B4 information flow analytics ---

def test_information_flow_analytics_unknown_without_reliable_data(tmp_path):
    root = tmp_path / 'fixtures'
    data = demo.base_data()
    data['Tasks'][6][5] = 'BLOCKED'  # C-AS-01 blocked already at baseline: duration unknown
    demo.prepare(root, data)
    conn = connect(tmp_path / 'a.sqlite')
    ingest_project(conn, root, demo.PROJECT, date(2026, 11, 28), datetime(2026, 11, 28, 8, 0, tzinfo=UTC))
    later = copy.deepcopy(data)
    later['Documents'][0][3:6] = ['B', 'APPROVED', '2026-11-27']
    later['Tasks'][1][5] = 'DONE'
    later['Handoffs'][0][6:9] = ['ACCEPTED', 'B', '2026-11-28']
    later['Handoffs'][1][6:10] = ['REJECTED', 'B', '2026-11-28', 'Brak listy zacisków']
    later['Tasks'][7][5] = 'BLOCKED'  # C-CO-01 becomes blocked after baseline: duration known
    demo.write_workbook(root / demo.SOURCE, later)
    ingest_project(conn, root, demo.PROJECT, date(2026, 11, 28), datetime(2026, 11, 28, 9, 0, tzinfo=UTC))
    a = reports.build(conn, root, demo.PROJECT, 'analytics', NOW)['sections']
    assert a['handoff_time_to_accept_days'] == {'count': 1, 'min': 1, 'max': 1, 'mean': 1.0,
                                                 'items': [{'handoff_id': 'H-01', 'days': 1}]}
    assert a['unconfirmed_handoffs'] == 0 and a['rejected_handoffs'] == 1
    assert a['open_blocks'] == 2
    durations = {d['task_id']: d['hours'] for d in a['block_durations']}
    assert durations == {'C-AS-01': 'UNKNOWN', 'C-CO-01': 7.0}
    assert a['wait_time_between_departments']['Elektryka -> Automatyka']['accepted_days'] == [1]
    assert a['changes_per_department']['Elektryka'] >= 1
    text = json.dumps(a)
    assert '%' not in text and 'percent' not in text.lower() and 'progress' not in text.lower()
    conn.close()


def test_analytics_unknown_when_no_accepted_handoffs(dconn):
    root, conn = dconn
    a = reports.build(conn, root, demo.PROJECT, 'analytics', NOW)['sections']
    assert a['handoff_time_to_accept_days'] == 'UNKNOWN'


# --- B5 audiences and formats ---

def test_external_report_contains_only_approved_current_public_facts(tmp_path):
    conn = connect(tmp_path / 'e.sqlite')
    ingest_project(conn, FIXTURES, 'DEMO-A', date(2026, 11, 28), NOW)
    r = reports.build(conn, FIXTURES, 'DEMO-A', 'external', NOW)
    text = json.dumps(r, ensure_ascii=False)
    assert r['audience'] == 'external' and r['status'] == 'AVAILABLE'
    assert [f['summary'] for f in r['facts']] == ['Communication configuration', 'Visualization updates']
    assert 'INTERNAL-ONLY' not in text and 'PLC lead' not in text and 'owner' not in text
    stale = reports.build(conn, FIXTURES, 'DEMO-A', 'external', datetime(2026, 11, 30, 12, 0, tzinfo=UTC))
    assert stale['status'] == 'UNAVAILABLE' and stale['facts'] == [] and stale['reason'] == 'SNAPSHOT_NOT_VALIDATED_FOR_AS_OF'
    conn.close()


def test_markdown_and_html_renderers_escape_and_never_link(tmp_path):
    root = tmp_path / 'fixtures'
    data = demo.base_data()
    data['Tasks'][0][2] = '<script>alert(1)</script> Koordynacja'
    data['Documents'][0][6] = 'https://dms.example.com/d?x=1&y=2'
    demo.prepare(root, data)
    conn = connect(tmp_path / 'h.sqlite')
    ingest_project(conn, root, demo.PROJECT, date(2026, 11, 28), NOW)
    r = reports.build(conn, root, demo.PROJECT, 'daily', NOW)
    md, page = reports.render(r, 'md'), reports.render(r, 'html')
    assert md.startswith('# ') and 'Raport dzienny kierownika projektu' in md and 'Europe/Warsaw' in md
    assert '<script>' not in page and '&lt;script&gt;' in page and '<a ' not in page.lower()
    assert json.loads(reports.render(r, 'json'))['report_type'] == 'daily'
    gone = reports.build(conn, root, demo.PROJECT, 'daily', datetime(2026, 12, 2, 12, 0, tzinfo=UTC))
    assert 'UNKNOWN' in reports.render(gone, 'md') and 'UNKNOWN' in reports.render(gone, 'html')
    conn.close()


def test_cli(dconn, capsys):
    root, _ = dconn
    db = root.parent / 'demo.sqlite'
    assert reports.main(['--root', str(root), '--db', str(db), '--project', demo.PROJECT, '--type', 'department',
                         '--role', 'ASSEMBLY', '--now', '2026-11-28T16:00:00Z', '--format', 'md']) == 0
    out = capsys.readouterr().out
    assert out.startswith('# ') and 'ASSEMBLY' in out


# --- Sprint 04 / P03.1 ---

def _scenario(tmp_path, steps):
    """steps: list of (utc_hour, mutate) applied in order; returns (root, conn)."""
    root = tmp_path / 'fixtures'
    demo.prepare(root)
    conn = connect(tmp_path / 'p31.sqlite')
    data = demo.base_data()
    for hour, mutate in steps:
        data = copy.deepcopy(data)
        if mutate:
            mutate(data)
        demo.write_workbook(root / demo.SOURCE, data)
        ingest_project(conn, root, demo.PROJECT, date(2026, 11, 28), datetime(2026, 11, 28, hour, 0, tzinfo=UTC))
    return root, conn


def _done(d):
    d['Tasks'][1][5] = 'DONE'


def _reopen_and_rename(d):
    d['Tasks'][1][5] = 'IN_PROGRESS'
    d['Tasks'][1][2] = 'Schematy — nowa nazwa'


def test_historical_items_use_the_snapshot_of_the_event(tmp_path):  # 1
    root, conn = _scenario(tmp_path, [(8, None), (9, _done), (10, _reopen_and_rename)])
    done = reports.build(conn, root, demo.PROJECT, 'weekly', NOW)['sections']['completed_tasks']
    assert [(t['task_id'], t['status'], t['title']) for t in done] == [('C-EL-01', 'DONE', 'Schematy elektryczne szafy')]
    conn.close()


def test_report_for_an_earlier_time_ignores_later_activations_events_and_decisions(tmp_path):  # 2
    def approve(d):
        d['Documents'][0][3:6] = ['B', 'APPROVED', '2026-11-27']
        d['Tasks'][4][5] = 'BLOCKED'
    root, conn = _scenario(tmp_path, [(8, None), (12, approve)])
    early = reports.build(conn, root, demo.PROJECT, 'daily', datetime(2026, 11, 28, 10, 0, tzinfo=UTC))
    assert early['sources'][0]['last_checked_utc'] == '2026-11-28T08:00:00Z'
    assert early['sections']['new_document_revisions'] == [] and early['sections']['blocked'] == []
    late = reports.build(conn, root, demo.PROJECT, 'daily', NOW)
    assert late['sections']['new_document_revisions'] and ids(late['sections']['blocked']) == ['C-WH-01']
    before_any = reports.build(conn, root, demo.PROJECT, 'daily', datetime(2026, 11, 28, 7, 0, tzinfo=UTC))
    assert before_any['data_status'] == 'UNKNOWN' and before_any['unknown_reason'] == 'SOURCE_NOT_INGESTED'
    conn.close()


def test_block_duration_is_never_negative(tmp_path):  # 3
    def block(d):
        d['Tasks'][7][5] = 'BLOCKED'
    root, conn = _scenario(tmp_path, [(8, None), (9, block)])
    for hour, minute in ((8, 30), (9, 0), (16, 0)):
        a = reports.build(conn, root, demo.PROJECT, 'analytics', datetime(2026, 11, 28, hour, minute, tzinfo=UTC))['sections']
        assert all(d['hours'] == 'UNKNOWN' or d['hours'] >= 0 for d in a['block_durations'])
    conn.close()


def test_presentation_uses_standard_zoneinfo():  # 4
    assert reports.warsaw(NOW).tzinfo.key == 'Europe/Warsaw'


def test_no_data_unavailable_forbidden_and_empty_are_distinguished(tmp_path, dconn):  # 5
    root, conn = dconn
    ok = reports.build(conn, root, demo.PROJECT, 'daily', NOW)
    assert ok['section_status']['blocked'] == 'EMPTY' and ok['section_status']['overdue'] == 'DATA'
    a = reports.build(conn, root, demo.PROJECT, 'analytics', NOW)
    assert a['section_status']['handoff_time_to_accept_days'] == 'NO_DATA'
    denied = reports.build(conn, root, demo.PROJECT, 'daily', NOW, allowed=False)
    assert denied['data_status'] == 'UNKNOWN' and denied['unknown_reason'] == 'FORBIDDEN' and denied['sections'] == {}
    stale = reports.build(conn, root, demo.PROJECT, 'daily', datetime(2026, 12, 2, 12, 0, tzinfo=UTC))
    assert stale['unknown_reason'] == 'SOURCE_STALE' and set(stale['section_status'].values()) == {'SOURCE_STALE'}
    texts = {reason: reports.render(r, 'md') for reason, r in (('ok', ok), ('a', a), ('denied', denied), ('stale', stale))}
    assert 'Brak pozycji' in texts['ok'] and 'Brak wiarygodnych danych' in texts['a']
    assert 'Brak uprawnień' in texts['denied'] and 'Dane źródłowe nieaktualne' in texts['stale']


def test_external_report_exposes_no_internal_identifiers_or_locators(tmp_path):  # 6
    conn = connect(tmp_path / 'x.sqlite')
    ingest_project(conn, FIXTURES, 'DEMO-A', date(2026, 11, 28), NOW)
    for r in (reports.build(conn, FIXTURES, 'DEMO-A', 'external', NOW),
              reports.build(conn, FIXTURES, 'DEMO-A', 'external', datetime(2026, 11, 30, 12, 0, tzinfo=UTC))):
        text = json.dumps(r, ensure_ascii=False) + reports.render(r, 'md') + reports.render(r, 'html')
        for leak in ('projects/', '.xlsx', 'sha256', 'task_id', 'source', 'A-00', 'locator', 'threshold', 'Tasks!'):
            assert leak not in text, leak
    conn.close()


def test_same_day_reacceptance_with_new_decision_reference(tmp_path):  # 7 (P02.1 limitation)
    from project_flow.store import current_state

    def b(d):
        d['Documents'][0][3:6] = ['B', 'APPROVED', '2026-11-28']
        d['Tasks'][1][5] = 'DONE'
        d['Handoffs'][0][6:11] = ['ACCEPTED', 'B', '2026-11-28', None, 'ACK-1']

    def c(d):
        d['Documents'][0][3:6] = ['C', 'APPROVED', '2026-11-28']

    def back_to_b(d):
        d['Documents'][0][3:6] = ['B', 'APPROVED', '2026-11-28']

    def reaccept(d):
        d['Handoffs'][0][10] = 'ACK-2'

    root, conn = _scenario(tmp_path, [(8, None), (9, b), (10, c), (11, back_to_b)])
    status = lambda: current_state(conn, demo.PROJECT, demo.SOURCE)[('HandoffState', 'H-01')]['status']
    assert status() == 'READY'  # the old same-day acceptance is not restored
    data = demo.base_data()
    for m in (b, back_to_b, reaccept):
        m(data)
    demo.write_workbook(root / demo.SOURCE, data)
    ingest_project(conn, root, demo.PROJECT, date(2026, 11, 28), datetime(2026, 11, 28, 12, 0, tzinfo=UTC))
    assert status() == 'ACCEPTED'
    conn.close()

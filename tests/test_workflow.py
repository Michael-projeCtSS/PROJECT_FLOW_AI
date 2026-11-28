import copy
import json
from datetime import date, datetime, timezone

import pytest
from openpyxl import load_workbook
from openpyxl.styles import Font

from project_flow import demo
from project_flow.store import connect, ingest_project
from project_flow.workflow import Event, derive, detect, route, validate_config

AS_OF = date(2026, 11, 28)
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
CFG = demo.WORKFLOW


def task(status='TODO', dept='Elektryka', due='', owner='lead'):
    return {'status': status, 'department': dept, 'owner': owner, **({'due_date': due} if due else {})}


def dep(t, d):
    return ('Dependency', json.dumps([t, d], separators=(',', ':'))), {'task_id': t, 'depends_on_task_id': d}


def state(tasks=None, deps=(), **entities):
    s = {('Task', k): v for k, v in (tasks or {}).items()}
    s.update(dict(dep(t, d) for t, d in deps))
    for kind, items in entities.items():
        s.update({(kind, k): v for k, v in items.items()})
    return s


def types(events):
    return sorted(e.event_type for e in events)


# --- B1 change detection (pure) ---

def test_identical_or_reordered_state_has_no_events():
    s = derive(state({'A': task(), 'B': task('DONE')}, [('A', 'B')]))
    assert detect(s, copy.deepcopy(s)) == []


def test_task_changes_keep_previous_and_current_values():
    old = derive(state({'A': task('TODO', due='2026-12-01', owner='x', dept='Elektryka')}))
    new = derive(state({'A': task('IN_PROGRESS', due='2026-12-05', owner='y', dept='Automatyka')}))
    events = [e for e in detect(old, new) if e.entity_kind == 'Task']
    assert {(e.event_type, e.old, e.new) for e in events} == {
        ('TASK_STATUS_CHANGED', 'TODO', 'IN_PROGRESS'), ('TASK_DUE_DATE_CHANGED', '2026-12-01', '2026-12-05'),
        ('TASK_OWNER_CHANGED', 'x', 'y'), ('TASK_DEPARTMENT_CHANGED', 'Elektryka', 'Automatyka')}


def test_task_added_and_removed():
    events = detect(derive(state({'A': task()})), derive(state({'B': task()})))
    assert {(e.event_type, e.entity_key) for e in events if e.entity_kind == 'Task'} == {('TASK_REMOVED', 'A'), ('TASK_ADDED', 'B')}


# --- B3 handoffs (pure) ---

def handoff_state(doc_status='APPROVED', revision='B', decision='', decision_revision='', task_status='DONE'):
    h = {'source_task_id': 'E', 'from_department': 'Elektryka', 'to_department': 'Automatyka', 'doc_id': 'D'}
    if decision:
        h.update(decision=decision, decision_revision=decision_revision, decided_at='2026-11-28')
        if decision == 'REJECTED':
            h['reject_reason'] = 'missing terminal plan'
    doc = {'title': 'Schematy', 'department': 'Elektryka', 'revision': revision, 'status': doc_status,
           **({'approved_at': '2026-11-27'} if doc_status == 'APPROVED' else {})}
    return derive(state({'E': task(task_status), 'P': task(dept='Automatyka')}, [('P', 'E')],
                        Handoff={'H': h}, Document={'D': doc}))


@pytest.mark.parametrize('kwargs,status', [
    ({'doc_status': 'DRAFT'}, 'PENDING'),
    ({}, 'READY'),
    ({'decision': 'ACCEPTED', 'decision_revision': 'B'}, 'ACCEPTED'),
    ({'decision': 'ACCEPTED', 'decision_revision': 'A'}, 'READY'),  # acceptance of an old revision is not transferable
    ({'decision': 'REJECTED', 'decision_revision': 'B'}, 'REJECTED'),
])
def test_handoff_effective_status(kwargs, status):
    assert handoff_state(**kwargs)[('HandoffState', 'H')]['status'] == status


def test_task_done_is_not_acceptance_and_new_revision_requires_reacceptance():
    ready = handoff_state()
    assert ready[('Readiness', 'P')]['readiness'] == 'WAITING'
    assert ('Finding', json.dumps(['DONE_WITHOUT_ACCEPTED_HANDOFF', 'H'], separators=(',', ':'))) in ready
    accepted = handoff_state(decision='ACCEPTED', decision_revision='B')
    assert accepted[('Readiness', 'P')]['readiness'] == 'READY'
    assert types(detect(ready, accepted)) == ['FINDING_RESOLVED', 'HANDOFF_ACCEPTED', 'TASK_READINESS_CHANGED']
    rev_c = handoff_state(revision='C', decision='ACCEPTED', decision_revision='B')
    assert 'HANDOFF_REACCEPTANCE_REQUIRED' in types(detect(accepted, rev_c))
    assert rev_c[('Readiness', 'P')]['readiness'] == 'WAITING'


# --- B4 dependencies (pure) ---

def test_dependency_findings_cycle_missing_and_at_risk():
    s = derive(state({'A': task(), 'B': task(), 'C': task(due='2026-12-01'), 'D': task(due='2026-12-10')},
                     [('A', 'B'), ('B', 'A'), ('C', 'X'), ('C', 'D')]))
    findings = {json.loads(k)[0] for (kind, k) in s if kind == 'Finding'}
    assert findings == {'DEPENDENCY_CYCLE', 'MISSING_DEPENDENCY'}
    assert s[('Readiness', 'A')]['readiness'] == 'BLOCKED' and s[('Readiness', 'C')]['readiness'] == 'BLOCKED'
    risky = derive(state({'C': task(due='2026-12-01'), 'D': task(due='2026-12-10')}, [('C', 'D')]))
    assert risky[('Readiness', 'C')] == {'readiness': 'AT_RISK', 'waiting_on': 'task:D'}


def test_engine_never_changes_task_fields():
    s = state({'A': task('TODO', due='2026-12-01'), 'B': task('BLOCKED')}, [('A', 'B')])
    before = copy.deepcopy(s)
    derived = derive(s)
    assert s == before and all(derived[k] == v for k, v in before.items())


# --- B2 routing (pure) ---

def test_routing_by_explicit_configuration_and_coordinator_issues():
    s = derive(state({'A': task(dept='Elektryka'), 'B': task(dept='Nieznany dział')}, [('B', 'A')]))
    ev = Event('TASK_STATUS_CHANGED', 'Task', 'A', 'status', 'TODO', 'DONE')
    notes = route([ev], s, s, CFG)
    assert sorted((n.recipient_role, n.event_type, n.detail) for n in notes) == [
        ('ELECTRICAL_ENGINEERING', 'TASK_STATUS_CHANGED', ''),
        ('PROJECT_MANAGER', 'ROUTING_UNMAPPED_DEPARTMENT', 'Nieznany dział')]
    no_rule = route([ev], s, s, {**CFG, 'rules': {}})
    assert [(n.recipient_role, n.event_type, n.priority) for n in no_rule] == [('PROJECT_MANAGER', 'ROUTING_NO_RULE', 'HIGH')]
    nobody = route([Event('HANDOFF_READY', 'HandoffState', 'missing')], s, s, CFG)
    assert [n.event_type for n in nobody] == ['ROUTING_NO_RECIPIENT']


@pytest.mark.parametrize('broken', [
    {'coordinator': 'CEO'}, {'departments': {'Elektryka': 'jan.kowalski@example.com'}},
    {'rules': {'TASK_STATUS_CHANGED': ['everyone']}}, {'rules': {'NOT_AN_EVENT': ['owner']}},
    {'priorities': {'TASK_ADDED': 'URGENT'}}])
def test_invalid_workflow_configuration_rejected(broken):
    validate_config(CFG)
    with pytest.raises(ValueError):
        validate_config({**CFG, **broken})


# --- integration through SQLite (B1, B5, B6) ---

@pytest.fixture
def project(tmp_path):
    root = tmp_path / 'fixtures'
    demo.prepare(root)
    conn = connect(tmp_path / 'flow.sqlite')
    yield root, conn
    conn.close()


def counts(conn):
    return tuple(conn.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in ('change_events', 'notifications', 'snapshots'))


def ingest(root, conn, data=None, as_of=AS_OF):
    if data is not None:
        demo.write_workbook(root / demo.SOURCE, data)
    return ingest_project(conn, root, demo.PROJECT, as_of, NOW)


def test_first_import_is_a_baseline_without_mass_notifications(project):
    root, conn = project
    assert ingest(root, conn)['outcome'] == 'NEW'
    rows = conn.execute('SELECT recipient_role, event_type, priority FROM notifications').fetchall()
    assert rows == [('PROJECT_MANAGER', 'BASELINE_CREATED', 'LOW')]


def test_reordered_rows_and_formatting_produce_no_business_events(project):
    root, conn = project
    ingest(root, conn)
    before = counts(conn)
    data = demo.base_data()
    data['Tasks'].reverse()
    data['Dependencies'].reverse()
    assert ingest(root, conn, data)['outcome'] == 'NEW'  # new bytes, new snapshot
    path = root / demo.SOURCE
    wb = load_workbook(path)
    wb['Tasks']['C2'].font = Font(bold=True)
    wb.save(path)
    assert ingest(root, conn)['outcome'] == 'NEW'
    after = counts(conn)
    assert after[:2] == before[:2] and after[2] == before[2] + 2


def test_revert_to_previous_version_reports_the_reverse_change(project):
    root, conn = project
    base = demo.base_data()
    ingest(root, conn, base)
    changed = demo.base_data()
    changed['Tasks'][1][5] = 'BLOCKED'
    ingest(root, conn, changed)
    assert ingest(root, conn, base)['outcome'] == 'REACTIVATED'
    rows = conn.execute("SELECT old_value, new_value FROM change_events WHERE event_type = 'TASK_STATUS_CHANGED' "
                        'ORDER BY id').fetchall()
    assert rows == [('IN_PROGRESS', 'BLOCKED'), ('BLOCKED', 'IN_PROGRESS')]


def test_notification_contains_logical_recipient_project_type_priority_source_and_unique_id(project):
    root, conn = project
    ingest(root, conn)
    data = demo.base_data()
    data['Materials'][0][4] = 'SHORTAGE'
    ingest(root, conn, data)
    rows = conn.execute("SELECT id, notification_key, project_id, recipient_role, event_type, priority, source_json, status "
                        "FROM notifications WHERE event_type = 'MATERIAL_SHORTAGE' ORDER BY recipient_role").fetchall()
    assert [r[3] for r in rows] == ['ASSEMBLY', 'PROJECT_MANAGER', 'PURCHASING']
    _, key, project_id, _, _, priority, source, status = rows[0]
    assert project_id == 'DEMO-C' and priority == 'HIGH' and status == 'PLANNED' and json.loads(key)[0] == 'notification'
    src = json.loads(source)
    assert src['entity_kind'] == 'Material' and src['entity_key'] == 'M-01' and (src['old'], src['new']) == ('ORDERED', 'SHORTAGE')
    assert src['snapshot_id'] and src['activation_id'] and src['sha256']
    assert len({r[1] for r in rows}) == len(rows)


@pytest.mark.parametrize('mutate,code', [
    (lambda d: d['Handoffs'][0].__setitem__(6, 'REJECTED'), 'HANDOFFS_INVALID_DECISION'),
    (lambda d: d['Handoffs'][0].__setitem__(2, 'Automatyka'), 'HANDOFFS_DEPARTMENT_MISMATCH'),
    (lambda d: d['Handoffs'][0].__setitem__(1, 'C-XX-99'), 'HANDOFFS_UNKNOWN_TASK'),
    (lambda d: d['Documents'][0].__setitem__(4, 'APPROVED'), 'DOCUMENTS_INVALID_APPROVAL'),
    (lambda d: d['Materials'][0].__setitem__(4, 'LOST'), 'MATERIALS_INVALID_VALUE'),
    (lambda d: d['Changes'][0].__setitem__(4, 'C-XX-99'), 'CHANGES_UNKNOWN_TASK'),
    (lambda d: d['Dependencies'].append(['C-AU-01', 'C-EL-01']), 'DEPENDENCIES_DUPLICATE_KEY'),
])
def test_invalid_extended_sheets_reject_the_snapshot_without_deleting_data(project, mutate, code):
    root, conn = project
    ingest(root, conn)
    before = counts(conn)
    data = demo.base_data()
    mutate(data)
    r = ingest(root, conn, data)
    assert r['outcome'] == 'FAILED' and r['error_code'] == code
    assert conn.execute("SELECT count(*) FROM change_events WHERE event_type LIKE '%REMOVED'").fetchone()[0] == 0
    assert counts(conn)[2] == before[2]


def test_wrong_extended_sheet_headers_rejected(project):
    root, conn = project
    demo.write_workbook(root / demo.SOURCE, demo.base_data())
    wb = load_workbook(root / demo.SOURCE)
    wb['Documents']['B1'] = 'name'
    wb.save(root / demo.SOURCE)
    assert ingest(root, conn)['error_code'] == 'DOCUMENTS_SCHEMA_MISMATCH'


def test_invalid_routing_configuration_records_changes_but_plans_no_notifications(project):
    root, conn = project
    registry = json.loads((root / 'registry.json').read_text(encoding='utf-8'))
    registry['projects'][0]['workflow']['coordinator'] = 'CEO'
    (root / 'registry.json').write_text(json.dumps(registry), encoding='utf-8')
    ingest(root, conn)
    assert counts(conn)[1] == 0
    assert conn.execute("SELECT count(*) FROM events WHERE kind = 'ROUTING_CONFIG_INVALID'").fetchone()[0] == 1


# --- ETAP C: end-to-end demonstration ---

def test_end_to_end_demo_ten_steps(tmp_path):
    steps = {s['step']: s for s in demo.run_demo(tmp_path)}
    note = lambda n: {tuple(x) for x in steps[n]['notifications']}
    assert steps[1]['ingest']['outcome'] == 'NEW' and note(1) == {('PROJECT_MANAGER', 'BASELINE_CREATED')}
    assert {('AUTOMATION_ENGINEERING', 'DOCUMENT_REVISION_APPROVED'), ('ASSEMBLY', 'DOCUMENT_REVISION_APPROVED'),
            ('AUTOMATION_ENGINEERING', 'HANDOFF_READY'), ('ASSEMBLY', 'HANDOFF_READY')} <= note(2)  # steps 2-4
    assert {('ELECTRICAL_ENGINEERING', 'HANDOFF_ACCEPTED'), ('AUTOMATION_ENGINEERING', 'TASK_READINESS_CHANGED')} <= note(5)
    assert steps[7]['ingest']['outcome'] == 'UNCHANGED' and steps[7]['events'] == [] and steps[7]['notifications'] == []
    assert {('AUTOMATION_ENGINEERING', 'HANDOFF_REACCEPTANCE_REQUIRED'), ('ASSEMBLY', 'HANDOFF_READY'),
            ('AUTOMATION_ENGINEERING', 'TASK_READINESS_CHANGED')} <= note(8)
    assert steps[9]['ingest']['outcome'] == 'FAILED' and steps[9]['events'] == ['SOURCE_UNAVAILABLE']
    assert steps[9]['snapshots'] == steps[8]['snapshots'] and steps[9]['facts'] == steps[8]['facts']
    assert steps[10]['ingest']['recovered'] is True and steps[10]['events'] == ['SOURCE_RECOVERED']
    assert steps[10]['snapshots'] == steps[8]['snapshots']
    assert not any(e.endswith('REMOVED') for s in steps.values() for e in s.get('events', []))
    assert steps[3]['see_step'] == steps[4]['see_step'] == 2 and steps[6]['see_step'] == 5


# --- Sprint 03 / P02.1 hardening (W01-W05) ---

def test_blocked_task_is_never_ready():  # W01
    s = derive(state({'A': task('BLOCKED')}))
    assert s[('Readiness', 'A')]['readiness'] == 'BLOCKED'


def approved_b(data=None):
    data = data or demo.base_data()
    data['Documents'][0][3:6] = ['B', 'APPROVED', '2026-11-27']
    data['Tasks'][1][5] = 'DONE'
    return data


def h01(conn):
    from project_flow.store import current_state
    return current_state(conn, demo.PROJECT, demo.SOURCE)[('HandoffState', 'H-01')]['status']


def test_reactivated_revision_requires_fresh_acceptance(project):  # W02
    root, conn = project
    data = approved_b()
    ingest(root, conn, data)
    data['Handoffs'][0][6:9] = ['ACCEPTED', 'B', '2026-11-27']
    ingest(root, conn, data)
    assert h01(conn) == 'ACCEPTED'
    rev_c = copy.deepcopy(data)
    rev_c['Documents'][0][3:6] = ['C', 'APPROVED', '2026-11-28']
    ingest(root, conn, rev_c)
    assert h01(conn) == 'READY'
    ingest(root, conn, data)  # B again; the old acceptance is still in the sheet
    assert h01(conn) == 'READY'
    fresh = copy.deepcopy(data)
    fresh['Handoffs'][0][8] = '2026-11-28'  # a new decision recorded after the re-approval
    ingest(root, conn, fresh)
    assert h01(conn) == 'ACCEPTED'


def test_acceptance_bound_to_sender_receiver_deliverable_and_revision(project):  # W03
    root, conn = project
    data = approved_b()
    data['Handoffs'][0][6:9] = ['ACCEPTED', 'B', '2026-11-27']
    ingest(root, conn, data)
    assert h01(conn) == 'ACCEPTED'
    moved = copy.deepcopy(data)
    moved['Handoffs'][0][3] = 'Rozruch'  # different receiver, same decision cells
    ingest(root, conn, moved)
    assert h01(conn) == 'READY'
    ingest(root, conn, data)  # back to the original receiver: the old decision is not restored
    assert h01(conn) == 'READY'


def test_document_locator_is_validated_and_carried_to_notifications(project):  # W04
    root, conn = project
    ingest(root, conn)
    data = approved_b()
    data['Documents'][0][6] = 'https://dms.example.com/docs/D-EL-01?rev=B'
    ingest(root, conn, data)
    sources = [json.loads(r[0]) for r in conn.execute(
        "SELECT source_json FROM notifications WHERE event_type IN ('DOCUMENT_REVISION_APPROVED', 'HANDOFF_READY')")]
    assert sources and all(s['document_locator'] == 'https://dms.example.com/docs/D-EL-01?rev=B'
                           and s['document_revision'] == 'B' for s in sources)


@pytest.mark.parametrize('locator', ['javascript:alert(1)', 'file:///C:/x.pdf', r'\\server\share\x.pdf',
                                     '../secret.pdf', 'http://dms.example.com/x', 'https://user:pw@dms.example.com/x'])
def test_unsafe_document_locator_rejected(project, locator):  # W04
    root, conn = project
    data = demo.base_data()
    data['Documents'][0][6] = locator
    assert ingest(root, conn, data)['error_code'] == 'DOCUMENTS_INVALID_LOCATOR'


def test_documents_sheet_without_locator_column_still_valid(project):  # W04 compatibility
    root, conn = project
    data = demo.base_data()
    data['Documents'] = [row[:6] for row in data['Documents']]
    assert ingest(root, conn, data)['outcome'] == 'NEW'


@pytest.mark.parametrize('mutate,code', [
    (lambda d: d['Documents'][0].__setitem__(slice(3, 6), ['B', 'APPROVED', '2026-11-30']), 'DOCUMENTS_FUTURE_DATE'),
    (lambda d: d['Handoffs'][2].__setitem__(8, '2026-12-01'), 'HANDOFFS_FUTURE_DATE'),
])
def test_future_business_dates_rejected(project, mutate, code):  # W05
    root, conn = project
    data = demo.base_data()
    mutate(data)
    assert ingest(root, conn, data)['error_code'] == code


def test_old_unchanged_history_needs_no_artificial_update_and_early_decision_does_not_apply(project):  # W05
    root, conn = project
    data = demo.base_data()
    data['Documents'][0][3:6] = ['B', 'APPROVED', '2026-01-10']
    data['Handoffs'][0][6:9] = ['ACCEPTED', 'B', '2026-01-12']
    data['Handoffs'][1][6:9] = ['ACCEPTED', 'B', '2026-01-05']  # decided before the approval it claims to accept
    assert ingest(root, conn, data)['outcome'] == 'NEW'
    from project_flow.store import current_state
    s = current_state(conn, demo.PROJECT, demo.SOURCE)
    assert s[('HandoffState', 'H-01')]['status'] == 'ACCEPTED' and s[('HandoffState', 'H-02')]['status'] == 'READY'


def test_demo_workbook_bytes_are_deterministic(tmp_path):  # flake: openpyxl stamps the current time
    import zipfile
    first, second = tmp_path / 'a.xlsx', tmp_path / 'b.xlsx'
    demo.write_workbook(first, demo.base_data())
    demo.write_workbook(second, demo.base_data())
    with zipfile.ZipFile(first) as archive:
        assert {i.date_time for i in archive.infolist()} == {demo.FIXED_ZIP_TIME}
        assert b'2026-01-01T00:00:00Z' in archive.read('docProps/core.xml')
    assert first.read_bytes() == second.read_bytes()

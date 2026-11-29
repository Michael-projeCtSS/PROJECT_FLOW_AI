"""Sprint 06 / ETAP B: P05 approval engine — state machine, approval integrity, authorisation, concurrency, expiry,
in-app handoff confirmation (source workbooks untouched) and project isolation."""
import io
import json
import re
import sqlite3
import threading
from datetime import timedelta

import pytest
from openpyxl import load_workbook

from test_web import PASSWORD, login, make_client
from project_flow import approvals, connect, control, demo, store
from project_flow.web import auth
from project_flow.web.demo_setup import prepare_demo

NOW = demo.REPORT_NOW


@pytest.fixture
def ws(tmp_path):
    ws = prepare_demo(tmp_path, password=PASSWORD)
    make_client(ws)  # migrates the registry into the control database and installs the registry provider
    return ws


def dbs(ws):
    return auth.connect(ws['auth_db']), store.connect(ws['data_db'])


def user(ctl, username):
    uid, role = ctl.execute('SELECT id, system_role FROM users WHERE username = ?', (username,)).fetchone()
    projects = dict(ctl.execute('SELECT project_id, role FROM user_projects WHERE user_id = ?', (uid,)).fetchall())
    return {'id': uid, 'username': username, 'system_role': role, 'projects': projects}


def manual(ctl, data, author='elektryk', tasks='C-AS-01'):
    return approvals.create_manual(ctl, data, user(ctl, author), {'project_id': 'DEMO-C', 'case_type': 'PROJECT_DECISION',
                                                                   'title': 'Przesunięcie montażu', 'body': 'Propozycja', 'tasks': tasks}, NOW)


def head(ctl, key):
    c = approvals.details(ctl, key)
    return c['version'], c['current']['binding_hash'], c['state']


def change_document(ws, revision, status='APPROVED', approved='2026-11-28', task_status=None, when=NOW - timedelta(minutes=5)):
    path = ws['root'] / demo.SOURCE
    wb = load_workbook(path)
    for row in wb['Documents'].iter_rows(min_row=2):
        if row[0].value == 'D-EL-01':
            row[3].value, row[4].value, row[5].value = revision, status, approved
    if task_status:
        for row in wb['Tasks'].iter_rows(min_row=2):
            if row[1].value == task_status[0]:
                row[5].value = task_status[1]
    buf = io.BytesIO()
    wb.save(buf)
    path.write_bytes(demo._deterministic(buf.getvalue()))
    _, data = dbs(ws)
    store.ingest_project(data, ws['root'], 'DEMO-C', demo.AS_OF, when)


# --- B2: state machine ---------------------------------------------------------------------------------------

def test_transitions_are_explicit_and_terminal_states_stay_terminal(ws):
    ctl, data = dbs(ws)
    key = manual(ctl, data)
    pm = user(ctl, 'kierownik')
    v, h, state = head(ctl, key)
    assert state == 'PENDING_REVIEW'
    assert approvals.decide(ctl, data, pm, key, 'REJECT', version=v, binding_hash=h, reason='Brak uzasadnienia', now=NOW) == 'REJECTED'
    for action in ('APPROVE', 'SUBMIT', 'REQUEST_CHANGES'):
        with pytest.raises(approvals.ApprovalError):
            approvals.decide(ctl, data, pm, key, action, version=v, binding_hash=h, reason='xxx', now=NOW)
    with pytest.raises(approvals.ApprovalError, match='Nieznana operacja'):
        approvals.decide(ctl, data, pm, key, 'SET_STATE', version=v, binding_hash=h, now=NOW)
    with pytest.raises(sqlite3.IntegrityError):
        ctl.execute("UPDATE approval_cases SET state = 'SENT' WHERE case_key = ?", (key,))
    assert all(state in approvals.STATES and target in approvals.STATES for (state, _), target in approvals.TRANSITIONS.items())
    assert not {s for (s, _), _ in approvals.TRANSITIONS.items()} & {'REJECTED', 'EXPIRED', 'CANCELLED'}


def test_request_changes_edit_and_resubmit_creates_new_version(ws):
    ctl, data = dbs(ws)
    key = manual(ctl, data)
    pm, author = user(ctl, 'kierownik'), user(ctl, 'elektryk')
    v, h, _ = head(ctl, key)
    with pytest.raises(approvals.ApprovalError, match='uzasadnienie'):
        approvals.decide(ctl, data, pm, key, 'REQUEST_CHANGES', version=v, binding_hash=h, reason='', now=NOW)
    approvals.decide(ctl, data, pm, key, 'REQUEST_CHANGES', version=v, binding_hash=h, reason='Dodaj termin', now=NOW)
    assert approvals.edit(ctl, data, author, key, version=1, title='Przesunięcie montażu o tydzień', body='Nowy termin', rationale='Dostawa',
                          now=NOW) == 2
    v2, h2, state = head(ctl, key)
    assert state == 'DRAFT' and h2 != h
    approvals.decide(ctl, data, author, key, 'SUBMIT', version=v2, binding_hash=h2, now=NOW)
    with pytest.raises(approvals.ApprovalError, match='nowszą wersję'):  # the old version cannot be approved
        approvals.decide(ctl, data, pm, key, 'APPROVE', version=1, binding_hash=h, now=NOW)
    assert approvals.decide(ctl, data, pm, key, 'APPROVE', version=v2, binding_hash=h2, now=NOW) == 'APPROVED'
    with pytest.raises(sqlite3.IntegrityError, match='IMMUTABLE_VERSION'):
        ctl.execute("UPDATE approval_versions SET rationale = 'x'")


# --- B3: integrity -------------------------------------------------------------------------------------------

def test_changed_source_data_invalidates_pending_and_approved_cases(ws):
    ctl, data = dbs(ws)
    pm = user(ctl, 'kierownik')
    pending, approved = manual(ctl, data, tasks='C-AS-01'), manual(ctl, data, tasks='C-AS-01')
    v, h, _ = head(ctl, approved)
    approvals.decide(ctl, data, pm, approved, 'APPROVE', version=v, binding_hash=h, now=NOW)
    change_document(ws, 'C', task_status=('C-AS-01', 'IN_PROGRESS'))  # evidence value changes
    v, h, _ = head(ctl, pending)
    with pytest.raises(approvals.ApprovalError, match='dane źródłowe'):
        approvals.decide(ctl, data, pm, pending, 'APPROVE', version=v, binding_hash=h, now=NOW)
    assert head(ctl, pending)[2] == 'INVALIDATED'
    assert approvals.revalidate(ctl, data, NOW)['invalidated'] == 1 and head(ctl, approved)[2] == 'INVALIDATED'
    assert approvals.edit(ctl, data, user(ctl, 'elektryk'), approved, version=1, title='Przesunięcie montażu', body='Ponownie',
                          rationale='Nowe dane', now=NOW) == 2  # re-preparation refreshes the evidence -> new approval needed
    case = approvals.details(ctl, approved)
    assert case['state'] == 'DRAFT' and case['current']['evidence'][0]['value'] == 'IN_PROGRESS'


def test_expired_case_cannot_be_approved(ws):
    ctl, data = dbs(ws)
    key = manual(ctl, data)
    v, h, _ = head(ctl, key)
    with pytest.raises(approvals.ApprovalError, match='wygasła'):
        approvals.decide(ctl, data, user(ctl, 'kierownik'), key, 'APPROVE', version=v, binding_hash=h, now=NOW + timedelta(days=8))
    assert head(ctl, key)[2] == 'EXPIRED'


# --- authorisation, four eyes, revocation --------------------------------------------------------------------

def test_only_current_approvers_decide_and_admin_has_no_automatic_right(ws):
    ctl, data = dbs(ws)
    key = manual(ctl, data, author='kierownik')
    v, h, _ = head(ctl, key)
    with pytest.raises(approvals.ApprovalError, match='uprawnień'):  # the author cannot approve own case
        approvals.decide(ctl, data, user(ctl, 'kierownik'), key, 'APPROVE', version=v, binding_hash=h, now=NOW)
    with pytest.raises(approvals.ApprovalError, match='uprawnień'):
        approvals.decide(ctl, data, user(ctl, 'admin'), key, 'APPROVE', version=v, binding_hash=h, now=NOW)
    key = manual(ctl, data)
    v, h, _ = head(ctl, key)
    stale = user(ctl, 'kierownik')  # session view loaded before the role was revoked
    admin = user(ctl, 'admin')
    control.set_project_role(ctl, admin, stale['id'], 'DEMO-C', None)
    with pytest.raises(approvals.ApprovalError, match='uprawnień'):
        approvals.decide(ctl, data, stale, key, 'APPROVE', version=v, binding_hash=h, now=NOW)


def test_concurrent_approvals_of_one_version_succeed_once(ws, tmp_path):
    ctl, data = dbs(ws)
    key = manual(ctl, data)
    v, h, _ = head(ctl, key)
    admin = user(ctl, 'admin')
    other = auth.create_user(ctl, 'kierownik2', 'Drugi kierownik', PASSWORD, 'USER', {'DEMO-C': 'PROJECT_MANAGER'})
    results, barrier = [], threading.Barrier(2)

    def approve(username):
        c, d = dbs(ws)
        barrier.wait()
        try:
            results.append(approvals.decide(c, d, user(c, username), key, 'APPROVE', version=v, binding_hash=h, now=NOW))
        except approvals.ApprovalError as exc:
            results.append(str(exc))
    threads = [threading.Thread(target=approve, args=(u,)) for u in ('kierownik', 'kierownik2')]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count('APPROVED') == 1 and len(results) == 2
    assert [a for (a,) in ctl.execute("SELECT action FROM approval_decisions d JOIN approval_cases c ON c.id = d.case_id "
                                      "WHERE c.case_key = ? AND action = 'APPROVE'", (key,))] == ['APPROVE']
    assert other and admin


# --- B5: in-app handoff confirmation -------------------------------------------------------------------------

def test_handoff_confirmed_in_app_updates_readiness_without_touching_the_workbook(ws):
    ctl, data = dbs(ws)
    before = (ws['root'] / demo.SOURCE).read_bytes()
    entry = approvals.project_entry(ctl, 'DEMO-C')
    created = approvals.sync_handoffs(ctl, data, entry, NOW)
    assert len(created) == 2 and approvals.sync_handoffs(ctl, data, entry, NOW) == []  # idempotent: nothing new (P05.1)
    cases = {approvals.details(ctl, k)['approver_roles'][0]: k for k in created}
    h01 = cases['AUTOMATION_ENGINEERING']
    v, h, _ = head(ctl, h01)
    with pytest.raises(approvals.ApprovalError, match='uprawnień'):
        approvals.decide(ctl, data, user(ctl, 'elektryk'), h01, 'APPROVE', version=v, binding_hash=h, now=NOW)
    assert connect.project_state(data, entry, store.utc_stamp(NOW))['state'][('Readiness', 'C-AU-01')]['readiness'] == 'WAITING'
    assert approvals.decide(ctl, data, user(ctl, 'automatyk'), h01, 'APPROVE', version=v, binding_hash=h, now=NOW) == 'APPROVED'
    ps = connect.project_state(data, entry, store.utc_stamp(NOW))
    assert ps['state'][('HandoffState', 'H-01')]['status'] == 'ACCEPTED'
    assert ps['state'][('Readiness', 'C-AU-01')]['readiness'] == 'READY'
    assert ps['raw'][('Handoff', 'H-01')]['decision_source'] == f'APP:{h01}'
    assert (ws['root'] / demo.SOURCE).read_bytes() == before  # the source workbook is never modified
    events = data.execute("SELECT event_type, entity_key FROM change_events WHERE project_id = 'DEMO-C' AND created_at = ?",
                          (store.utc_stamp(NOW),)).fetchall()
    assert sorted(events) == [('HANDOFF_ACCEPTED', 'H-01'), ('TASK_READINESS_CHANGED', 'C-AU-01')]
    approvals.recover_effects(ctl, data, NOW)  # repeated recovery: no duplicates
    assert data.execute('SELECT count(*) FROM app_decisions').fetchone()[0] == 1


def test_new_revision_requires_new_confirmation(ws):
    ctl, data = dbs(ws)
    entry = approvals.project_entry(ctl, 'DEMO-C')
    created = approvals.sync_handoffs(ctl, data, entry, NOW)
    h01 = next(k for k in created if approvals.details(ctl, k)['approver_roles'] == ['AUTOMATION_ENGINEERING'])
    v, h, _ = head(ctl, h01)
    approvals.decide(ctl, data, user(ctl, 'automatyk'), h01, 'APPROVE', version=v, binding_hash=h, now=NOW)
    change_document(ws, 'D', when=NOW + timedelta(minutes=10))
    later = NOW + timedelta(minutes=15)
    connect.detect_consolidated(data, entry, later)
    approvals.revalidate(ctl, data, later)
    assert head(ctl, h01)[2] == 'APPROVED'  # P05-05: the rev. C receipt stays a historical fact
    ps = connect.project_state(data, entry, store.utc_stamp(later))
    assert ps['state'][('HandoffState', 'H-01')]['status'] == 'READY'  # the rev. C confirmation does not cover rev. D
    fresh = approvals.sync_handoffs(ctl, data, entry, later)
    assert any(approvals.details(ctl, k)['current']['proposal']['operation']['handoff']['revision'] == 'D' for k in fresh)
    kinds = [r[0] for r in data.execute("SELECT event_type FROM change_events WHERE entity_key = 'H-01' AND created_at >= ?",
                                        (store.utc_stamp(NOW),))]
    assert kinds.count('HANDOFF_REACCEPTANCE_REQUIRED') == 1


# --- B4: web centre, isolation --------------------------------------------------------------------------------

def test_approval_centre_shows_my_cases_and_records_decisions(ws):
    from project_flow import maintenance
    ctl, data = dbs(ws)
    assert ctl.execute('SELECT count(*) FROM approval_cases').fetchone()[0] == 0
    automatyk = make_client(ws)
    login(automatyk, 'automatyk')
    automatyk.get('/approvals?tab=mine')
    assert ctl.execute('SELECT count(*) FROM approval_cases').fetchone()[0] == 0  # P05-07: GET runs no maintenance
    maintenance.run_once(ctl, data, NOW, {'DEMO-C'})
    page = automatyk.get('/approvals?tab=mine')
    assert page.status_code == 200 and 'Potwierdź odbiór' in page.text
    key = re.search(r'/approvals/(AC-\d+)', page.text).group(1)
    detail = automatyk.get(f'/approvals/{key}').text
    assert 'Dowody i dane źródłowe' in detail and 'nie wysyła wiadomości' in detail
    form = {n: re.search(rf'name="{n}" value="([^"]+)"', detail).group(1) for n in ('csrf', 'version', 'binding_hash')}
    r = automatyk.post(f'/approvals/{key}/decide', data={**form, 'action': 'APPROVE'})
    assert r.status_code == 200 and 'Zatwierdzona' in r.text
    assert automatyk.get('/p/DEMO-C/my-tasks').status_code == 200
    elektryk = make_client(ws)
    login(elektryk, 'elektryk')
    assert elektryk.get(f'/approvals/{key}').status_code == 403  # neither approver nor manager of that case
    admin = make_client(ws)
    login(admin, 'admin')
    assert 'Potwierdź odbiór' not in admin.get('/approvals?tab=mine').text
    r = admin.post(f'/approvals/{key}/decide', data={'csrf': re.search(r'name="csrf" value="([^"]+)"', admin.get('/approvals').text).group(1),
                                                      'action': 'APPROVE', 'version': '1', 'binding_hash': 'x'})
    assert r.status_code == 403


def test_cases_of_other_projects_are_invisible(ws):
    ctl, data = dbs(ws)
    key = approvals.create_manual(ctl, data, user(ctl, 'kierownik'), {'project_id': 'DEMO-A', 'case_type': 'CHANGE_REQUEST',
                                                                       'title': 'Zmiana zakresu', 'tasks': 'A-001'}, NOW) \
        if ctl.execute("SELECT 1 FROM projects WHERE project_id = 'DEMO-A'").fetchone() else None
    with pytest.raises(approvals.ApprovalError, match='uczestnik projektu'):
        approvals.create_manual(ctl, data, user(ctl, 'elektryk'), {'project_id': 'DEMO-A', 'case_type': 'CHANGE_REQUEST',
                                                                    'title': 'Zmiana', 'tasks': 'A-001'}, NOW)
    if key:
        assert key not in json.dumps(approvals.listing(ctl, user(ctl, 'automatyk'), 'created'))
        assert not approvals.can_view(ctl, user(ctl, 'automatyk'), approvals.details(ctl, key))

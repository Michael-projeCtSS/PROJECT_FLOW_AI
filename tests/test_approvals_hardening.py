"""Sprint 07 / P05.1: approval hardening (audit findings P05-01..P05-08)."""
import re
from datetime import timedelta

import pytest

from test_approvals import NOW, change_document, dbs, head, manual, user, ws  # noqa: F401
from test_web import login, make_client
from project_flow import acl, approvals, connect, control, demo, maintenance, store


def _h01(ctl, data):
    entry = approvals.project_entry(ctl, 'DEMO-C')
    maintenance.run_once(ctl, data, NOW, {'DEMO-C'})
    key = next(r[0] for r in ctl.execute("SELECT case_key, approver_roles_json FROM approval_cases WHERE case_type = 'DOCUMENT_HANDOFF' "
                                         "AND state = 'PENDING_REVIEW'") if 'AUTOMATION' in r[1])
    return entry, key


def _state(data, entry, when=NOW):
    return connect.project_state(data, entry, store.utc_stamp(when))['state']


# P05-01 ---------------------------------------------------------------------------------------------------------

def test_revoked_author_loses_every_access_to_the_case(ws):
    ctl, data = dbs(ws)
    key = manual(ctl, data)  # author: elektryk
    author = user(ctl, 'elektryk')
    control.set_project_role(ctl, user(ctl, 'admin'), author['id'], 'DEMO-C', None)
    case = approvals.details(ctl, key)
    assert not approvals.can_view(ctl, author, case) and not approvals.can_edit(ctl, author, case)
    assert key not in [c['case_key'] for c in approvals.listing(ctl, author, 'created')]
    v, h, _ = head(ctl, key)
    for action in ('CANCEL', 'SUBMIT'):
        with pytest.raises(approvals.ApprovalError, match='uprawnień'):
            approvals.decide(ctl, data, author, key, action, version=v, binding_hash=h, now=NOW)
    with pytest.raises(approvals.ApprovalError, match='uprawnień'):
        approvals.edit(ctl, data, author, key, version=v, title='Nowy tytuł', body='', rationale='', now=NOW)


# P05-02 ---------------------------------------------------------------------------------------------------------

def test_evidence_outside_the_users_scope_looks_like_missing_data(ws):
    ctl, data = dbs(ws)
    entry = approvals.project_entry(ctl, 'DEMO-C')
    state = _state(data, entry)
    scope = acl.scope_for(entry, 'ELECTRICAL_ENGINEERING')
    hidden = next(t for (k, t) in state if k == 'Task' and not acl.visible(state, 'Task', t, scope))
    errors = []
    for task in (hidden, 'NO-SUCH-TASK'):
        with pytest.raises(approvals.ApprovalError) as exc:
            manual(ctl, data, author='elektryk', tasks=task)
        errors.append(str(exc.value))
    assert errors[0] == errors[1] and 'brak uprawnień' in errors[0]  # no existence oracle


def test_decision_makers_must_be_able_to_read_the_evidence(ws):
    ctl, data = dbs(ws)
    with pytest.raises(approvals.ApprovalError, match='Osoba decydująca'):
        approvals.create(ctl, data, project_id='DEMO-C', case_type='INTERNAL_NOTIFICATION', origin='system:test', title='Informacja',
                         items=[('Task', 'C-WH-01', ['status'])], approver_roles=['ELECTRICAL_ENGINEERING'], now=NOW)


# P05-03 / P05-05 ------------------------------------------------------------------------------------------------

def test_b_c_b_starts_new_cycles_and_never_restores_an_earlier_receipt(ws):
    ctl, data = dbs(ws)
    entry, key = _h01(ctl, data)
    v, h, _ = head(ctl, key)
    approvals.decide(ctl, data, user(ctl, 'automatyk'), key, 'APPROVE', version=v, binding_hash=h, now=NOW)
    assert _state(data, entry)[('HandoffState', 'H-01')]['status'] == 'ACCEPTED'
    for i, rev in enumerate(('D', 'C'), 1):  # rev C was accepted; D; back to C
        when = NOW + timedelta(minutes=10 * i)
        change_document(ws, rev, when=when)
        connect.detect_consolidated(data, entry, when)
    when = NOW + timedelta(minutes=25)
    assert _state(data, entry, when)[('HandoffState', 'H-01')]['status'] == 'READY'
    assert store.handoff_cycles(data, 'DEMO-C')['H-01'] == 3
    assert head(ctl, key)[2] == 'APPROVED'  # history of cycle 1 is kept
    maintenance.run_once(ctl, data, when, {'DEMO-C'})
    open_cases = ctl.execute("SELECT dedup_key FROM approval_cases WHERE case_type = 'DOCUMENT_HANDOFF' AND state = 'PENDING_REVIEW' "
                             "AND dedup_key LIKE '%H-01%'").fetchall()
    assert [d for (d,) in open_cases] == [store.key('handoff', 'DEMO-C', 'H-01', 3, 0)]


def test_expired_case_does_not_block_a_new_case_for_the_same_cycle(ws):
    ctl, data = dbs(ws)
    entry, key = _h01(ctl, data)
    approvals.revalidate(ctl, data, NOW + timedelta(days=15))  # the confirmation case expired unanswered
    assert head(ctl, key)[2] == 'EXPIRED'
    maintenance.run_once(ctl, data, NOW, {'DEMO-C'})  # same cycle, current data: a new case may be created
    fresh = ctl.execute("SELECT case_key, dedup_key FROM approval_cases WHERE state = 'PENDING_REVIEW' AND dedup_key LIKE '%H-01%'").fetchall()
    assert len(fresh) == 1 and fresh[0][1].endswith(',1]')


def test_rejection_is_a_business_decision_with_reason_and_rehandover(ws):
    ctl, data = dbs(ws)
    entry, key = _h01(ctl, data)
    v, h, _ = head(ctl, key)
    approvals.decide(ctl, data, user(ctl, 'automatyk'), key, 'REJECT', version=v, binding_hash=h, reason='Brak listy kabli', now=NOW)
    state = _state(data, entry)
    assert state[('HandoffState', 'H-01')]['status'] == 'REJECTED' and state[('HandoffState', 'H-01')]['reject_reason'] == 'Brak listy kabli'
    assert state[('Readiness', 'C-AU-01')]['readiness'] != 'READY'
    roles = {r for (r,) in data.execute("SELECT n.recipient_role FROM notifications n JOIN change_events c ON c.id = n.change_event_id "
                                        "WHERE c.event_type = 'HANDOFF_REJECTED'")}
    assert 'ELECTRICAL_ENGINEERING' in roles  # the sender is informed
    with pytest.raises(approvals.ApprovalError, match='nadawcy'):
        approvals.rehandover(ctl, data, user(ctl, 'automatyk'), key, reason='x' * 5, now=NOW)
    approvals.rehandover(ctl, data, user(ctl, 'elektryk'), key, reason='Dodano listę kabli', now=NOW + timedelta(minutes=1))
    state = _state(data, entry, NOW + timedelta(minutes=1))
    assert state[('HandoffState', 'H-01')]['status'] == 'READY' and store.handoff_cycles(data, 'DEMO-C')['H-01'] == 2
    assert ctl.execute("SELECT count(*) FROM approval_cases WHERE state = 'PENDING_REVIEW' AND dedup_key LIKE '%H-01\",2,%'").fetchone()[0] == 1


def test_expiry_never_revokes_a_recorded_receipt(ws):
    ctl, data = dbs(ws)
    entry, key = _h01(ctl, data)
    v, h, _ = head(ctl, key)
    approvals.decide(ctl, data, user(ctl, 'automatyk'), key, 'APPROVE', version=v, binding_hash=h, now=NOW)
    maintenance.run_once(ctl, data, NOW + timedelta(days=60), {'DEMO-C'})
    assert head(ctl, key)[2] == 'APPROVED' and _state(data, entry)[('HandoffState', 'H-01')]['status'] == 'ACCEPTED'


# P05-04 ---------------------------------------------------------------------------------------------------------

def test_irrelevant_change_keeps_and_relevant_change_breaks_the_approval(ws):
    ctl, data = dbs(ws)
    pm = user(ctl, 'kierownik')
    key = manual(ctl, data, author='monter', tasks='C-AS-01')
    v, h, _ = head(ctl, key)
    approvals.decide(ctl, data, pm, key, 'APPROVE', version=v, binding_hash=h, now=NOW)
    change_document(ws, 'C', task_status=('C-WH-01', 'DONE'))  # unrelated task changes
    assert approvals.revalidate(ctl, data, NOW)['invalidated'] == 0 and head(ctl, key)[2] == 'APPROVED'
    change_document(ws, 'C', task_status=('C-AS-01', 'IN_PROGRESS'), when=NOW - timedelta(minutes=2))
    assert approvals.revalidate(ctl, data, NOW)['invalidated'] == 1
    reason = approvals.details(ctl, key)['history'][-1]['reason']
    assert 'C-AS-01.status' in reason


def test_change_between_reading_evidence_and_approving_invalidates(ws, monkeypatch):
    ctl, data = dbs(ws)
    key = manual(ctl, data, author='monter', tasks='C-AS-01')
    v, h, _ = head(ctl, key)
    real = approvals.current_binding
    calls = []

    def racing(conn_ctl, conn_data, case, version, now):  # the first read sees the old data, then the source changes
        calls.append(1)
        if len(calls) == 1:
            result = real(conn_ctl, conn_data, case, version, now)
            change_document(ws, 'C', task_status=('C-AS-01', 'BLOCKED'), when=NOW - timedelta(minutes=1))
            return result
        return real(conn_ctl, conn_data, case, version, now)
    monkeypatch.setattr(approvals, 'current_binding', racing)
    with pytest.raises(approvals.ApprovalError, match='w trakcie zatwierdzania'):
        approvals.decide(ctl, data, user(ctl, 'kierownik'), key, 'APPROVE', version=v, binding_hash=h, now=NOW)
    assert head(ctl, key)[2] == 'INVALIDATED'


def test_unavailable_source_cannot_support_a_new_approval(ws):
    ctl, data = dbs(ws)
    key = manual(ctl, data, author='monter', tasks='C-AS-01')
    v, h, _ = head(ctl, key)
    (ws['root'] / demo.SOURCE).rename(ws['root'] / 'moved.xlsx')
    store.ingest_project(data, ws['root'], 'DEMO-C', demo.AS_OF, NOW - timedelta(minutes=1))
    with pytest.raises(approvals.ApprovalError, match='dane źródłowe'):
        approvals.decide(ctl, data, user(ctl, 'kierownik'), key, 'APPROVE', version=v, binding_hash=h, now=NOW)


# P05-06 ---------------------------------------------------------------------------------------------------------

def test_failed_effect_is_visible_and_recovered_after_restart(ws):
    ctl, data = dbs(ws)
    entry, key = _h01(ctl, data)
    v, h, _ = head(ctl, key)
    data.execute("CREATE TEMP TRIGGER f BEFORE INSERT ON app_decisions BEGIN SELECT RAISE(ABORT, 'boom'); END")
    with pytest.raises(approvals.ApprovalError, match='skutek'):
        approvals.decide(ctl, data, user(ctl, 'automatyk'), key, 'APPROVE', version=v, binding_hash=h, now=NOW)
    assert approvals.details(ctl, key)['effect_state'] == 'PENDING'
    assert _state(data, entry)[('HandoffState', 'H-01')]['status'] == 'READY'  # not shown as done
    ctl.close()
    data.close()
    ctl, data = dbs(ws)  # "restart": new connections, the temporary trigger is gone
    assert maintenance.run_once(ctl, data, NOW, {'DEMO-C'})['effects_applied'] == 1
    assert approvals.details(ctl, key)['effect_state'] == 'APPLIED'
    assert _state(data, entry)[('HandoffState', 'H-01')]['status'] == 'ACCEPTED'
    assert maintenance.run_once(ctl, data, NOW, {'DEMO-C'})['effects_applied'] == 0


# P05-07 / P05-08 ------------------------------------------------------------------------------------------------

def test_maintenance_touches_only_requested_projects(ws):
    ctl, data = dbs(ws)
    report = maintenance.run_once(ctl, data, NOW, {'DEMO-A'})
    assert report['projects'] == ['DEMO-A'] and ctl.execute("SELECT count(*) FROM approval_cases WHERE project_id = 'DEMO-C'").fetchone()[0] == 0


def test_detail_shows_version_comparison_and_invalidation_reason(ws):
    ctl, data = dbs(ws)
    key = manual(ctl, data, author='monter', tasks='C-AS-01')
    pm = user(ctl, 'kierownik')
    v, h, _ = head(ctl, key)
    approvals.decide(ctl, data, pm, key, 'REQUEST_CHANGES', version=v, binding_hash=h, reason='Doprecyzuj', now=NOW)
    approvals.edit(ctl, data, user(ctl, 'monter'), key, version=1, title='Przesunięcie montażu (v2)', body='Nowa treść', rationale='', now=NOW)
    client = make_client(ws)
    login(client, 'kierownik')
    page = client.get(f'/approvals/{key}').text
    assert 'Porównanie wersji v1 → v2' in page and 'Przesunięcie montażu (v2)' in page
    v, h, _ = head(ctl, key)
    approvals.decide(ctl, data, user(ctl, 'monter'), key, 'SUBMIT', version=v, binding_hash=h, now=NOW)
    change_document(ws, 'C', task_status=('C-AS-01', 'BLOCKED'), when=NOW - timedelta(minutes=1))
    approvals.revalidate(ctl, data, NOW)
    page = client.get(f'/approvals/{key}').text
    assert 'Unieważniona — przyczyna' in page and 'C-AS-01.status' in page

"""Sprint 08 / ETAP A: stabilisation & security — scheduler safety (S01-S03), Copilot history ACL (S04), Mail Center
integrity (S05-S07), AI output validation (S08), internal reminders and escalations (S09)."""
import json
import threading
import time as _time
from datetime import timedelta

import pytest

from test_approvals import NOW, dbs, head, user, ws  # noqa: F401
from test_web import PASSWORD, make_client
from project_flow import approvals, control, copilot, demo, mailcenter, reminders, scheduler, store
from project_flow.web import auth
from project_flow.web.demo_setup import prepare_demo


def job(ctl, key):
    return ctl.execute('SELECT id FROM jobs WHERE job_key = ?', (key,)).fetchone()[0]


def enable(ctl, key, at=NOW):
    admin = user(ctl, 'admin')
    scheduler.set_settings(ctl, admin, False, 20, at)
    jid = job(ctl, key)
    scheduler.set_enabled(ctl, admin, jid, True, at)
    ctl.execute('UPDATE jobs SET next_run_at = ? WHERE id = ?', (scheduler._stamp(at), jid))
    return jid


# --- S01-S02: execution safety ----------------------------------------------------------------------------------

def test_lease_is_renewed_and_a_taken_over_worker_cannot_write(ws, monkeypatch):
    ctl, data = dbs(ws)
    jid = enable(ctl, 'IMPORT_RECOVERY')
    seen = []

    def takeover(conn_ctl, conn_data, root, j, now, ctx):
        before = conn_ctl.execute('SELECT lease_until FROM jobs WHERE id = ?', (j['id'],)).fetchone()[0]
        _time.sleep(1.1)
        ctx.check()  # renews the lease
        seen.append((before, conn_ctl.execute('SELECT lease_until FROM jobs WHERE id = ?', (j['id'],)).fetchone()[0]))
        conn_ctl.execute('UPDATE jobs SET fence = fence + 1, lease_owner = ? WHERE id = ?', ('w-other', j['id']))  # another worker took over
        ctx.check()
    monkeypatch.setitem(scheduler.HANDLERS, 'IMPORT_RECOVERY', takeover)
    assert scheduler.run_job(ctl, data, ws['root'], jid, 'SCHEDULE', now_real=NOW, now_business=NOW, owner='w-me') == 'STALE'
    assert seen[0][1] > seen[0][0]  # renewed
    assert scheduler._job(ctl, jid)['lease_owner'] == 'w-other'  # the stale worker did not overwrite the new owner's state
    assert ctl.execute('SELECT outcome FROM job_runs ORDER BY id DESC LIMIT 1').fetchone()[0] == 'STALE'


def test_concurrent_manual_and_scheduled_runs_execute_once(ws, monkeypatch):
    ctl, data = dbs(ws)
    jid = enable(ctl, 'IMPORT_RECOVERY')
    started = threading.Event()

    def slow(conn_ctl, conn_data, root, j, now, ctx):
        started.set()
        _time.sleep(0.8)
        return {}
    monkeypatch.setitem(scheduler.HANDLERS, 'IMPORT_RECOVERY', slow)
    results = []

    def worker(trigger, owner):
        c, d = dbs(ws)
        results.append(scheduler.run_job(c, d, ws['root'], jid, trigger, now_real=NOW, now_business=NOW, owner=owner))
    a = threading.Thread(target=worker, args=('SCHEDULE', 'w-a'))
    a.start()
    started.wait(5)
    worker('MANUAL', 'w-b')
    a.join()
    assert sorted(results) == ['BUSY', 'OK']


def test_kill_switch_and_disabled_state_are_checked_before_and_during_execution(ws, monkeypatch):
    ctl, data = dbs(ws)
    jid = enable(ctl, 'IMPORT_RECOVERY')
    scheduler.set_enabled(ctl, user(ctl, 'admin'), jid, False, NOW)
    ctl.execute('UPDATE jobs SET next_run_at = ? WHERE id = ?', (scheduler._stamp(NOW), jid))
    assert scheduler.run_job(ctl, data, ws['root'], jid, 'SCHEDULE', now_real=NOW, now_business=NOW) == 'NOT_DUE'
    jid = enable(ctl, 'IMPORT_RECOVERY')

    def kill_midway(conn_ctl, conn_data, root, j, now, ctx):
        conn_ctl.execute('UPDATE scheduler_settings SET kill_switch = 1')
        ctx.check()
    monkeypatch.setitem(scheduler.HANDLERS, 'IMPORT_RECOVERY', kill_midway)
    assert scheduler.run_job(ctl, data, ws['root'], jid, 'SCHEDULE', now_real=NOW, now_business=NOW) == 'CANCELLED'
    assert scheduler.run_job(ctl, data, ws['root'], jid, 'MANUAL', now_real=NOW, now_business=NOW) == 'KILLED'


# --- S03: logical execution vs attempt, no duplicates after a crash -----------------------------------------------

def test_crash_after_effects_retries_the_same_execution_without_duplicates(ws, monkeypatch):
    ctl, data = dbs(ws)
    jid = enable(ctl, 'DAILY_BRIEFING:DEMO-C:manager')
    real_finish = scheduler._finish
    monkeypatch.setattr(scheduler, '_finish', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('crash before the job update')))
    with pytest.raises(RuntimeError):
        scheduler.run_job(ctl, data, ws['root'], jid, 'SCHEDULE', now_real=NOW, now_business=NOW)
    monkeypatch.setattr(scheduler, '_finish', real_finish)
    ctl.close()
    data.close()
    ctl, data = dbs(ws)  # restart
    later = NOW + timedelta(minutes=10)
    report = scheduler.tick(ctl, data, ws['root'], now_real=later, now_business=NOW)
    assert report['recovered'] == 1 and report['ran'] == ['OK']
    runs = ctl.execute('SELECT execution_key, attempt, outcome FROM job_runs ORDER BY id').fetchall()
    assert [r[1:] for r in runs] == [(1, 'ABANDONED'), (2, 'OK')] and runs[0][0] == runs[1][0]
    assert ctl.execute("SELECT count(*) FROM generated_reports WHERE report_type = 'daily'").fetchone()[0] == 1


def test_partial_and_failed_source_refresh_are_distinguished(tmp_path):
    ws = prepare_demo(tmp_path, password=PASSWORD, include_demo_d=True)
    make_client(ws)
    ctl, data = dbs(ws)
    jid = enable(ctl, 'SOURCE_REFRESH:DEMO-D', demo.REPORT_NOW)
    root = ws['root']
    (root / 'projects/DEMO-D/lista-io.xlsx').rename(root / 'io.bak')
    assert scheduler.run_job(ctl, data, root, jid, 'MANUAL', now_real=demo.REPORT_NOW, now_business=demo.REPORT_NOW) == 'PARTIAL'
    for name in ('harmonogram', 'dokumentacja', 'lista-materialowa', 'lista-urzadzen'):
        (root / f'projects/DEMO-D/{name}.xlsx').rename(root / f'{name}.bak')
    assert scheduler.run_job(ctl, data, root, jid, 'MANUAL', now_real=demo.REPORT_NOW + timedelta(minutes=1),
                             now_business=demo.REPORT_NOW) == 'FAILED'


# --- S04: Copilot history ACL -------------------------------------------------------------------------------------

def test_history_is_reauthorised_retained_and_deletable(tmp_path):
    ws = prepare_demo(tmp_path, password=PASSWORD, include_demo_d=True)
    make_client(ws)
    ctl, data = dbs(ws)
    copilot.ask(ctl, data, user(ctl, 'automatyk'), 'DEMO-D', 'Lista I/O', demo.REPORT_NOW)
    shown = copilot.history(ctl, data, user(ctl, 'automatyk'), 'DEMO-D', demo.REPORT_NOW)
    assert 'DI-101' in json.dumps(shown) and not shown[0].get('hidden')
    control.set_project_role(ctl, user(ctl, 'admin'), user(ctl, 'automatyk')['id'], 'DEMO-D', 'PURCHASING')  # role change
    hidden = copilot.history(ctl, data, user(ctl, 'automatyk'), 'DEMO-D', demo.REPORT_NOW)
    assert hidden[0]['hidden'] and 'DI-101' not in json.dumps(hidden)
    control.set_project_role(ctl, user(ctl, 'admin'), user(ctl, 'automatyk')['id'], 'DEMO-D', None)  # access revoked
    with pytest.raises(PermissionError):
        copilot.history(ctl, data, user(ctl, 'automatyk'), 'DEMO-D', demo.REPORT_NOW)
    copilot.ask(ctl, data, user(ctl, 'kierownik'), 'DEMO-D', 'Co blokuje montaż?', demo.REPORT_NOW)
    later = demo.REPORT_NOW + timedelta(days=31)
    copilot._retention(ctl, later)
    assert ctl.execute('SELECT count(*) FROM copilot_messages').fetchone()[0] == 0
    copilot.ask(ctl, data, user(ctl, 'kierownik'), 'DEMO-D', 'Co blokuje montaż?', demo.REPORT_NOW)
    assert copilot.clear_history(ctl, user(ctl, 'kierownik'), 'DEMO-D') == 1


# --- S05-S07: Mail Center integrity -------------------------------------------------------------------------------

@pytest.fixture
def mws(ws):
    ctl, _ = dbs(ws)
    mailcenter.load_synthetic(ctl, NOW)
    return ws


def test_unassigned_mail_needs_mail_triage(mws):
    ctl, _ = dbs(mws)
    pm, admin = user(ctl, 'kierownik'), user(ctl, 'admin')
    assert 'SYN-003' not in [m['message_key'] for m in mailcenter.listing(ctl, pm, 'inbox')]
    with pytest.raises(PermissionError):
        mailcenter.message(ctl, pm, 'SYN-004')
    mailcenter.set_triage(ctl, admin, pm['id'], True, NOW)
    assert 'SYN-004' in [m['message_key'] for m in mailcenter.listing(ctl, pm, 'assign')]
    mailcenter.set_triage(ctl, admin, pm['id'], False, NOW)
    with pytest.raises(PermissionError):
        mailcenter.message(ctl, pm, 'SYN-004')


def test_reassignment_invalidates_the_draft_and_concurrent_actions_are_safe(mws):
    ctl, data = dbs(mws)
    pm, admin = user(ctl, 'kierownik'), user(ctl, 'admin')
    mailcenter.set_triage(ctl, admin, pm['id'], True, NOW)
    ctl.execute("UPDATE projects SET senders_json = '[\"customer-a@example.com\"]' WHERE project_id = 'DEMO-C'")
    key = mailcenter.draft(data, ctl, pm, 'SYN-001', NOW)
    v, h, _ = head(ctl, key)
    approvals.decide(ctl, data, pm, key, 'APPROVE', version=v, binding_hash=h, now=NOW)
    stale_version = mailcenter.message(ctl, pm, 'SYN-001')['assignment_version']
    mailcenter.assign(ctl, pm, 'SYN-001', 'DEMO-C', NOW)
    assert head(ctl, key)[2] == 'INVALIDATED' and mailcenter.message(ctl, pm, 'SYN-001')['case_key'] is None
    with pytest.raises(mailcenter.MailError, match='w międzyczasie'):
        mailcenter.assign(ctl, pm, 'SYN-001', 'DEMO-A', NOW, expected_version=stale_version)
    mailcenter.assign(ctl, pm, 'SYN-001', 'DEMO-A', NOW)  # back to the project with approved public facts
    real = mailcenter.message
    first = mailcenter.draft(data, ctl, pm, 'SYN-001', NOW)
    mailcenter.message = lambda c, u, k: {**real(c, u, k), 'case_key': None, 'case': None}  # a racing request saw no draft
    try:
        second = mailcenter.draft(data, ctl, pm, 'SYN-001', NOW)
    finally:
        mailcenter.message = real
    assert first == second and ctl.execute("SELECT count(*) FROM approval_cases WHERE case_type = 'CLIENT_REPLY'").fetchone()[0] == 2


def test_revoked_user_loses_mail_access(mws):
    ctl, _ = dbs(mws)
    pm = user(ctl, 'kierownik')
    control.set_project_role(ctl, user(ctl, 'admin'), pm['id'], 'DEMO-A', None)
    with pytest.raises(PermissionError):
        mailcenter.message(ctl, pm, 'SYN-001')


# --- S08: AI output validation --------------------------------------------------------------------------------------

def test_output_contract_rejects_unsupported_claims_records_and_actions(ws):
    ctl, data = dbs(ws)
    ctx = copilot.build_context(ctl, data, user(ctl, 'zakupy'), 'DEMO-C', NOW)
    eid = ctx.cite('Material', 'M-01', 'ORDERED')
    for lines, code in ((['C-PU-01 jest opóźnione'], 'CLAIM_WITHOUT_EVIDENCE'), ([f'A-999 jest gotowe [{eid}]'], 'UNKNOWN_OR_UNAUTHORISED_RECORD'),
                        ([f'C-PU-01 ok [E999]'], 'EVIDENCE_NOT_IN_CONTEXT'), (['x' * 3000], 'ANSWER_FORMAT_INVALID')):
        with pytest.raises(ValueError, match=code):
            copilot.validate(copilot.Answer('llm', 'x', lines, [eid]), ctx)
    ok = copilot.validate(copilot.Answer('llm', 'x', [f'M-01 zamówione [{eid}]'], [eid], [
        {'type': 'OPEN_VIEW', 'href': 'https://evil.example.com'}, {'type': 'OPEN_VIEW', 'href': '/p/DEMO-C/reports', 'label': 'Raport'},
        {'type': 'CREATE_CLIENT_REPLY_CASE', 'lang': 'en'}, {'type': 'RUN_SQL', 'q': 'drop table'}]), ctx)
    assert ok.actions == [{'type': 'OPEN_VIEW', 'href': '/p/DEMO-C/reports', 'label': 'Raport'}]  # no external URL; not a PM


# --- S09: reminders and escalations ----------------------------------------------------------------------------------

def test_reminders_stages_dedup_mute_and_no_sending(ws):
    ctl, data = dbs(ws)
    admin = user(ctl, 'admin')
    reminders.set_settings(ctl, admin, 1, 1, 24, NOW)
    entry = approvals.project_entry(ctl, 'DEMO-C')
    first = reminders.run(ctl, data, entry, NOW)
    kinds = {(k, e) for k, e in data.execute('SELECT kind, entity_key FROM reminders')}
    assert ('TASK_OVERDUE', 'C-WH-01') in kinds and ('TASK_ESCALATION', 'C-WH-01') in kinds and ('TASK_DUE_SOON', 'C-PU-01') in kinds
    assert first['created'] >= 3 and reminders.run(ctl, data, entry, NOW)['created'] == 0  # dedup per stage
    reminders.mute(ctl, user(ctl, 'zakupy'), 'DEMO-C', 'Task', 'C-PU-01', 24, NOW)
    data.execute("DELETE FROM reminders") if False else None
    assert ctl.execute("SELECT count(*) FROM audit_log WHERE action = 'REMINDER_MUTED'").fetchone()[0] == 1
    key = approvals.create_manual(ctl, data, user(ctl, 'monter'), {'project_id': 'DEMO-C', 'case_type': 'PROJECT_DECISION',
                                                                   'title': 'Decyzja', 'tasks': 'C-AS-01'}, NOW)
    later = NOW + timedelta(hours=25)
    reminders.run(ctl, data, entry, later)
    assert data.execute("SELECT count(*) FROM reminders WHERE kind = 'APPROVAL_PENDING' AND entity_key = ?", (key,)).fetchone()[0] == 1
    assert data.execute("SELECT count(*) FROM reminders WHERE status <> 'PLANNED'").fetchone()[0] == 0
    assert reminders.for_role(data, 'DEMO-C', 'WAREHOUSE') and reminders.for_role(data, 'DEMO-C', None) == []


def test_reminder_check_job_runs_through_the_scheduler(ws):
    ctl, data = dbs(ws)
    jid = enable(ctl, 'REMINDER_CHECK')
    assert scheduler.run_job(ctl, data, ws['root'], jid, 'SCHEDULE', now_real=NOW, now_business=NOW) == 'OK'
    result = json.loads(ctl.execute('SELECT result_json FROM job_runs ORDER BY id DESC LIMIT 1').fetchone()[0])
    assert result['created'] >= 1 and result['sent'] == 0
    assert auth  # noqa: B018 — module imported for fixtures

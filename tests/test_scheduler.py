"""Sprint 07 / ETAP C: local scheduler — schedules (Europe/Warsaw, DST), default-off jobs, kill switch, leases, idempotency,
backoff, timeout, recovery after restart, admin UI with CSRF and audit, and the C5 demo."""
import ast
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from test_approvals import dbs, user  # noqa: F401
from test_web import PASSWORD, login, make_client
from project_flow import demo_scheduler, scheduler
from project_flow.web.demo_setup import prepare_demo

UTC = timezone.utc
T = datetime(2026, 11, 28, 11, 0, tzinfo=UTC)


def test_daily_weekly_interval_and_dst():
    assert scheduler.next_run('DAILY', {'time': '07:00'}, datetime(2026, 3, 28, 7, 0, tzinfo=UTC)) == datetime(2026, 3, 29, 5, 0, tzinfo=UTC)
    assert scheduler.next_run('DAILY', {'time': '07:00'}, datetime(2026, 3, 27, 7, 0, tzinfo=UTC)) == datetime(2026, 3, 28, 6, 0, tzinfo=UTC)
    assert scheduler.next_run('DAILY', {'time': '07:00'}, datetime(2026, 10, 24, 7, 0, tzinfo=UTC)) == datetime(2026, 10, 25, 6, 0, tzinfo=UTC)
    assert scheduler.next_run('WEEKLY', {'weekday': 4, 'time': '14:00'}, T) == datetime(2026, 12, 4, 13, 0, tzinfo=UTC)  # Friday
    assert scheduler.next_run('INTERVAL', {'minutes': 5}, T) == T + timedelta(minutes=5)
    assert scheduler.next_run('ONCE', {'at': '2026-11-28T10:00:00Z'}, T) is None and scheduler.next_run('MANUAL', {}, T) is None
    with pytest.raises(scheduler.SchedulerError):
        scheduler.validate_schedule('DAILY', {'time': '25:00'})


@pytest.fixture
def ws(tmp_path):
    ws = prepare_demo(tmp_path, password=PASSWORD)
    make_client(ws)  # startup seeds the default jobs
    return ws


def job_id(ctl, key):
    return ctl.execute('SELECT id FROM jobs WHERE job_key = ?', (key,)).fetchone()[0]


def test_defaults_are_disabled_and_the_kill_switch_is_on(ws):
    ctl, data = dbs(ws)
    jobs = scheduler.jobs(ctl)
    assert {j['job_type'] for j in jobs} == set(scheduler.JOB_TYPES) and not any(j['enabled'] for j in jobs)
    describe = {j['job_key']: j['describe'] for j in jobs}
    assert describe['SOURCE_REFRESH:DEMO-C'] == 'co 5 min' and describe['DAILY_BRIEFING:DEMO-C:manager'] == 'codziennie 07:00'
    assert describe['DAILY_BRIEFING:DEMO-C:staff'] == 'codziennie 07:30' and describe['WEEKLY_REPORT:DEMO-C'] == 'piątek 14:00'
    assert scheduler.tick(ctl, data, ws['root'], now_real=T + timedelta(days=1), now_business=T)['killed'] is True
    assert ctl.execute('SELECT count(*) FROM job_runs').fetchone()[0] == 0


def test_lease_idempotency_backoff_and_recovery(ws, monkeypatch):
    ctl, data = dbs(ws)
    admin = user(ctl, 'admin')
    scheduler.set_settings(ctl, admin, False, 20, T)
    jid = job_id(ctl, 'IMPORT_RECOVERY')
    scheduler.set_enabled(ctl, admin, jid, True, T)
    ctl.execute("UPDATE jobs SET status = 'RUNNING', lease_until = ? WHERE id = ?", (scheduler._stamp(T + timedelta(minutes=5)), jid))
    assert scheduler.run_job(ctl, data, ws['root'], jid, 'MANUAL', now_real=T, now_business=T) == 'BUSY'  # no concurrent execution
    ctl.execute("INSERT INTO job_runs (job_id, execution_key, run_key, trigger, started_at, outcome) VALUES (?, 'x', 'x#1', 'SCHEDULE', ?, 'RUNNING')",
                (jid, scheduler._stamp(T)))
    later = T + timedelta(minutes=30)
    assert scheduler.recover_abandoned(ctl, later) == 1  # restart: the lease expired
    assert ctl.execute("SELECT outcome FROM job_runs WHERE run_key = 'x#1'").fetchone()[0] == 'ABANDONED'
    ctl.execute('UPDATE jobs SET attempts = 0, next_run_at = ? WHERE id = ?', (scheduler._stamp(later), jid))
    monkeypatch.setitem(scheduler.HANDLERS, 'IMPORT_RECOVERY', lambda *a: (_ for _ in ()).throw(RuntimeError('boom')))
    assert scheduler.tick(ctl, data, ws['root'], now_real=later, now_business=T)['ran'] == ['FAILED']
    job = scheduler._job(ctl, jid)
    assert job['attempts'] == 1 and job['next_run_at'] == scheduler._stamp(later + timedelta(minutes=2))  # backoff
    for i in range(2):
        ctl.execute('UPDATE jobs SET next_run_at = ? WHERE id = ?', (scheduler._stamp(later), jid))
        scheduler.tick(ctl, data, ws['root'], now_real=later, now_business=T)
    assert scheduler._job(ctl, jid)['status'] == 'FAILED'  # bounded attempts, then a human resumes
    monkeypatch.undo()
    scheduler.set_enabled(ctl, admin, jid, True, later)
    job = scheduler._job(ctl, jid)
    assert job['status'] == 'IDLE' and job['attempts'] == 0
    run_at = scheduler._parse(job['next_run_at'])
    assert scheduler.tick(ctl, data, ws['root'], now_real=run_at, now_business=T)['ran'] == ['OK']
    ctl.execute('UPDATE jobs SET next_run_at = ? WHERE id = ?', (scheduler._stamp(run_at), jid))  # same slot again (crash before update)
    assert scheduler.tick(ctl, data, ws['root'], now_real=run_at, now_business=T)['ran'] == ['SKIPPED']


def test_timeout_and_cap_per_tick(ws, monkeypatch):
    ctl, data = dbs(ws)
    admin = user(ctl, 'admin')
    scheduler.set_settings(ctl, admin, False, 1, T)
    for key in ('IMPORT_RECOVERY', 'REMINDER_CHECK'):
        scheduler.set_enabled(ctl, admin, job_id(ctl, key), True, T)
    ctl.execute('UPDATE jobs SET timeout_s = 1, next_run_at = ? WHERE enabled = 1', (scheduler._stamp(T),))

    def long_running(conn_ctl, conn_data, root, job, now, ctx):  # a handler that keeps working unit by unit
        while True:
            scheduler.time.sleep(0.2)
            ctx.check()  # cooperative cancellation point
    for job_type in ('IMPORT_RECOVERY', 'REMINDER_CHECK'):
        monkeypatch.setitem(scheduler.HANDLERS, job_type, long_running)
    report = scheduler.tick(ctl, data, ws['root'], now_real=T, now_business=T)
    assert report['ran'] == ['TIMEOUT']  # max_jobs_per_tick = 1; the run was cancelled at its next check after the limit


def test_scheduler_ui_requires_admin_csrf_and_is_audited(ws):
    pm = make_client(ws)
    login(pm, 'kierownik')
    assert pm.get('/admin/scheduler').status_code == 403
    admin = make_client(ws)
    login(admin, 'admin')
    page = admin.get('/admin/scheduler').text
    assert 'Harmonogram automatyzacji' in page and 'kill switch włączony' in page and 'Uruchom teraz' in page
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    ctl, _ = dbs(ws)
    jid = job_id(ctl, 'REMINDER_CHECK')
    assert admin.post(f'/admin/scheduler/jobs/{jid}/run', data={'csrf': 'forged'}).status_code == 403
    r = admin.post(f'/admin/scheduler/jobs/{jid}/run', data={'csrf': token})
    assert 'run-KILLED' in r.headers['location']  # Sprint 08 / S01: the kill switch stops every execution
    admin.post('/admin/scheduler/settings', data={'csrf': token, 'kill_switch': '0', 'max_jobs': '20'})
    r = admin.post(f'/admin/scheduler/jobs/{jid}/run', data={'csrf': token})
    assert r.status_code == 303 and 'run-OK' in r.headers['location']
    admin.post(f'/admin/scheduler/jobs/{jid}/toggle', data={'csrf': token, 'enabled': '1'})
    actions = [a for (a,) in ctl.execute("SELECT action FROM audit_log WHERE action LIKE 'SCHEDULER%'")]
    assert 'SCHEDULER_JOB_RUN_NOW' in actions and 'SCHEDULER_JOB_RESUMED' in actions


def test_scheduler_module_runs_no_commands_or_network():
    tree = ast.parse(Path(scheduler.__file__).read_text(encoding='utf-8'))
    imported = {a.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {(n.module or '').split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not imported & {'subprocess', 'os', 'smtplib', 'urllib', 'http', 'socket', 'requests', 'httpx', 'importlib', 'shlex'}


def test_c5_demo_scenario(tmp_path):
    steps = demo_scheduler.run(tmp_path)
    assert [s['step'] for s in steps] == list(range(1, 11))
    assert steps[0]['disabled'] == 5 and 'DEMO-D: NEW' in steps[2]['refresh']
    assert 'HANDOFF_READY H-D1' in steps[3]['events']
    assert any('rule:' in c for c in steps[4]['cases']) and any('DOCUMENT_HANDOFF' in c for c in steps[4]['cases'])
    assert steps[6]['readiness'] == 'READY' and steps[8]['at_utc'] == '2026-11-29T06:00:00Z' and steps[8]['reports']
    assert steps[9]['before'] == steps[9]['after'] and steps[9]['ran'] == []


def test_application_starts_with_the_background_scheduler(ws):
    client = make_client(ws, scheduler_thread=True)  # regression: the launcher (start_demo.ps1) enables the loop
    assert client.get('/login').status_code == 200
    client.app.state.scheduler_stop.set()


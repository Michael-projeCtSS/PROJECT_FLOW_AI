"""Local scheduler foundation (Sprint 07 / ETAP C) — the base of the future P09. No Redis, Celery or extra services.

Durable jobs and runs live in the control database (SQLite). Safety: a lease (no concurrent execution of a job),
idempotency key per run (job + scheduled slot), bounded attempts with exponential backoff, a time limit per run,
a cap on jobs per tick, a global kill switch (ON by default) and every job disabled until consciously enabled.
Schedules are computed in Europe/Warsaw (daylight-saving changes included) and stored in UTC. The scheduling clock
is the real/security clock; data operations use the business clock (frozen in the demo). Handlers only call internal
project functions — there are no system commands, URLs, external integrations or sending of any kind.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import approvals, automation_runtime, connect, control, maintenance, reports, store

WARSAW = ZoneInfo('Europe/Warsaw')
JOB_TYPES = {'SOURCE_REFRESH': 'Odświeżanie źródeł', 'APPROVAL_MAINTENANCE': 'Utrzymanie spraw', 'AUTOMATION_PROCESSING': 'Przetwarzanie reguł',
             'DAILY_BRIEFING': 'Raport dzienny', 'WEEKLY_REPORT': 'Raport tygodniowy', 'REMINDER_CHECK': 'Kontrola przypomnień',
             'IMPORT_RECOVERY': 'Odzyskiwanie importów i decyzji'}
KINDS = ('MANUAL', 'ONCE', 'INTERVAL', 'DAILY', 'WEEKLY')
WEEKDAYS = ('poniedziałek', 'wtorek', 'środa', 'czwartek', 'piątek', 'sobota', 'niedziela')
MAX_BACKOFF_MINUTES = 60


class SchedulerError(ValueError):
    """User-facing (Polish) scheduler problem."""


def _stamp(dt: datetime) -> str:
    return store.utc_stamp(dt)


def _parse(text: str) -> datetime:
    return datetime.fromisoformat(text.replace('Z', '+00:00'))


# --- schedules ------------------------------------------------------------------------------------------------

def _local_at(day, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(':'))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=WARSAW)


def next_run(kind: str, schedule: dict, after: datetime) -> datetime | None:
    """First run strictly after `after` (UTC result). Missed slots are not replayed one by one: a job that was
    offline runs once and continues from now (catch-up without a burst)."""
    after = after.astimezone(timezone.utc)
    if kind == 'MANUAL':
        return None
    if kind == 'ONCE':
        at = _parse(schedule['at'])
        return at if at > after else None
    if kind == 'INTERVAL':
        return after + timedelta(minutes=int(schedule['minutes']))
    local = after.astimezone(WARSAW)
    for offset in range(0, 9):
        day = local.date() + timedelta(days=offset)
        if kind == 'WEEKLY' and day.weekday() != int(schedule['weekday']):
            continue
        candidate = _local_at(day, schedule['time']).astimezone(timezone.utc)
        if candidate > after:
            return candidate
    raise SchedulerError('Nie można wyznaczyć następnego terminu.')


def describe(kind: str, schedule: dict) -> str:
    return {'MANUAL': 'ręcznie', 'ONCE': f"jednorazowo {schedule.get('at', '')}", 'INTERVAL': f"co {schedule.get('minutes')} min",
            'DAILY': f"codziennie {schedule.get('time')}",
            'WEEKLY': f"{WEEKDAYS[int(schedule.get('weekday', 0))]} {schedule.get('time')}"}[kind]


def validate_schedule(kind: str, schedule: dict) -> None:
    if kind not in KINDS:
        raise SchedulerError('Nieznany rodzaj harmonogramu.')
    if kind == 'INTERVAL' and not 1 <= int(schedule.get('minutes', 0)) <= 1440:
        raise SchedulerError('Interwał: 1–1440 minut.')
    if kind in ('DAILY', 'WEEKLY'):
        h, _, m = str(schedule.get('time', '')).partition(':')
        if not (h.isdigit() and m.isdigit() and 0 <= int(h) <= 23 and 0 <= int(m) <= 59):
            raise SchedulerError('Godzina w formacie GG:MM.')
    if kind == 'WEEKLY' and not 0 <= int(schedule.get('weekday', -1)) <= 6:
        raise SchedulerError('Dzień tygodnia 0–6.')


# --- jobs ---------------------------------------------------------------------------------------------------------

def settings(conn_ctl) -> dict:
    return dict(zip(('kill_switch', 'max_jobs_per_tick', 'lease_seconds', 'updated_at', 'updated_by'), conn_ctl.execute(
        'SELECT kill_switch, max_jobs_per_tick, lease_seconds, updated_at, updated_by FROM scheduler_settings WHERE id = 1').fetchone()))


def set_settings(conn_ctl, actor: dict, kill_switch: bool, max_jobs: int, now: datetime) -> None:
    control.require_admin(actor)
    if not 1 <= max_jobs <= 200:
        raise SchedulerError('Limit zadań na cykl: 1–200.')
    with control._tx(conn_ctl, actor):
        conn_ctl.execute('UPDATE scheduler_settings SET kill_switch = ?, max_jobs_per_tick = ?, updated_at = ?, updated_by = ? WHERE id = 1',
                         (int(kill_switch), max_jobs, _stamp(now), actor['username']))
        control.audit(conn_ctl, actor, 'SCHEDULER_SETTINGS', new={'kill_switch': bool(kill_switch), 'max_jobs_per_tick': max_jobs})


def upsert_job(conn_ctl, job_key: str, job_type: str, project_id: str | None, kind: str, schedule: dict, params: dict | None,
               now: datetime) -> None:
    """Idempotent definition of a job (default demo jobs); never enables it."""
    if job_type not in JOB_TYPES:
        raise SchedulerError('Nieznany typ zadania.')
    validate_schedule(kind, schedule)
    conn_ctl.execute('INSERT INTO jobs (job_key, job_type, project_id, schedule_kind, schedule_json, params_json, enabled, status, next_run_at, '
                     "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 0, 'IDLE', ?, ?, ?) ON CONFLICT (job_key) DO NOTHING",
                     (job_key, job_type, project_id, kind, json.dumps(schedule), json.dumps(params or {}),
                      _stamp(n) if (n := next_run(kind, schedule, now)) else None, _stamp(now), _stamp(now)))


def ensure_default_jobs(conn_ctl, now: datetime) -> None:
    """Demo defaults (all DISABLED): source refresh every 5 min, manager report 07:00, staff report 07:30, weekly report
    Friday 14:00, plus maintenance, automation, reminders and recovery."""
    for entry in control.registry(conn_ctl):
        pid = entry['project_id']
        upsert_job(conn_ctl, f'SOURCE_REFRESH:{pid}', 'SOURCE_REFRESH', pid, 'INTERVAL', {'minutes': 5}, None, now)
        upsert_job(conn_ctl, f'DAILY_BRIEFING:{pid}:manager', 'DAILY_BRIEFING', pid, 'DAILY', {'time': '07:00'}, {'audience': 'manager'}, now)
        upsert_job(conn_ctl, f'DAILY_BRIEFING:{pid}:staff', 'DAILY_BRIEFING', pid, 'DAILY', {'time': '07:30'}, {'audience': 'staff'}, now)
        upsert_job(conn_ctl, f'WEEKLY_REPORT:{pid}', 'WEEKLY_REPORT', pid, 'WEEKLY', {'weekday': 4, 'time': '14:00'}, None, now)
    upsert_job(conn_ctl, 'APPROVAL_MAINTENANCE', 'APPROVAL_MAINTENANCE', None, 'INTERVAL', {'minutes': 15}, None, now)
    upsert_job(conn_ctl, 'AUTOMATION_PROCESSING', 'AUTOMATION_PROCESSING', None, 'INTERVAL', {'minutes': 5}, None, now)
    upsert_job(conn_ctl, 'REMINDER_CHECK', 'REMINDER_CHECK', None, 'DAILY', {'time': '08:00'}, None, now)
    upsert_job(conn_ctl, 'IMPORT_RECOVERY', 'IMPORT_RECOVERY', None, 'INTERVAL', {'minutes': 10}, None, now)


JOB_COLUMNS = ('id', 'job_key', 'job_type', 'project_id', 'schedule_kind', 'schedule_json', 'params_json', 'enabled', 'status', 'next_run_at',
               'attempts', 'max_attempts', 'timeout_s', 'last_result', 'last_error', 'last_run_at', 'lease_until', 'lease_owner')


def _job(conn_ctl, job_id: int) -> dict:
    row = conn_ctl.execute(f'SELECT {", ".join(JOB_COLUMNS)} FROM jobs WHERE id = ?', (job_id,)).fetchone()
    if row is None:
        raise SchedulerError('Nie znaleziono zadania.')
    job = dict(zip(JOB_COLUMNS, row))
    job['schedule'], job['params'] = json.loads(job.pop('schedule_json')), json.loads(job.pop('params_json'))
    return job


def jobs(conn_ctl) -> list[dict]:
    out = []
    for (jid,) in conn_ctl.execute('SELECT id FROM jobs ORDER BY job_type, project_id, job_key').fetchall():
        j = _job(conn_ctl, jid)
        j['describe'] = describe(j['schedule_kind'], j['schedule'])
        j['next_local'] = _parse(j['next_run_at']).astimezone(WARSAW).strftime('%Y-%m-%d %H:%M') if j['next_run_at'] else '—'
        out.append(j)
    return out


def runs(conn_ctl, limit: int = 50) -> list[dict]:
    keys = ('job_key', 'job_type', 'run_key', 'trigger', 'started_at', 'finished_at', 'outcome', 'result_json', 'error')
    return [dict(zip(keys, r)) for r in conn_ctl.execute(
        'SELECT j.job_key, j.job_type, r.run_key, r.trigger, r.started_at, r.finished_at, r.outcome, r.result_json, r.error '
        'FROM job_runs r JOIN jobs j ON j.id = r.job_id ORDER BY r.id DESC LIMIT ?', (limit,))]


def set_enabled(conn_ctl, actor: dict, job_id: int, enabled: bool, now: datetime) -> None:
    """Stop / resume. Resuming also clears a FAILED state and schedules the next run from now."""
    control.require_admin(actor)
    job = _job(conn_ctl, job_id)
    nxt = next_run(job['schedule_kind'], job['schedule'], now)
    with control._tx(conn_ctl, actor):
        conn_ctl.execute("UPDATE jobs SET enabled = ?, status = CASE WHEN status = 'FAILED' AND ? = 1 THEN 'IDLE' ELSE status END, "
                         'attempts = CASE WHEN ? = 1 THEN 0 ELSE attempts END, next_run_at = coalesce(?, next_run_at), updated_at = ? WHERE id = ?',
                         (int(enabled), int(enabled), int(enabled), _stamp(nxt) if (enabled and nxt) else None, _stamp(now), job_id))
        control.audit(conn_ctl, actor, 'SCHEDULER_JOB_RESUMED' if enabled else 'SCHEDULER_JOB_STOPPED', project_id=job['project_id'],
                      target=job['job_key'])


# --- execution ----------------------------------------------------------------------------------------------------

def recover_abandoned(conn_ctl, now_real: datetime) -> int:
    """After a crash or restart: runs left RUNNING with an expired lease become ABANDONED; the job is retried."""
    stamp = _stamp(now_real)
    rows = conn_ctl.execute("SELECT id FROM jobs WHERE status = 'RUNNING' AND lease_until < ?", (stamp,)).fetchall()
    with control._tx(conn_ctl):
        for (jid,) in rows:
            conn_ctl.execute("UPDATE job_runs SET outcome = 'ABANDONED', finished_at = ?, error = 'przerwane (restart lub awaria)' "
                             "WHERE job_id = ? AND outcome = 'RUNNING'", (stamp, jid))
            conn_ctl.execute("UPDATE jobs SET status = 'IDLE', lease_until = NULL, lease_owner = NULL, attempts = attempts + 1 WHERE id = ?", (jid,))
    return len(rows)


def tick(conn_ctl, conn_data, root, *, now_real: datetime, now_business: datetime, owner: str = 'local') -> dict:
    """One scheduler cycle: recover, then run due enabled jobs (capped). Nothing runs while the kill switch is on."""
    cfg = settings(conn_ctl)
    report = {'killed': bool(cfg['kill_switch']), 'recovered': 0, 'ran': [], 'busy': 0}
    if cfg['kill_switch']:
        return report
    report['recovered'] = recover_abandoned(conn_ctl, now_real)
    due = conn_ctl.execute("SELECT id FROM jobs WHERE enabled = 1 AND status = 'IDLE' AND next_run_at IS NOT NULL AND next_run_at <= ? "
                           'ORDER BY next_run_at, id LIMIT ?', (_stamp(now_real), cfg['max_jobs_per_tick'])).fetchall()
    for (jid,) in due:
        outcome = run_job(conn_ctl, conn_data, root, jid, 'SCHEDULE', now_real=now_real, now_business=now_business, owner=owner)
        if outcome == 'BUSY':
            report['busy'] += 1
        else:
            report['ran'].append(outcome)
    return report


def run_job(conn_ctl, conn_data, root, job_id: int, trigger: str, *, now_real: datetime, now_business: datetime, owner: str = 'local',
            actor: dict | None = None) -> str:
    job = _job(conn_ctl, job_id)
    cfg = settings(conn_ctl)
    slot = job['next_run_at'] if trigger == 'SCHEDULE' else f'manual:{_stamp(now_real)}'
    run_key = f"{job['job_key']}:{slot}" + (f"#a{job['attempts']}" if job['attempts'] else '')
    with control._tx(conn_ctl):  # claim: a lease prevents concurrent execution of the same job
        if conn_ctl.execute("UPDATE jobs SET status = 'RUNNING', lease_until = ?, lease_owner = ? WHERE id = ? "
                            "AND (status <> 'RUNNING' OR lease_until < ?)",
                            (_stamp(now_real + timedelta(seconds=cfg['lease_seconds'])), owner, job_id, _stamp(now_real))).rowcount != 1:
            return 'BUSY'
        if conn_ctl.execute("SELECT 1 FROM job_runs WHERE run_key = ? AND outcome = 'OK'", (run_key,)).fetchone():
            conn_ctl.execute("UPDATE jobs SET status = 'IDLE', lease_until = NULL, lease_owner = NULL, next_run_at = ? WHERE id = ?",
                             (_advance(job, now_real), job_id))
            return 'SKIPPED'  # idempotency: this slot already ran (crash after the run, before the job update)
        cur = conn_ctl.execute("INSERT INTO job_runs (job_id, run_key, trigger, started_at, outcome) VALUES (?, ?, ?, ?, 'RUNNING') "
                               'ON CONFLICT (run_key) DO NOTHING', (job_id, run_key, trigger, _stamp(now_real)))
        if cur.rowcount != 1:  # the same run key already exists (not OK): never execute it twice
            conn_ctl.execute("UPDATE jobs SET status = 'IDLE', lease_until = NULL, lease_owner = NULL, attempts = attempts + 1 WHERE id = ?", (job_id,))
            return 'SKIPPED'
        run_id = cur.lastrowid
        if actor:
            control.audit(conn_ctl, actor, 'SCHEDULER_JOB_RUN_NOW', project_id=job['project_id'], target=job['job_key'])
    started = time.monotonic()
    try:
        result = HANDLERS[job['job_type']](conn_ctl, conn_data, root, job, now_business, run_id)
        outcome = 'TIMEOUT' if time.monotonic() - started > job['timeout_s'] else 'OK'
        error = 'przekroczony limit czasu' if outcome == 'TIMEOUT' else ''
    except Exception as exc:  # recorded, retried with backoff
        result, outcome = {}, 'FAILED'
        error = type(exc).__name__ + (f': {exc}' if isinstance(exc, (SchedulerError, approvals.ApprovalError, store.StoreError)) else '')
    stamp = _stamp(now_real)
    with control._tx(conn_ctl):
        conn_ctl.execute('UPDATE job_runs SET outcome = ?, finished_at = ?, result_json = ?, error = ? WHERE id = ?',
                         (outcome, stamp, json.dumps(result, ensure_ascii=False, default=str), error[:300], run_id))
        if outcome == 'OK':
            conn_ctl.execute("UPDATE jobs SET status = ?, attempts = 0, last_result = ?, last_error = '', last_run_at = ?, lease_until = NULL, "
                             'lease_owner = NULL, next_run_at = ? WHERE id = ?',
                             ('IDLE', _summary(result), stamp, _advance(job, now_real) if trigger == 'SCHEDULE' else job['next_run_at'], job_id))
        else:
            attempts = job['attempts'] + 1
            exhausted = attempts >= job['max_attempts']
            retry = None if exhausted else _stamp(now_real + timedelta(minutes=min(2 ** attempts, MAX_BACKOFF_MINUTES)))
            conn_ctl.execute('UPDATE jobs SET status = ?, attempts = ?, last_error = ?, last_run_at = ?, lease_until = NULL, lease_owner = NULL, '
                             'next_run_at = ? WHERE id = ?', ('FAILED' if exhausted else 'IDLE', attempts, error[:300], stamp, retry, job_id))
    return outcome


def _advance(job: dict, now_real: datetime) -> str | None:
    nxt = next_run(job['schedule_kind'], job['schedule'], now_real)
    return _stamp(nxt) if nxt else None


def _summary(result: dict) -> str:
    return ', '.join(f'{k}: {v}' for k, v in result.items() if not isinstance(v, (dict, list)))[:300]


# --- handlers: internal functions only ------------------------------------------------------------------------------

def _entries(conn_ctl, job: dict) -> list[dict]:
    return [e for e in control.registry(conn_ctl) if job['project_id'] in (None, e['project_id'])]


def _source_refresh(conn_ctl, conn_data, root, job, now, run_id) -> dict:
    as_of = reports.warsaw(now).date()
    out = {'projects': 0, 'outcomes': []}
    for entry in _entries(conn_ctl, job):
        pid = entry['project_id']
        out['outcomes'].append(f"{pid}: {store.ingest_project(conn_data, root, pid, as_of, now)['outcome']}")
        for src in control.sources(conn_ctl, pid):
            if not src['is_primary'] and src['active'] and src['path'] and src['config']:
                out['outcomes'].append(f"{src['source_id']}: {connect.ingest(conn_data, root, src, as_of, now, entry.get('workflow'), entry)['outcome']}")
        connect.detect_consolidated(conn_data, entry, now)
        maintenance.run_once(conn_ctl, conn_data, now, {pid})
        out['projects'] += 1
    return out


def _approval_maintenance(conn_ctl, conn_data, root, job, now, run_id) -> dict:
    r = maintenance.run_once(conn_ctl, conn_data, now, {job['project_id']} if job['project_id'] else None)
    return {k: v for k, v in r.items() if k != 'projects'}


def _automation(conn_ctl, conn_data, root, job, now, run_id) -> dict:
    r = automation_runtime.process(conn_ctl, conn_data, now, {job['project_id']} if job['project_id'] else None)
    return {k: v for k, v in r.items() if k != 'projects'}


def _save_report(conn_ctl, run_id, pid, rtype, role, content, now) -> None:
    conn_ctl.execute('INSERT INTO generated_reports (job_run_id, project_id, report_type, role, generated_at, content_json) VALUES (?, ?, ?, ?, ?, ?)',
                     (run_id, pid, rtype, role, _stamp(now), json.dumps(content, ensure_ascii=False, default=str)))


def _daily(conn_ctl, conn_data, root, job, now, run_id) -> dict:
    made = 0
    for entry in _entries(conn_ctl, job):
        pid = entry['project_id']
        if job['params'].get('audience') == 'staff':
            roles = sorted({r for r in (entry.get('workflow') or {}).get('departments', {}).values() if r != 'PROJECT_MANAGER'})
            targets = [('department', r) for r in roles]
        else:
            targets = [('daily', None)]
        for rtype, role in targets:
            _save_report(conn_ctl, run_id, pid, rtype, role, reports.build(conn_data, root, pid, rtype, now, role=role), now)
            made += 1
    return {'reports': made}


def _weekly(conn_ctl, conn_data, root, job, now, run_id) -> dict:
    made = 0
    for entry in _entries(conn_ctl, job):
        _save_report(conn_ctl, run_id, entry['project_id'], 'weekly', None, reports.build(conn_data, root, entry['project_id'], 'weekly', now), now)
        made += 1
    return {'reports': made}


def _reminders(conn_ctl, conn_data, root, job, now, run_id) -> dict:
    soon = _stamp(now + timedelta(hours=24))
    expiring = conn_ctl.execute("SELECT count(*) FROM approval_cases WHERE state = 'PENDING_REVIEW' AND expires_at <= ?", (soon,)).fetchone()[0]
    proposals = conn_ctl.execute("SELECT count(*) FROM approval_cases WHERE case_type = 'REMINDER_PROPOSAL' AND state = 'APPROVED'").fetchone()[0]
    return {'expiring_within_24h': expiring, 'approved_reminder_proposals': proposals, 'sent': 0}


def _recovery(conn_ctl, conn_data, root, job, now, run_id) -> dict:
    return {'imports': connect.recover_imports(conn_data, conn_ctl), 'effects': approvals.recover_effects(conn_ctl, conn_data, now)}


HANDLERS = {'SOURCE_REFRESH': _source_refresh, 'APPROVAL_MAINTENANCE': _approval_maintenance, 'AUTOMATION_PROCESSING': _automation,
            'DAILY_BRIEFING': _daily, 'WEEKLY_REPORT': _weekly, 'REMINDER_CHECK': _reminders, 'IMPORT_RECOVERY': _recovery}


def generated(conn_ctl, project_id: str, limit: int = 20) -> list[dict]:
    return [dict(zip(('report_type', 'role', 'generated_at'), r)) for r in conn_ctl.execute(
        'SELECT report_type, role, generated_at FROM generated_reports WHERE project_id = ? ORDER BY id DESC LIMIT ?', (project_id, limit))]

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
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import approvals, automation_runtime, connect, control, maintenance, reports, source_io, store

WARSAW = ZoneInfo('Europe/Warsaw')
JOB_TYPES = {'SOURCE_REFRESH': 'Odświeżanie źródeł', 'APPROVAL_MAINTENANCE': 'Utrzymanie spraw', 'AUTOMATION_PROCESSING': 'Przetwarzanie reguł',
             'DAILY_BRIEFING': 'Raport dzienny', 'WEEKLY_REPORT': 'Raport tygodniowy', 'REMINDER_CHECK': 'Kontrola przypomnień',
             'IMPORT_RECOVERY': 'Odzyskiwanie importów i decyzji', 'MAIL_SYNC': 'Synchronizacja poczty (tylko odczyt) i retencja treści'}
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
    upsert_job(conn_ctl, 'MAIL_SYNC', 'MAIL_SYNC', None, 'INTERVAL', {'minutes': 10}, None, now)


JOB_COLUMNS = ('id', 'job_key', 'job_type', 'project_id', 'schedule_kind', 'schedule_json', 'params_json', 'enabled', 'status', 'next_run_at',
               'attempts', 'max_attempts', 'timeout_s', 'last_result', 'last_error', 'last_run_at', 'lease_until', 'lease_owner', 'fence')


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

WORKER_ID = 'w-' + uuid.uuid4().hex[:12]  # unique identity of this process as a scheduler worker


class JobCancelled(Exception):
    """Cooperative cancellation: time limit reached or kill switch turned on during the run."""


class StaleWorker(Exception):
    """The lease was taken over (fencing token changed): this worker must stop writing."""


class RunContext:
    """Given to every handler. `check()` is called between units of work: it enforces the time limit COOPERATIVELY
    (a single unit — e.g. reading one workbook — is not interrupted), renews the lease, verifies the fencing token
    and re-checks the kill switch. This is not a hard timeout; the documentation says so."""

    def __init__(self, conn_ctl, job: dict, fence: int, owner: str, run_id: int, execution_key: str, now_real: datetime,
                 lease_seconds: int, clock=time.monotonic):
        self.conn_ctl, self.job, self.fence, self.owner = conn_ctl, job, fence, owner
        self.run_id, self.execution_key, self.now_real = run_id, execution_key, now_real
        self.lease_seconds, self.clock = lease_seconds, clock
        self.started = clock()
        self.deadline = self.started + job['timeout_s']

    def check(self) -> None:
        elapsed = self.clock() - self.started
        if self.clock() > self.deadline:
            raise JobCancelled('przekroczony limit czasu (anulowanie kooperacyjne)')
        if settings(self.conn_ctl)['kill_switch']:
            raise JobCancelled('kill switch włączony w trakcie wykonania')
        lease = _stamp(self.now_real + timedelta(seconds=elapsed + self.lease_seconds))
        with control._tx(self.conn_ctl):
            if self.conn_ctl.execute("UPDATE jobs SET lease_until = ? WHERE id = ? AND fence = ? AND lease_owner = ? AND status = 'RUNNING'",
                                     (lease, self.job['id'], self.fence, self.owner)).rowcount != 1:
                raise StaleWorker('dzierżawa przejęta przez innego workera')


def recover_abandoned(conn_ctl, now_real: datetime) -> int:
    """After a crash or restart: runs left RUNNING with an expired lease become ABANDONED; the job returns to IDLE with
    the same logical execution (same slot), so the retry is a new ATTEMPT of the same execution. The next claim
    increments the fencing token, so a late write of the old worker is rejected."""
    stamp = _stamp(now_real)
    rows = conn_ctl.execute("SELECT id FROM jobs WHERE status = 'RUNNING' AND lease_until < ?", (stamp,)).fetchall()
    with control._tx(conn_ctl):
        for (jid,) in rows:
            conn_ctl.execute("UPDATE job_runs SET outcome = 'ABANDONED', finished_at = ?, error = 'przerwane (restart lub awaria workera)' "
                             "WHERE job_id = ? AND outcome = 'RUNNING'", (stamp, jid))
            conn_ctl.execute("UPDATE jobs SET status = 'IDLE', lease_until = NULL, lease_owner = NULL, attempts = attempts + 1 WHERE id = ?", (jid,))
    return len(rows)


def tick(conn_ctl, conn_data, root, *, now_real: datetime, now_business: datetime, owner: str = WORKER_ID) -> dict:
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
        if outcome in ('BUSY', 'KILLED', 'NOT_DUE'):
            report['busy'] += 1
        else:
            report['ran'].append(outcome)
    return report


def run_job(conn_ctl, conn_data, root, job_id: int, trigger: str, *, now_real: datetime, now_business: datetime, owner: str = WORKER_ID,
            actor: dict | None = None) -> str:
    """Claim (lease + fencing token, conditions re-checked inside the transaction) -> run the handler with a RunContext
    -> finish only if this worker still holds the fencing token. Manual and automatic runs share the same claim."""
    if settings(conn_ctl)['kill_switch']:
        return 'KILLED'  # the global kill switch stops every execution, also "run now"
    cfg = settings(conn_ctl)
    stamp = _stamp(now_real)
    with control._tx(conn_ctl):
        job = _job(conn_ctl, job_id)
        if settings(conn_ctl)['kill_switch']:
            return 'KILLED'
        busy = job['status'] == 'RUNNING' and (job['lease_until'] or '') >= stamp
        if busy:
            return 'BUSY'
        if trigger == 'SCHEDULE' and not (job['enabled'] and job['status'] == 'IDLE' and job['next_run_at'] and job['next_run_at'] <= stamp):
            return 'NOT_DUE'  # disabled, failed or rescheduled meanwhile
        fence = job['fence'] + 1
        conn_ctl.execute("UPDATE jobs SET status = 'RUNNING', lease_until = ?, lease_owner = ?, fence = ? WHERE id = ? AND fence = ?",
                         (_stamp(now_real + timedelta(seconds=cfg['lease_seconds'])), owner, fence, job_id, job['fence']))
        slot = job['next_run_at'] if trigger == 'SCHEDULE' else f'manual:{stamp}'
        execution_key = f"{job['job_key']}:{slot}"
        if conn_ctl.execute("SELECT 1 FROM job_runs WHERE execution_key = ? AND outcome IN ('OK', 'PARTIAL')", (execution_key,)).fetchone():
            conn_ctl.execute("UPDATE jobs SET status = 'IDLE', lease_until = NULL, lease_owner = NULL, attempts = 0, next_run_at = ? "
                             'WHERE id = ? AND fence = ?', (_advance(job, now_real) if trigger == 'SCHEDULE' else job['next_run_at'], job_id, fence))
            return 'SKIPPED'  # this logical execution already completed (crash after the effects, before the job update)
        attempt = conn_ctl.execute('SELECT count(*) FROM job_runs WHERE execution_key = ?', (execution_key,)).fetchone()[0] + 1
        run_id = conn_ctl.execute("INSERT INTO job_runs (job_id, execution_key, attempt, run_key, fence, worker, trigger, started_at, outcome) "
                                  "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'RUNNING')",
                                  (job_id, execution_key, attempt, f'{execution_key}#{attempt}', fence, owner, trigger, stamp)).lastrowid
        if actor:
            control.audit(conn_ctl, actor, 'SCHEDULER_JOB_RUN_NOW', project_id=job['project_id'], target=job['job_key'])
    ctx = RunContext(conn_ctl, job, fence, owner, run_id, execution_key, now_real, cfg['lease_seconds'])
    try:
        ctx.check()
        result = HANDLERS[job['job_type']](conn_ctl, conn_data, root, job, now_business, ctx)
        units, failed = result.get('units', 0), result.get('failed', 0)
        outcome = 'FAILED' if units and failed == units else 'PARTIAL' if failed else 'OK'
        error = f'nieudane jednostki: {failed}/{units}' if failed else ''
    except StaleWorker as exc:
        _finish_stale(conn_ctl, run_id, now_real, str(exc))
        return 'STALE'
    except JobCancelled as exc:
        result, outcome, error = {}, 'TIMEOUT' if 'limit' in str(exc) else 'CANCELLED', str(exc)
    except Exception as exc:  # recorded, retried with backoff
        result, outcome = {}, 'FAILED'
        error = type(exc).__name__ + (f': {exc}' if isinstance(exc, (SchedulerError, approvals.ApprovalError, store.StoreError)) else '')
    return _finish(conn_ctl, job, fence, run_id, trigger, outcome, result, error, now_real)


def _finish_stale(conn_ctl, run_id: int, now_real: datetime, error: str) -> None:
    with control._tx(conn_ctl):
        conn_ctl.execute("UPDATE job_runs SET outcome = 'STALE', finished_at = ?, error = ? WHERE id = ? AND outcome = 'RUNNING'",
                         (_stamp(now_real), error[:300], run_id))


def _finish(conn_ctl, job: dict, fence: int, run_id: int, trigger: str, outcome: str, result: dict, error: str, now_real: datetime) -> str:
    stamp = _stamp(now_real)
    with control._tx(conn_ctl):
        ok = outcome in ('OK', 'PARTIAL')
        if ok:
            changed = conn_ctl.execute("UPDATE jobs SET status = 'IDLE', attempts = 0, last_result = ?, last_error = ?, last_run_at = ?, "
                                       'lease_until = NULL, lease_owner = NULL, next_run_at = ? WHERE id = ? AND fence = ?',
                                       (_summary(result), error[:300], stamp, _advance(job, now_real) if trigger == 'SCHEDULE' else job['next_run_at'],
                                        job['id'], fence)).rowcount
        else:
            attempts = job['attempts'] + 1
            exhausted = attempts >= job['max_attempts']
            retry = None if exhausted else _stamp(now_real + timedelta(minutes=min(2 ** attempts, MAX_BACKOFF_MINUTES)))
            changed = conn_ctl.execute('UPDATE jobs SET status = ?, attempts = ?, last_error = ?, last_run_at = ?, lease_until = NULL, '
                                       'lease_owner = NULL, next_run_at = ? WHERE id = ? AND fence = ?',
                                       ('FAILED' if exhausted else 'IDLE', attempts, error[:300], stamp, retry, job['id'], fence)).rowcount
        if changed != 1:  # fencing: a newer worker owns the job; never overwrite its state
            conn_ctl.execute("UPDATE job_runs SET outcome = 'STALE', finished_at = ?, error = 'zapis odrzucony (nieaktualny token)' WHERE id = ?",
                             (stamp, run_id))
            return 'STALE'
        conn_ctl.execute('UPDATE job_runs SET outcome = ?, finished_at = ?, result_json = ?, error = ? WHERE id = ?',
                         (outcome, stamp, json.dumps(result, ensure_ascii=False, default=str), error[:300], run_id))
    return outcome


def _advance(job: dict, now_real: datetime) -> str | None:
    nxt = next_run(job['schedule_kind'], job['schedule'], now_real)
    return _stamp(nxt) if nxt else None


def _summary(result: dict) -> str:
    return ', '.join(f'{k}: {v}' for k, v in result.items() if not isinstance(v, (dict, list)))[:300]


# --- handlers: internal functions only; ctx.check() between units ----------------------------------------------------

def _entries(conn_ctl, job: dict) -> list[dict]:
    return [e for e in control.registry(conn_ctl) if job['project_id'] in (None, e['project_id'])]


def _source_refresh(conn_ctl, conn_data, root, job, now, ctx) -> dict:
    as_of = reports.warsaw(now).date()
    out = {'units': 0, 'failed': 0, 'outcomes': []}
    for entry in _entries(conn_ctl, job):
        pid = entry['project_id']
        ctx.check()
        main = next((s for s in control.sources(conn_ctl, pid) if s['is_primary'] and s['active']), None)
        if main is not None and not source_io.due(conn_ctl, main, now):
            r = {'outcome': 'SKIPPED'}  # Retry-After / refresh interval of the primary source (real clock)
        else:
            r = source_io.refresh_primary(conn_ctl, conn_data, root, main, as_of, now, entry) if main else                 store.ingest_project(conn_data, root, pid, as_of, now)
        out['units'] += 1
        out['failed'] += r['outcome'] == 'FAILED'
        out['outcomes'].append(f"{pid}: {r['outcome']}{' (' + r['error_code'] + ')' if r.get('error_code') else ''}")
        for src in control.sources(conn_ctl, pid):
            if not src['is_primary'] and src['active'] and src['monitored'] and src['config'] and source_io.due(conn_ctl, src, now):
                ctx.check()
                r = source_io.refresh(conn_ctl, conn_data, root, src, as_of, now, entry.get('workflow'), entry)
                out['units'] += 1
                out['failed'] += r['outcome'] == 'FAILED'
                out['outcomes'].append(f"{src['source_id']}: {r['outcome']}{' (' + r['error_code'] + ')' if r.get('error_code') else ''}")
        connect.detect_consolidated(conn_data, entry, now)
        maintenance.run_once(conn_ctl, conn_data, now, {pid})
    return out


def _approval_maintenance(conn_ctl, conn_data, root, job, now, ctx) -> dict:
    ctx.check()
    r = maintenance.run_once(conn_ctl, conn_data, now, {job['project_id']} if job['project_id'] else None)
    return {k: v for k, v in r.items() if k != 'projects'}


def _automation(conn_ctl, conn_data, root, job, now, ctx) -> dict:
    ctx.check()
    r = automation_runtime.process(conn_ctl, conn_data, now, {job['project_id']} if job['project_id'] else None)
    return {k: v for k, v in r.items() if k != 'projects'}


def _save_report(conn_ctl, ctx, pid, rtype, role, content, now) -> bool:
    """Idempotent per logical execution: a retry after a crash never stores the same report twice."""
    return conn_ctl.execute('INSERT INTO generated_reports (job_run_id, execution_key, project_id, report_type, role, generated_at, content_json) '
                            'VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING',
                            (ctx.run_id, ctx.execution_key, pid, rtype, role, _stamp(now), json.dumps(content, ensure_ascii=False, default=str))
                            ).rowcount == 1


def _daily(conn_ctl, conn_data, root, job, now, ctx) -> dict:
    made = 0
    for entry in _entries(conn_ctl, job):
        pid = entry['project_id']
        if job['params'].get('audience') == 'staff':
            targets = [('department', r) for r in sorted({r for r in (entry.get('workflow') or {}).get('departments', {}).values() if r != 'PROJECT_MANAGER'})]
        else:
            targets = [('daily', None)]
        for rtype, role in targets:
            ctx.check()
            made += _save_report(conn_ctl, ctx, pid, rtype, role, reports.build(conn_data, root, pid, rtype, now, role=role), now)
    return {'reports': made}


def _weekly(conn_ctl, conn_data, root, job, now, ctx) -> dict:
    made = 0
    for entry in _entries(conn_ctl, job):
        ctx.check()
        made += _save_report(conn_ctl, ctx, entry['project_id'], 'weekly', None, reports.build(conn_data, root, entry['project_id'], 'weekly', now), now)
    return {'reports': made}


def _reminders(conn_ctl, conn_data, root, job, now, ctx) -> dict:
    from . import reminders
    out = {'created': 0, 'muted': 0, 'sent': 0}
    for entry in _entries(conn_ctl, job):
        ctx.check()
        r = reminders.run(conn_ctl, conn_data, entry, now)
        out['created'] += r['created']
        out['muted'] += r['muted']
    return out


def _mail_sync(conn_ctl, conn_data, root, job, now, ctx) -> dict:
    """ETAP E: read-only mail sync + content retention. A failed sync is a FAILED unit (the cursor is not advanced)."""
    from . import mailcenter
    ctx.check()
    if not mailcenter.settings(conn_ctl)['enabled']:
        return {'units': 0, 'failed': 0, 'skipped': 'poczta wyłączona'}
    r = mailcenter.sync(conn_ctl, now)
    return {'units': 1, 'failed': int(r['outcome'] == 'FAILED'), **{k: v for k, v in r.items() if k != 'outcome'}}


def _recovery(conn_ctl, conn_data, root, job, now, ctx) -> dict:
    ctx.check()
    return {'imports': connect.recover_imports(conn_data, conn_ctl), 'effects': approvals.recover_effects(conn_ctl, conn_data, now)}


HANDLERS = {'SOURCE_REFRESH': _source_refresh, 'APPROVAL_MAINTENANCE': _approval_maintenance, 'AUTOMATION_PROCESSING': _automation,
            'DAILY_BRIEFING': _daily, 'WEEKLY_REPORT': _weekly, 'REMINDER_CHECK': _reminders, 'IMPORT_RECOVERY': _recovery, 'MAIL_SYNC': _mail_sync}


def generated(conn_ctl, project_id: str, limit: int = 20) -> list[dict]:
    return [dict(zip(('report_type', 'role', 'generated_at'), r)) for r in conn_ctl.execute(
        'SELECT report_type, role, generated_at FROM generated_reports WHERE project_id = ? ORDER BY id DESC LIMIT ?', (project_id, limit))]

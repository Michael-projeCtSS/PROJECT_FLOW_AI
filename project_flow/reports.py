"""P03 deterministic reporting & project control. No LLM, mail, network or paid services.

Times: UTC in the database, Europe/Warsaw for presentation (EU summer-time rule implemented here, no tzdata
dependency); the clock is always injected. Only the current, available snapshot is used — otherwise every
section is UNKNOWN (None). No progress percentages or estimates are produced; missing data is UNKNOWN.
Run: python -m project_flow.reports --root fixtures --db runtime/project_flow.sqlite --project DEMO-C --type daily
"""
from __future__ import annotations

import argparse
import html
import json
import sqlite3
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo

from . import model
from .core import registered
from .store import StoreError, connect, current_public_facts, state_of_activation
from .workflow import ROLES

UNKNOWN = 'UNKNOWN'
TIMEZONE = 'Europe/Warsaw'
ZONE = ZoneInfo(TIMEZONE)  # tzdata package on Windows (requirements.lock.txt)
DEFAULT_THRESHOLDS = {'handoff_ack_days': 1, 'decision_days': 2, 'risk_horizon_days': 7, 'source_max_age_days': 0}
TITLES = {'daily': 'Raport dzienny kierownika projektu', 'department': 'Raport działu',
          'weekly': 'Raport tygodniowy projektu', 'analytics': 'Analityka przepływu informacji',
          'external': 'Status projektu (raport zewnętrzny)'}
SECTIONS = {
    'daily': ('overdue', 'due_today', 'no_due_date', 'blocked', 'at_risk_dependencies', 'unconfirmed_handoffs',
              'new_document_revisions', 'material_shortages', 'decisions_required'),
    'department': ('tasks_to_do', 'news_from_other_departments', 'pending_handoffs_to_accept', 'awaited_by_others',
                   'startable', 'blocked_or_waiting', 'schedule_and_responsibility_changes'),
    'weekly': ('completed_tasks', 'new_tasks', 'project_changes', 'main_issues', 'open_decisions', 'next_week_risks',
               'handoff_delays'),
    'analytics': ('handoff_time_to_accept_days', 'unconfirmed_handoffs', 'rejected_handoffs', 'open_blocks',
                  'block_durations', 'changes_per_department', 'wait_time_between_departments'),
}
SECTION_TITLES = {
    'extra_tasks': 'Zadania dodatkowe (aplikacja)',  # Sprint 09: tasks created in the app (docs/EXTRA_TASKS.md)
    'overdue': 'Zadania opóźnione', 'due_today': 'Termin dzisiaj', 'no_due_date': 'Bez określonego terminu',
    'blocked': 'Zadania zablokowane', 'at_risk_dependencies': 'Zagrożone zależności',
    'unconfirmed_handoffs': 'Niepotwierdzone przekazania', 'new_document_revisions': 'Nowe rewizje dokumentacji',
    'material_shortages': 'Braki i ryzyka materiałowe', 'decisions_required': 'Decyzje do podjęcia',
    'tasks_to_do': 'Zadania do wykonania', 'news_from_other_departments': 'Nowe informacje od innych działów',
    'pending_handoffs_to_accept': 'Przekazania oczekujące na potwierdzenie',
    'awaited_by_others': 'Na co czekają inne działy', 'startable': 'Zadania możliwe do rozpoczęcia',
    'blocked_or_waiting': 'Zadania zablokowane lub oczekujące (przyczyna)',
    'schedule_and_responsibility_changes': 'Zmiany terminów i odpowiedzialności',
    'completed_tasks': 'Zakończone zadania', 'new_tasks': 'Nowe zadania', 'project_changes': 'Zmiany projektowe',
    'main_issues': 'Najważniejsze problemy', 'open_decisions': 'Otwarte decyzje',
    'next_week_risks': 'Zagrożenia kolejnego tygodnia', 'handoff_delays': 'Opóźnienia w przekazywaniu informacji',
    'handoff_time_to_accept_days': 'Czas od przekazania do akceptacji [dni]', 'rejected_handoffs': 'Odrzucone przekazania',
    'open_blocks': 'Otwarte blokady', 'block_durations': 'Czas trwania blokad [h]',
    'changes_per_department': 'Zmiany wg działów (7 dni)', 'wait_time_between_departments': 'Oczekiwanie między działami [dni]',
}
DATE_ORDER = {'OVERDUE': 0, 'TODAY': 1, 'FUTURE': 2, 'UNKNOWN': 3}


# --- time ---

def warsaw(moment: datetime) -> datetime:
    """Presentation time in Europe/Warsaw (standard zoneinfo)."""
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError('clock must be timezone-aware')
    return moment.astimezone(ZONE)


def _utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _parse_utc(stamp: str) -> datetime:
    return datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)


def _local(stamp: str) -> str:
    return warsaw(_parse_utc(stamp)).strftime('%Y-%m-%d %H:%M')


def _day_start_utc(day: date) -> str:
    return _utc(datetime.combine(day, time(0), ZONE))


def date_class(due: str | None, today: date) -> str:
    if not due:
        return UNKNOWN
    d = date.fromisoformat(due)
    return 'OVERDUE' if d < today else 'TODAY' if d == today else 'FUTURE'


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


# --- context ---

class _Ctx:
    def __init__(self, conn: sqlite3.Connection, project_id: str, state: dict, today: date, now: datetime,
                 thresholds: dict, departments: list[str] | None, role: str | None):
        self.conn, self.project_id, self.state, self.today, self.now = conn, project_id, state, today, now
        self.t, self.depts, self.role = thresholds, set(departments or ()), role
        self._history: dict[int, dict] = {}

    def of(self, kind: str) -> dict[str, dict[str, str]]:
        return {k: f for (kd, k), f in self.state.items() if kd == kind}

    def task(self, tid: str) -> dict[str, Any]:
        t = self.state.get(('Task', tid), {})
        r = self.state.get(('Readiness', tid), {})
        return {'task_id': tid, 'title': t.get('title', ''), 'department': t.get('department', ''),
                'status': t.get('status', ''), 'due_date': t.get('due_date') or None,
                'date_class': date_class(t.get('due_date'), self.today), 'readiness': r.get('readiness', UNKNOWN),
                'waiting_on': r.get('waiting_on') or None}

    def open_tasks(self, departments: set[str] | None = None) -> list[dict]:
        items = [self.task(tid) for tid, t in self.of('Task').items()
                 if t.get('status') != 'DONE' and (departments is None or t.get('department') in departments)]
        return sorted(items, key=lambda i: (DATE_ORDER[i['date_class']], i['due_date'] or '', i['task_id']))

    def handoff(self, hid: str, h: dict) -> dict[str, Any]:
        doc = self.state.get(('Document', h.get('doc_id', '')), {})
        age = _days(h['handed_over_at'], self.today.isoformat()) if h.get('handed_over_at') else UNKNOWN
        return {'handoff_id': hid, 'status': h['status'], 'from_department': h['from_department'],
                'to_department': h['to_department'], 'source_task_id': h['source_task_id'],
                'doc_id': h.get('doc_id') or None, 'revision': h.get('revision') or None,
                'document_locator': doc.get('locator') or None, 'handed_over_at': h.get('handed_over_at') or None,
                'due_date': h.get('due_date') or None, 'age_days': age,
                'escalated': isinstance(age, int) and age >= self.t['handoff_ack_days'],
                'reject_reason': h.get('reject_reason') or None}

    def handoffs(self, statuses: tuple[str, ...], **match: str) -> list[dict]:
        return [self.handoff(hid, h) for hid, h in sorted(self.of('HandoffState').items())
                if h['status'] in statuses and all(h.get(k) in v for k, v in match.items())]

    def events(self, start_day: date, types: tuple[str, ...] | None = None) -> list[dict]:
        rows = self.conn.execute(
            'SELECT event_type, entity_kind, entity_key, field, old_value, new_value, created_at, activation_id FROM change_events '
            'WHERE project_id = ? AND created_at >= ? AND created_at <= ? ORDER BY id',
            (self.project_id, _day_start_utc(start_day), _utc(self.now))).fetchall()
        keys = ('event_type', 'entity_kind', 'entity_key', 'field', 'old', 'new', 'created_at', 'activation_id')
        return [dict(zip(keys, r)) for r in rows if types is None or r[0] in types]

    def task_at(self, event: dict) -> dict[str, Any]:
        """Task attributes as recorded in the snapshot of the event's activation (not today's values)."""
        if not event.get('activation_id'):
            return {'task_id': event['entity_key'], 'title': UNKNOWN, 'department': UNKNOWN, 'status': UNKNOWN}
        if event['activation_id'] not in self._history:
            self._history[event['activation_id']] = state_of_activation(self.conn, event['activation_id'])
        t = self._history[event['activation_id']].get(('Task', event['entity_key']), {})
        return {'task_id': event['entity_key'], 'title': t.get('title', UNKNOWN), 'department': t.get('department', UNKNOWN),
                'status': t.get('status', UNKNOWN), 'due_date': t.get('due_date') or None}

    def decisions(self) -> list[dict]:
        items = [{'id': cid, 'kind': 'CHANGE_PROPOSED', 'title': c.get('title', ''), 'department': c.get('department', ''),
                  'affected_task_ids': c.get('affected_task_ids') or None}
                 for cid, c in sorted(self.of('Change').items()) if c.get('status') == 'PROPOSED']
        items += [{'id': h['handoff_id'], 'kind': 'HANDOFF_REJECTED', 'title': h['reject_reason'],
                   'department': h['from_department']} for h in self.handoffs(('REJECTED',))]
        return items


def _event_department(ev: dict, ctx: _Ctx) -> str:
    kind, key = ev['entity_kind'], ev['entity_key']
    if kind in ('Task', 'Readiness', 'TaskPlan'):
        return ctx.state.get(('Task', key), {}).get('department') or UNKNOWN
    if kind in ('Handoff', 'HandoffState'):
        return ctx.state.get((kind, key), {}).get('from_department') or UNKNOWN
    if kind in ('Document', 'Material', 'Change', 'Equipment', 'IOPoint', 'Commissioning'):  # Sprint 09: mapped records too
        return ctx.state.get((kind, key), {}).get('department') or UNKNOWN
    if kind == 'Dependency':
        task_id = ctx.state.get((kind, key), {}).get('task_id', '')
        return ctx.state.get(('Task', task_id), {}).get('department') or UNKNOWN
    return UNKNOWN


# --- report builders ---

def _daily(c: _Ctx) -> dict:
    open_tasks = c.open_tasks()
    findings = [{'task_id': f.get('task_id', ''), 'finding': f['code'], 'depends_on': f.get('depends_on')}
                for f in c.of('Finding').values() if f['code'] in ('DEPENDENCY_CYCLE', 'MISSING_DEPENDENCY')]
    docs = c.of('Document')
    revisions = [{'doc_id': e['entity_key'], 'revision': e['new'], 'previous_revision': e['old'] or None,
                  'title': docs.get(e['entity_key'], {}).get('title', ''),
                  'department': docs.get(e['entity_key'], {}).get('department', ''),
                  'document_locator': docs.get(e['entity_key'], {}).get('locator') or None,
                  'recorded_at_local': _local(e['created_at'])}
                 for e in c.events(c.today, ('DOCUMENT_REVISION_APPROVED',))]
    return {
        'overdue': [t for t in open_tasks if t['date_class'] == 'OVERDUE'],
        'due_today': [t for t in open_tasks if t['date_class'] == 'TODAY'],
        'no_due_date': [t for t in open_tasks if t['date_class'] == UNKNOWN],
        'blocked': [t for t in open_tasks if t['status'] == 'BLOCKED' or t['readiness'] == 'BLOCKED'],
        'at_risk_dependencies': [t for t in open_tasks if t['readiness'] == 'AT_RISK'] + sorted(findings, key=str),
        'unconfirmed_handoffs': c.handoffs(('READY',)),
        'new_document_revisions': revisions,
        'material_shortages': _materials(c),
        'decisions_required': c.decisions() + _routing_issues(c),
    }


def _materials(c: _Ctx) -> list[dict]:
    return material_risks(c.of('Material'), c.of('Task'), c.today)


def material_risks(materials: dict[str, dict], tasks: dict[str, dict], today: date) -> list[dict]:
    """Material risks over the given records only. A caller with a department scope passes the ACL projection
    (acl.filter_state), so no risk can be derived from a record the scope may not see (PF-001)."""
    items = []
    for mid, m in sorted(materials.items()):
        if m.get('status') == 'DELIVERED':
            continue
        due, eta = (tasks.get(m.get('task_id') or '') or {}).get('due_date') or '', m.get('eta') or ''
        reasons = (['SHORTAGE'] if m.get('status') == 'SHORTAGE' else []) + \
            (['ETA_PASSED'] if eta and eta < today.isoformat() else []) + \
            (['ETA_AFTER_TASK_DUE'] if eta and due and eta > due else []) + (['ETA_UNKNOWN'] if not eta else [])
        if reasons:
            items.append({'material_id': mid, 'task_id': m.get('task_id'), 'description': m.get('description', ''),
                          'department': m.get('department', ''), 'status': m.get('status'), 'eta': eta or None,
                          'reasons': reasons})
    return items


def _routing_issues(c: _Ctx) -> list[dict]:
    rows = c.conn.execute("SELECT DISTINCT event_type, source_json FROM notifications WHERE project_id = ? "
                          "AND event_type LIKE 'ROUTING_%' AND created_at >= ? AND created_at <= ? ORDER BY id",
                          (c.project_id, _day_start_utc(c.today), _utc(c.now))).fetchall()
    return [{'id': f"{json.loads(s)['entity_kind']}:{json.loads(s)['entity_key']}", 'kind': t,
             'title': json.loads(s).get('detail') or None} for t, s in rows]


def _department(c: _Ctx) -> dict:
    rows = c.conn.execute('SELECT event_type, source_json, created_at FROM notifications WHERE project_id = ? '
                          'AND recipient_role = ? AND created_at >= ? AND created_at <= ? ORDER BY id',
                          (c.project_id, c.role, _day_start_utc(c.today), _utc(c.now))).fetchall()
    news = []
    for event_type, source, created in rows:
        s = json.loads(source)
        news.append({'event_type': event_type, 'entity_kind': s['entity_kind'], 'entity_key': s['entity_key'],
                     'old': s.get('old') or None, 'new': s.get('new') or None,
                     'document_locator': s.get('document_locator'), 'at_local': _local(created)})
    mine = c.open_tasks(c.depts)
    changes = []
    for e in c.events(c.today, ('TASK_DUE_DATE_CHANGED', 'TASK_OWNER_CHANGED', 'TASK_DEPARTMENT_CHANGED')):
        dept = c.state.get(('Task', e['entity_key']), {}).get('department')
        if dept in c.depts or {e['old'], e['new']} & c.depts:
            changes.append({'task_id': e['entity_key'], 'event_type': e['event_type'], 'old': e['old'] or None,
                            'new': e['new'] or None, 'at_local': _local(e['created_at'])})
    return {
        'tasks_to_do': mine,
        'news_from_other_departments': news,
        'pending_handoffs_to_accept': c.handoffs(('READY',), to_department=c.depts),
        'awaited_by_others': c.handoffs(('PENDING', 'READY', 'REJECTED'), from_department=c.depts),
        'startable': [t for t in mine if t['status'] == 'TODO' and t['readiness'] == 'READY'],
        'blocked_or_waiting': [t for t in mine if t['status'] == 'BLOCKED' or t['readiness'] in ('BLOCKED', 'WAITING', 'AT_RISK')],
        'schedule_and_responsibility_changes': changes,
    }


def _weekly(c: _Ctx) -> dict:
    start = c.today - timedelta(days=6)
    open_tasks = c.open_tasks()
    horizon = (c.today + timedelta(days=c.t['risk_horizon_days'])).isoformat()
    done = [{**c.task_at(e), 'completed_at_local': _local(e['created_at'])}
            for e in c.events(start, ('TASK_STATUS_CHANGED',)) if e['new'] == 'DONE']
    issues = [{'kind': 'OVERDUE', 'id': t['task_id'], 'detail': t['due_date']} for t in open_tasks if t['date_class'] == 'OVERDUE']
    issues += [{'kind': 'BLOCKED', 'id': t['task_id'], 'detail': t['waiting_on']} for t in open_tasks
               if t['status'] == 'BLOCKED' or t['readiness'] == 'BLOCKED']
    issues += [{'kind': f['code'], 'id': f.get('task_id') or f.get('handoff_id'), 'detail': f.get('depends_on')}
               for _, f in sorted(c.of('Finding').items())]
    issues += [{'kind': 'SOURCE_UNAVAILABLE', 'id': e['entity_key'], 'detail': e['new'] or None}
               for e in c.events(start, ('SOURCE_UNAVAILABLE',))]
    return {
        'completed_tasks': done,
        'new_tasks': [{**c.task_at(e), 'added_at_local': _local(e['created_at'])}
                      for e in c.events(start, ('TASK_ADDED',))],
        'project_changes': [{'change_id': cid, 'title': ch.get('title', ''), 'department': ch.get('department', ''),
                             'status': ch.get('status'), 'affected_task_ids': ch.get('affected_task_ids') or None}
                            for cid, ch in sorted(c.of('Change').items())],
        'main_issues': issues,
        'open_decisions': c.decisions(),
        'next_week_risks': [t for t in open_tasks if t['readiness'] in ('AT_RISK', 'BLOCKED')
                            or (t['due_date'] and t['due_date'] <= horizon and t['readiness'] != 'READY')],
        'handoff_delays': c.handoffs(('READY', 'REJECTED')),
    }


def _analytics(c: _Ctx) -> dict:
    hs = sorted(c.of('HandoffState').items())
    accepted = [{'handoff_id': hid, 'days': _days(h['handed_over_at'], h['decided_at'])} for hid, h in hs
                if h['status'] == 'ACCEPTED' and h.get('handed_over_at') and h.get('decided_at')]
    days = [a['days'] for a in accepted]
    tasks = c.of('Task')
    blocked = sorted(tid for tid, t in tasks.items() if t.get('status') != 'DONE'
                     and (t.get('status') == 'BLOCKED' or c.state.get(('Readiness', tid), {}).get('readiness') == 'BLOCKED'))
    durations = []
    for tid in sorted(t for t, f in tasks.items() if f.get('status') == 'BLOCKED'):
        last = c.conn.execute("SELECT new_value, created_at FROM change_events WHERE project_id = ? AND entity_kind = 'Task' "
                              "AND entity_key = ? AND event_type = 'TASK_STATUS_CHANGED' AND created_at <= ? "
                              "ORDER BY id DESC LIMIT 1", (c.project_id, tid, _utc(c.now))).fetchone()
        hours = round((c.now - _parse_utc(last[1])).total_seconds() / 3600, 1) if last and last[0] == 'BLOCKED' else UNKNOWN
        hours = UNKNOWN if hours != UNKNOWN and hours < 0 else hours
        durations.append({'task_id': tid, 'hours': hours})
    pairs: dict[str, dict[str, list[int]]] = {}
    for _, h in hs:
        pair = pairs.setdefault(f"{h['from_department']} -> {h['to_department']}", {'accepted_days': [], 'open_waits_days': []})
        if h['status'] == 'ACCEPTED' and h.get('handed_over_at') and h.get('decided_at'):
            pair['accepted_days'].append(_days(h['handed_over_at'], h['decided_at']))
        elif h['status'] == 'READY' and h.get('handed_over_at'):
            pair['open_waits_days'].append(_days(h['handed_over_at'], c.today.isoformat()))
    counts = Counter(_event_department(e, c) for e in c.events(c.today - timedelta(days=6))
                     if e['entity_kind'] not in ('Snapshot', 'Source', 'Finding'))
    return {
        'handoff_time_to_accept_days': {'count': len(days), 'min': min(days), 'max': max(days),
                                        'mean': round(sum(days) / len(days), 2), 'items': accepted} if days else UNKNOWN,
        'unconfirmed_handoffs': sum(1 for _, h in hs if h['status'] == 'READY'),
        'rejected_handoffs': sum(1 for _, h in hs if h['status'] == 'REJECTED'),
        'open_blocks': len(blocked),
        'block_durations': durations,
        'changes_per_department': dict(sorted(counts.items())),
        'wait_time_between_departments': {k: {kk: sorted(vv) for kk, vv in v.items()} for k, v in sorted(pairs.items())},
    }


BUILDERS = {'daily': _daily, 'department': _department, 'weekly': _weekly, 'analytics': _analytics}


def _external(conn: sqlite3.Connection, project: dict, today: date) -> dict:
    """Customer-facing: only approved public facts of the current snapshot validated for today."""
    try:
        _, _, facts = current_public_facts(conn, project['project_id'], project['workbook'], today)
    except StoreError as exc:
        return {'status': 'UNAVAILABLE', 'reason': exc.code, 'facts': []}
    # No internal identifiers, file paths, hashes, locators or thresholds leave the organisation.
    return {'status': 'AVAILABLE', 'data_as_of': today.isoformat(),
            'facts': [{'summary': f.summary, 'status': f.status, 'approved_due_date': f.due} for f in facts]}


def _thresholds(cfg: dict, override: dict | None) -> dict:
    t = {**DEFAULT_THRESHOLDS, **cfg.get('reporting', {}), **(override or {})}
    if set(t) != set(DEFAULT_THRESHOLDS) or any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in t.values()):
        raise ValueError('REPORTING_THRESHOLDS_INVALID')
    return t


_source = model.source_status  # one definition of source freshness (project_flow/model.py)


REASONS = {'UNAVAILABLE': 'SOURCE_UNAVAILABLE', 'STALE': 'SOURCE_STALE', 'NOT_INGESTED': 'SOURCE_NOT_INGESTED'}


def _section_status(value: Any) -> str:
    if value == UNKNOWN:
        return 'NO_DATA'
    return 'EMPTY' if isinstance(value, (list, dict)) and not value else 'DATA'


def build(conn: sqlite3.Connection, root: Path, project_id: str, report_type: str, now: datetime,
          role: str | None = None, thresholds: dict | None = None, allowed: bool = True, projection: dict | None = None) -> dict:
    """allowed=False (decided by the caller's ACL) yields an explicit FORBIDDEN report without reading data.
    `projection`: model.project_state() the caller already computed for this project and moment with the project's own
    thresholds (PF-008: one projection per request) — ignored when custom thresholds are given."""
    if report_type not in TITLES:
        raise ValueError('UNKNOWN_REPORT_TYPE')
    matches = registered(root, project_id)
    if len(matches) != 1:
        raise ValueError('UNKNOWN_PROJECT')
    project = matches[0]
    cfg = project.get('workflow') or {}
    t = _thresholds(cfg, thresholds)
    local = warsaw(now)
    today = local.date()
    if report_type == 'external' and allowed:
        return {'report_type': report_type, 'title': TITLES[report_type], 'project_id': project_id, 'audience': 'external',
                'generated_at_local': local.strftime('%Y-%m-%d %H:%M'), 'report_date_local': today.isoformat(),
                'timezone': TIMEZONE, **_external(conn, project, today)}
    if projection is not None and thresholds is None:
        ps = projection
    else:
        ps = model.project_state(conn, project, _utc(now), today, t['source_max_age_days'])
    src = ps['primary']
    report: dict[str, Any] = {
        'report_type': report_type, 'title': TITLES[report_type], 'project_id': project_id,
        'audience': 'external' if report_type == 'external' else 'internal',
        'generated_at_utc': _utc(now), 'generated_at_local': local.strftime('%Y-%m-%d %H:%M'),
        'report_date_local': today.isoformat(), 'timezone': TIMEZONE,
        'sources': [src, *[{k: s[k] for k in ('source_id', 'status', 'error_code', 'last_checked_utc', 'last_valid_as_of', 'usable')}
                           for s in ps['sources']]], 'completeness': ps['status']}
    if not allowed:
        return {**report, 'sources': [], 'completeness': UNKNOWN, 'data_status': UNKNOWN, 'unknown_reason': 'FORBIDDEN', 'sections': {},
                'section_status': {}}
    departments = None
    if report_type == 'department':
        if role not in ROLES:
            raise ValueError('UNKNOWN_ROLE')
        departments = sorted(d for d, r in cfg.get('departments', {}).items() if r == role)
        report.update(title=f"{TITLES['department']} — {role}", role=role, departments=departments)
    state = ps['state']  # consolidated model: primary + usable additional sources (C04)
    report['thresholds'] = t
    if state is None:
        reason = REASONS.get(src['status'], 'SOURCE_UNAVAILABLE')
        return {**report, 'data_status': UNKNOWN, 'unknown_reason': reason,
                'sections': {name: None for name in SECTIONS[report_type]},
                'section_status': {name: reason for name in SECTIONS[report_type]}}
    sections = BUILDERS[report_type](_Ctx(conn, project_id, state, today, now, t, departments, role))
    if role is None and conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'automation_runs'").fetchone():
        from .automation_runtime import report_highlights  # events a rule marked for reports (Automate REPORT_INCLUDE)
        highlights = report_highlights(conn, project_id, _utc(now - timedelta(days=7)), _utc(now))
        if highlights:
            report['automation_highlights'] = highlights
    return {**report, 'data_status': 'AVAILABLE', 'unknown_reason': None, 'sections': sections,
            'section_status': {name: _section_status(value) for name, value in sections.items()}}


# --- rendering (Markdown for people, HTML as a future e-mail template; text only, no links) ---

def _fmt(value: Any) -> str:
    if isinstance(value, dict):
        return ' | '.join(f'{k}: {_fmt(v)}' for k, v in value.items()
                          if not (v is None or v is False or (isinstance(v, (str, list)) and not v)))
    if isinstance(value, list):
        return ', '.join(_fmt(v) for v in value)
    return str(value)


MESSAGES = {'SOURCE_UNAVAILABLE': 'UNKNOWN — Źródło danych niedostępne; starsze dane nie są prezentowane jako aktualne',
            'SOURCE_STALE': 'UNKNOWN — Dane źródłowe nieaktualne dla daty raportu',
            'SOURCE_NOT_INGESTED': 'UNKNOWN — Źródło nie zostało jeszcze wczytane',
            'FORBIDDEN': 'Brak uprawnień do tego raportu', 'EMPTY': 'Brak pozycji',
            'NO_DATA': 'UNKNOWN — Brak wiarygodnych danych'}


def _blocks(r: dict) -> Iterator[tuple[str, str]]:
    yield 'h1', f"{r['title']} — {r['project_id']}"
    yield 'meta', (f"Data raportu: {r['report_date_local']} ({r['timezone']}); wygenerowano {r['generated_at_local']}"
                   f"; odbiorcy: {'wewnętrzni' if r['audience'] == 'internal' else 'zewnętrzni'}")
    if r['report_type'] == 'external':
        yield 'h2', 'Zatwierdzone informacje'
        if r['status'] != 'AVAILABLE':
            yield 'unknown', 'UNKNOWN — Brak aktualnych zatwierdzonych informacji'
        for f in r['facts']:
            yield 'item', _fmt(f)
        return
    for s in r['sources']:
        yield 'meta', (f"Źródło {s['source_id']}: {s['status']}" + (f" ({s['error_code']})" if s.get('error_code') else '')
                       + f"; ostatnia poprawna walidacja: {s['last_valid_as_of'] or UNKNOWN}")
    if r.get('unknown_reason') == 'FORBIDDEN':
        yield 'h2', 'Dostęp'
        yield 'unknown', MESSAGES['FORBIDDEN']
        return
    for name, value in r['sections'].items():
        yield 'h2', SECTION_TITLES.get(name, name)
        status = r['section_status'][name]
        if value is None or status in ('NO_DATA', 'EMPTY'):
            yield ('unknown' if status != 'EMPTY' else 'empty'), MESSAGES.get(status, MESSAGES['SOURCE_UNAVAILABLE'])
        elif isinstance(value, list):
            yield from (('item', _fmt(v)) for v in value)
        elif isinstance(value, dict):
            yield from (('item', f'{k}: {_fmt(v)}') for k, v in value.items())
        else:
            yield 'item', str(value)


def render(report: dict, fmt: str) -> str:
    if fmt == 'json':
        return json.dumps(report, ensure_ascii=False, indent=2)
    if fmt == 'md':
        prefix = {'h1': '# ', 'h2': '\n## ', 'meta': '', 'item': '- ', 'empty': '- ', 'unknown': '- **'}
        suffix = {'unknown': '**'}
        return '\n'.join(prefix[k] + text + suffix.get(k, '') + ('  ' if k == 'meta' else '') for k, text in _blocks(report)) + '\n'
    if fmt == 'html':
        out, in_list = [], False
        for kind, text in _blocks(report):
            listed = kind in ('item', 'empty', 'unknown')
            if listed and not in_list:
                out.append('<ul>')
            if not listed and in_list:
                out.append('</ul>')
            in_list = listed
            tag = {'h1': 'h1', 'h2': 'h2', 'meta': 'p'}.get(kind, 'li')
            body = html.escape(text, quote=True)
            out.append(f'<{tag}><strong>{body}</strong></{tag}>' if kind == 'unknown' else f'<{tag}>{body}</{tag}>')
        if in_list:
            out.append('</ul>')
        title = html.escape(f"{report['title']} — {report['project_id']}", quote=True)
        return ('<!DOCTYPE html>\n<html lang="pl"><head><meta charset="utf-8"><title>' + title + '</title></head>\n<body>\n'
                + '\n'.join(out) + '\n</body></html>\n')
    raise ValueError('UNKNOWN_FORMAT')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Deterministic project reports (offline, no sending)')
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--project', required=True)
    parser.add_argument('--type', choices=tuple(TITLES), required=True)
    parser.add_argument('--role', default=None)
    parser.add_argument('--now', default=None, help='UTC clock override, e.g. 2026-11-28T16:00:00Z')
    parser.add_argument('--format', choices=('json', 'md', 'html'), default='json')
    args = parser.parse_args(argv)
    now = datetime.fromisoformat(args.now.replace('Z', '+00:00')) if args.now else datetime.now(timezone.utc)
    conn = connect(args.db)
    try:
        print(render(build(conn, args.root, args.project, args.type, now, role=args.role), args.format), end='')
    finally:
        conn.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())


# Public helpers reused by the web UI (no duplicated business logic there).
source_status = _source
event_department = _event_department
utc_text = _utc
local_text = _local


def thresholds_for(cfg: dict) -> dict:
    return _thresholds(cfg, None)

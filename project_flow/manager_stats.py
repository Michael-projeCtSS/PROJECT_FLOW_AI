"""Sprint 11: manager statistics over the projects a user COORDINATES (role PROJECT_MANAGER), computed on the same
workspace projection as every other view (`workspace.Workspace`, the coordinator's projection = the full model).

Honesty rules (docs/SPRINT_11.md):
- no generated data: a missing history is shown as missing, never as a flat or interpolated line;
- the number of tasks is not working time — "liczba przypisanych zadań", never "obciążenie godzinowe";
- the share of finished tasks is not the physical progress of the project — named "udział zakończonych zadań";
- a completion date is the date the status change to DONE was DETECTED in an import (the sources have no completion
  date field); tasks finished before the first import have no completion date and are counted as such;
- every number has a drill-down (`records`) listing exactly the records it was computed from.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from . import planning
from .workspace import TEST_STATES, Workspace, test_state

STATUSES = ('DONE', 'IN_PROGRESS', 'TODO', 'BLOCKED')
STATUS_TONE = {'DONE': 'done', 'IN_PROGRESS': 'planned', 'TODO': 'waiting', 'BLOCKED': 'late'}
READINESS = ('READY', 'WAITING', 'AT_RISK', 'BLOCKED')
READINESS_TONE = {'READY': 'planned', 'WAITING': 'waiting', 'AT_RISK': 'risk', 'BLOCKED': 'late'}
MATERIAL = ('DELIVERED', 'ORDERED', 'REQUESTED', 'SHORTAGE')
MATERIAL_TONE = {'DELIVERED': 'done', 'ORDERED': 'planned', 'REQUESTED': 'waiting', 'SHORTAGE': 'late'}
TEST_TONE = {'PASSED': 'done', 'NOT_RUN': 'planned', 'NO_DATA': 'waiting', 'BLOCKED': 'risk', 'FAILED': 'late', 'UNRECOGNISED': 'waiting'}
PERIODS = {'7': 7, '30': 30, '90': 90, '365': 365}
ACTIVE_STATES = ('PLANNED', 'ACTIVE')  # a project in preparation or in progress (not on hold, completed or archived)


@dataclass
class ProjectData:
    ws: Workspace                       # the coordinator's projection of the project
    meta: dict                          # control-database project row (name, status, planned dates); {} for legacy entries
    extra: list = field(default_factory=list)          # additional tasks of the project (all states) visible to the user
    completions: dict = field(default_factory=dict)    # task_id -> date the DONE status was detected (YYYY-MM-DD)
    series: list | None = None          # [(date, overdue count)] from earlier activations; None = not computed


@dataclass(frozen=True)
class Filters:
    project: str = ''
    department: str = ''
    person: str = ''
    period: int = 30

    def query(self, **override) -> str:
        values = {'project': self.project, 'department': self.department, 'person': self.person, 'period': str(self.period), **override}
        from urllib.parse import urlencode
        return urlencode({k: v for k, v in values.items() if v})


def _tasks(p: ProjectData, f: Filters) -> dict[str, dict]:
    return {tid: t for tid, t in p.ws.of('Task').items()
            if (not f.department or t.get('department') == f.department) and (not f.person or t.get('owner') == f.person)}


def _extra(p: ProjectData, f: Filters) -> list[dict]:
    return [t for t in p.extra if (not f.department or t['department'] == f.department) and (not f.person or t.get('assignee_name', t['assignee']) == f.person)]


def _readiness(p: ProjectData, tid: str) -> str:
    return p.ws.state.get(('Readiness', tid), {}).get('readiness', 'UNKNOWN')


def _overdue(t: dict, today: date) -> bool:
    return t.get('status') != 'DONE' and bool(t.get('due_date')) and t['due_date'] < today.isoformat()


def _blocked(p: ProjectData, tid: str, t: dict) -> bool:
    return t.get('status') != 'DONE' and (t.get('status') == 'BLOCKED' or _readiness(p, tid) == 'BLOCKED')


def risk_reasons(p: ProjectData, f: Filters, today: date) -> list[str]:
    """Rule of a project at risk (shown with the project): an overdue or blocked task, a material that is missing or
    late for its task, or a FAT/SAT test past its planned date."""
    tasks = _tasks(p, f)
    out = []
    late = sum(_overdue(t, today) for t in tasks.values())
    blocked = sum(_blocked(p, tid, t) for tid, t in tasks.items())
    if late:
        out.append(f'{late} zad. po terminie')
    if blocked:
        out.append(f'{blocked} zad. zablokowanych')
    materials = [c for c in planning.candidates(p.ws) if c['kind'] == 'material']
    if materials and not (f.department or f.person):
        out.append(f'{len(materials)} materiał(y) zagrożone')
    tests = sum(1 for m in planning.milestones(p.ws) if m['kind'] == 'test' and m['tone'] == 'late')
    if tests and not (f.department or f.person):
        out.append(f'{tests} test(y) FAT/SAT po planowanym terminie lub niezaliczone')
    return out


def build(projects: list[ProjectData], f: Filters, today: date) -> dict:
    period_start = today - timedelta(days=f.period)
    active = [p for p in projects if (p.meta.get('status') or 'ACTIVE') in ACTIVE_STATES]
    status = {s: 0 for s in STATUSES}
    progress, people, depts, materials, tests, risky = [], {}, {}, [], {}, []
    timeliness = {'on_time': 0, 'late': 0, 'unknown': 0}
    done_period = decisions = 0
    overdue = blocked = 0
    for p in projects:
        pid = p.ws.project_id
        tasks = _tasks(p, f)
        counts = {s: sum(t.get('status') == s for t in tasks.values()) for s in STATUSES}
        for s in STATUSES:
            status[s] += counts[s]
        total = sum(counts.values())
        progress.append({'project': pid, 'name': p.meta.get('name') or pid, 'counts': counts, 'total': total,
                         'share': round(100 * counts['DONE'] / total) if total else None})
        for tid, t in tasks.items():
            overdue += _overdue(t, today)
            blocked += _blocked(p, tid, t)
            if t.get('status') != 'DONE':
                person = people.setdefault(t.get('owner') or 'bez osoby odpowiedzialnej', {'source': 0, 'app': 0, 'overdue': 0})
                person['source'] += 1
                person['overdue'] += _overdue(t, today)
                dept = depts.setdefault(t.get('department') or 'bez działu', {r: 0 for r in READINESS})
                r = _readiness(p, tid)
                if r in dept:
                    dept[r] += 1
            else:
                done_at = p.completions.get(tid)
                if done_at is None:
                    timeliness['unknown'] += 1
                elif done_at >= period_start.isoformat():
                    done_period += 1
                    timeliness['on_time' if not t.get('due_date') or done_at <= t['due_date'] else 'late'] += 1
        for lt in _extra(p, f):
            if lt['status'] in ('OPEN', 'IN_PROGRESS'):
                person = people.setdefault(lt.get('assignee_name') or lt['assignee'], {'source': 0, 'app': 0, 'overdue': 0})
                person['app'] += 1
                person['overdue'] += bool(lt.get('due_date') and lt['due_date'] < today.isoformat())
        decisions += len(p.ws.cases) + sum(1 for c in p.ws.of('Change').values() if c.get('status') == 'PROPOSED')
        if not (f.department or f.person):
            mats = {s: 0 for s in MATERIAL}
            for m in p.ws.of('Material').values():
                if m.get('status') in mats:
                    mats[m['status']] += 1
            if sum(mats.values()):
                materials.append({'project': pid, 'counts': mats, 'at_risk': sum(1 for c in planning.candidates(p.ws) if c['kind'] == 'material')})
            for key, rec in p.ws.of('Commissioning').items():
                kind = (rec.get('test_type') or '').upper() or 'inne'
                tests.setdefault(kind if kind in ('FAT', 'SAT') else 'inne', {s: 0 for s in TEST_STATES})[test_state(rec.get('test_result'), p.ws.test_words)] += 1
        reasons = risk_reasons(p, f, today)
        if reasons and p in active:
            risky.append({'project': pid, 'name': p.meta.get('name') or pid, 'reasons': reasons})
    kpis = [
        {'key': 'active', 'label': 'Aktywne projekty', 'value': len(active), 'tone': 'neutral', 'note': f'planowane lub w realizacji, z {len(projects)} kierowanych'},
        {'key': 'at_risk', 'label': 'Projekty zagrożone', 'value': len(risky), 'tone': 'danger' if risky else 'ok', 'note': 'reguła: termin, blokada, materiał, test'},
        {'key': 'done', 'label': 'Zadania zakończone', 'value': status['DONE'], 'tone': 'ok', 'note': f'{done_period} wykryte w ostatnich {f.period} dniach'},
        {'key': 'overdue', 'label': 'Zadania po terminie', 'value': overdue, 'tone': 'danger' if overdue else 'ok', 'note': 'niezakończone, termin minął'},
        {'key': 'blocked', 'label': 'Otwarte blokady', 'value': blocked, 'tone': 'danger' if blocked else 'ok', 'note': 'status lub gotowość: zablokowane'},
        {'key': 'decisions', 'label': 'Oczekujące decyzje', 'value': decisions, 'tone': 'warn' if decisions else 'ok', 'note': 'sprawy do decyzji i proponowane zmiany'},
    ]
    series = [p.series for p in projects if p.series]
    backlog = merge_series(series) if series else []
    return {'kpis': kpis, 'progress': progress, 'status': status, 'status_total': sum(status.values()),
            'people': sorted(({'name': k, **v, 'open': v['source'] + v['app']} for k, v in people.items()), key=lambda r: (-r['open'], r['name']))[:15],
            'people_total': len(people),
            'departments': sorted(({'name': k, 'counts': v, 'open': sum(v.values())} for k, v in depts.items()), key=lambda r: (-r['open'], r['name'])),
            'timeliness': timeliness, 'timeliness_period': done_period, 'backlog': backlog,
            'backlog_reason': '' if len(backlog) >= 2 else 'Brak danych historycznych: potrzebne są co najmniej dwa odczyty źródła w wybranym okresie.',
            'materials': materials, 'tests': tests, 'risky': risky, 'period': f.period}


def merge_series(series: list[list[tuple[str, int]]]) -> list[tuple[str, int]]:
    """Sum the per-project series on the dates EVERY series has (a date missing in one project is left out, not filled)."""
    common = set(d for d, _ in series[0])
    for s in series[1:]:
        common &= {d for d, _ in s}
    return [(d, sum(dict(s)[d] for s in series)) for d in sorted(common)]


def overdue_at(raw: dict, day: date, f: Filters) -> int:
    """Overdue tasks of an earlier state of the primary workbook: not DONE and due before that day."""
    return sum(1 for (kind, _), t in raw.items() if kind == 'Task' and _overdue(t, day)
               and (not f.department or t.get('department') == f.department) and (not f.person or t.get('owner') == f.person))


def sample_days(today: date, period: int, points: int = 12) -> list[date]:
    step = max(1, period // points)
    return sorted({today - timedelta(days=i * step) for i in range(points + 1) if i * step <= period})


def _row(p: ProjectData, tid: str, t: dict, today: date, **extra) -> dict:
    return {'project': p.ws.project_id, 'id': tid, 'title': t.get('title', ''), 'department': t.get('department', ''),
            'owner': t.get('owner', ''), 'status': t.get('status', ''), 'due': t.get('due_date', ''), 'readiness': _readiness(p, tid),
            'href': p.ws.href('project', f'task-{tid}'), **extra}


METRICS = {'active': 'Aktywne projekty', 'at_risk': 'Projekty zagrożone', 'done': 'Zadania zakończone', 'overdue': 'Zadania po terminie',
           'blocked': 'Otwarte blokady', 'decisions': 'Oczekujące decyzje', 'status': 'Zadania o statusie', 'person': 'Otwarte zadania osoby',
           'department': 'Otwarte zadania działu', 'timeliness': 'Terminowość zakończonych zadań', 'materials': 'Materiały',
           'tests': 'Testy FAT/SAT', 'project': 'Zadania projektu'}


def records(projects: list[ProjectData], f: Filters, metric: str, value: str, today: date) -> dict:
    """The records behind one number of the statistics page (same filters, same rules)."""
    period_start = (today - timedelta(days=f.period)).isoformat()
    rows: list[dict] = []
    kind = 'tasks'
    for p in projects:
        tasks = _tasks(p, f)
        if metric in ('active', 'at_risk'):
            kind = 'projects'
            if (p.meta.get('status') or 'ACTIVE') not in ACTIVE_STATES:
                continue
            reasons = risk_reasons(p, f, today)
            if metric == 'active' or reasons:
                rows.append({'project': p.ws.project_id, 'name': p.meta.get('name') or p.ws.project_id, 'status': p.meta.get('status') or 'ACTIVE',
                             'reasons': reasons, 'href': p.ws.href('dashboard')})
        elif metric == 'decisions':
            kind = 'decisions'
            rows += [{'project': p.ws.project_id, 'id': c['case_key'], 'title': c['title'], 'type': c['type_label'], 'href': f"/approvals/{c['case_key']}"}
                     for c in p.ws.cases]
            rows += [{'project': p.ws.project_id, 'id': cid, 'title': c.get('title', ''), 'type': 'Proponowana zmiana (rejestr zmian)',
                      'href': p.ws.href('changes')} for cid, c in sorted(p.ws.of('Change').items()) if c.get('status') == 'PROPOSED']
        elif metric == 'materials':
            kind = 'materials'
            rows += [{'project': p.ws.project_id, 'id': mid, 'title': m.get('description', ''), 'status': m.get('status', ''),
                      'due': m.get('eta', ''), 'department': m.get('department', ''), 'href': p.ws.href('materials')}
                     for mid, m in sorted(p.ws.of('Material').items()) if not value or m.get('status') == value]
        elif metric == 'tests':
            kind = 'tests'
            typ, _, state = value.partition(':')
            for key, rec in sorted(p.ws.of('Commissioning').items()):
                t = (rec.get('test_type') or '').upper()
                t = t if t in ('FAT', 'SAT') else 'inne'
                s = test_state(rec.get('test_result'), p.ws.test_words)
                if (not typ or typ == t) and (not state or state == s):
                    rows.append({'project': p.ws.project_id, 'id': key, 'title': rec.get('device', ''), 'status': TEST_STATES.get(s, s),
                                 'due': rec.get('planned_date', ''), 'department': t, 'href': p.ws.href('tests')})
        else:
            for tid, t in sorted(tasks.items()):
                done_at = p.completions.get(tid)
                keep = {'done': t.get('status') == 'DONE', 'overdue': _overdue(t, today), 'blocked': _blocked(p, tid, t),
                        'status': t.get('status') == value, 'person': t.get('status') != 'DONE' and (t.get('owner') or 'bez osoby odpowiedzialnej') == value,
                        'department': t.get('status') != 'DONE' and (t.get('department') or 'bez działu') == value.partition(':')[0]
                        and (not value.partition(':')[2] or _readiness(p, tid) == value.partition(':')[2]),
                        'project': p.ws.project_id == value and (not f.project or f.project == value),
                        'timeliness': t.get('status') == 'DONE' and (
                            (value == 'unknown' and done_at is None) or (done_at is not None and done_at >= period_start and value ==
                                                                         ('on_time' if not t.get('due_date') or done_at <= t['due_date'] else 'late')))
                        }.get(metric, False)
                if keep:
                    rows.append(_row(p, tid, t, today, done_at=done_at or ''))
            if metric == 'person':
                rows += [{'project': p.ws.project_id, 'id': lt['task_key'], 'title': lt['title'], 'department': lt['department'],
                          'owner': lt.get('assignee_name') or lt['assignee'], 'status': lt['status'], 'due': lt.get('due_date') or '',
                          'readiness': 'zadanie w aplikacji', 'href': p.ws.href(f"extra-tasks/{lt['task_key']}"), 'done_at': ''}
                         for lt in _extra(p, f) if lt['status'] in ('OPEN', 'IN_PROGRESS') and (lt.get('assignee_name') or lt['assignee']) == value]
    return {'metric': metric, 'title': METRICS.get(metric, metric), 'value': value, 'kind': kind, 'rows': rows[:1000],
            'truncated': len(rows) > 1000, 'count': len(rows)}

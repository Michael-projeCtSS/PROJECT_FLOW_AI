"""Sprint 11: manager statistics over the projects a user COORDINATES (role PROJECT_MANAGER), computed on the same
workspace projection as every other view (`workspace.Workspace`, the coordinator's projection = the full model).

Honesty rules (docs/SPRINT_11.md):
- no generated data: a missing history is shown as missing, never as a flat or interpolated line;
- the number of tasks is not working time — "liczba przypisanych zadań", never "obciążenie godzinowe";
- the share of finished tasks is not the physical progress of the project — named "udział zakończonych zadań";
- the sources have no completion date: only the date the change to DONE was DETECTED in an import is known. It is
  never shown as the date the work was done. Detected on or before the due date proves completion on time; detected
  after it does NOT prove lateness ("wykryte po terminie"); no due date or no detection = no data to assess
  (`timeliness_class`, shared by the chart and its list of records);
- the overdue history is summed only when EVERY selected project has history on the same days (no partial sums);
- every number has a drill-down (`records`) listing exactly the records it was computed from.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from . import planning
from .web.i18n import plural
from .workspace import TEST_STATES, Workspace, test_state

STATUSES = ('DONE', 'IN_PROGRESS', 'TODO', 'BLOCKED')
STATUS_TONE = {'DONE': 'done', 'IN_PROGRESS': 'planned', 'TODO': 'waiting', 'BLOCKED': 'late'}
READINESS = ('READY', 'WAITING', 'AT_RISK', 'BLOCKED')
READINESS_TONE = {'READY': 'planned', 'WAITING': 'waiting', 'AT_RISK': 'risk', 'BLOCKED': 'late'}
MATERIAL = ('DELIVERED', 'ORDERED', 'REQUESTED', 'SHORTAGE')
MATERIAL_TONE = {'DELIVERED': 'done', 'ORDERED': 'planned', 'REQUESTED': 'waiting', 'SHORTAGE': 'late'}
TEST_TONE = {'PASSED': 'done', 'NOT_RUN': 'planned', 'NO_DATA': 'waiting', 'BLOCKED': 'risk', 'FAILED': 'late', 'UNRECOGNISED': 'waiting'}
PERIODS = {'7': 7, '30': 30, '90': 90, '365': 365}
ACTIVE, PLANNED = 'ACTIVE', 'PLANNED'  # PO decision (Sprint 11): "aktywne" = in realisation; planned projects are shown apart
OPEN_STATES = (ACTIVE, PLANNED)
TIMELINESS = {'on_time': 'Wykryte do terminu', 'detected_late': 'Wykryte po terminie', 'no_due': 'Bez terminu',
              'no_date': 'Bez daty wykrycia'}
TIMELINESS_TONE = {'on_time': 'done', 'detected_late': 'risk', 'no_due': 'waiting', 'no_date': 'waiting'}


def project_status(p) -> str:
    return p.meta.get('status') or ACTIVE  # a legacy registry entry without a control-database row is in operation


def is_current(p, f) -> bool:
    """Sprint 12 (S-02): current numbers (overdue, blocked, people, departments, decisions, deliveries, tests, overdue history)
    cover projects in realisation and planned ones; a closed or suspended project only when it is chosen in the filter."""
    return project_status(p) in OPEN_STATES or f.project == p.ws.project_id


def timeliness_class(task: dict, detected: str | None, period_start: str) -> str | None:
    """One rule for the chart and its records. None = not a finished task, or finished (detected) before the period."""
    if task.get('status') != 'DONE':
        return None
    if not detected:
        return 'no_date'      # finished before the first import (or never seen changing): no date at all
    if detected < period_start:
        return None
    if not task.get('due_date'):
        return 'no_due'       # nothing to compare with
    return 'on_time' if detected <= task['due_date'] else 'detected_late'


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
        out.append(f"{late} {plural(late, 'zadanie', 'zadania', 'zadań')} po terminie")
    if blocked:
        out.append(f"{blocked} {plural(blocked, 'zadanie zablokowane', 'zadania zablokowane', 'zadań zablokowanych')}")
    materials = [c for c in planning.candidates(p.ws) if c['kind'] == 'material']
    if materials and not (f.department or f.person):
        n = len(materials)
        out.append(f"{n} {plural(n, 'zagrożona dostawa', 'zagrożone dostawy', 'zagrożonych dostaw')}")
    # Sprint 12 (S-03): also a failed test without a planned date (it is not on the time axis, so not among the milestones)
    tests = sum(1 for rec in p.ws.of('Commissioning').values() if (state := test_state(rec.get('test_result'), p.ws.test_words)) == 'FAILED'
                or (state != 'PASSED' and (rec.get('planned_date') or '9999') < today.isoformat()))
    if tests and not (f.department or f.person):
        out.append(f"{tests} {plural(tests, 'test', 'testy', 'testów')} FAT/SAT po planowanym terminie lub niezaliczone")
    return out


def build(projects: list[ProjectData], f: Filters, today: date) -> dict:
    period_start = today - timedelta(days=f.period)
    active = [p for p in projects if project_status(p) == ACTIVE]
    planned = [p for p in projects if project_status(p) == PLANNED]
    status = {s: 0 for s in STATUSES}
    progress, people, depts, materials, tests, risky = [], {}, {}, [], {}, []
    timeliness = {k: 0 for k in TIMELINESS}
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
        current = is_current(p, f)
        for tid, t in tasks.items():
            if current:
                overdue += _overdue(t, today)
                blocked += _blocked(p, tid, t)
            if t.get('status') != 'DONE':
                if not current:
                    continue
                person = people.setdefault(t.get('owner') or 'bez osoby odpowiedzialnej', {'source': 0, 'app': 0, 'overdue': 0})
                person['source'] += 1
                person['overdue'] += _overdue(t, today)
                dept = depts.setdefault(t.get('department') or 'bez działu', {r: 0 for r in READINESS})
                r = _readiness(p, tid)
                if r in dept:
                    dept[r] += 1
            else:
                done_at = p.completions.get(tid)
                done_period += bool(done_at and done_at >= period_start.isoformat())
                cls = timeliness_class(t, done_at, period_start.isoformat())
                if cls:
                    timeliness[cls] += 1
        for lt in _extra(p, f) if current else ():
            if lt['status'] in ('OPEN', 'IN_PROGRESS'):
                person = people.setdefault(lt.get('assignee_name') or lt['assignee'], {'source': 0, 'app': 0, 'overdue': 0})
                person['app'] += 1
                person['overdue'] += bool(lt.get('due_date') and lt['due_date'] < today.isoformat())
        if current:
            decisions += len(p.ws.cases) + sum(1 for c in p.ws.of('Change').values() if c.get('status') == 'PROPOSED')
        if current and not (f.department or f.person):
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
        if reasons and project_status(p) in OPEN_STATES:
            risky.append({'project': pid, 'name': p.meta.get('name') or pid, 'reasons': reasons, 'status': project_status(p)})
    closed = sum(not is_current(p, f) for p in projects)
    scope = 'projekty w realizacji i planowane' if closed else 'z harmonogramu'
    kpis = [
        {'key': 'active', 'label': 'Projekty w realizacji', 'value': len(active), 'tone': 'neutral', 'note': f'status „w realizacji”, z {len(projects)} kierowanych'},
        {'key': 'planned', 'label': 'Projekty planowane', 'value': len(planned), 'tone': 'neutral', 'note': 'status „planowany” — przed realizacją'},
        {'key': 'at_risk', 'label': 'Projekty zagrożone', 'value': len(risky), 'tone': 'danger' if risky else 'ok', 'note': 'w realizacji lub planowane; reguła: termin, blokada, materiał, test'},
        {'key': 'done', 'label': 'Zadania zakończone', 'value': status['DONE'], 'tone': 'ok', 'note': f'{done_period} wykryte w ostatnich {f.period} dniach'},
        {'key': 'overdue', 'label': 'Zadania po terminie', 'value': overdue, 'tone': 'danger' if overdue else 'ok', 'note': f'niezakończone, termin minął ({scope})'},
        {'key': 'blocked', 'label': 'Otwarte blokady', 'value': blocked, 'tone': 'danger' if blocked else 'ok', 'note': f'status lub gotowość: zablokowane ({scope})'},
        {'key': 'decisions', 'label': 'Oczekujące decyzje', 'value': decisions, 'tone': 'warn' if decisions else 'ok', 'note': 'sprawy do decyzji i proponowane zmiany' + (' — bez filtra działu i osoby' if f.department or f.person else '')},
    ]
    history = backlog_history([p for p in projects if is_current(p, f)], period_start)
    return {'kpis': kpis, 'progress': progress, 'status': status, 'status_total': sum(status.values()),
            'people': sorted(({'name': k, **v, 'open': v['source'] + v['app']} for k, v in people.items()), key=lambda r: (-r['open'], r['name']))[:15],
            'people_total': len(people),
            'departments': sorted(({'name': k, 'counts': v, 'open': sum(v.values())} for k, v in depts.items()), key=lambda r: (-r['open'], r['name'])),
            'timeliness': timeliness, 'timeliness_period': done_period, 'backlog': history['points'], 'backlog_reason': history['reason'],
            'backlog_note': history['note'],
            'materials': materials, 'tests': tests, 'risky': risky, 'period': f.period, 'closed': closed}


def backlog_history(projects: list[ProjectData], period_start: date) -> dict:
    """The overdue history of the selected projects — complete or not shown. A project without history in the period is
    never left out of the sum silently: the chart is replaced by the list of such projects. Shared days only."""
    missing = sorted(p.ws.project_id for p in projects if not p.series)
    if not projects:
        return {'points': [], 'reason': 'Brak projektów w wybranym zakresie.', 'note': ''}
    if missing:
        return {'points': [], 'note': '', 'reason': (f'Niepełne dane historyczne: brak odczytów w wybranym okresie dla {", ".join(missing)}. Suma '
                                                     'wszystkich projektów byłaby niepełna — wybierz w filtrze projekt z historią albo poczekaj na kolejne odczyty.')}
    points = merge_series([p.series for p in projects])
    if len(points) < 2:
        return {'points': [], 'note': '', 'reason': 'Brak danych historycznych: potrzebne są co najmniej dwa dni z odczytem źródła '
                                                    '(wspólne dla wszystkich wybranych projektów) w wybranym okresie.'}
    note = f'Dane od {points[0][0]} do {points[-1][0]}'
    if points[0][0] > period_start.isoformat():
        note += f' — wcześniejszych odczytów brak (okres od {period_start.isoformat()} jest pokryty częściowo)'
    if len(projects) > 1:
        note += '; tylko dni z odczytem we wszystkich wybranych projektach'
    return {'points': points, 'reason': '', 'note': note + '.'}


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


METRICS = {'active': 'Projekty w realizacji', 'planned': 'Projekty planowane', 'at_risk': 'Projekty zagrożone', 'done': 'Zadania zakończone', 'overdue': 'Zadania po terminie',
           'blocked': 'Otwarte blokady', 'decisions': 'Oczekujące decyzje', 'status': 'Zadania o statusie', 'person': 'Otwarte zadania osoby',
           'department': 'Otwarte zadania działu', 'timeliness': 'Terminowość zakończonych zadań', 'materials': 'Materiały',
           'tests': 'Testy FAT/SAT', 'project': 'Zadania projektu'}


CURRENT_METRICS = ('overdue', 'blocked', 'person', 'department', 'decisions', 'materials', 'tests')


def records(projects: list[ProjectData], f: Filters, metric: str, value: str, today: date, part: str = '') -> dict:
    """The records behind one number of the statistics page (same filters, same rules). `part` is the segment of a row:
    'source' / 'app' for a person, the readiness for a department."""
    period_start = (today - timedelta(days=f.period)).isoformat()
    rows: list[dict] = []
    kind = 'tasks'
    for p in projects:
        if metric in CURRENT_METRICS and not is_current(p, f):
            continue
        tasks = _tasks(p, f)
        if metric in ('active', 'planned', 'at_risk'):
            kind = 'projects'
            status = project_status(p)
            reasons = risk_reasons(p, f, today)
            if (metric == 'active' and status == ACTIVE) or (metric == 'planned' and status == PLANNED) \
                    or (metric == 'at_risk' and reasons and status in OPEN_STATES):
                rows.append({'project': p.ws.project_id, 'name': p.meta.get('name') or p.ws.project_id, 'status': status,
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
                     for mid, m in sorted(p.ws.of('Material').items()) if (m.get('status') == value if value else m.get('status') in MATERIAL)]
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
                        'status': t.get('status') == value if value else t.get('status') in STATUSES,
                        'person': t.get('status') != 'DONE' and part != 'app' and (t.get('owner') or 'bez osoby odpowiedzialnej') == value,
                        'department': t.get('status') != 'DONE' and (t.get('department') or 'bez działu') == value
                        and (_readiness(p, tid) == part if part else _readiness(p, tid) in READINESS),
                        'project': p.ws.project_id == value and (not f.project or f.project == value),
                        'timeliness': (cls := timeliness_class(t, done_at, period_start)) is not None and (not value or cls == value),
                        }.get(metric, False)
                if keep:
                    rows.append(_row(p, tid, t, today, done_at=done_at or ''))
            if metric == 'person' and part != 'source':
                rows += [{'project': p.ws.project_id, 'id': lt['task_key'], 'title': lt['title'], 'department': lt['department'],
                          'owner': lt.get('assignee_name') or lt['assignee'], 'status': lt['status'], 'due': lt.get('due_date') or '',
                          'readiness': 'zadanie w aplikacji', 'href': p.ws.href(f"extra-tasks/{lt['task_key']}"), 'done_at': ''}
                         for lt in _extra(p, f) if lt['status'] in ('OPEN', 'IN_PROGRESS') and (lt.get('assignee_name') or lt['assignee']) == value]
    return {'metric': metric, 'title': METRICS.get(metric, metric), 'value': value, 'part': part, 'kind': kind, 'rows': rows[:1000],
            'truncated': len(rows) > 1000, 'count': len(rows)}

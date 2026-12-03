"""Sprint 11: project planning views — the schedule (Gantt), the delay impact analysis and the relation map — as pure
functions over ONE authorised projection of the consolidated project model (`workspace.Workspace`).

Rules (docs/SPRINT_11.md):
- every value comes from `ws.state` (the user's ACL projection) or from the user's visible additional tasks; nothing is
  computed on the unfiltered state, so a relation outside the user's scope cannot appear (not even as a count);
- nothing is invented: a task with only a due date is a POINT on the time axis (no start, no duration); a task without
  dates is listed as undated; an end before the start is a data error, never a drawn bar;
- the critical path is computed (CPM, finish-to-start, calendar days) only for the coordinator and only when EVERY task
  of the dependency network has a planned start and end and the network has no cycle — otherwise the reason is shown;
- the impact analysis separates source facts from system inferences and never forecasts a number of days: the only
  numbers are differences between two dates that are both in the sources;
- the source workbooks are never written: the schedule is read-only (plan changes are made in the source Excel).
"""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import date, timedelta

from .workflow import _cycle_members
from .web.i18n import plural, t as label
from .workspace import TEST_STATES, Workspace, test_state

TONES = {'planned': 'Zaplanowane', 'done': 'Zakończone', 'late': 'Po terminie', 'risk': 'Zagrożone', 'waiting': 'Oczekujące'}
GROUP_TESTS, GROUP_HANDOFFS, GROUP_DELIVERIES, GROUP_EXTRA = 'Testy FAT/SAT', 'Przekazania', 'Dostawy materiałów', 'Zadania dodatkowe'
MAP_LIMIT = 120          # nodes drawn at once on a detailed map (never thousands of connected nodes)
IMPACT_LIMIT = 500       # affected tasks listed by one impact analysis


def _d(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def task_tone(task: dict, readiness: str, today: date, end: str = '') -> str:
    """Gantt colour of a task: green done, red past its due date (or planned end without a due date), amber at risk or
    blocked, grey waiting for predecessors, blue planned."""
    if task.get('status') == 'DONE':
        return 'done'
    deadline = _d(task.get('due_date') or end)
    if deadline and deadline < today:
        return 'late'
    if readiness in ('AT_RISK', 'BLOCKED') or task.get('status') == 'BLOCKED':
        return 'risk'
    if readiness == 'WAITING':
        return 'waiting'
    return 'planned'


def _deps(ws: Workspace) -> list[tuple[str, str]]:
    """(predecessor, successor) pairs of the projection whose both tasks are visible."""
    tasks = ws.of('Task')
    pairs = {(f.get('depends_on_task_id', ''), f.get('task_id', '')) for f in ws.of('Dependency').values()}
    return sorted((a, b) for a, b in pairs if a in tasks and b in tasks)


def _handoff_label(status) -> str:
    return 'do potwierdzenia' if status == 'READY' else label(status or '').lower()


def cycles(ws: Workspace) -> list[str]:
    preds: dict[str, set[str]] = defaultdict(set)
    for a, b in _deps(ws):
        preds[b].add(a)
    return sorted(_cycle_members(set(ws.of('Task')), preds))


# --- schedule (Gantt) -----------------------------------------------------------------------------------------------

def _plan_dates(task: dict, plan: dict) -> tuple[str, str, str, str]:
    """(kind, start, end, error): 'bar' with a planned start and an end (planned end, else the due date), 'point' with
    one date only, 'none' without dates. Never a guessed start or duration."""
    start, finish, due = plan.get('planned_start', ''), plan.get('planned_finish', ''), task.get('due_date', '')
    end = finish or due
    if start and end:
        if end < start:
            return 'point', '', end, f'Termin {end} przed planowanym startem {start} — popraw daty w źródle.'
        return 'bar', start, end, ''
    if end:
        return 'point', '', end, ''
    if start:
        return 'point', start, '', ''
    return 'none', '', '', ''


def schedule(ws: Workspace, project: dict | None = None) -> dict:
    """The project's Gantt model from the projection: tasks (with plan dates from a Schedule source when present),
    FAT/SAT tests, handoffs, material deliveries and the user's additional tasks; dependencies between visible tasks."""
    today = ws.today
    tasks, plans = ws.of('Task'), ws.of('TaskPlan')
    rows, errors = [], []
    for tid, t in sorted(tasks.items(), key=lambda kv: (kv[1].get('department', ''), kv[1].get('due_date') or '9999', kv[0])):
        plan = plans.get(tid, {})
        kind, start, end, error = _plan_dates(t, plan)
        readiness = ws.state.get(('Readiness', tid), {}).get('readiness', 'UNKNOWN')
        if error:
            errors.append({'id': tid, 'text': error})
        rows.append({'id': tid, 't': t.get('title', ''), 'g': t.get('department', '') or 'Bez działu', 'o': t.get('owner', ''),
                     's': t.get('status', ''), 'r': readiness, 'c': task_tone(t, readiness, today, end), 'k': kind, 'a': start, 'b': end,
                     'd': t.get('due_date', ''), 'ps': plan.get('planned_start', ''), 'pf': plan.get('planned_finish', ''),
                     'as': plan.get('actual_start', ''), 'af': plan.get('actual_finish', ''), 'm': plan.get('milestone') == 'true',
                     'src': ws.source_of('Task', tid), 'psrc': ws.source_of('TaskPlan', tid) if plan else '', 'w': readiness_text(ws, tid),
                     'x': 0, 'e': error})
    for lt in ws.extra:  # additional tasks of the application: always marked, never a source record
        due = lt.get('due_date') or ''
        tone = 'done' if lt['status'] == 'DONE' else 'late' if due and due < today.isoformat() else 'planned'
        rows.append({'id': lt['task_key'], 't': lt['title'], 'g': GROUP_EXTRA, 'o': lt['assignee'], 's': lt['status'], 'r': '',
                     'c': tone, 'k': 'point' if due else 'none', 'a': '', 'b': due, 'd': due, 'ps': '', 'pf': '', 'as': '', 'af': '',
                     'm': False, 'src': 'zadanie w aplikacji', 'psrc': '', 'w': '', 'x': 1, 'e': ''})
    marks = milestones(ws)
    in_cycle = cycles(ws)
    links = [[a, b] for a, b in _deps(ws)]
    dates = [d for r in rows for d in (r['a'], r['b'], r['as'], r['af']) if d] + [m['date'] for m in marks]
    project = project or {}
    dates += [d for d in (project.get('planned_start'), project.get('planned_end')) if d]
    first = min([*dates, today.isoformat()])
    last = max([*dates, today.isoformat()])
    groups: dict[str, dict] = {}
    for r in rows:
        g = groups.setdefault(r['g'], {'name': r['g'], 'count': 0, 'late': 0, 'risk': 0})
        g['count'] += 1
        g['late'] += r['c'] == 'late'
        g['risk'] += r['c'] == 'risk'
    critical = critical_path(ws, rows, in_cycle)
    for r in rows:
        if r['id'] in critical['float']:
            r['fl'] = critical['float'][r['id']]
    return {'today': today.isoformat(), 'rows': rows, 'milestones': marks, 'links': links, 'groups': list(groups.values()),
            'range': {'min': first, 'max': last}, 'cycles': in_cycle, 'errors': errors,
            'critical': critical,
            'undated': sum(r['k'] == 'none' for r in rows), 'owners': sorted({r['o'] for r in rows if r['o']}),
            'counts': {tone: sum(r['c'] == tone for r in rows) for tone in TONES},
            'bars': sum(r['k'] == 'bar' for r in rows), 'has_plan': bool(plans),
            'project': {k: project.get(k) or '' for k in ('planned_start', 'planned_end')},
            'labels': {v: TEST_STATES.get(v) or label(v) for v in {r['s'] for r in rows} | {r['r'] for r in rows} | {m['state'] for m in marks} if v}}


def readiness_text(ws: Workspace, tid: str) -> str:
    """Why a task waits, in words, from the projection only (a predecessor the user cannot see is not named)."""
    waits = ws.state.get(('Readiness', tid), {}).get('waiting_on', '')
    out = []
    for item in [w for w in waits.split(',') if w]:
        kind, _, key = item.partition(':')
        if kind == 'task':
            t = ws.state.get(('Task', key))
            out.append(f"zadanie {key} · {t.get('title', '')} ({t.get('department', '')}, {label(t.get('status', '')).lower()})" if t else 'zadanie poza Twoim zakresem')
        elif kind == 'material':
            m = ws.state.get(('Material', key))
            out.append(f"materiał {key} · {m.get('description', '')} ({label(m.get('status', '')).lower()}, ETA {m.get('eta') or 'brak'})" if m
                       else 'materiał poza Twoim zakresem')
        elif kind == 'handoff':
            h = ws.state.get(('HandoffState', key))
            out.append(f"przekazanie {key} od {h.get('from_department', '')} ({label(h.get('status', '')).lower()})" if h else 'przekazanie poza Twoim zakresem')
    return '; '.join(out)


def milestones(ws: Workspace) -> list[dict]:
    today = ws.today.isoformat()
    tasks = ws.of('Task')
    out = []
    for key, f in sorted(ws.of('Commissioning').items()):
        when = f.get('planned_date', '')
        if not when:
            continue
        state = test_state(f.get('test_result'), ws.test_words)
        tone = {'PASSED': 'done', 'FAILED': 'late', 'BLOCKED': 'risk'}.get(state, 'late' if when < today else 'planned')
        out.append({'id': key, 'title': f"{(f.get('test_type') or 'Test').upper()} {f.get('device', '')}".strip(), 'date': when,
                    'group': GROUP_TESTS, 'tone': tone, 'kind': 'test', 'state': state, 'src': ws.source_of('Commissioning', key)})
    for hid, h in sorted(ws.of('HandoffState').items()):
        when = h.get('due_date', '')
        if not when:
            continue
        status = h.get('status', '')
        tone = 'done' if status == 'ACCEPTED' else 'late' if when < today else 'risk' if status == 'REJECTED' else \
            'waiting' if status == 'PENDING' else 'planned'
        out.append({'id': hid, 'title': f"{h.get('doc_id') or h.get('source_task_id', '')} {h.get('from_department', '')} → {h.get('to_department', '')}",
                    'date': when, 'group': GROUP_HANDOFFS, 'tone': tone, 'kind': 'handoff', 'state': status, 'src': ws.source_of('Handoff', hid)})
    for mid, m in sorted(ws.of('Material').items()):
        when = m.get('eta', '')
        if not when:
            continue
        due = tasks.get(m.get('task_id') or '', {}).get('due_date', '')
        status = m.get('status', '')
        tone = 'done' if status == 'DELIVERED' else 'late' if status == 'SHORTAGE' or when < today else \
            'risk' if due and when > due else 'planned'
        out.append({'id': mid, 'title': m.get('description', mid), 'date': when, 'group': GROUP_DELIVERIES, 'tone': tone,
                    'kind': 'delivery', 'state': status, 'src': ws.source_of('Material', mid)})
    return out


CPM_VARIANT = ('CPM sieci zależności: zależności koniec→start bez opóźnień i wyprzedzeń; zadanie startuje nie wcześniej niż '
               'w planowanym dniu startu (ograniczenie „start nie wcześniej niż”) i nie wcześniej niż po zakończeniu poprzedników; '
               'dni kalendarzowe; kamień milowy = zdarzenie o zerowym czasie trwania. Ścieżka krytyczna = zadania z zerowym zapasem.')
CPM_LIMITS = ('obliczenie opiera się na datach planu — daty rzeczywiste i postęp zadań nie są uwzględniane',
              'kalendarz dni roboczych, urlopy i przestoje nie są uwzględniane (źródła ich nie zawierają)',
              'tylko zależności koniec→start; inne typy i opóźnienia między zadaniami nie są obsługiwane',
              'zadania bez zależności nie tworzą ścieżki — wymienione osobno, jeśli kończą się po końcu sieci',
              'konflikt dat (plan startu przed końcem poprzednika) jest pokazany; obliczenie przesuwa start, plan nie jest zmieniany')


def critical_path(ws: Workspace, rows: list[dict], in_cycle: list[str]) -> dict:
    """Critical path of the dependency network when — and only when — the data allows it (see CPM_VARIANT/CPM_LIMITS).

    Day arithmetic on calendar day numbers with an exclusive end: a task planned 1–3 Dec occupies [1 Dec, 4 Dec), duration
    3; a milestone dated 3 Dec is the event at the end of that day [4 Dec, 4 Dec), duration 0. Forward pass: ES = max(planned start, latest EF of the
    predecessors); backward pass from the network finish: LF = min LS of the successors; total float = LS − ES."""
    base = {'available': False, 'tasks': [], 'variant': CPM_VARIANT, 'limits': list(CPM_LIMITS), 'float': {}, 'conflicts': [], 'outside': []}
    if not ws.is_pm:
        return {**base, 'reason': 'Ścieżkę krytyczną wyznacza się dla koordynatora projektu — wymaga pełnej sieci zależności.'}
    if in_cycle:
        return {**base, 'reason': f'Cykl zależności ({", ".join(in_cycle[:6])}) — ścieżki krytycznej nie wyznaczono.'}
    deps = _deps(ws)
    if not deps:
        return {**base, 'reason': 'Brak zależności między zadaniami — ścieżki krytycznej nie wyznaczono.'}
    nodes = {n for pair in deps for n in pair}
    by_id = {r['id']: r for r in rows if not r['x']}

    def span(r: dict) -> tuple[int, int] | None:
        if r.get('m') and (r.get('b') or r.get('a')):  # milestone: an event at the END of its day, zero duration
            day = _d(r.get('b') or r.get('a')).toordinal() + 1
            return day, day
        if r.get('k') == 'bar':
            return _d(r['a']).toordinal(), _d(r['b']).toordinal() + 1
        return None
    spans = {n: span(by_id.get(n, {})) for n in nodes}
    missing = sorted(n for n in nodes if spans[n] is None)
    if missing:
        return {**base, 'missing': missing[:20],
                'reason': f'{len(missing)} z {len(nodes)} zadań sieci zależności nie ma planowanego startu i końca '
                          f'(np. {", ".join(missing[:3])}) — ścieżki krytycznej nie wyznaczono. Dodaj daty w źródle typu Harmonogram.'}
    dur = {n: spans[n][1] - spans[n][0] for n in nodes}
    preds: dict[str, list[str]] = defaultdict(list)
    succ: dict[str, list[str]] = defaultdict(list)
    indeg = {n: 0 for n in nodes}
    for a, b in deps:
        succ[a].append(b)
        preds[b].append(a)
        indeg[b] += 1
    order, queue = [], deque(sorted(n for n in nodes if indeg[n] == 0))
    while queue:
        n = queue.popleft()
        order.append(n)
        for s in sorted(succ[n]):
            indeg[s] -= 1
            if indeg[s] == 0:
                queue.append(s)
    es, ef, conflicts = {}, {}, []
    for n in order:
        ready = max((ef[p] for p in preds[n]), default=spans[n][0])
        es[n] = max(spans[n][0], ready)
        ef[n] = es[n] + dur[n]
        if ready > spans[n][0]:
            late = max(preds[n], key=lambda p: (ef[p], p))
            conflicts.append({'task': n, 'after': late, 'planned_start': by_id[n].get('a') or by_id[n].get('b'),
                              'ready': date.fromordinal(ready).isoformat()})
    finish = max(ef.values())
    lf = {}
    for n in reversed(order):
        lf[n] = min((lf[s] - dur[s] for s in succ[n]), default=finish)
    total_float = {n: lf[n] - dur[n] - es[n] for n in nodes}
    critical = sorted((n for n in nodes if total_float[n] == 0), key=lambda n: (es[n], n))
    outside = sorted(r['id'] for r in by_id.values() if r['id'] not in nodes and span(r) and span(r)[1] > finish)
    return {**base, 'available': True, 'tasks': critical, 'float': total_float, 'conflicts': conflicts, 'outside': outside,
            'days': finish - min(es.values()), 'finish': date.fromordinal(finish - 1).isoformat(),
            'reason': CPM_VARIANT}


# --- delay impact ---------------------------------------------------------------------------------------------------

def _task_entry(ws: Workspace, tid: str, via: str, reason: str) -> dict:
    t = ws.state.get(('Task', tid), {})
    plan = ws.state.get(('TaskPlan', tid), {})
    return {'task_id': tid, 'title': t.get('title', ''), 'department': t.get('department', ''), 'owner': t.get('owner', ''),
            'due_date': t.get('due_date', ''), 'planned_start': plan.get('planned_start', ''), 'status': t.get('status', ''),
            'readiness': ws.state.get(('Readiness', tid), {}).get('readiness', 'UNKNOWN'), 'via': via, 'reason': reason,
            'href': ws.href('project', f'task-{tid}')}


def candidates(ws: Workspace) -> list[dict]:
    """Current problems the user may analyse: overdue or blocked tasks, materials at risk, open handoffs past due."""
    today = ws.today.isoformat()
    out = []
    for tid, t in sorted(ws.of('Task').items()):
        r = ws.state.get(('Readiness', tid), {}).get('readiness', '')
        if t.get('status') != 'DONE' and ((t.get('due_date') or '9999') < today or t.get('status') == 'BLOCKED' or r == 'BLOCKED'):
            out.append({'kind': 'task', 'key': tid, 'label': f"{tid} · {t.get('title', '')}",
                        'why': 'po terminie' if (t.get('due_date') or '9999') < today else 'zablokowane', 'tone': 'danger'})
    tasks = ws.of('Task')
    for mid, m in sorted(ws.of('Material').items()):
        if m.get('status') == 'DELIVERED':
            continue
        due = tasks.get(m.get('task_id') or '', {}).get('due_date', '')
        eta = m.get('eta', '')
        why = 'brak materiału' if m.get('status') == 'SHORTAGE' else 'termin dostawy minął' if eta and eta < today else \
            'dostawa po terminie zadania' if eta and due and eta > due else ''
        if why:
            out.append({'kind': 'material', 'key': mid, 'label': f"{mid} · {m.get('description', '')}", 'why': why, 'tone': 'warn'})
    for hid, h in sorted(ws.of('HandoffState').items()):
        if h.get('status') == 'REJECTED' or (h.get('status') != 'ACCEPTED' and (h.get('due_date') or '9999') < today):
            out.append({'kind': 'handoff', 'key': hid, 'label': f"{hid} · {h.get('doc_id') or h.get('source_task_id', '')}",
                        'why': 'odrzucone' if h.get('status') == 'REJECTED' else 'termin przekazania minął', 'tone': 'warn'})
    return out


def impact(ws: Workspace, kind: str, key: str) -> dict:
    """What a delayed or missing record may affect: the record (facts with their source), the directly affected tasks
    and the further dependent stages — every link with the rule that made it. Read-only: the baseline is not changed."""
    tasks = ws.of('Task')
    dependents: dict[str, set[str]] = defaultdict(set)
    for a, b in _deps(ws):
        dependents[a].add(b)
    seeds: list[tuple[str, str, str]] = []  # (task, via, reason)
    facts: list[tuple[str, str]] = []
    comparisons: list[str] = []
    origin = None
    if kind == 'task' and key in tasks:
        t = tasks[key]
        origin = {'kind': 'Zadanie', 'key': key, 'title': t.get('title', ''), 'href': ws.href('project', f'task-{key}'), 'source': ws.source_of('Task', key)}
        facts = [('Dział', t.get('department', '')), ('Odpowiedzialny', t.get('owner', '') or 'brak'), ('Status', t.get('status', '')),
                 ('Termin', t.get('due_date') or 'brak')]
        for d in sorted(dependents.get(key, ())):
            seeds.append((d, key, f'zależy od {key} (zależność koniec→start z rejestru zależności)'))
    elif kind == 'material' and ('Material', key) in ws.state:
        m = ws.state[('Material', key)]
        origin = {'kind': 'Materiał', 'key': key, 'title': m.get('description', ''), 'href': ws.href('materials', f'mat-{key}'), 'source': ws.source_of('Material', key)}
        facts = [('Status', m.get('status', '')), ('Termin dostawy (ETA)', m.get('eta') or 'brak'), ('Dział', m.get('department', '')),
                 ('Zadanie', m.get('task_id') or 'brak powiązania')]
        tid = m.get('task_id', '')
        if tid in tasks:
            seeds.append((tid, key, f'materiał {key} jest przypisany do zadania {tid} (lista materiałowa)'))
            due, eta = tasks[tid].get('due_date', ''), m.get('eta', '')
            if due and eta and eta > due:
                comparisons.append(f'ETA {eta} jest {(_d(eta) - _d(due)).days} dni po terminie zadania {tid} ({due}).')
    elif kind in ('handoff', 'document'):
        handoffs = {hid: h for hid, h in ws.of('HandoffState').items() if (hid == key if kind == 'handoff' else h.get('doc_id') == key)}
        doc = ws.state.get(('Document', key if kind == 'document' else next(iter(handoffs.values()), {}).get('doc_id', '')), {})
        if handoffs or (kind == 'document' and doc):
            if kind == 'document':
                origin = {'kind': 'Dokument', 'key': key, 'title': doc.get('title', ''), 'href': ws.href('documents', f'doc-{key}'), 'source': ws.source_of('Document', key)}
                facts = [('Rewizja', doc.get('revision') or 'brak'), ('Status', doc.get('status', '')), ('Dział', doc.get('department', ''))]
            else:
                h = handoffs[key]
                origin = {'kind': 'Przekazanie', 'key': key, 'title': f"{h.get('from_department', '')} → {h.get('to_department', '')}",
                          'href': ws.href('documents'), 'source': ws.source_of('Handoff', key)}
                facts = [('Status', h.get('status', '')), ('Dokument', h.get('doc_id') or 'brak'), ('Termin', h.get('due_date') or 'brak')]
            for hid in sorted(handoffs):
                for tid in sorted(tasks):
                    waits = ws.state.get(('Readiness', tid), {}).get('waiting_on', '').split(',')
                    if f'handoff:{hid}' in waits:
                        seeds.append((tid, hid, f'czeka na potwierdzenie przekazania {hid} (gotowość zadania)'))
    elif kind == 'change' and ('Change', key) in ws.state:
        c = ws.state[('Change', key)]
        origin = {'kind': 'Zmiana', 'key': key, 'title': c.get('title', ''), 'href': ws.href('changes', f'chg-{key}'), 'source': ws.source_of('Change', key)}
        facts = [('Status', c.get('status', '')), ('Dział', c.get('department', ''))]
        for tid in [x.strip() for x in (c.get('affected_task_ids') or '').split(',') if x.strip() in tasks]:
            seeds.append((tid, key, f'zadanie wskazane w zmianie {key} (rejestr zmian)'))
    if origin is None:
        return {'found': False}
    levels: list[list[dict]] = []
    seen = {key} if kind == 'task' else set()
    frontier = []
    for tid, via, reason in seeds:
        if tid not in seen:
            seen.add(tid)
            frontier.append(_task_entry(ws, tid, via, reason))
    truncated = False
    while frontier:
        levels.append(frontier)
        nxt = []
        for e in frontier:
            for d in sorted(dependents.get(e['task_id'], ())):
                if d in seen:
                    continue
                if len(seen) >= IMPACT_LIMIT:
                    truncated = True
                    break
                seen.add(d)
                nxt.append(_task_entry(ws, d, e['task_id'], f"zależy od {e['task_id']} (zależność koniec→start z rejestru zależności)"))
        frontier = nxt
    by_id = {e['task_id']: e for lvl in levels for e in lvl}
    origin_due = tasks.get(key, {}).get('due_date', '') if kind == 'task' else ''
    for e in levels[0] if levels else []:
        if kind == 'task' and origin_due and e['planned_start'] and origin_due > e['planned_start']:
            comparisons.append(f"Termin {key} ({origin_due}) jest późniejszy niż planowany start {e['task_id']} ({e['planned_start']}).")
    for lvl in levels[1:]:
        for e in lvl:
            via = by_id.get(e['via']) or {}
            if via.get('due_date') and e['planned_start'] and via['due_date'] > e['planned_start']:
                comparisons.append(f"Termin {e['via']} ({via['due_date']}) jest późniejszy niż planowany start {e['task_id']} ({e['planned_start']}).")
    stages = []
    for lvl in levels:
        for e in lvl:
            if e['department'] and e['department'] not in stages:
                stages.append(e['department'])
    people = sorted({(e['owner'], e['department']) for lvl in levels for e in lvl if e['owner']})
    return {'found': True, 'origin': {**origin, 'facts': facts}, 'levels': levels, 'stages': stages, 'people': people,
            'comparisons': comparisons, 'truncated': truncated, 'count': sum(len(lvl) for lvl in levels)}


# --- relation map ---------------------------------------------------------------------------------------------------

def _tone_of_status(status: str) -> str:
    return {'ACCEPTED': 'ok', 'DONE': 'ok', 'READY': 'info', 'PENDING': 'warn', 'WAITING': 'warn', 'REJECTED': 'danger',
            'BLOCKED': 'danger'}.get(status, 'neutral')


GANTT_TO_TONE = {'done': 'ok', 'late': 'danger', 'risk': 'warn', 'waiting': 'neutral', 'planned': 'info'}


def map_departments(ws: Workspace) -> dict:
    """Departments and the links between them from the projection (handoffs + aggregated cross-department dependencies).
    Workload of a department is shown only for the coordinator or the user's own department."""
    tasks = ws.of('Task')
    depts = sorted({f.get('department', '') for f in tasks.values() if f.get('department')}
                   | {h[k] for h in ws.of('HandoffState').values() for k in ('from_department', 'to_department') if h.get(k)})
    nodes = []
    for d in depts:
        counted = ws.is_pm or d in ws.scope.departments
        own = [t for t, f in tasks.items() if f.get('department') == d and f.get('status') != 'DONE']
        blocked = sum(1 for t in own if ws.state.get(('Readiness', t), {}).get('readiness') == 'BLOCKED' or tasks[t].get('status') == 'BLOCKED')
        late = sum(1 for t in own if (tasks[t].get('due_date') or '9999') < ws.today.isoformat())
        nodes.append({'id': d, 'label': d, 'sub': (f"{len(own)} {plural(len(own), 'otwarte', 'otwarte', 'otwartych')} · {blocked} {plural(blocked, 'zablokowane', 'zablokowane', 'zablokowanych')}"
                              if counted else 'dział powiązany'),
                      'tone': ('danger' if blocked or late else 'info') if counted else 'neutral', 'kind': 'department',
                      'mine': d in ws.scope.departments, 'focus': d,
                      'detail': {'Otwarte zadania': len(own), 'Zablokowane': blocked, 'Po terminie': late} if counted else {}})
    edges = []
    for hid, h in sorted(ws.of('HandoffState').items()):
        edges.append({'s': h['from_department'], 't': h['to_department'], 'kind': 'handoff', 'tone': _tone_of_status(h.get('status', '')),
                      'label': f"{hid}: {h.get('doc_id') or h.get('source_task_id', '')} ({_handoff_label(h.get('status'))})"})
    grouped: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    for a, b in _deps(ws):
        da, db = tasks[a].get('department', ''), tasks[b].get('department', '')
        if da and db and da != db:
            grouped[(da, db)].append((a, b))
    for (da, db), pairs in sorted(grouped.items()):
        blocked = any(ws.state.get(('Readiness', b), {}).get('readiness') == 'BLOCKED' for _, b in pairs)
        waiting = any(tasks[a].get('status') != 'DONE' for a, _ in pairs)
        edges.append({'s': da, 't': db, 'kind': 'dependency', 'tone': 'danger' if blocked else 'warn' if waiting else 'ok',
                      'label': f"{len(pairs)} {'zależność' if len(pairs) == 1 else 'zależności'} zadań: " + ', '.join(f'{a}→{b}' for a, b in pairs[:4])})
    return {'view': 'departments', 'nodes': nodes, 'edges': edges, 'truncated': False,
            'hint': 'Wybierz dział, aby zobaczyć, od kogo potrzebuje wyników i kto na niego czeka.'}


def map_tasks(ws: Workspace, department: str, today: date | None = None) -> dict:
    tasks = ws.of('Task')
    today = today or ws.today
    if not department:
        return {'view': 'tasks', 'nodes': [], 'edges': [], 'truncated': False, 'hint': 'Wybierz dział na mapie działów albo z listy.'}
    own = {t for t, f in tasks.items() if f.get('department') == department}
    deps = [(a, b) for a, b in _deps(ws) if a in own or b in own]
    ids = sorted(own | {n for pair in deps for n in pair}, key=lambda t: (tasks[t].get('department') != department, t))
    truncated = len(ids) > MAP_LIMIT
    ids = ids[:MAP_LIMIT]
    keep = set(ids)
    in_cycle = set(cycles(ws))
    nodes = []
    for t in ids:
        f = tasks[t]
        r = ws.state.get(('Readiness', t), {}).get('readiness', 'UNKNOWN')
        tone = GANTT_TO_TONE[task_tone(f, r, today)]
        nodes.append({'id': t, 'label': t, 'sub': f.get('title', '')[:48], 'tone': 'danger' if t in in_cycle else tone, 'kind': 'task',
                      'group': f.get('department', ''), 'mine': f.get('department') in ws.scope.departments,
                      'href': ws.href('project', f'task-{t}'), 'impact': ws.href('impact') + f'?kind=task&key={t}',
                      'detail': {'Nazwa': f.get('title', ''), 'Dział': f.get('department', ''), 'Odpowiedzialny': f.get('owner', '') or 'brak',
                                 'Status': label(f.get('status', '')), 'Gotowość': label(r), 'Termin': f.get('due_date') or 'brak',
                                 **({'Błąd danych': 'zadanie w cyklu zależności'} if t in in_cycle else {})}})
    edges = [{'s': a, 't': b, 'kind': 'dependency', 'label': f'{b} zależy od {a}',
              'tone': 'danger' if ws.state.get(('Readiness', b), {}).get('readiness') == 'BLOCKED' else
              'ok' if tasks[a].get('status') == 'DONE' else 'warn'} for a, b in deps if a in keep and b in keep]
    return {'view': 'tasks', 'nodes': nodes, 'edges': edges, 'truncated': truncated, 'focus': department,
            'hint': f'Pokazano {MAP_LIMIT} z {len(own | {n for pair in deps for n in pair})} zadań — zawęź widok.' if truncated else ''}


def map_documents(ws: Workspace, focus: str = '') -> dict:
    """Documents ↔ devices (I/O list: signal of a device drawn on a document) ↔ receiving departments (handoffs)."""
    docs, devices = ws.of('Document'), ws.of('Equipment')
    links: dict[tuple[str, str], int] = defaultdict(int)
    for io in ws.of('IOPoint').values():
        if io.get('device') and io.get('doc_id'):
            links[(io['doc_id'], io['device'])] += 1
    handoffs = [(h.get('doc_id'), h['to_department'], h.get('status', '')) for h in ws.of('HandoffState').values() if h.get('doc_id')]
    if focus:
        keep_docs = {focus} if focus in docs else {d for d, dev in links if dev == focus}
        keep_dev = {dev for d, dev in links if d in keep_docs} | ({focus} if focus in devices else set())
    else:
        keep_docs = set(docs) | {d for d, _ in links}
        keep_dev = {dev for _, dev in links}
    nodes, edges = [], []
    total = len(keep_docs) + len(keep_dev)
    truncated = total > MAP_LIMIT
    for d in sorted(keep_docs)[:MAP_LIMIT // 2 if truncated else None]:
        f = docs.get(d, {})
        nodes.append({'id': f'doc:{d}', 'label': d, 'sub': (f.get('title') or 'dokument spoza rejestru')[:48], 'kind': 'document', 'focus': d,
                      'tone': 'ok' if f.get('status') == 'APPROVED' else 'warn' if f else 'neutral', 'href': ws.href('documents', f'doc-{d}'),
                      'impact': ws.href('impact') + f'?kind=document&key={d}',
                      'detail': {'Tytuł': f.get('title', '') or 'brak w rejestrze', 'Rewizja': f.get('revision', '') or '—', 'Status': label(f.get('status', '')) or '—'}})
    shown = {n['id'] for n in nodes}
    for dev in sorted(keep_dev)[:MAP_LIMIT // 2 if truncated else None]:
        f = devices.get(dev, {})
        nodes.append({'id': f'dev:{dev}', 'label': dev, 'sub': (f.get('name') or f.get('description') or '')[:48], 'kind': 'device', 'focus': dev,
                      'tone': 'info', 'href': ws.href('cards', f'card-{dev}'), 'detail': {'Nazwa': f.get('name', '') or '—', 'Szafa': f.get('cabinet', '') or '—'}})
    shown = {n['id'] for n in nodes}
    for (d, dev), n in sorted(links.items()):
        if f'doc:{d}' in shown and f'dev:{dev}' in shown:
            edges.append({'s': f'doc:{d}', 't': f'dev:{dev}', 'kind': 'io', 'tone': 'neutral', 'label': f'{n} sygn. I/O z listy I/O'})
    for d, dept, status in sorted(handoffs):
        if f'doc:{d}' in shown:
            if f'dept:{dept}' not in shown:
                nodes.append({'id': f'dept:{dept}', 'label': dept, 'sub': 'odbiorca dokumentacji', 'kind': 'department', 'tone': 'neutral', 'detail': {}})
                shown.add(f'dept:{dept}')
            edges.append({'s': f'doc:{d}', 't': f'dept:{dept}', 'kind': 'handoff', 'tone': _tone_of_status(status), 'label': f'przekazanie ({_handoff_label(status)})'})
    return {'view': 'documents', 'nodes': nodes, 'edges': edges, 'truncated': truncated, 'focus': focus,
            'hint': 'Za dużo elementów — wybierz dokument lub urządzenie.' if truncated else
            ('' if nodes else 'Brak dokumentów lub listy I/O łączącej dokumenty z urządzeniami w Twoim zakresie.')}


def map_impact(ws: Workspace, kind: str, key: str) -> dict:
    result = impact(ws, kind, key)
    if not result.get('found'):
        return {'view': 'impact', 'nodes': [], 'edges': [], 'truncated': False, 'hint': 'Wybierz problem do analizy.'}
    o = result['origin']
    nodes = [{'id': f'origin:{o["key"]}', 'label': o['key'], 'sub': o['title'][:48], 'kind': 'origin', 'tone': 'danger', 'href': o['href'],
              'detail': {k: label(v) for k, v in o['facts']}}]
    edges = []
    count = 0
    for depth, lvl in enumerate(result['levels']):
        for e in lvl:
            if count >= MAP_LIMIT:
                break
            count += 1
            nodes.append({'id': e['task_id'], 'label': e['task_id'], 'sub': e['title'][:48], 'kind': 'task', 'group': e['department'],
                          'tone': 'danger' if depth == 0 else 'warn', 'href': e['href'],
                          'detail': {'Dział': e['department'], 'Odpowiedzialny': e['owner'] or 'brak', 'Termin': e['due_date'] or 'brak',
                                     'Przyczyna (wniosek systemu)': e['reason']}})
            src = f'origin:{o["key"]}' if depth == 0 or e['via'] == o['key'] else e['via']
            edges.append({'s': src, 't': e['task_id'], 'kind': 'impact', 'tone': 'danger' if depth == 0 else 'warn', 'label': e['reason']})
    ids = {n['id'] for n in nodes}
    edges = [e for e in edges if e['s'] in ids and e['t'] in ids]
    return {'view': 'impact', 'nodes': nodes, 'edges': edges, 'truncated': count >= MAP_LIMIT, 'focus': f'{kind}:{key}',
            'hint': 'Kolor czerwony: bezpośrednio zależne; bursztynowy: dalsze etapy (wniosek systemu z zależności).'}

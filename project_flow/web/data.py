"""View models for the web UI. Business rules live in store/workflow/reports; this layer only selects data the
current user may see (backend ACL), and shapes it for templates. Read-only: nothing here writes to sources."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from .. import acl, connect, model, reports, workspace

PM = 'PROJECT_MANAGER'
OPEN_HANDOFF = ('PENDING', 'READY', 'REJECTED')
REASONS = {'SHORTAGE': 'Brak materiału', 'ETA_PASSED': 'ETA minęła', 'ETA_AFTER_TASK_DUE': 'ETA po terminie zadania',
           'ETA_UNKNOWN': 'Brak ETA'}


class Forbidden(Exception):
    """Raised when the authenticated user has no right to the requested project or view."""


@dataclass
class Access:
    user: dict
    project_id: str
    role: str
    entry: dict
    departments: set[str] = field(default_factory=set)

    @property
    def is_pm(self) -> bool:
        return self.role == PM


class RegistryError(Exception):
    """The project registry is missing or malformed: fail closed, never treat it as an empty registry."""


def registry_projects(root: Path) -> list[dict]:
    """Validated registry entries from the data root's operational registry (control DB) or legacy registry.json."""
    from .. import core
    try:
        projects = core.registry_entries(root)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RegistryError('REGISTRY_UNREADABLE') from exc
    except Exception as exc:  # e.g. control database unavailable
        raise RegistryError('REGISTRY_UNAVAILABLE') from exc
    if not isinstance(projects, list):
        raise RegistryError('REGISTRY_INVALID')
    for p in projects:
        if not (isinstance(p, dict) and isinstance(p.get('project_id'), str) and p['project_id'].strip()
                and isinstance(p.get('workbook'), str) and p['workbook'].strip()
                and isinstance(p.get('authorized_senders', []), list) and isinstance(p.get('workflow', {}), dict)):
            raise RegistryError('REGISTRY_INVALID_ENTRY')
    ids = [p['project_id'] for p in projects]
    if len(ids) != len(set(ids)):
        raise RegistryError('REGISTRY_DUPLICATE_PROJECT')
    return projects


def access_for(user: dict, project_id: str, root: Path) -> Access:
    """Backend ACL: the role comes only from the user's assignment, never from request parameters."""
    role = user['projects'].get(project_id)
    entry = next((p for p in registry_projects(root) if p['project_id'] == project_id), None)
    if role is None or entry is None:
        raise Forbidden(project_id)
    depts = {d for d, r in (entry.get('workflow') or {}).get('departments', {}).items() if r == role}
    return Access(user, project_id, role, entry, depts)


def of(state: dict, kind: str) -> dict[str, dict]:
    return {k: f for (kd, k), f in state.items() if kd == kind}


def projection(conn: sqlite3.Connection, access: Access, now: datetime) -> dict:
    moment = reports.utc_text(now)
    ps = connect.project_state(conn, access.entry, moment)
    today, limit = reports.warsaw(now).date(), model.business_max_age(access.entry)
    ps['business'] = {s['source_id']: model.business_freshness(conn, access.project_id, s['source_id'], today, limit, moment)
                      for s in [ps['primary'], *ps['sources']]}  # PF-013: owner's update date, separate from the read date
    return ps


def source_of(ps: dict) -> dict:
    business = ps.get('business') or {}
    return {**ps['primary'], **business.get(ps['primary']['source_id'], {}),
            'extra': [{**s, **business.get(s['source_id'], {})} for s in ps['sources']], 'conflicts': ps['conflicts'],
            'completeness': ps['status']}


def snapshot(conn: sqlite3.Connection, access: Access, now: datetime) -> tuple[dict, dict | None]:
    """The authoritative consolidated project model (C04): primary workbook + usable additional sources."""
    ps = projection(conn, access, now)
    return source_of(ps), ps['state']


def visible_tasks(state: dict, access: Access) -> set[str]:
    tasks = of(state, 'Task')
    if access.is_pm:
        return set(tasks)
    mine = {t for t, f in tasks.items() if f.get('department') in access.departments}
    deps = [(f['task_id'], f['depends_on_task_id']) for f in of(state, 'Dependency').values()]
    related = {d for t, d in deps if t in mine} | {t for t, d in deps if d in mine}
    related |= {h['source_task_id'] for h in of(state, 'HandoffState').values() if h['to_department'] in access.departments}
    return (mine | related) & set(tasks)


def task_rows(state: dict, ids: set[str], today: date, access: Access) -> list[dict]:
    limit = model.business_max_age(access.entry)
    rows = []
    for tid in ids:
        t, r = state[('Task', tid)], state.get(('Readiness', tid), {})
        updated = (t.get('updated_at') or '')[:10]
        age = (today - date.fromisoformat(updated)).days if updated else None
        rows.append({'task_id': tid, 'title': t.get('title', ''), 'department': t.get('department', ''),
                     'owner': t.get('owner', ''), 'status': t.get('status', ''), 'due_date': t.get('due_date'),
                     'date_class': reports.date_class(t.get('due_date'), today), 'readiness': r.get('readiness', 'UNKNOWN'),
                     'waiting_on': r.get('waiting_on', ''), 'mine': t.get('department') in access.departments,
                     'updated_at': updated or None, 'business_age_days': age,
                     'needs_confirmation': age is None or age > limit})  # PF-013: the record itself is old
    order = {'OVERDUE': 0, 'TODAY': 1, 'FUTURE': 2, 'UNKNOWN': 3}
    return sorted(rows, key=lambda r: (r['status'] == 'DONE', order[r['date_class']], r['due_date'] or '', r['task_id']))


def handoff_rows(state: dict, access: Access, only_mine: bool = False) -> list[dict]:
    docs = of(state, 'Document')
    rows = []
    for hid, h in sorted(of(state, 'HandoffState').items()):
        involved = h['to_department'] in access.departments or h['from_department'] in access.departments
        if (only_mine or not access.is_pm) and not involved:
            continue
        rows.append({'handoff_id': hid, **h, 'title': docs.get(h.get('doc_id', ''), {}).get('title', ''),
                     'locator': docs.get(h.get('doc_id', ''), {}).get('locator', ''),
                     'incoming': h['to_department'] in access.departments})
    return rows


def recent_events(conn: sqlite3.Connection, state: dict | None, access: Access, now: datetime, limit: int = 12) -> list[dict]:
    rows = conn.execute('SELECT id, event_type, entity_kind, entity_key, field, old_value, new_value, created_at '
                        'FROM change_events WHERE project_id = ? AND created_at <= ? ORDER BY id DESC LIMIT 400',
                        (access.project_id, reports.utc_text(now))).fetchall()
    holder = SimpleNamespace(state=state or {})
    out = []
    for r in rows:
        ev = dict(zip(('id', 'event_type', 'entity_kind', 'entity_key', 'field', 'old', 'new', 'created_at'), r))
        if not access.is_pm and ev['entity_kind'] not in ('Source', 'Snapshot') \
                and reports.event_department(ev, holder) not in access.departments \
                and not (ev['entity_kind'] in ('Handoff', 'HandoffState')
                         and holder.state.get((ev['entity_kind'], ev['entity_key']), {}).get('to_department') in access.departments):
            continue
        if ev['entity_kind'] == 'Snapshot':  # baseline: no old/new values to show
            ev.update(old='', new='', entity_key='stan bazowy projektu')
        out.append({**ev, 'at_local': reports.local_text(ev['created_at'])})
        if len(out) >= limit:
            break
    return out


def dashboard(conn: sqlite3.Connection, root: Path, access: Access, now: datetime, conn_ctl: sqlite3.Connection | None = None) -> dict:
    ps = projection(conn, access, now)  # PF-008: computed once for the whole page (report included)
    src, state = source_of(ps), ps['state']
    today = reports.warsaw(now).date()
    view: dict[str, Any] = {'source': src, 'available': state is not None, 'today': today}
    if state is None:
        return view
    rtype = 'daily' if access.is_pm else 'department'
    report = reports.build(conn, root, access.project_id, rtype, now, role=None if access.is_pm else access.role, projection=ps)
    s = report['sections']
    if access.is_pm:
        kpis = [('Po terminie', len(s['overdue']), 'danger' if s['overdue'] else 'ok', 'overdue'),
                ('Zablokowane', len(s['blocked']), 'danger' if s['blocked'] else 'ok', 'blocked'),
                ('Przekazania do potwierdzenia', len(s['unconfirmed_handoffs']), 'warn' if s['unconfirmed_handoffs'] else 'ok', 'handoffs'),
                ('Braki materiałowe', len(s['material_shortages']), 'warn' if s['material_shortages'] else 'ok', 'materials'),
                ('Decyzje do podjęcia', len(s['decisions_required']), 'info' if s['decisions_required'] else 'ok', 'decisions')]
        attention = ([('danger', f"{t['task_id']} · {t['title']}", f"Termin minął {t['due_date']} · {t['department']}") for t in s['overdue']]
                     + [('danger', f"{t['task_id']} · {t['title']}", f"Zablokowane · {t['waiting_on'] or 'status zadania'}") for t in s['blocked']]
                     + [('warn', f"{h['handoff_id']} · {h['from_department']} → {h['to_department']}",
                         f"Czeka na potwierdzenie {h['age_days']} dni" if h['escalated'] else 'Czeka na potwierdzenie odbioru')
                        for h in s['unconfirmed_handoffs']]
                     + [('warn', f"{m['material_id']} · {m['description']}", ', '.join(REASONS.get(r, r) for r in m['reasons']))
                        for m in s['material_shortages']]
                     + [('info', f"{d['id']} · {d['title']}", 'Wymaga decyzji') for d in s['decisions_required']])
    else:
        kpis = [('Moje otwarte zadania', len(s['tasks_to_do']), 'info', 'tasks'),
                ('Do potwierdzenia', len(s['pending_handoffs_to_accept']), 'warn' if s['pending_handoffs_to_accept'] else 'ok', 'handoffs'),
                ('Możliwe do rozpoczęcia', len(s['startable']), 'ok', 'startable'),
                ('Zablokowane / oczekujące', len(s['blocked_or_waiting']), 'danger' if s['blocked_or_waiting'] else 'ok', 'blocked')]
        attention = ([('warn', f"{h['handoff_id']} · {h.get('doc_id') or h['source_task_id']} rev. {h.get('revision') or '—'}",
                       f"Od: {h['from_department']} — potwierdź odbiór") for h in s['pending_handoffs_to_accept']]
                     + [('danger' if t['readiness'] == 'BLOCKED' else 'warn', f"{t['task_id']} · {t['title']}",
                         f"Czeka na: {t['waiting_on'] or 'status zadania'}") for t in s['blocked_or_waiting']]
                     + [('info', f"{c['task_id']} · {c['event_type']}", f"{c['old'] or '—'} → {c['new'] or '—'}")
                        for c in s['schedule_and_responsibility_changes']])
    ids = visible_tasks(state, access)
    scoped_ids = ids if access.is_pm else {i for i in ids if state[('Task', i)].get('department') in access.departments}
    scoped_rows = task_rows(state, scoped_ids, today, access)
    view['task_total'] = len(scoped_rows)
    view['task_counts'] = {status: sum(r['status'] == status for r in scoped_rows)
                           for status in ('TODO', 'IN_PROGRESS', 'BLOCKED', 'DONE')}
    view['readiness_counts'] = {status: sum(r['readiness'] == status for r in scoped_rows)
                                for status in ('READY', 'WAITING', 'AT_RISK', 'BLOCKED', 'DONE', 'UNKNOWN')}
    horizon = (today + timedelta(days=14)).isoformat()
    upcoming = [r for r in task_rows(state, ids if access.is_pm else {i for i in ids if state[('Task', i)].get('department') in access.departments}, today, access)
                if r['status'] != 'DONE' and r['due_date'] and r['due_date'] <= horizon][:8]
    view.update(report=report, kpis=kpis, attention=attention[:8], upcoming=upcoming,
                handoffs=[h for h in handoff_rows(state, access) if h['status'] in OPEN_HANDOFF][:6],
                events=recent_events(conn, state, access, now, 8))
    if access.role == 'PURCHASING' or access.is_pm:
        view['materials'] = materials(state, acl.scope_for(access.entry, access.role), today)
    if access.role == 'ASSEMBLY':
        view['missing_documents'] = [h for h in handoff_rows(state, access, only_mine=True)
                                     if h['incoming'] and h['status'] != 'ACCEPTED']
    if conn_ctl is not None:  # Sprint 09: role panels on the same projection (no second model computation)
        ws = work(conn, conn_ctl, access, now, ps, report)
        view['panels'] = workspace.panels(ws)
        view['seen_event'] = ws.seen_event
    return view


def seen_mark(conn_ctl: sqlite3.Connection, access: Access, view: str = 'project') -> int | None:
    row = conn_ctl.execute('SELECT last_event_id FROM view_marks WHERE user_id = ? AND project_id = ? AND view = ?',
                           (access.user.get('id'), access.project_id, view)).fetchone()
    return row[0] if row else None


def mark_seen(conn: sqlite3.Connection, conn_ctl: sqlite3.Connection, access: Access, now: datetime, view: str = 'project') -> int:
    """Sprint 09 / ETAP G: the user reviewed everything up to the newest change event they may see (explicit POST)."""
    last = conn.execute('SELECT max(id) FROM change_events WHERE project_id = ? AND created_at <= ?',
                        (access.project_id, reports.utc_text(now))).fetchone()[0] or 0  # an id, not content: nothing is revealed
    conn_ctl.execute('INSERT INTO view_marks VALUES (?, ?, ?, ?, ?) ON CONFLICT (user_id, project_id, view) DO UPDATE SET '
                     'last_event_id = max(view_marks.last_event_id, excluded.last_event_id), marked_at = excluded.marked_at',
                     (access.user['id'], access.project_id, view, last, reports.utc_text(now)))
    conn_ctl.commit()
    return last


def work(conn: sqlite3.Connection, conn_ctl: sqlite3.Connection, access: Access, now: datetime, ps: dict | None = None,
         report: dict | None = None, cards: bool = True) -> workspace.Workspace:
    """The workspace of one request: one projection, device cards on it, the user's decidable cases, mail, review mark."""
    ps = ps if ps is not None else projection(conn, access, now)
    scope = acl.scope_for(access.entry, access.role)
    moment = reports.utc_text(now)
    card_view = connect.device_cards(conn, conn_ctl, access.entry, moment, scope=scope, ps=ps)['cards'] if cards and ps['state'] else []
    mail = []
    if access.is_pm:
        from .. import mailcenter
        mail = [m for m in mailcenter.listing(conn_ctl, access.user, 'drafts') if m.get('project_id') == access.project_id]
    sources = [{**s, **(ps.get('business') or {}).get(s['source_id'], {})} for s in [ps['primary'], *ps['sources']]]
    ws = workspace.build(access.project_id, access.role, scope, reports.warsaw(now).date(), ps,
                         events=recent_events(conn, ps['state'], access, now, 60), cards=card_view, report=report or {},
                         cases=workspace.pending_cases(conn_ctl, access.user, access.project_id), mail=mail,
                         seen_event=seen_mark(conn_ctl, access))
    from .. import dictionaries, local_tasks
    ws.extra = local_tasks.listing(conn, conn_ctl, access.user, access.project_id)
    org = dictionaries.active(conn_ctl)
    ws.test_words, ws.dictionary_version = dictionaries.test_words(org['content']), org['version']
    ws.sources = sources
    ws.banner = source_of(ps)  # the page's source banner from the same projection (PF-008)
    return ws


def source_of_ws(ws: workspace.Workspace) -> dict:
    return ws.banner


def materials(state: dict, scope: acl.Scope, today: date) -> list[dict]:
    """Materials table (PF-001) on the shared ACL projection: only materials the scope may see, with the linked task's
    id, title and due date only when the scope may also see that task (otherwise the row looks like a material without
    a linked task). Risks are computed on the same projection, so a risk derived from an invisible task cannot appear.
    The coordinator's projection is the full state."""
    view = acl.filter_state(state, scope)
    tasks, items = of(view, 'Task'), of(view, 'Material')
    reasons = {m['material_id']: m['reasons'] for m in reports.material_risks(items, tasks, today)}
    return [{'material_id': mid, **m, 'task_title': tasks.get(m.get('task_id') or '', {}).get('title', ''),
             'task_due': tasks.get(m.get('task_id') or '', {}).get('due_date', ''), 'reasons': reasons.get(mid, [])}
            for mid, m in sorted(items.items())]


def flow(state: dict, access: Access) -> dict:
    """Department graph from real dependencies and handoffs of the current snapshot."""
    tasks, visible = of(state, 'Task'), visible_tasks(state, access)
    mapping = (access.entry.get('workflow') or {}).get('departments', {})
    depts = sorted({f.get('department', '') for f in tasks.values()} | {h[k] for h in of(state, 'HandoffState').values()
                                                                        for k in ('from_department', 'to_department')})
    nodes = []
    for d in depts:  # workload of other departments is visible to the coordinator only
        own = [t for t, f in tasks.items() if f.get('department') == d and f.get('status') != 'DONE']
        counted = access.is_pm or d in access.departments
        nodes.append({'id': d, 'label': d, 'role': mapping.get(d, ''), 'open': len(own) if counted else None,
                      'mine': d in access.departments,
                      'blocked': sum(1 for t in own if state.get(('Readiness', t), {}).get('readiness') == 'BLOCKED'
                                     or tasks[t].get('status') == 'BLOCKED') if counted else None})
    edges = []
    for hid, h in sorted(of(state, 'HandoffState').items()):
        show = access.is_pm or h['to_department'] in access.departments or h['from_department'] in access.departments
        edges.append({'id': f'handoff:{hid}', 'kind': 'handoff', 'source': h['from_department'], 'target': h['to_department'],
                      'status': h['status'], 'label': f"{h.get('doc_id') or h['source_task_id']} {h.get('revision', '')}".strip(),
                      'items': [{'handoff_id': hid, 'source_task_id': h['source_task_id'], 'doc_id': h.get('doc_id', ''),
                                 'revision': h.get('revision', ''), 'due_date': h.get('due_date', ''),
                                 'reject_reason': h.get('reject_reason', '')}] if show else []})
    grouped: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for dep in of(state, 'Dependency').values():
        t, d = dep['task_id'], dep['depends_on_task_id']
        if t in tasks and d in tasks and tasks[t].get('department') != tasks[d].get('department'):
            grouped.setdefault((tasks[d]['department'], tasks[t]['department']), []).append((d, t))
    for (up, down), pairs in sorted(grouped.items()):
        waiting = [p for p in pairs if tasks[p[0]].get('status') != 'DONE']
        blocked = [p for p in pairs if state.get(('Readiness', p[1]), {}).get('readiness') == 'BLOCKED']
        edges.append({'id': f'dependency:{up}>{down}', 'kind': 'dependency', 'source': up, 'target': down,
                      'status': 'BLOCKED' if blocked else 'WAITING' if waiting else 'DONE',
                      'label': f"{len(pairs)} {'zależność' if len(pairs) == 1 else 'zależności'}",
                      'items': [{'from_task': a, 'to_task': b, 'from_title': tasks[a].get('title', ''),
                                 'to_title': tasks[b].get('title', ''), 'from_status': tasks[a].get('status'),
                                 'to_readiness': state.get(('Readiness', b), {}).get('readiness')}
                                for a, b in pairs if access.is_pm or a in visible or b in visible]})
    if not access.is_pm:  # department view: only links that start or end in the user's departments
        edges = [e for e in edges if e['source'] in access.departments or e['target'] in access.departments]
    open_edge = lambda e: e['status'] not in ('DONE', 'ACCEPTED')
    if access.is_pm:  # coordinator view: every open handoff and every open dependency chain
        return {'nodes': nodes, 'edges': edges, 'coordinator': True,
                'waits_on': [e for e in edges if e['kind'] == 'handoff' and open_edge(e)],
                'waited_by': [e for e in edges if e['kind'] == 'dependency' and open_edge(e)]}
    return {'nodes': nodes, 'edges': edges, 'coordinator': False,
            'waits_on': [e for e in edges if e['target'] in access.departments and open_edge(e)],
            'waited_by': [e for e in edges if e['source'] in access.departments and open_edge(e)]}


def documents(state: dict, access: Access) -> list[dict]:
    """Visibility policy: the coordinator sees every document; the owning department sees its documents with all
    receivers; a receiving department sees the document and only its own handoff; others see nothing."""
    hs = sorted(of(state, 'HandoffState').items())
    out = []
    for did, d in sorted(of(state, 'Document').items()):
        related = [(hid, h) for hid, h in hs if h.get('doc_id') == did]
        if not access.is_pm and d.get('department') not in access.departments:
            related = [(hid, h) for hid, h in related if h['to_department'] in access.departments]
            if not related:
                continue
        out.append({'doc_id': did, **d, 'handoffs': [{'handoff_id': hid, **h} for hid, h in related]})
    return out


def notifications(conn: sqlite3.Connection, access: Access, now: datetime, limit: int = 200) -> list[dict]:
    sql = ('SELECT id, recipient_role, event_type, priority, source_json, status, created_at FROM notifications '
           'WHERE project_id = ? AND created_at <= ?' + ('' if access.is_pm else ' AND recipient_role = ?') + ' ORDER BY id DESC LIMIT ?')
    args = (access.project_id, reports.utc_text(now)) + (() if access.is_pm else (access.role,)) + (limit,)
    out = []
    for nid, role, etype, prio, source, status, created in conn.execute(sql, args):
        s = json.loads(source)
        out.append({'id': nid, 'recipient_role': role, 'event_type': etype, 'priority': prio, 'status': status,
                    'entity': f"{s.get('entity_kind', '')} {s.get('entity_key', '')}".strip(), 'old': s.get('old', ''),
                    'new': s.get('new', ''), 'detail': s.get('detail', ''), 'document_locator': s.get('document_locator', ''),
                    'document_revision': s.get('document_revision', ''), 'at_local': reports.local_text(created)})
    return out


def history(conn: sqlite3.Connection, access: Access, state: dict | None, now: datetime) -> dict:
    checks = conn.execute('SELECT c.id, c.checked_at, c.as_of, c.outcome, c.error_code, c.snapshot_id, c.recovered, '
                          '(SELECT a.id FROM snapshot_activations a WHERE a.check_id = c.id) FROM source_checks c '
                          'WHERE c.project_id = ? AND c.checked_at <= ? ORDER BY c.id DESC LIMIT 100',
                          (access.project_id, reports.utc_text(now))).fetchall()
    keys = ('id', 'checked_at', 'as_of', 'outcome', 'error_code', 'snapshot_id', 'recovered', 'activation_id')
    return {'events': recent_events(conn, state, access, now, 200),
            'checks': [{**dict(zip(keys, c)), 'at_local': reports.local_text(c[1])} for c in checks]}


REPORT_TYPES = ('daily', 'weekly', 'analytics', 'department', 'external')


def report(conn: sqlite3.Connection, root: Path, access: Access, now: datetime, rtype: str, role: str | None) -> dict:
    """Managers: every report. Other roles: only their own department briefing (role is not taken from the URL)."""
    if rtype not in REPORT_TYPES:
        raise Forbidden(rtype)
    if not access.is_pm:
        if rtype != 'department' or (role and role != access.role):
            raise Forbidden(rtype)
        role = access.role
    if rtype == 'department':
        role = role or access.role
        if role not in reports.ROLES:  # Sprint 12 (A-01): an unknown department role in the address is not a server error
            raise Forbidden('role')
    r = reports.build(conn, root, access.project_id, rtype, now, role=role if rtype == 'department' else None)
    if rtype in ('daily', 'department', 'weekly') and r.get('sections') is not None:  # Sprint 09: app tasks, marked as such
        from .. import local_tasks
        scope = acl.scope_for(access.entry, access.role) if rtype == 'department' else None
        items = [f"{t['task_key']} · {t['title']} · {t['assignee']} ({t['department']}) · termin {t['due_date'] or 'brak'} · "
                 f"{reports_label(t['priority'])} · zadanie w aplikacji" for t in local_tasks.for_scope(conn, access.project_id, scope)]
        r['sections']['extra_tasks'] = items
        r.setdefault('section_status', {})['extra_tasks'] = 'OK' if items else 'EMPTY'
    return r


def reports_label(priority: str) -> str:
    return {'HIGH': 'priorytet wysoki', 'NORMAL': 'priorytet normalny', 'LOW': 'priorytet niski'}.get(priority, priority)


def search(conn: sqlite3.Connection, root: Path, user: dict, query: str, now: datetime, conn_ctl: sqlite3.Connection | None = None) -> list[dict]:
    """Sprint 11: one search for projects, tasks, devices and documents — each project on the user's ACL projection."""
    q = query.strip().casefold()
    if len(q) < 2:
        return []
    results = []
    names = {}
    if conn_ctl is not None:
        from .. import control
        names = {p['project_id']: p['name'] for p in control.projects(conn_ctl)}
    for pid in sorted(user['projects']):
        if q in pid.casefold() or q in (names.get(pid) or '').casefold():
            results.append({'project_id': pid, 'kind': 'Projekt', 'id': pid, 'title': names.get(pid) or pid, 'meta': t_role(user['projects'][pid]),
                            'href': f'/p/{pid}/dashboard'})
    for pid in sorted(user['projects']):
        try:
            access = access_for(user, pid, root)
        except Forbidden:
            continue
        _, state = snapshot(conn, access, now)
        if state is None:
            continue
        view = acl.filter_state(state, acl.scope_for(access.entry, access.role))
        for tag, e in sorted(of(view, 'Equipment').items()):
            if q in tag.casefold() or q in (e.get('name') or e.get('description') or '').casefold():
                results.append({'project_id': pid, 'kind': 'Urządzenie', 'id': tag, 'title': e.get('name') or e.get('description') or '',
                                'meta': e.get('cabinet', ''), 'href': f'/p/{pid}/cards#card-{tag}'})
        for tid in sorted(visible_tasks(state, access)):
            t = state[('Task', tid)]
            if q in tid.casefold() or q in t.get('title', '').casefold():
                results.append({'project_id': pid, 'kind': 'Zadanie', 'id': tid, 'title': t.get('title', ''),
                                'meta': t.get('department', ''), 'href': f'/p/{pid}/project#task-{tid}'})
        for d in documents(state, access):
            did = d['doc_id']
            if q in did.casefold() or q in d.get('title', '').casefold():
                results.append({'project_id': pid, 'kind': 'Dokument', 'id': did, 'title': d.get('title', ''),
                                'meta': f"rev. {d.get('revision', '')}", 'href': f'/p/{pid}/documents#doc-{did}'})
    return results[:60]


def t_role(role: str) -> str:
    from .i18n import t
    return t(role)

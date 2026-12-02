"""P02 workflow & infoflow engine: pure, deterministic functions over snapshot states.

State = {(kind, key): {field: value}} with string values (Task, Document, Dependency, Handoff, Material, Change).
derive() adds computed entities (HandoffState, Readiness, Finding) without touching source fields; detect()
compares two derived states by stable keys; route() maps business events to logical recipients (roles) from
explicit project configuration. No I/O, clock, transport or LLM here.
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Callable

ROLES = ('PROJECT_MANAGER', 'ELECTRICAL_ENGINEERING', 'INSTRUMENTATION_ENGINEERING', 'AUTOMATION_ENGINEERING',
         'PURCHASING', 'WAREHOUSE', 'ASSEMBLY', 'COMMISSIONING')
SELECTORS = ('owner', 'receivers', 'sender', 'dependents', 'impacted', 'coordinator')
PRIORITIES = ('LOW', 'NORMAL', 'HIGH')
TASK_FIELDS = {'status': 'TASK_STATUS_CHANGED', 'due_date': 'TASK_DUE_DATE_CHANGED',
               'owner': 'TASK_OWNER_CHANGED', 'department': 'TASK_DEPARTMENT_CHANGED'}
EVENT_TYPES = frozenset({
    'BASELINE_CREATED', 'SOURCE_UNAVAILABLE', 'SOURCE_RECOVERED', 'TASK_ADDED', 'TASK_REMOVED', *TASK_FIELDS.values(),
    'TASK_READINESS_CHANGED', 'DOCUMENT_ADDED', 'DOCUMENT_REMOVED', 'DOCUMENT_REVISION_APPROVED',
    'DEPENDENCY_ADDED', 'DEPENDENCY_REMOVED', 'HANDOFF_ADDED', 'HANDOFF_REMOVED', 'HANDOFF_READY',
    'HANDOFF_ACCEPTED', 'HANDOFF_REJECTED', 'HANDOFF_REACCEPTANCE_REQUIRED', 'HANDOFF_WITHDRAWN',
    'MATERIAL_ADDED', 'MATERIAL_REMOVED', 'MATERIAL_STATUS_CHANGED', 'MATERIAL_SHORTAGE', 'MATERIAL_ETA_CHANGED',
    'CHANGE_PROPOSED', 'CHANGE_REMOVED', 'CHANGE_STATUS_CHANGED', 'FINDING_RAISED', 'FINDING_RESOLVED',
    'RECORD_ADDED', 'RECORD_REMOVED', 'RECORD_CHANGED'})
State = dict[tuple[str, str], dict[str, str]]


@dataclass(frozen=True)
class Event:
    event_type: str
    entity_kind: str
    entity_key: str
    field: str = ''
    old: str = ''
    new: str = ''


@dataclass(frozen=True)
class Notification:
    recipient_role: str
    event: Event
    priority: str
    issue: str = ''   # coordinator issue code (routing problem); empty for regular notifications
    detail: str = ''

    @property
    def event_type(self) -> str:
        return self.issue or self.event.event_type


def _key(*parts: str) -> str:
    return json.dumps(list(parts), separators=(',', ':'), ensure_ascii=False)


def _of(state: State, kind: str) -> dict[str, dict[str, str]]:
    return {k: f for (kd, k), f in state.items() if kd == kind}


def _cycle_members(nodes: set[str], edges: dict[str, set[str]]) -> set[str]:
    """Tasks inside dependency cycles (iterative Tarjan SCC; self-dependency counts)."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    members: set[str] = set()
    for root in sorted(nodes):
        if root in index:
            continue
        index[root] = low[root] = len(index)
        stack.append(root)
        on_stack.add(root)
        work = [(root, iter(sorted(edges.get(root, set()) & nodes)))]
        while work:
            v, children = work[-1]
            for w in children:
                if w not in index:
                    index[w] = low[w] = len(index)
                    stack.append(w)
                    on_stack.add(w)
                    work.append((w, iter(sorted(edges.get(w, set()) & nodes))))
                    break
                if w in on_stack:
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == index[v]:
                    component = []
                    while True:
                        w = stack.pop()
                        on_stack.discard(w)
                        component.append(w)
                        if w == v:
                            break
                    if len(component) > 1 or v in edges.get(v, set()):
                        members.update(component)
    return members


def derive(state: State, stale_decisions: frozenset[str] | set[str] = frozenset()) -> State:
    """Add HandoffState, Readiness and Finding entities. Source entities are returned unchanged.

    stale_decisions: handoff IDs whose recorded decision was carried over from an earlier binding
    (revision, sender, receiver, deliverable) — determined from history by the store; ignored here."""
    tasks, docs, handoffs, materials = (_of(state, k) for k in ('Task', 'Document', 'Handoff', 'Material'))
    deps = [(f['task_id'], f['depends_on_task_id']) for f in _of(state, 'Dependency').values()]
    out: State = dict(state)
    hstates: dict[str, dict[str, str]] = {}
    for hid, h in handoffs.items():
        doc_id = h.get('doc_id', '')
        if doc_id:  # deliverable = approved document revision
            doc = docs.get(doc_id, {})
            available = doc.get('status') == 'APPROVED'
            revision = doc.get('revision', '') if available else ''
            handed_over = doc.get('approved_at', '') if available else ''
        else:  # deliverable = completed source task (DONE means READY, never ACCEPTED)
            available = tasks.get(h['source_task_id'], {}).get('status') == 'DONE'
            revision = handed_over = ''
        applies = bool(available and h.get('decision') and hid not in stale_decisions
                       and h.get('decision_revision', '') == revision and h.get('decided_at', '') >= handed_over)
        s = {'status': 'PENDING' if not available else (h['decision'] if applies else 'READY'),
             'source_task_id': h['source_task_id'], 'from_department': h['from_department'],
             'to_department': h['to_department']}
        for field, value in (('doc_id', doc_id), ('revision', revision), ('handed_over_at', handed_over),
                             ('due_date', h.get('due_date', '')), ('decided_at', h.get('decided_at', '') if applies else ''),
                             ('reject_reason', h.get('reject_reason', '') if applies else '')):
            if value:
                s[field] = value
        hstates[hid] = out[('HandoffState', hid)] = s

    preds: dict[str, set[str]] = defaultdict(set)
    for t, d in deps:
        preds[t].add(d)
    cyclic = _cycle_members(set(tasks), preds)
    findings: dict[str, dict[str, str]] = {}
    for t, d in deps:
        if t not in tasks or d not in tasks:
            findings[_key('MISSING_DEPENDENCY', t, d)] = {'code': 'MISSING_DEPENDENCY', 'task_id': t, 'depends_on': d}
    for t in sorted(cyclic):
        findings[_key('DEPENDENCY_CYCLE', t)] = {'code': 'DEPENDENCY_CYCLE', 'task_id': t}
    for hid, s in hstates.items():
        if tasks.get(s['source_task_id'], {}).get('status') == 'DONE' and s['status'] != 'ACCEPTED':
            findings[_key('DONE_WITHOUT_ACCEPTED_HANDOFF', hid)] = {'code': 'DONE_WITHOUT_ACCEPTED_HANDOFF', 'handoff_id': hid}
    out.update({('Finding', k): v for k, v in findings.items()})

    for tid, t in tasks.items():
        if t.get('status') == 'DONE':
            out[('Readiness', tid)] = {'readiness': 'DONE'}
            continue
        p = preds.get(tid, set())
        open_preds = [d for d in p if d in tasks and tasks[d].get('status') != 'DONE']
        own_materials = [m for m in materials.values() if m.get('task_id') == tid and m.get('status') != 'DELIVERED']
        waits = sorted([f'task:{d}' for d in open_preds]
                       + [f'handoff:{hid}' for hid, s in hstates.items() if s['source_task_id'] in p
                          and s['to_department'] == t.get('department') and s['status'] != 'ACCEPTED']
                       + [f'material:{mid}' for mid, m in materials.items()
                          if m.get('task_id') == tid and m.get('status') != 'DELIVERED'])
        due = t.get('due_date', '')
        risk = (any(tasks[d].get('status') == 'BLOCKED' or (due and tasks[d].get('due_date', '') > due) for d in open_preds)
                or any(m.get('status') == 'SHORTAGE' or (due and m.get('eta', '') > due) for m in own_materials))
        blocked = t.get('status') == 'BLOCKED' or tid in cyclic or any(d not in tasks for d in p)
        readiness = 'BLOCKED' if blocked else 'READY' if not waits else 'AT_RISK' if risk else 'WAITING'
        out[('Readiness', tid)] = {'readiness': readiness, **({'waiting_on': ','.join(waits)} if waits else {})}
    return out


# --- change detection ---

def _task(key: str, old: dict | None, new: dict | None) -> list[Event]:
    if old is None:
        return [Event('TASK_ADDED', 'Task', key)]
    if new is None:
        return [Event('TASK_REMOVED', 'Task', key)]
    return [Event(t, 'Task', key, f, old.get(f, ''), new.get(f, '')) for f, t in TASK_FIELDS.items()
            if old.get(f, '') != new.get(f, '')]


def _presence(kind: str, prefix: str, added: str = 'ADDED') -> Callable[[str, dict | None, dict | None], list[Event]]:
    def rule(key: str, old: dict | None, new: dict | None) -> list[Event]:
        if old is None:
            return [Event(f'{prefix}_{added}', kind, key)]
        if new is None:
            return [Event(f'{prefix}_REMOVED', kind, key)]
        return []
    return rule


def _document(key: str, old: dict | None, new: dict | None) -> list[Event]:
    events = _presence('Document', 'DOCUMENT')(key, old, new)
    if new and new.get('status') == 'APPROVED' and (old is None or old.get('status') != 'APPROVED'
                                                    or old.get('revision') != new.get('revision')):
        events.append(Event('DOCUMENT_REVISION_APPROVED', 'Document', key, 'revision', (old or {}).get('revision', ''),
                            new.get('revision', '')))
    return events


def _handoff_state(key: str, old: dict | None, new: dict | None) -> list[Event]:
    if new is None:
        return []  # HANDOFF_REMOVED comes from the source entity
    o, n = (old or {}).get('status', ''), new['status']
    same_revision = (old or {}).get('revision', '') == new.get('revision', '')
    if n == 'READY':
        if o in ('ACCEPTED', 'REJECTED'):
            event_type = 'HANDOFF_REACCEPTANCE_REQUIRED'
        elif o != 'READY' or not same_revision:
            event_type = 'HANDOFF_READY'
        else:
            return []
    elif n == o and same_revision:
        return []
    elif n in ('ACCEPTED', 'REJECTED'):
        event_type = f'HANDOFF_{n}'
    elif old is None:
        return []  # new PENDING handoff: HANDOFF_ADDED is enough
    else:
        event_type = 'HANDOFF_WITHDRAWN'
    return [Event(event_type, 'HandoffState', key, 'status', o, n)]


def _material(key: str, old: dict | None, new: dict | None) -> list[Event]:
    events = _presence('Material', 'MATERIAL')(key, old, new)
    if old and new:
        if old.get('status') != new.get('status'):
            events.append(Event('MATERIAL_SHORTAGE' if new.get('status') == 'SHORTAGE' else 'MATERIAL_STATUS_CHANGED',
                                'Material', key, 'status', old.get('status', ''), new.get('status', '')))
        if old.get('eta', '') != new.get('eta', ''):
            events.append(Event('MATERIAL_ETA_CHANGED', 'Material', key, 'eta', old.get('eta', ''), new.get('eta', '')))
    return events


def _change(key: str, old: dict | None, new: dict | None) -> list[Event]:
    events = _presence('Change', 'CHANGE', added='PROPOSED')(key, old, new)
    if old and new and old.get('status') != new.get('status'):
        events.append(Event('CHANGE_STATUS_CHANGED', 'Change', key, 'status', old.get('status', ''), new.get('status', '')))
    return events


def _readiness(key: str, old: dict | None, new: dict | None) -> list[Event]:
    if old is None or new is None or old['readiness'] == new['readiness'] or 'DONE' in (old['readiness'], new['readiness']):
        return []  # completion/reopening is already reported by TASK_STATUS_CHANGED
    return [Event('TASK_READINESS_CHANGED', 'Readiness', key, 'readiness', old['readiness'], new['readiness'])]


def _finding(key: str, old: dict | None, new: dict | None) -> list[Event]:
    if old is None:
        return [Event('FINDING_RAISED', 'Finding', key, 'code', '', new['code'])]
    if new is None:
        return [Event('FINDING_RESOLVED', 'Finding', key, 'code', old['code'], '')]
    return []


def _record(key: str, old: dict | None, new: dict | None, kind: str = 'Record') -> list[Event]:
    """Generic records from mapped sources (Equipment, IOPoint, Commissioning): one event per record change."""
    if old is None:
        return [Event('RECORD_ADDED', kind, key)]
    if new is None:
        return [Event('RECORD_REMOVED', kind, key)]
    changed = sorted(f for f in set(old) | set(new) if old.get(f, '') != new.get(f, ''))
    if not changed:
        return []
    return [Event('RECORD_CHANGED', kind, key, ','.join(changed), json.dumps({f: old.get(f, '') for f in changed}, ensure_ascii=False),
                  json.dumps({f: new.get(f, '') for f in changed}, ensure_ascii=False))]


RECORD_KINDS = ('Equipment', 'IOPoint', 'Commissioning')
RULES = {'Task': _task, 'Document': _document, 'Dependency': _presence('Dependency', 'DEPENDENCY'),
         'Handoff': _presence('Handoff', 'HANDOFF'), 'HandoffState': _handoff_state, 'Material': _material,
         'Change': _change, 'Readiness': _readiness, 'Finding': _finding}


def detect(prev: State, new: State) -> list[Event]:
    """Business events between two derived states, keyed by stable IDs (row order and formatting are ignored)."""
    events: list[Event] = []
    for kind, key in sorted(set(prev) | set(new)):
        old, cur = prev.get((kind, key)), new.get((kind, key))
        if old != cur:
            events += RULES[kind](key, old, cur) if kind in RULES else _record(key, old, cur, kind)
    return events


# --- routing ---

def validate_config(cfg: Any) -> None:
    """Explicit project workflow configuration: roles only (no people or e-mail addresses)."""
    ok = (isinstance(cfg, dict) and cfg.get('coordinator') in ROLES
          and isinstance(cfg.get('departments'), dict)
          and all(isinstance(k, str) and k and v in ROLES for k, v in cfg['departments'].items())
          and isinstance(cfg.get('rules'), dict)
          and all(e in EVENT_TYPES and isinstance(s, list) and all(x in ROLES or x in SELECTORS for x in s)
                  for e, s in cfg['rules'].items())
          and isinstance(cfg.get('priorities', {}), dict)
          and all(e in EVENT_TYPES and p in PRIORITIES for e, p in cfg.get('priorities', {}).items()))
    if not ok:
        raise ValueError('WORKFLOW_CONFIG_INVALID')


def _departments(selector: str, ev: Event, look: State) -> set[str]:
    kind, key = ev.entity_kind, ev.entity_key
    e = look.get((kind, key), {})
    tasks = _of(look, 'Task')
    task_dept = lambda t: tasks.get(t, {}).get('department', '')
    if selector == 'owner':
        if kind == 'Task' and ev.field == 'department':
            found = {ev.old, ev.new}
        elif kind in ('Task', 'Document', 'Material', 'Change', *RECORD_KINDS):
            found = {e.get('department', '')}
        elif kind in ('Handoff', 'HandoffState'):
            found = {e.get('from_department', '')}
        elif kind == 'Dependency':
            found = {task_dept(e.get('task_id', ''))}
        elif kind in ('Readiness', 'TaskPlan'):  # Sprint 11: plan dates belong to the task's department
            found = {task_dept(key)}
        else:
            found = set()
    elif selector == 'sender':
        found = {e.get('from_department', '')} if kind in ('Handoff', 'HandoffState') else set()
    elif selector == 'receivers':
        handoffs = _of(look, 'Handoff').values()
        if kind in ('Handoff', 'HandoffState'):
            found = {e.get('to_department', '')}
        elif kind == 'Document':
            found = {h['to_department'] for h in handoffs if h.get('doc_id') == key}
        elif kind == 'Task':
            found = {h['to_department'] for h in handoffs if h['source_task_id'] == key}
        else:
            found = set()
    elif selector == 'dependents' and kind in ('Task', 'Readiness'):
        found = {task_dept(d['task_id']) for d in _of(look, 'Dependency').values() if d['depends_on_task_id'] == key}
    elif selector == 'impacted':
        if kind == 'Material':
            found = {task_dept(e.get('task_id', ''))}
        elif kind == 'Change':
            found = {task_dept(t.strip()) for t in e.get('affected_task_ids', '').split(',') if t.strip()}
        elif kind == 'Dependency':
            found = {task_dept(e.get('depends_on_task_id', ''))}
        else:
            found = set()
    else:
        found = set()
    return found - {''}


def route(events: list[Event], prev: State, new: State, cfg: dict) -> list[Notification]:
    """Logical recipients per explicit rules; ambiguity becomes a coordinator issue, never a guess."""
    look = {**prev, **new}
    coordinator, mapping, priorities = cfg['coordinator'], cfg['departments'], cfg.get('priorities', {})
    notes: list[Notification] = []
    for ev in events:
        selectors = cfg['rules'].get(ev.event_type)
        if selectors is None:
            notes.append(Notification(coordinator, ev, 'HIGH', 'ROUTING_NO_RULE'))
            continue
        roles: set[str] = set()
        unmapped: set[str] = set()
        for selector in selectors:
            if selector in ROLES or selector == 'coordinator':
                roles.add(coordinator if selector == 'coordinator' else selector)
                continue
            for dept in _departments(selector, ev, look):
                (roles.add(mapping[dept]) if dept in mapping else unmapped.add(dept))
        notes += [Notification(coordinator, ev, 'HIGH', 'ROUTING_UNMAPPED_DEPARTMENT', d) for d in sorted(unmapped)]
        if not roles and not unmapped:
            notes.append(Notification(coordinator, ev, 'HIGH', 'ROUTING_NO_RECIPIENT'))
        notes += [Notification(r, ev, priorities.get(ev.event_type, 'NORMAL')) for r in sorted(roles)]
    return notes

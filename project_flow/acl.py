"""Shared data-visibility rules (Sprint 07 / P05-02) for the web views, the approval engine, the Copilot context and
the Mail Center. Pure functions over a derived project state; the role always comes from the database.

Coordinator (PROJECT_MANAGER) sees everything. A department role sees: its own tasks and tasks linked to them by
dependencies or incoming handoffs; documents it owns or receives; handoffs it sends or receives; materials, changes and
mapped records (equipment, I/O points, commissioning) of its departments or of its visible tasks. Everything else is
invisible — and "invisible" must look exactly like "does not exist" to the caller.

Field level (PF-001): a visible record keeps only links to tasks the scope may see — a material linked to an invisible
task looks like a material without a linked task, a change lists only the visible affected tasks. Anything derived from
records (risks, counts, readiness explanations) must be computed on this projection, never on the full state.
"""
from __future__ import annotations

from dataclasses import dataclass, field

PM = 'PROJECT_MANAGER'


@dataclass(frozen=True)
class Scope:
    project_id: str
    role: str | None
    departments: frozenset = field(default_factory=frozenset)

    @property
    def is_pm(self) -> bool:
        return self.role == PM


def scope_for(entry: dict, role: str | None) -> Scope:
    depts = frozenset(d for d, r in ((entry.get('workflow') or {}).get('departments') or {}).items() if r == role)
    return Scope(entry['project_id'], role, depts)


def _of(state: dict, kind: str) -> dict:
    return {k: f for (kd, k), f in state.items() if kd == kind}


def visible_tasks(state: dict, scope: Scope) -> set[str]:
    tasks = _of(state, 'Task')
    if scope.is_pm:
        return set(tasks)
    mine = {t for t, f in tasks.items() if f.get('department') in scope.departments}
    deps = [(f.get('task_id'), f.get('depends_on_task_id')) for f in _of(state, 'Dependency').values()]
    related = {d for t, d in deps if t in mine} | {t for t, d in deps if d in mine}
    related |= {h.get('source_task_id') for h in list(_of(state, 'HandoffState').values()) + list(_of(state, 'Handoff').values())
                if h.get('to_department') in scope.departments}
    return (mine | related) & set(tasks)


def visible(state: dict, kind: str, key: str, scope: Scope | None, tasks: set[str] | None = None) -> bool:
    """None scope = the system itself (deterministic generators); a missing role sees nothing.
    `tasks` may pass visible_tasks(state, scope) precomputed by a caller that checks many records."""
    if scope is None:
        return True
    if scope.is_pm:
        return (kind, key) in state
    if scope.role is None or (kind, key) not in state:
        return False
    e, depts = state[(kind, key)], scope.departments
    if kind in ('Task', 'Readiness', 'Dependency', 'Material', 'Change') and tasks is None:
        tasks = visible_tasks(state, scope)
    if kind in ('Task', 'Readiness'):
        return key in tasks
    if kind == 'Document':
        return e.get('department') in depts or any(h.get('doc_id') == key and h.get('to_department') in depts
                                                   for h in _of(state, 'Handoff').values())
    if kind in ('Handoff', 'HandoffState'):
        return e.get('from_department') in depts or e.get('to_department') in depts
    if kind == 'Dependency':
        return e.get('task_id') in tasks or e.get('depends_on_task_id') in tasks
    if kind == 'Material':
        return e.get('department') in depts or e.get('task_id') in tasks
    if kind == 'Change':
        return e.get('department') in depts or any(t.strip() in tasks for t in (e.get('affected_task_ids') or '').split(','))
    if kind in ('Equipment', 'IOPoint', 'Commissioning'):
        return e.get('department') in depts
    return False


def redact(kind: str, fields: dict, tasks: set[str]) -> dict:
    """Fields of a visible record without links to tasks outside `tasks` (the scope's visible tasks)."""
    if kind == 'Material' and fields.get('task_id') and fields['task_id'] not in tasks:
        return {**fields, 'task_id': ''}
    if kind == 'Change' and fields.get('affected_task_ids'):
        ids = [t.strip() for t in fields['affected_task_ids'].split(',') if t.strip()]
        kept = [t for t in ids if t in tasks]
        if kept != ids:
            return {**fields, 'affected_task_ids': ', '.join(kept)}
    return fields


def filter_state(state: dict, scope: Scope | None) -> dict:
    """The authorised view of a state: only entities the scope may see (findings only for the coordinator), each with
    only the fields the scope may see (see redact)."""
    if scope is None or scope.is_pm:
        return dict(state)
    tasks = visible_tasks(state, scope) if scope.role is not None else set()
    return {k: redact(k[0], v, tasks) for k, v in state.items()
            if k[0] != 'Finding' and visible(state, k[0], k[1], scope, tasks)}

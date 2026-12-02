"""Sprint 09 / ETAP H: additional tasks created in the application (contract: docs/EXTRA_TASKS.md).

A LocalTask is NOT a source record: its key LT-<n> is assigned here, it never enters the consolidated model as a Task,
and nothing is written to a workbook. Authorization is deterministic and read from the control database on every
call (the role is never taken from the request): the coordinator sees and assigns everything in the project; a
department member sees tasks assigned to or created by them and tasks of their departments, and assigns to themself or
to people of their own department. Edits are versioned (optimistic concurrency); the history is append-only.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta

from . import acl, connect, control, store

STATUSES = ('OPEN', 'IN_PROGRESS', 'DONE', 'CANCELLED')
PRIORITIES = ('LOW', 'NORMAL', 'HIGH')
OPEN_STATES = ('OPEN', 'IN_PROGRESS')
COLUMNS = ('id', 'project_id', 'task_key', 'title', 'description', 'department', 'assignee', 'due_date', 'priority', 'status',
           'related', 'created_by', 'created_at', 'updated_at', 'version')
EDITABLE = ('title', 'description', 'assignee', 'due_date', 'priority', 'status')
# Sprint 11: a task not tied to any project ("zadanie bez projektu") uses the reserved project code '' — project codes have
# at least two characters (control.PROJECT_CODE), so it cannot collide with a project. Visible and editable only by its
# author and the person responsible; assignable to oneself or to a person who shares a project with the author.
PERSONAL = ''
RESEND_WINDOW = timedelta(seconds=30)  # the same form sent again within this time is the same task


class TaskError(ValueError):
    """A request that breaks the contract (message in Polish, shown to the user)."""


class NotFound(LookupError):
    """Missing or not visible — the two look the same to the caller."""


def _one(form: dict, key: str, default: str = '') -> str:
    value = form.get(key, default)
    if isinstance(value, list):
        value = value[0] if value else default
    return str(value if value is not None else default).strip()


@contextmanager
def _tx(conn: sqlite3.Connection):
    conn.execute('BEGIN IMMEDIATE')
    try:
        yield
    except BaseException:
        conn.execute('ROLLBACK')
        raise
    conn.execute('COMMIT')


def _context(conn_ctl, user: dict, project_id: str) -> tuple[dict, str, acl.Scope]:
    if project_id == PERSONAL:
        if conn_ctl.execute('SELECT 1 FROM users WHERE id = ? AND active = 1', (user.get('id'),)).fetchone() is None:
            raise NotFound(project_id)
        return {'project_id': PERSONAL, 'workflow': {}}, '', acl.Scope(PERSONAL, None, frozenset())
    entry = next((e for e in control.registry(conn_ctl) if e['project_id'] == project_id), None)
    row = conn_ctl.execute('SELECT p.role FROM user_projects p JOIN users u ON u.id = p.user_id WHERE p.user_id = ? AND p.project_id = ? '
                           'AND u.active = 1', (user.get('id'), project_id)).fetchone()
    if entry is None or row is None:
        raise NotFound(project_id)
    return entry, row[0], acl.scope_for(entry, row[0])


def members(conn_ctl, project_id: str) -> list[dict]:
    rows = conn_ctl.execute('SELECT u.username, u.display_name, p.role FROM user_projects p JOIN users u ON u.id = p.user_id '
                            'WHERE p.project_id = ? AND u.active = 1 ORDER BY u.display_name', (project_id,)).fetchall()
    return [{'username': r[0], 'display_name': r[1], 'role': r[2]} for r in rows]


def colleagues(conn_ctl, username: str) -> list[dict]:
    """People `username` may assign a task to (the user themself first): in every project of the user, the same rule
    as for project tasks — the coordinator any member, a department member the people of their own departments.
    No wider list of names is revealed than the project assignment rule already shows."""
    me = conn_ctl.execute('SELECT id, display_name FROM users WHERE username = ? AND active = 1', (username,)).fetchone()
    if me is None:
        return []
    found = {username: {'username': username, 'display_name': me[1], 'role': ''}}
    entries = {e['project_id']: e for e in control.registry(conn_ctl)}
    for pid, role in conn_ctl.execute('SELECT project_id, role FROM user_projects WHERE user_id = ?', (me[0],)).fetchall():
        entry = entries.get(pid)
        if entry is None:
            continue
        scope = acl.scope_for(entry, role)
        for m in members(conn_ctl, pid):
            if scope.is_pm or department_of(entry, m['role']) in scope.departments:
                found.setdefault(m['username'], {'username': m['username'], 'display_name': m['display_name'], 'role': ''})
    return sorted(found.values(), key=lambda m: (m['username'] != username, m['display_name']))


def department_of(entry: dict, role: str) -> str:
    depts = sorted(d for d, r in ((entry.get('workflow') or {}).get('departments') or {}).items() if r == role)
    return depts[0] if depts else role


def _row(r) -> dict:
    return dict(zip(COLUMNS, r))


def _visible(task: dict, me: str, scope: acl.Scope) -> bool:
    return scope.is_pm or task['assignee'] == me or task['created_by'] == me or task['department'] in scope.departments


def _can_edit(task: dict, me: str, scope: acl.Scope) -> bool:
    return scope.is_pm or task['assignee'] == me or task['created_by'] == me


def _assignee(conn_ctl, entry: dict, scope: acl.Scope, me: str, username: str) -> tuple[str, str]:
    if entry['project_id'] == PERSONAL:
        if username not in {m['username'] for m in colleagues(conn_ctl, me)}:
            raise TaskError('Zadanie bez projektu możesz przypisać sobie lub osobie, której przydzielasz zadania w swoim projekcie.')
        return username, ''
    member = next((m for m in members(conn_ctl, entry['project_id']) if m['username'] == username), None)
    if member is None:
        raise TaskError('Osoba odpowiedzialna musi mieć rolę w projekcie.')
    dept = department_of(entry, member['role'])
    if not scope.is_pm and username != me and dept not in scope.departments:
        raise TaskError('Możesz przypisać zadanie sobie lub osobie ze swojego działu (dowolnej osobie przypisuje kierownik projektu).')
    return username, dept


def _due(value: str) -> str | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise TaskError('Termin podaj jako datę (RRRR-MM-DD).') from exc


def _related(conn_data, entry: dict, scope: acl.Scope, value: str, now: datetime) -> str:
    if not value:
        return ''
    if entry['project_id'] == PERSONAL:
        raise TaskError('Zadanie bez projektu nie odwołuje się do rekordów projektu.')
    if len(value) > 60:
        raise TaskError('Odwołanie do rekordu jest za długie.')
    ps = connect.project_state(conn_data, entry, store.utc_stamp(now))
    view = acl.filter_state(ps['state'] or {}, scope)
    if value not in {key for (_, key) in view}:
        raise TaskError(f'Rekord {value} nie istnieje lub jest niewidoczny w Twoim zakresie.')
    return value


def _event(conn_data, task_id: int, action: str, actor: str, at: str, field: str | None = None, old=None, new=None, comment=None):
    conn_data.execute('INSERT INTO local_task_events (task_id, action, field, old_value, new_value, comment, actor, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                      (task_id, action, field, None if old is None else str(old), None if new is None else str(new), comment, actor, at))


def create(conn_data, conn_ctl, user: dict, project_id: str, form: dict, now: datetime) -> str:
    entry, role, scope = _context(conn_ctl, user, project_id)
    me = user['username']
    title = _one(form, 'title')
    if not 3 <= len(title) <= 200:
        raise TaskError('Tytuł zadania: od 3 do 200 znaków.')
    description = _one(form, 'description')
    if len(description) > 4000:
        raise TaskError('Opis zadania: najwyżej 4000 znaków.')
    priority = _one(form, 'priority', 'NORMAL') or 'NORMAL'
    if priority not in PRIORITIES:
        raise TaskError('Nieznany priorytet.')
    assignee, dept = _assignee(conn_ctl, entry, scope, me, _one(form, 'assignee') or me)
    due = _due(_one(form, 'due_date'))
    related = _related(conn_data, entry, scope, _one(form, 'related'), now)
    at = store.utc_stamp(now)
    with _tx(conn_data):
        # Sprint 12 (L): the same form sent twice (double click, refresh, back and send) is one task
        again = conn_data.execute("SELECT task_key FROM local_tasks WHERE project_id = ? AND title = ? AND description = ? AND assignee = ? AND due_date IS ? "
                                  "AND priority = ? AND related = ? AND created_by = ? AND status = 'OPEN' AND created_at >= ? ORDER BY id DESC LIMIT 1",
                                  (project_id, title, description, assignee, due, priority, related, me,
                                   store.utc_stamp(now - RESEND_WINDOW))).fetchone()
        if again:
            return again[0]
        cur = conn_data.execute("INSERT INTO local_tasks (project_id, task_key, title, description, department, assignee, due_date, priority, "
                                "status, related, created_by, created_at, updated_at) VALUES (?, 'LT-0', ?, ?, ?, ?, ?, ?, 'OPEN', ?, ?, ?, ?)",
                                (project_id, title, description, dept, assignee, due, priority, related, me, at, at))
        key = f'LT-{cur.lastrowid}'  # assigned by the application, never by the form
        conn_data.execute('UPDATE local_tasks SET task_key = ? WHERE id = ?', (key, cur.lastrowid))
        _event(conn_data, cur.lastrowid, 'CREATED', me, at)
    return key


def _load(conn_data, project_id: str, key: str) -> dict:
    row = conn_data.execute(f'SELECT {", ".join(COLUMNS)} FROM local_tasks WHERE project_id = ? AND task_key = ?', (project_id, key)).fetchone()
    if row is None:
        raise NotFound(key)
    return _row(row)


def get(conn_data, conn_ctl, user: dict, project_id: str, key: str) -> dict:
    _, _, scope = _context(conn_ctl, user, project_id)
    task = _load(conn_data, project_id, key)
    if not _visible(task, user['username'], scope):
        raise NotFound(key)
    task['history'] = [dict(zip(('action', 'field', 'old', 'new', 'comment', 'actor', 'at'), r)) for r in conn_data.execute(
        'SELECT action, field, old_value, new_value, comment, actor, at FROM local_task_events WHERE task_id = ? ORDER BY id', (task['id'],))]
    task['can_edit'] = _can_edit(task, user['username'], scope)
    return task


def listing(conn_data, conn_ctl, user: dict, project_id: str, include_closed: bool = False, only_mine: bool = False) -> list[dict]:
    _, _, scope = _context(conn_ctl, user, project_id)
    states = STATUSES if include_closed else OPEN_STATES
    rows = conn_data.execute(f'SELECT {", ".join(COLUMNS)} FROM local_tasks WHERE project_id = ? AND status IN ({",".join("?" * len(states))}) '
                             'ORDER BY coalesce(due_date, \'9999\'), id', (project_id, *states)).fetchall()
    me = user['username']
    out = [_row(r) for r in rows]
    out = [t for t in out if _visible(t, me, scope) and (not only_mine or t['assignee'] == me)]
    order = {'HIGH': 0, 'NORMAL': 1, 'LOW': 2}
    return sorted(out, key=lambda t: (t['status'] not in OPEN_STATES, order[t['priority']], t['due_date'] or '9999', t['id']))


def update(conn_data, conn_ctl, user: dict, project_id: str, key: str, form: dict, now: datetime) -> dict:
    entry, _, scope = _context(conn_ctl, user, project_id)
    me = user['username']
    task = _load(conn_data, project_id, key)
    if not _visible(task, me, scope):
        raise NotFound(key)
    if not _can_edit(task, me, scope):
        raise TaskError('Zmienia osoba odpowiedzialna, autor zadania lub kierownik projektu.')
    changes = {}
    for field in EDITABLE:
        if field not in form:
            continue
        value = _one(form, field)
        if field == 'status' and value not in STATUSES:
            raise TaskError('Nieznany status zadania.')
        if field == 'priority' and value not in PRIORITIES:
            raise TaskError('Nieznany priorytet.')
        if field == 'title' and not 3 <= len(value) <= 200:
            raise TaskError('Tytuł zadania: od 3 do 200 znaków.')
        if field == 'description' and len(value) > 4000:
            raise TaskError('Opis zadania: najwyżej 4000 znaków.')
        if field == 'due_date':
            value = _due(value)
        if field == 'assignee':
            value, dept = _assignee(conn_ctl, entry, scope, me, value or me)
            if dept != task['department']:
                changes['department'] = dept
        if value != task[field]:
            changes[field] = value
    try:
        version = int(_one(form, 'version'))
    except ValueError as exc:
        raise TaskError('Brak wersji zadania — odśwież stronę.') from exc
    if not changes:
        return task
    at = store.utc_stamp(now)
    with _tx(conn_data):
        sets = ', '.join(f'{k} = ?' for k in changes)
        cur = conn_data.execute(f'UPDATE local_tasks SET {sets}, updated_at = ?, version = version + 1 WHERE id = ? AND version = ?',
                                (*changes.values(), at, task['id'], version))
        if cur.rowcount != 1:
            raise TaskError('Zadanie zostało w międzyczasie zmienione przez inną osobę — odśwież stronę i powtórz zmianę.')
        for field, value in changes.items():
            if field != 'department':
                _event(conn_data, task['id'], 'UPDATED', me, at, field, task[field], value)
    return _load(conn_data, project_id, key)


def comment(conn_data, conn_ctl, user: dict, project_id: str, key: str, text: str, now: datetime) -> None:
    _, _, scope = _context(conn_ctl, user, project_id)
    task = _load(conn_data, project_id, key)
    if not _visible(task, user['username'], scope):
        raise NotFound(key)
    text = (text or '').strip()
    if not 1 <= len(text) <= 2000:
        raise TaskError('Komentarz: od 1 do 2000 znaków.')
    with _tx(conn_data):
        _event(conn_data, task['id'], 'COMMENT', user['username'], store.utc_stamp(now), comment=text)


def for_scope(conn_data, project_id: str, scope: acl.Scope | None, username: str | None = None) -> list[dict]:
    """Open tasks for a report or the assistant (the system itself: scope None = all)."""
    rows = [_row(r) for r in conn_data.execute(f'SELECT {", ".join(COLUMNS)} FROM local_tasks WHERE project_id = ? AND status IN (?, ?) '
                                                "ORDER BY coalesce(due_date, '9999'), id", (project_id, *OPEN_STATES))]
    if scope is None or scope.is_pm:
        return rows
    return [t for t in rows if t['department'] in scope.departments or (username and username in (t['assignee'], t['created_by']))]


def assigned_everywhere(conn_data, user: dict, projects: list[str], include_closed: bool = False) -> list[dict]:
    """Sprint 11 / "Moje zadania": tasks assigned to or created by the user in the projects they still belong to, and their
    tasks without a project. The caller passes the user's CURRENT projects (control database), so a revoked role hides them."""
    states = STATUSES if include_closed else OPEN_STATES
    allowed = [*projects, PERSONAL]
    me = user['username']
    rows = conn_data.execute(f'SELECT {", ".join(COLUMNS)} FROM local_tasks WHERE (assignee = ? OR created_by = ?) '
                             f'AND status IN ({",".join("?" * len(states))}) AND project_id IN ({",".join("?" * len(allowed))})',
                             (me, me, *states, *allowed)).fetchall()
    order = {'HIGH': 0, 'NORMAL': 1, 'LOW': 2}
    return sorted((_row(r) for r in rows), key=lambda t: (t['status'] not in OPEN_STATES, t['due_date'] or '9999', order[t['priority']], t['id']))

"""ProjectFlow Control: organisation, departments, users, operational project registry and audit.

The control database (the web identity database, schema v2) is the single source of truth for project
configuration. registry.json is migrated once and afterwards only informational; the engine (core, store,
reports) reads projects through `core.register_registry_provider`. Every administrative change is audited
(append-only); passwords, hashes, tokens and secrets are never written to the audit log.
"""
from __future__ import annotations

import json
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import core
from .workflow import ROLES
from .web import auth

STATUSES = ('PLANNED', 'ACTIVE', 'ON_HOLD', 'COMPLETED', 'ARCHIVED')
STATUS_LABELS = {'ACTIVE': 'W realizacji', 'PLANNED': 'Planowany', 'ON_HOLD': 'Wstrzymany', 'COMPLETED': 'Zakończony', 'ARCHIVED': 'Zarchiwizowany'}
SOURCE_TYPES = ('Tasks', 'Documents', 'Materials', 'Dependencies', 'Handoffs', 'Changes', 'Equipment', 'IO List',
                'Commissioning', 'Schedule')
DEFAULT_DEPARTMENTS = (('Kierownictwo projektu', 'PROJECT_MANAGER'), ('Elektryka', 'ELECTRICAL_ENGINEERING'),
                       ('Automatyka', 'AUTOMATION_ENGINEERING'), ('AKPiA', 'INSTRUMENTATION_ENGINEERING'),
                       ('Zaopatrzenie', 'PURCHASING'), ('Magazyn', 'WAREHOUSE'), ('Montaż', 'ASSEMBLY'),
                       ('Rozruch', 'COMMISSIONING'))
PROJECT_CODE = re.compile(r'[A-Z0-9][A-Z0-9-]{1,31}')
USERNAME = re.compile(r'[a-z0-9][a-z0-9._-]{1,39}')


class ControlError(ValueError):
    """Validation or authorisation failure with a user-facing Polish message."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def require_admin(actor: dict) -> None:
    if not actor or actor.get('system_role') != 'ADMIN':
        raise ControlError('Ta operacja wymaga uprawnień administratora.')


def audit(conn: sqlite3.Connection, actor: dict | None, action: str, *, project_id: str | None = None,
          target: str | None = None, old: Any = None, new: Any = None, result: str = 'OK') -> None:
    conn.execute('INSERT INTO audit_log (at, actor_user_id, actor, action, project_id, target, old_json, new_json, result) '
                 'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                 (_now(), (actor or {}).get('id'), (actor or {}).get('username', 'system'), action, project_id, target,
                  None if old is None else json.dumps(old, ensure_ascii=False, sort_keys=True),
                  None if new is None else json.dumps(new, ensure_ascii=False, sort_keys=True), result))


def _tx(conn: sqlite3.Connection, actor: dict | None = None):
    """Write transaction (BEGIN IMMEDIATE serialises writers). With `actor`, the actor's administrator right is
    re-checked inside the transaction (C07): a demotion or deactivation committed meanwhile wins."""
    class Tx:
        def __enter__(self):
            conn.execute('BEGIN IMMEDIATE')
            if actor is not None and actor.get('id') is not None:
                row = conn.execute('SELECT system_role, active FROM users WHERE id = ?', (actor['id'],)).fetchone()
                if row is None or row[0] != 'ADMIN' or not row[1]:
                    conn.execute('ROLLBACK')
                    raise ControlError('Ta operacja wymaga uprawnień administratora.')

        def __exit__(self, exc_type, exc, tb):
            conn.execute('ROLLBACK' if exc_type else 'COMMIT')
            return False
    return Tx()


# --- organisation & departments -------------------------------------------------------------------------

def ensure_defaults(conn: sqlite3.Connection, org_name: str = 'Organizacja') -> None:
    with _tx(conn):
        conn.execute('INSERT INTO organization (id, name) VALUES (1, ?) ON CONFLICT (id) DO NOTHING', (org_name,))
        if not conn.execute('SELECT 1 FROM departments LIMIT 1').fetchone():
            conn.executemany('INSERT INTO departments (name, role) VALUES (?, ?)', DEFAULT_DEPARTMENTS)


def organization(conn: sqlite3.Connection) -> dict:
    row = conn.execute('SELECT name FROM organization WHERE id = 1').fetchone()
    return {'name': row[0] if row else 'Organizacja'}


def rename_organization(conn: sqlite3.Connection, actor: dict, name: str) -> None:
    require_admin(actor)
    name = name.strip()
    if not 2 <= len(name) <= 120:
        raise ControlError('Nazwa organizacji musi mieć od 2 do 120 znaków.')
    with _tx(conn, actor):
        old = organization(conn)['name']
        conn.execute('INSERT INTO organization (id, name) VALUES (1, ?) ON CONFLICT (id) DO UPDATE SET name = excluded.name', (name,))
        audit(conn, actor, 'ORGANIZATION_RENAMED', old={'name': old}, new={'name': name})


def departments(conn: sqlite3.Connection, active_only: bool = False) -> list[dict]:
    rows = conn.execute('SELECT id, name, role, active FROM departments' + (' WHERE active = 1' if active_only else '') + ' ORDER BY id')
    return [{'id': r[0], 'name': r[1], 'role': r[2], 'active': bool(r[3])} for r in rows]


def save_department(conn: sqlite3.Connection, actor: dict, name: str, role: str, active: bool = True,
                    department_id: int | None = None) -> int:
    require_admin(actor)
    name = name.strip()
    if not 1 <= len(name) <= 80:
        raise ControlError('Nazwa działu musi mieć od 1 do 80 znaków.')
    if role not in ROLES:
        raise ControlError('Wybierz rolę workflow z listy.')
    with _tx(conn, actor):
        if department_id is None:
            if conn.execute('SELECT 1 FROM departments WHERE name = ?', (name,)).fetchone():
                raise ControlError('Dział o tej nazwie już istnieje.')
            department_id = conn.execute('INSERT INTO departments (name, role, active) VALUES (?, ?, ?)',
                                         (name, role, int(active))).lastrowid
            audit(conn, actor, 'DEPARTMENT_CREATED', target=name, new={'name': name, 'role': role, 'active': active})
        else:
            old = conn.execute('SELECT name, role, active FROM departments WHERE id = ?', (department_id,)).fetchone()
            if old is None:
                raise ControlError('Nie znaleziono działu.')
            conn.execute('UPDATE departments SET name = ?, role = ?, active = ? WHERE id = ?', (name, role, int(active), department_id))
            audit(conn, actor, 'DEPARTMENT_UPDATED', target=name, old={'name': old[0], 'role': old[1], 'active': bool(old[2])},
                  new={'name': name, 'role': role, 'active': active})
            _refresh_workflows(conn)
    return department_id


# --- users ------------------------------------------------------------------------------------------------

def users(conn: sqlite3.Connection) -> list[dict]:
    """Account list for administrators. Never returns password hashes or session tokens."""
    rows = conn.execute('SELECT u.id, u.username, u.display_name, u.system_role, u.active, u.must_change_password, '
                        'd.name, (SELECT count(*) FROM sessions s WHERE s.user_id = u.id) FROM users u '
                        'LEFT JOIN departments d ON d.id = u.department_id ORDER BY u.username').fetchall()
    out = []
    for r in rows:
        projects = dict(conn.execute('SELECT project_id, role FROM user_projects WHERE user_id = ? ORDER BY project_id', (r[0],)))
        out.append({'id': r[0], 'username': r[1], 'display_name': r[2], 'system_role': r[3], 'active': bool(r[4]),
                    'must_change_password': bool(r[5]), 'department': r[6] or '', 'sessions': r[7], 'projects': projects})
    return out


def user(conn: sqlite3.Connection, user_id: int) -> dict:
    found = next((u for u in users(conn) if u['id'] == user_id), None)
    if found is None:
        raise ControlError('Nie znaleziono użytkownika.')
    row = conn.execute('SELECT department_id FROM users WHERE id = ?', (user_id,)).fetchone()
    return {**found, 'department_id': row[0]}


def temporary_password() -> str:
    return secrets.token_urlsafe(12)


def create_user(conn: sqlite3.Connection, actor: dict, username: str, display_name: str, system_role: str = 'USER',
                department_id: int | None = None) -> tuple[int, str]:
    """Returns (user id, one-time temporary password). The user must change it at first login."""
    require_admin(actor)
    username, display_name = username.strip().lower(), display_name.strip()
    if not USERNAME.fullmatch(username):
        raise ControlError('Login: 2–40 znaków, małe litery, cyfry, kropka, myślnik lub podkreślenie.')
    if not 2 <= len(display_name) <= 80:
        raise ControlError('Nazwa wyświetlana musi mieć od 2 do 80 znaków.')
    if system_role not in ('USER', 'ADMIN'):
        raise ControlError('Nieprawidłowa rola systemowa.')
    if conn.execute('SELECT 1 FROM users WHERE username = ?', (username,)).fetchone():
        raise ControlError('Login jest już zajęty.')
    mode = gate(conn, actor, 'CREATE_ADMIN', None, payload={'username': username, 'display_name': display_name,
                                                            'department_id': department_id}) if system_role == 'ADMIN' else None
    password = temporary_password()
    with _tx(conn, actor):
        user_id = conn.execute('INSERT INTO users (username, display_name, password_hash, system_role, must_change_password, '
                               'department_id, credential_issuer) VALUES (?, ?, ?, ?, 1, ?, ?)',
                               (username, display_name, auth.hash_password(password), system_role, department_id,
                                actor.get('username') or 'system')).lastrowid
        audit(conn, actor, 'USER_CREATED', target=username,
              new={'display_name': display_name, 'system_role': system_role, 'department_id': department_id,
                   **({'duty_separation': mode} if mode else {})})
        _refresh_duty_mode(conn, actor)
    return user_id, password


def _active_admins(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT count(*) FROM users WHERE system_role = 'ADMIN' AND active = 1").fetchone()[0]


def update_user(conn: sqlite3.Connection, actor: dict, user_id: int, display_name: str, system_role: str,
                department_id: int | None) -> None:
    require_admin(actor)
    old = user(conn, user_id)
    if system_role not in ('USER', 'ADMIN') or not 2 <= len(display_name.strip()) <= 80:
        raise ControlError('Sprawdź nazwę wyświetlaną i rolę systemową.')
    if old['system_role'] != 'ADMIN' and system_role == 'ADMIN':  # A01: promotion is a privileged change
        if _self(actor, user_id):
            raise ControlError(SELF_GRANT)
        try:
            gate(conn, actor, 'ADMIN_ROLE', user_id)
        except AccessRequested:
            update_user(conn, actor, user_id, display_name, 'USER', department_id)  # the other fields apply now
            raise
    with _tx(conn, actor):
        old = user(conn, user_id)  # re-read inside the transaction: the last-admin rule is checked atomically
        if old['system_role'] == 'ADMIN' and system_role != 'ADMIN' and old['active'] and _active_admins(conn) <= 1:
            raise ControlError('Nie można odebrać uprawnień ostatniemu aktywnemu administratorowi.')
        conn.execute('UPDATE users SET display_name = ?, system_role = ?, department_id = ? WHERE id = ?',
                     (display_name.strip(), system_role, department_id, user_id))
        if old['system_role'] != system_role:
            conn.execute('DELETE FROM sessions WHERE user_id = ?', (user_id,))  # changed rights: sign in again
            _refresh_duty_mode(conn, actor)
        audit(conn, actor, 'USER_UPDATED', target=old['username'],
              old={'display_name': old['display_name'], 'system_role': old['system_role'], 'department_id': old['department_id']},
              new={'display_name': display_name.strip(), 'system_role': system_role, 'department_id': department_id})


def set_active(conn: sqlite3.Connection, actor: dict, user_id: int, active: bool) -> None:
    require_admin(actor)
    old = user(conn, user_id)
    if active and not old['active'] and _privileged(conn, user_id):  # A01: restores privileges
        if _self(actor, user_id):
            raise ControlError(SELF_GRANT)
        gate(conn, actor, 'REACTIVATE', user_id)
    with _tx(conn, actor):
        old = user(conn, user_id)
        if not active and old['system_role'] == 'ADMIN' and old['active'] and _active_admins(conn) <= 1:
            raise ControlError('Nie można dezaktywować ostatniego aktywnego administratora.')
        conn.execute('UPDATE users SET active = ? WHERE id = ?', (int(active), user_id))
        if not active:
            conn.execute('DELETE FROM sessions WHERE user_id = ?', (user_id,))
        audit(conn, actor, 'USER_ACTIVATED' if active else 'USER_DEACTIVATED', target=old['username'],
              old={'active': old['active']}, new={'active': active})
        if active:
            _refresh_duty_mode(conn, actor)


def set_project_role(conn: sqlite3.Connection, actor: dict, user_id: int, project_id: str, role: str | None) -> None:
    """Grant (role) or revoke (None) project access. Applies to existing sessions immediately."""
    require_admin(actor)
    old = user(conn, user_id)
    if role is not None and role not in ROLES:
        raise ControlError('Wybierz rolę projektową z listy.')
    if not conn.execute('SELECT 1 FROM projects WHERE project_id = ?', (project_id,)).fetchone():
        raise ControlError('Nie znaleziono projektu.')
    if role is not None and _self(actor, user_id):  # PF-002: no self-granted access to project content
        audit(conn, actor, 'PROJECT_ACCESS_SELF_GRANT_DENIED', project_id=project_id, target=old['username'], new={'role': role},
              result='DENIED')
        raise ControlError(SELF_GRANT)
    mode = gate(conn, actor, 'PROJECT_ROLE', user_id, project_id, {'role': role}) if role is not None else None
    with _tx(conn, actor):
        if role is None:
            conn.execute('DELETE FROM user_projects WHERE user_id = ? AND project_id = ?', (user_id, project_id))
        else:
            conn.execute('INSERT INTO user_projects VALUES (?, ?, ?) ON CONFLICT (user_id, project_id) DO UPDATE SET role = excluded.role',
                         (user_id, project_id, role))
        audit(conn, actor, 'PROJECT_ACCESS_REVOKED' if role is None else 'PROJECT_ACCESS_GRANTED', project_id=project_id,
              target=old['username'], old={'role': old['projects'].get(project_id)},
              new={'role': role, **({'duty_separation': mode} if mode else {})})


SELF_GRANT = 'Nie można nadać dostępu do treści projektu własnemu kontu — zrobi to inny administrator (rozdział obowiązków).'


def _self(actor: dict, user_id: int | None) -> bool:
    return actor.get('id') is not None and user_id is not None and actor['id'] == user_id


# --- PF-002: data operators — the only administrators who may read source CONTENT ---------------------------------

def source_operator(conn: sqlite3.Connection, actor: dict | None, project_id: str) -> bool:
    """May this actor read the content of the project's source files (sheet names, cells, samples, status values,
    previews, invalid-row details) and approve their imports? Only an active administrator designated as the
    project's data operator by ANOTHER administrator. Technical administration (sources, locations, relations,
    refresh, diagnostics) does not need it. A system actor (id None: setup scripts, demos, library tests) is trusted."""
    if not actor or actor.get('system_role') != 'ADMIN':
        return False
    if actor.get('id') is None:
        return True
    return conn.execute("SELECT 1 FROM source_operators o JOIN users u ON u.id = o.user_id WHERE o.user_id = ? AND o.project_id = ? "
                        "AND u.active = 1 AND u.system_role = 'ADMIN'", (actor['id'], project_id)).fetchone() is not None


def require_source_operator(conn: sqlite3.Connection, actor: dict | None, project_id: str) -> None:
    if not source_operator(conn, actor, project_id):
        raise ControlError(f'Treść arkuszy projektu {project_id} widzi i import zatwierdza tylko wyznaczony operator danych '
                           'tego projektu. Administrator techniczny konfiguruje źródła bez dostępu do ich zawartości.')


def set_source_operator(conn: sqlite3.Connection, actor: dict, user_id: int, project_id: str, enabled: bool,
                        now: datetime | None = None) -> None:
    """Designate (or withdraw) a data operator of a project. Never for one's own account; only active administrators."""
    require_admin(actor)
    target = user(conn, user_id)
    if not conn.execute('SELECT 1 FROM projects WHERE project_id = ?', (project_id,)).fetchone():
        raise ControlError('Nie znaleziono projektu.')
    if enabled:
        if _self(actor, user_id):
            audit(conn, actor, 'SOURCE_OPERATOR_SELF_GRANT_DENIED', project_id=project_id, target=target['username'], result='DENIED')
            raise ControlError(SELF_GRANT)
        if target['system_role'] != 'ADMIN' or not target['active']:
            raise ControlError('Operatorem danych może zostać tylko aktywne konto administratora.')
        gate(conn, actor, 'SOURCE_OPERATOR', user_id, project_id)
    with _tx(conn, actor):
        if enabled:
            conn.execute('INSERT INTO source_operators VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING',
                         (project_id, user_id, actor['username'], (now or datetime.now(timezone.utc)).strftime('%Y-%m-%dT%H:%M:%SZ')))
        else:
            conn.execute('DELETE FROM source_operators WHERE project_id = ? AND user_id = ?', (project_id, user_id))
        audit(conn, actor, 'SOURCE_OPERATOR_GRANTED' if enabled else 'SOURCE_OPERATOR_REVOKED', project_id=project_id,
              target=target['username'])


def seed_source_operator(conn: sqlite3.Connection, user_id: int, project_id: str, by: str) -> None:
    """Synthetic setups only (demo accounts created by a setup script): designate a data operator without an
    administrator actor. Audited like a grant."""
    with _tx(conn):
        conn.execute('INSERT INTO source_operators VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING', (project_id, user_id, by, _now()))
        audit(conn, {'username': by}, 'SOURCE_OPERATOR_GRANTED', project_id=project_id, target=str(user_id))


def source_operators(conn: sqlite3.Connection, user_id: int | None = None) -> list[dict]:
    rows = conn.execute('SELECT o.project_id, o.user_id, u.username, o.granted_by, o.granted_at FROM source_operators o '
                        'JOIN users u ON u.id = o.user_id' + (' WHERE o.user_id = ?' if user_id is not None else '')
                        + ' ORDER BY o.project_id, u.username', (user_id,) if user_id is not None else ()).fetchall()
    return [dict(zip(('project_id', 'user_id', 'username', 'granted_by', 'granted_at'), r)) for r in rows]


def reset_password(conn: sqlite3.Connection, actor: dict, user_id: int) -> str:
    require_admin(actor)
    old = user(conn, user_id)
    mode = gate(conn, actor, 'PASSWORD_RESET', user_id) if not _self(actor, user_id) and _privileged(conn, user_id) else None
    password = temporary_password()
    with _tx(conn, actor):
        conn.execute('UPDATE users SET password_hash = ?, must_change_password = 1, credential_issuer = ? WHERE id = ?',
                     (auth.hash_password(password), actor.get('username') or 'system', user_id))
        if mode:
            audit(conn, actor, 'PRIVILEGED_PASSWORD_RESET', target=old['username'], new={'duty_separation': mode})
        conn.execute('DELETE FROM sessions WHERE user_id = ?', (user_id,))
        audit(conn, actor, 'PASSWORD_RESET', target=old['username'])
    return password


def invalidate_sessions(conn: sqlite3.Connection, actor: dict, user_id: int) -> int:
    require_admin(actor)
    old = user(conn, user_id)
    with _tx(conn, actor):
        count = conn.execute('DELETE FROM sessions WHERE user_id = ?', (user_id,)).rowcount
        audit(conn, actor, 'SESSIONS_INVALIDATED', target=old['username'], new={'sessions': count})
    return count


def change_own_password(conn: sqlite3.Connection, actor: dict, current: str, new: str, keep_token: str | None) -> None:
    row = conn.execute('SELECT password_hash FROM users WHERE id = ?', (actor['id'],)).fetchone()
    if row is None or not auth.verify_password(current, row[0]):
        raise ControlError('Obecne hasło jest nieprawidłowe.')
    if new == current:
        raise ControlError('Nowe hasło musi różnić się od obecnego.')
    try:
        hashed = auth.hash_password(new)
    except ValueError as exc:
        raise ControlError(f'Hasło musi mieć co najmniej {auth.MIN_PASSWORD} znaków.') from exc
    with _tx(conn):
        conn.execute('UPDATE users SET password_hash = ?, must_change_password = 0 WHERE id = ?', (hashed, actor['id']))
        # other sessions of this account end; the current one stays
        conn.execute('DELETE FROM sessions WHERE user_id = ? AND token_hash <> ?',
                     (actor['id'], auth._token_hash(keep_token or '')))
        audit(conn, actor, 'PASSWORD_CHANGED', target=actor['username'])


# --- projects & sources -------------------------------------------------------------------------------------

def _default_workflow(department_rows: list[dict]) -> dict:
    from . import demo  # organisation defaults for routing rules (same validated set as the demo project)
    return {'coordinator': 'PROJECT_MANAGER', 'departments': {d['name']: d['role'] for d in department_rows},
            'rules': demo.WORKFLOW['rules'], 'priorities': demo.WORKFLOW['priorities']}


def _refresh_workflows(conn: sqlite3.Connection) -> None:
    """Keep each project's department -> role mapping in line with the organisation's departments."""
    for (pid, wf_json) in conn.execute('SELECT project_id, workflow_json FROM projects').fetchall():
        rows = conn.execute('SELECT d.name, d.role FROM project_departments pd JOIN departments d ON d.id = pd.department_id '
                            'WHERE pd.project_id = ? AND d.active = 1 ORDER BY d.id', (pid,)).fetchall()
        if rows:
            wf = json.loads(wf_json)
            wf['departments'] = {name: role for name, role in rows}
            conn.execute('UPDATE projects SET workflow_json = ? WHERE project_id = ?', (json.dumps(wf, ensure_ascii=False), pid))


def validate_source_path(root: Path, relative: str) -> str:
    rel = relative.strip().replace('\\', '/')
    parts = rel.split('/')
    if (not rel or rel.startswith('/') or ':' in rel or any(p in ('', '.', '..') for p in parts)
            or not rel.lower().endswith('.xlsx') or parts[0] != 'projects'):
        raise ControlError('Ścieżka źródła musi być względna, w katalogu projects/ i wskazywać plik .xlsx.')
    target = (root / rel)
    resolved = target.resolve()
    if not resolved.is_relative_to((root / 'projects').resolve()) or (target.exists() and target.is_symlink()):
        raise ControlError('Ścieżka źródła wychodzi poza katalog projektu lub jest dowiązaniem.')
    return rel


def projects(conn: sqlite3.Connection, include_archived: bool = True) -> list[dict]:
    rows = conn.execute('SELECT p.project_id, p.name, p.description, p.customer, p.manager_user_id, u.display_name, '
                        'p.planned_start, p.planned_end, p.status, p.version, p.updated_at FROM projects p '
                        'LEFT JOIN users u ON u.id = p.manager_user_id'
                        + ('' if include_archived else " WHERE p.status <> 'ARCHIVED'") + ' ORDER BY p.project_id').fetchall()
    keys = ('project_id', 'name', 'description', 'customer', 'manager_user_id', 'manager', 'planned_start', 'planned_end',
            'status', 'version', 'updated_at')
    out = []
    for r in rows:
        p = dict(zip(keys, r))
        p['departments'] = [n for (n,) in conn.execute('SELECT d.name FROM project_departments pd JOIN departments d ON '
                                                       'd.id = pd.department_id WHERE pd.project_id = ? ORDER BY d.id', (p['project_id'],))]
        p['sources'] = sources(conn, p['project_id'])
        out.append(p)
    return out


def sources(conn: sqlite3.Connection, project_id: str | None = None) -> list[dict]:
    rows = conn.execute('SELECT s.source_id, s.project_id, s.name, s.type, d.name, s.path, s.mapping_version, s.is_primary, '
                        's.active, s.config_json, s.priority, s.config_version, s.location_kind, s.location_json, s.refresh_minutes '
                        'FROM data_sources s LEFT JOIN departments d ON d.id = s.owner_department_id'
                        + (' WHERE s.project_id = ?' if project_id else '') + ' ORDER BY s.project_id, s.source_id',
                        (project_id,) if project_id else ()).fetchall()
    keys = ('source_id', 'project_id', 'name', 'type', 'owner', 'path', 'mapping_version', 'is_primary', 'active', 'config', 'priority',
            'config_version', 'location_kind', 'location', 'refresh_minutes')
    out = []
    for r in rows:
        s = {**dict(zip(keys, r)), 'is_primary': bool(r[7]), 'active': bool(r[8]), 'config': json.loads(r[9]), 'location': json.loads(r[13])}
        # Sprint 08 / ETAP D: a source is monitored when its file location is configured (local path, approved network
        # folder or SharePoint item) — `path` keeps the local relative path for compatibility
        s['monitored'] = bool(s['path']) if s['location_kind'] == 'LOCAL' else bool(s['location'])
        out.append(s)
    return out


def create_project(conn: sqlite3.Connection, actor: dict, root: Path, form: dict) -> str:
    require_admin(actor)
    pid = form.get('project_id', '').strip().upper()
    name = form.get('name', '').strip()
    errors = []
    if not PROJECT_CODE.fullmatch(pid):
        errors.append('Kod projektu: 2–32 znaki, wielkie litery, cyfry i myślniki (np. DEMO-D).')
    elif conn.execute('SELECT 1 FROM projects WHERE project_id = ?', (pid,)).fetchone():
        errors.append('Projekt o tym kodzie już istnieje.')
    if not 2 <= len(name) <= 120:
        errors.append('Nazwa projektu musi mieć od 2 do 120 znaków.')
    status = form.get('status', 'PLANNED')
    if status not in STATUSES or status == 'ARCHIVED':
        errors.append('Nieprawidłowy status początkowy.')
    dates = {}
    for key in ('planned_start', 'planned_end'):
        value = form.get(key, '').strip()
        if value:
            try:
                dates[key] = date.fromisoformat(value).isoformat()
            except ValueError:
                errors.append('Daty muszą mieć format RRRR-MM-DD.')
    if dates.get('planned_start') and dates.get('planned_end') and dates['planned_end'] < dates['planned_start']:
        errors.append('Planowany koniec nie może być wcześniejszy niż start.')
    dept_ids = sorted({int(x) for x in form.get('departments', []) if str(x).isdigit()})
    known = {d['id']: d for d in departments(conn, active_only=True)}
    if not dept_ids or any(d not in known for d in dept_ids):
        errors.append('Wybierz co najmniej jeden aktywny dział.')
    source_path = form.get('source_path', '').strip()
    try:
        source_path = validate_source_path(root, source_path)
    except ControlError as exc:
        errors.append(str(exc))
    manager = form.get('manager_user_id', '')
    manager_id = int(manager) if str(manager).isdigit() else None
    if manager_id is not None and not conn.execute('SELECT 1 FROM users WHERE id = ? AND active = 1', (manager_id,)).fetchone():
        errors.append('Kierownik projektu musi być aktywnym użytkownikiem.')
    if _self(actor, manager_id):  # PF-002: the manager role grants all project content
        errors.append(SELF_GRANT)
    if errors:
        raise ControlError(' '.join(errors))
    workflow = _default_workflow([known[d] for d in dept_ids])
    stamp = _now()
    enforced = actor.get('id') is not None and duty_mode(conn) == 'ENFORCED'  # A01: the manager role is then a request
    with _tx(conn, actor):
        conn.execute('INSERT INTO projects (project_id, name, description, customer, manager_user_id, planned_start, planned_end, '
                     'status, workflow_json, senders_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                     (pid, name, form.get('description', '').strip()[:2000], form.get('customer', '').strip()[:120], manager_id,
                      dates.get('planned_start'), dates.get('planned_end'), status,
                      json.dumps(workflow, ensure_ascii=False), '[]', stamp, stamp))
        conn.executemany('INSERT INTO project_departments VALUES (?, ?)', [(pid, d) for d in dept_ids])
        conn.execute('INSERT INTO data_sources (source_id, project_id, name, type, path, is_primary, created_at) '
                     "VALUES (?, ?, ?, 'Tasks', ?, 1, ?)", (f'{pid}:tasks', pid, 'Harmonogram (Tasks)', source_path, stamp))
        if manager_id is not None and not enforced:
            conn.execute("INSERT INTO user_projects VALUES (?, ?, 'PROJECT_MANAGER') ON CONFLICT (user_id, project_id) "
                         "DO UPDATE SET role = 'PROJECT_MANAGER'", (manager_id, pid))
        audit(conn, actor, 'PROJECT_CREATED', project_id=pid, target=pid,
              new={'name': name, 'status': status, 'departments': [known[d]['name'] for d in dept_ids],
                   'source': source_path, 'manager_user_id': manager_id, **dates})
    if manager_id is not None and enforced:
        try:
            gate(conn, actor, 'PROJECT_ROLE', manager_id, pid, {'role': 'PROJECT_MANAGER'})
        except AccessRequested:
            pass  # the project exists; its manager role waits for the second administrator
    return pid


EMAIL = re.compile(r'[^@\s]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}')


def set_authorized_senders(conn: sqlite3.Connection, actor: dict, project_id: str, senders: list[str]) -> None:
    """External addresses allowed to ask about the project (Mail Center assignment, client replies). Audited."""
    require_admin(actor)
    clean = sorted({s.strip().lower() for s in senders if s.strip()})
    if len(clean) > 50 or any(not EMAIL.fullmatch(s) for s in clean):
        raise ControlError('Podaj poprawne adresy e-mail nadawców (maks. 50).')
    row = conn.execute('SELECT senders_json FROM projects WHERE project_id = ?', (project_id,)).fetchone()
    if row is None:
        raise ControlError('Nie znaleziono projektu.')
    with _tx(conn, actor):
        conn.execute('UPDATE projects SET senders_json = ?, version = version + 1, updated_at = ? WHERE project_id = ?',
                     (json.dumps(clean), _now(), project_id))
        audit(conn, actor, 'PROJECT_SENDERS_CHANGED', project_id=project_id, target=project_id, old={'senders': json.loads(row[0])},
              new={'senders': clean})


TRANSITIONS = {'PLANNED': ('ACTIVE', 'ON_HOLD', 'ARCHIVED'), 'ACTIVE': ('ON_HOLD', 'COMPLETED', 'ARCHIVED'),
               'ON_HOLD': ('ACTIVE', 'COMPLETED', 'ARCHIVED'), 'COMPLETED': ('ACTIVE', 'ARCHIVED'), 'ARCHIVED': ()}


def set_project_status(conn: sqlite3.Connection, actor: dict, project_id: str, status: str) -> None:
    require_admin(actor)
    row = conn.execute('SELECT status, version FROM projects WHERE project_id = ?', (project_id,)).fetchone()
    if row is None:
        raise ControlError('Nie znaleziono projektu.')
    if status not in TRANSITIONS.get(row[0], ()):
        raise ControlError(f'Zmiana statusu z {row[0]} na {status} jest niedozwolona.')
    with _tx(conn, actor):
        conn.execute('UPDATE projects SET status = ?, version = version + 1, updated_at = ? WHERE project_id = ?',
                     (status, _now(), project_id))
        audit(conn, actor, 'PROJECT_ARCHIVED' if status == 'ARCHIVED' else 'PROJECT_STATUS_CHANGED', project_id=project_id,
              target=project_id, old={'status': row[0]}, new={'status': status})


def registry(conn: sqlite3.Connection) -> list[dict]:
    """Engine view of the registry (same shape as registry.json entries). Archived projects are excluded."""
    out = []
    from . import org_settings
    org_age = org_settings.explicit(conn, 'business_max_age_days')
    for pid, wf, senders in conn.execute("SELECT project_id, workflow_json, senders_json FROM projects "
                                         "WHERE status <> 'ARCHIVED' ORDER BY project_id").fetchall():
        primary = conn.execute('SELECT path FROM data_sources WHERE project_id = ? AND is_primary = 1 AND active = 1',
                               (pid,)).fetchone()
        if primary is None:
            continue
        entry = {'project_id': pid, 'workbook': primary[0], 'authorized_senders': json.loads(senders)}
        extra = conn.execute('SELECT source_id, type, priority, name FROM data_sources WHERE project_id = ? AND is_primary = 0 '
                             'AND active = 1 ORDER BY priority, source_id', (pid,)).fetchall()
        if extra:
            entry['extra_sources'] = [{'source_id': s, 'type': t, 'priority': p, 'name': n} for s, t, p, n in extra]
        workflow = json.loads(wf)
        if workflow:
            entry['workflow'] = workflow
        if org_age is not None:  # Sprint 10: organisation default of the business-freshness threshold (outside workflow: approval bindings unchanged)
            entry['org_business_max_age'] = org_age
        out.append(entry)
    return out


def install_registry(control_db: Path, root: Path) -> None:
    def provider() -> list[dict]:
        conn = auth.connect(control_db)
        try:
            return registry(conn)
        finally:
            conn.close()
    core.register_registry_provider(root, provider)


def migrate_registry(conn: sqlite3.Connection, root: Path) -> int:
    """One-time import of registry.json into the control database (only when no project exists yet)."""
    ensure_defaults(conn)
    if conn.execute('SELECT 1 FROM projects LIMIT 1').fetchone():
        return 0
    path = root / 'registry.json'
    if not path.exists():
        return 0
    entries = json.loads(path.read_text(encoding='utf-8'))['projects']
    stamp = _now()
    with _tx(conn):
        for e in entries:
            wf = e.get('workflow') or {}
            conn.execute('INSERT INTO projects (project_id, name, status, workflow_json, senders_json, created_at, updated_at) '
                         "VALUES (?, ?, 'ACTIVE', ?, ?, ?, ?)",
                         (e['project_id'], e['project_id'], json.dumps(wf, ensure_ascii=False),
                          json.dumps(e.get('authorized_senders', []), ensure_ascii=False), stamp, stamp))
            for name, role in (wf.get('departments') or {}).items():
                conn.execute('INSERT INTO departments (name, role) VALUES (?, ?) ON CONFLICT (name) DO NOTHING', (name, role))
                conn.execute('INSERT OR IGNORE INTO project_departments SELECT ?, id FROM departments WHERE name = ?',
                             (e['project_id'], name))
            conn.execute('INSERT INTO data_sources (source_id, project_id, name, type, path, is_primary, created_at) '
                         "VALUES (?, ?, 'Harmonogram (Tasks)', 'Tasks', ?, 1, ?)",
                         (f"{e['project_id']}:tasks", e['project_id'], e['workbook'], stamp))
        audit(conn, None, 'REGISTRY_MIGRATED', new={'projects': [e['project_id'] for e in entries]})
    return len(entries)


def audit_entries(conn: sqlite3.Connection, project_id: str = '', actor: str = '', action: str = '',
                  since: str = '', until: str = '', limit: int = 500, offset: int = 0) -> list[dict]:
    sql, args = 'SELECT id, at, actor, action, project_id, target, old_json, new_json, result FROM audit_log WHERE 1 = 1', []
    for column, value in (('project_id', project_id), ('actor', actor), ('action', action)):
        if value:
            sql += f' AND {column} = ?'
            args.append(value)
    if since:
        sql += ' AND at >= ?'
        args.append(since)
    if until:
        sql += ' AND at <= ?'
        args.append(until + 'T23:59:59Z' if len(until) == 10 else until)
    rows = conn.execute(sql + ' ORDER BY id DESC LIMIT ? OFFSET ?', (*args, limit, offset)).fetchall()
    keys = ('id', 'at', 'actor', 'action', 'project_id', 'target', 'old', 'new', 'result')
    return [dict(zip(keys, r)) for r in rows]


# --- A01: separation of duties (Alpha 2 final hardening) ------------------------------------------------------------
# Three duties: technical administration (sources, scheduler, backups, non-privileged accounts), identity management
# (credentials) and access to project content (project roles, data operators, MAIL_TRIAGE, AI_EXTERNAL, ADMIN role).
# The app separates them as far as an application can: in ENFORCED mode every privileged change is a persistent
# request approved by a SECOND administrator who is independent of the requester (neither issued the other's
# credential). When the requester issued the target's current credential, the approval re-issues it to the approver,
# so nobody can hand content access to an account whose password they know. BOOTSTRAP (fewer than two independent
# administrators — a new installation) keeps the installation configurable by one person; every privileged change is
# then marked in the audit and the admin pages say that separation is not active. An OS administrator with access to the
# SQLite files is outside this boundary (documented, FINAL_HARDENING.md).

REQUEST_TTL_DAYS = 7
PRIVILEGED_PERMISSIONS = ('MAIL_TRIAGE', 'AI_EXTERNAL')
UNTRUSTED_ISSUERS = ('system',)  # synthetic or unknown provenance: never establishes independence


class AccessRequested(Exception):
    """A privileged change was turned into a request for a second administrator (ENFORCED mode)."""

    def __init__(self, request_id: int):
        super().__init__(f'Utworzono wniosek nr {request_id} — zmiana wymaga zatwierdzenia przez drugiego, niezależnego administratora.')
        self.request_id = request_id


def _account(conn: sqlite3.Connection, user_id: int) -> dict | None:
    row = conn.execute('SELECT id, username, system_role, active, must_change_password, credential_issuer FROM users WHERE id = ?',
                       (user_id,)).fetchone()
    return None if row is None else dict(zip(('id', 'username', 'system_role', 'active', 'must_change_password', 'credential_issuer'), row))


def independent(a: dict, b: dict) -> bool:
    """Two accounts are independent when neither issued the other's current credential."""
    return a['username'] != b['username'] and a['credential_issuer'] != b['username'] and b['credential_issuer'] != a['username']


def _independent_admin_pair(conn: sqlite3.Connection) -> bool:
    admins = [_account(conn, uid) for (uid,) in conn.execute("SELECT id FROM users WHERE system_role = 'ADMIN' AND active = 1")]
    trusted = [a for a in admins if a['credential_issuer'] not in UNTRUSTED_ISSUERS]
    return any(independent(a, b) for i, a in enumerate(trusted) for b in trusted[i + 1:])


def duty_mode(conn: sqlite3.Connection) -> str:
    row = conn.execute('SELECT duty_separation FROM organization WHERE id = 1').fetchone()
    if row and row[0] == 'ENFORCED':
        return 'ENFORCED'
    return 'ENFORCED' if _independent_admin_pair(conn) else 'BOOTSTRAP'


def _refresh_duty_mode(conn: sqlite3.Connection, actor: dict | None) -> None:
    """Inside a write transaction: once two independent administrators exist, ENFORCED is persisted for good."""
    row = conn.execute('SELECT duty_separation FROM organization WHERE id = 1').fetchone()
    if row and row[0] != 'ENFORCED' and _independent_admin_pair(conn):
        conn.execute("UPDATE organization SET duty_separation = 'ENFORCED' WHERE id = 1")
        audit(conn, actor, 'DUTY_SEPARATION_ENFORCED', new={'mode': 'ENFORCED'})


def _privileged(conn: sqlite3.Connection, user_id: int) -> bool:
    u = _account(conn, user_id)
    if u is None:
        return False
    return u['system_role'] == 'ADMIN' or any(conn.execute(sql, (user_id,)).fetchone() for sql in (
        'SELECT 1 FROM user_projects WHERE user_id = ?', 'SELECT 1 FROM source_operators WHERE user_id = ?',
        'SELECT 1 FROM user_permissions WHERE user_id = ?'))


def gate(conn: sqlite3.Connection, actor: dict, kind: str, target_user_id: int | None, project_id: str | None = None,
         payload: dict | None = None) -> str:
    """Before a privileged change: BOOTSTRAP -> returns 'BOOTSTRAP' (the caller applies it and marks the audit);
    ENFORCED -> stores a request and raises AccessRequested. A system actor (id None: setup scripts) applies directly."""
    if actor.get('id') is None:
        return 'SYSTEM'
    if duty_mode(conn) != 'ENFORCED':
        return 'BOOTSTRAP'
    now = datetime.now(timezone.utc)
    with _tx(conn, actor):
        request_id = conn.execute('INSERT INTO access_requests (kind, target_user_id, project_id, payload_json, requested_by, requested_by_id, '
                                  'requested_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                                  (kind, target_user_id, project_id, json.dumps(payload or {}, ensure_ascii=False, sort_keys=True),
                                   actor['username'], actor['id'], now.strftime('%Y-%m-%dT%H:%M:%SZ'),
                                   (now + timedelta(days=REQUEST_TTL_DAYS)).strftime('%Y-%m-%dT%H:%M:%SZ'))).lastrowid
        audit(conn, actor, 'ACCESS_REQUESTED', project_id=project_id, target=str(target_user_id or (payload or {}).get('username', '')),
              new={'request': request_id, 'kind': kind, **(payload or {})})
    raise AccessRequested(request_id)


def access_requests(conn: sqlite3.Connection, state: str | None = 'PENDING') -> list[dict]:
    now = _now()
    keys = ('id', 'kind', 'target_user_id', 'project_id', 'payload_json', 'requested_by', 'requested_by_id', 'requested_at', 'expires_at',
            'state', 'decided_by', 'decided_at', 'reason')
    rows = conn.execute(f'SELECT {", ".join(keys)} FROM access_requests' + (' WHERE state = ?' if state else '') + ' ORDER BY id DESC LIMIT 200',
                        (state,) if state else ()).fetchall()
    out = []
    for r in rows:
        item = dict(zip(keys, r))
        item['payload'] = json.loads(item.pop('payload_json'))
        target = _account(conn, item['target_user_id']) if item['target_user_id'] else None
        item['target'] = target
        item['expired'] = item['state'] == 'PENDING' and item['expires_at'] < now
        out.append(item)
    return out


def _reissue(conn: sqlite3.Connection, approver: dict, target: dict) -> str:
    password = temporary_password()
    conn.execute('UPDATE users SET password_hash = ?, must_change_password = 1, credential_issuer = ? WHERE id = ?',
                 (auth.hash_password(password), approver['username'], target['id']))
    conn.execute('DELETE FROM sessions WHERE user_id = ?', (target['id'],))
    return password


def decide_request(conn: sqlite3.Connection, actor: dict, request_id: int, approve: bool, reason: str = '') -> dict:
    """Approve (apply) or reject a request. The approver: an active administrator, not the requester, not the target,
    independent of the requester and not the issuer of the target's current credential. Re-checked in the transaction.
    Returns {'temporary': password} when the approval issued a credential (shown ONCE to the approver only)."""
    require_admin(actor)
    out: dict = {}
    denied: list[str] = []
    with _tx(conn, actor):
        row = conn.execute('SELECT kind, target_user_id, project_id, payload_json, requested_by_id, state, expires_at FROM access_requests '
                           'WHERE id = ?', (request_id,)).fetchone()
        if row is None or row[5] != 'PENDING':
            raise ControlError('Wniosek nie istnieje albo został już rozpatrzony.')
        kind, target_id, project_id, payload, requester_id, _, expires = row[0], row[1], row[2], json.loads(row[3]), row[4], row[5], row[6]
        me, requester = _account(conn, actor['id']), _account(conn, requester_id)
        if expires < _now():
            conn.execute("UPDATE access_requests SET state = 'EXPIRED', decided_at = ? WHERE id = ?", (_now(), request_id))
            out['expired'] = True
            return out
        if not approve:
            if me is None:
                raise ControlError('Brak konta.')
            conn.execute("UPDATE access_requests SET state = 'REJECTED', decided_by = ?, decided_at = ?, reason = ? WHERE id = ?",
                         (me['username'], _now(), reason.strip()[:300], request_id))
            audit(conn, actor, 'ACCESS_REQUEST_REJECTED', project_id=project_id, target=str(target_id or ''), new={'request': request_id})
            return out
        target = _account(conn, target_id) if target_id else None
        problems = []
        if me is None or requester is None or me['id'] == requester['id']:
            problems.append('wniosek zatwierdza inny administrator niż wnioskodawca')
        elif not independent(me, requester):
            problems.append('zatwierdzający i wnioskodawca nie są niezależni (jeden wydał hasło drugiemu)')
        if requester is None or requester['system_role'] != 'ADMIN' or not requester['active']:
            problems.append('wnioskodawca nie jest już aktywnym administratorem')
        if target is not None and me is not None and (target['id'] == me['id'] or target['credential_issuer'] == me['username']):
            problems.append('zatwierdzający nie może być celem wniosku ani wystawcą jego hasła')
        if problems:  # the refusal itself is committed to the audit log (the transaction ends normally)
            audit(conn, actor, 'ACCESS_REQUEST_APPROVAL_DENIED', project_id=project_id, target=str(target_id or ''),
                  new={'request': request_id, 'reasons': problems}, result='DENIED')
            denied = problems
    if denied:
        raise ControlError('Nie można zatwierdzić: ' + '; '.join(denied) + '.')
    with _tx(conn, actor):
        row = conn.execute('SELECT state FROM access_requests WHERE id = ?', (request_id,)).fetchone()
        if row is None or row[0] != 'PENDING':
            raise ControlError('Wniosek został już rozpatrzony.')
        me, requester = _account(conn, actor['id']), _account(conn, requester_id)
        target = _account(conn, target_id) if target_id else None
        if (me is None or requester is None or not independent(me, requester) or requester['system_role'] != 'ADMIN'
                or not requester['active'] or (target is not None and (target['id'] == me['id'] or target['credential_issuer'] == me['username']))):
            raise ControlError('Zmienił się stan kont od sprawdzenia — ponów zatwierdzenie.')
        reissue = target is not None and requester is not None and target['credential_issuer'] == requester['username']
        if kind == 'PROJECT_ROLE':
            conn.execute('INSERT INTO user_projects VALUES (?, ?, ?) ON CONFLICT (user_id, project_id) DO UPDATE SET role = excluded.role',
                         (target['id'], project_id, payload['role']))
        elif kind == 'SOURCE_OPERATOR':
            if target['system_role'] != 'ADMIN' or not target['active']:
                raise ControlError('Operatorem danych może zostać tylko aktywne konto administratora.')
            conn.execute('INSERT INTO source_operators VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING', (project_id, target['id'], me['username'], _now()))
        elif kind == 'PERMISSION':
            conn.execute('INSERT INTO user_permissions VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING', (target['id'], payload['permission'], _now(), me['username']))
        elif kind == 'ADMIN_ROLE':
            conn.execute("UPDATE users SET system_role = 'ADMIN' WHERE id = ?", (target['id'],))
            conn.execute('DELETE FROM sessions WHERE user_id = ?', (target['id'],))
        elif kind == 'REACTIVATE':
            conn.execute('UPDATE users SET active = 1 WHERE id = ?', (target['id'],))
        elif kind == 'PASSWORD_RESET':
            reissue = True
        elif kind == 'CREATE_ADMIN':
            if conn.execute('SELECT 1 FROM users WHERE username = ?', (payload['username'],)).fetchone():
                raise ControlError('Login jest już zajęty.')
            password = temporary_password()
            new_id = conn.execute("INSERT INTO users (username, display_name, password_hash, system_role, must_change_password, department_id, "
                                  "credential_issuer) VALUES (?, ?, ?, 'ADMIN', 1, ?, ?)",
                                  (payload['username'], payload['display_name'], auth.hash_password(password), payload.get('department_id'),
                                   me['username'])).lastrowid
            target_id, out['temporary'] = new_id, password
        if reissue and target is not None:
            out['temporary'] = _reissue(conn, me, target)
        conn.execute("UPDATE access_requests SET state = 'APPROVED', decided_by = ?, decided_at = ?, target_user_id = ? WHERE id = ?",
                     (me['username'], _now(), target_id, request_id))
        audit(conn, actor, 'ACCESS_REQUEST_APPROVED', project_id=project_id, target=str(target_id or ''),
              new={'request': request_id, 'kind': kind, 'requested_by': requester['username'], 'credential_reissued': 'temporary' in out, **payload})
        _refresh_duty_mode(conn, actor)
    return out


def console_create_user(conn: sqlite3.Connection, username: str, display_name: str, password: str, system_role: str = 'USER',
                        projects: dict[str, str] | None = None) -> int:
    """OS-level CLI (python -m project_flow.web --add-user): the credential is issued by the console, outside the app's
    administrators — the way to add a second, independent administrator (and so to enter ENFORCED mode)."""
    user_id = auth.create_user(conn, username, display_name, password, system_role, projects, issuer='console')
    with _tx(conn):
        audit(conn, {'username': 'console'}, 'USER_CREATED_CONSOLE', target=username, new={'system_role': system_role, 'projects': projects or {}})
        _refresh_duty_mode(conn, {'username': 'console'})
    return user_id


# Sprint 10 pilot policy (a proposal for the pilot, not a company policy): 8 h by default, 24 h at most. Grants issued under
# the earlier 72 h limit are NOT shortened — they keep their expiry and are marked as issued under the previous policy.
EMERGENCY_DEFAULT_HOURS, EMERGENCY_MAX_HOURS, EMERGENCY_PREVIOUS_MAX_HOURS = 8, 24, 72


def emergency_access(conn: sqlite3.Connection, username: str, project_id: str, role: str, reason: str, hours: int = EMERGENCY_DEFAULT_HOURS,
                     now: datetime | None = None) -> str:
    """Break-glass from the OS console (python -m project_flow.ops emergency-access): a project role without a second
    administrator, only with a written reason; audited as EMERGENCY_ACCESS_GRANTED and listed on the admin dashboard.
    Sprint 09: the grant EXPIRES (default 8 h, at most 72 h) — it stops counting at that moment (read time) and
    maintenance restores the previous role, audited as EMERGENCY_ACCESS_EXPIRED. Returns the expiry (UTC)."""
    if len(reason.strip()) < 10:
        raise ControlError('Podaj uzasadnienie dostępu awaryjnego (co najmniej 10 znaków).')
    if role not in ROLES:
        raise ControlError('Nieznana rola projektowa.')
    if not 1 <= int(hours) <= EMERGENCY_MAX_HOURS:
        raise ControlError(f'Dostęp awaryjny: od 1 do {EMERGENCY_MAX_HOURS} godzin.')
    row = conn.execute('SELECT id FROM users WHERE username = ? AND active = 1', (username,)).fetchone()
    if row is None or not conn.execute('SELECT 1 FROM projects WHERE project_id = ?', (project_id,)).fetchone():
        raise ControlError('Nie znaleziono aktywnego konta lub projektu.')
    now = now or datetime.now(timezone.utc)
    stamp = lambda d: d.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')  # noqa: E731
    expires = stamp(now + timedelta(hours=int(hours)))
    with _tx(conn):
        current = conn.execute('SELECT role FROM user_projects WHERE user_id = ? AND project_id = ?', (row[0], project_id)).fetchone()
        active = conn.execute('SELECT previous_role FROM emergency_grants WHERE user_id = ? AND project_id = ? AND ended_at IS NULL',
                              (row[0], project_id)).fetchone()
        previous = active[0] if active else (current[0] if current else None)  # a renewal keeps the role from before the first grant
        conn.execute("UPDATE emergency_grants SET ended_at = ?, end_reason = 'RENEWED' WHERE user_id = ? AND project_id = ? AND ended_at IS NULL",
                     (stamp(now), row[0], project_id))
        conn.execute('INSERT INTO user_projects VALUES (?, ?, ?) ON CONFLICT (user_id, project_id) DO UPDATE SET role = excluded.role',
                     (row[0], project_id, role))
        conn.execute('INSERT INTO emergency_grants (user_id, project_id, role, previous_role, reason, granted_at, expires_at, policy_max_hours) '
                     'VALUES (?, ?, ?, ?, ?, ?, ?, ?)', (row[0], project_id, role, previous, reason.strip()[:300], stamp(now), expires, EMERGENCY_MAX_HOURS))
        audit(conn, {'username': 'console'}, 'EMERGENCY_ACCESS_GRANTED', project_id=project_id, target=username,
              new={'role': role, 'reason': reason.strip()[:300], 'expires_at': expires})
    return expires


def expired_grants(conn: sqlite3.Connection, now: datetime) -> list[tuple]:
    moment = now.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return conn.execute('SELECT id, user_id, project_id, role, previous_role FROM emergency_grants WHERE ended_at IS NULL AND expires_at <= ?',
                        (moment,)).fetchall()


def expire_emergency(conn: sqlite3.Connection, now: datetime) -> int:
    """End expired break-glass grants: the previous role comes back (or the assignment is removed), audited. A role
    changed meanwhile through the regular (approved) path is left as it is — the grant just ends."""
    ended = 0
    moment = now.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    with _tx(conn):
        for gid, uid, pid, role, previous in expired_grants(conn, now):
            current = conn.execute('SELECT role FROM user_projects WHERE user_id = ? AND project_id = ?', (uid, pid)).fetchone()
            reason = 'EXPIRED'
            if current and current[0] == role:
                if previous:
                    conn.execute('UPDATE user_projects SET role = ? WHERE user_id = ? AND project_id = ?', (previous, uid, pid))
                else:
                    conn.execute('DELETE FROM user_projects WHERE user_id = ? AND project_id = ?', (uid, pid))
            else:
                reason = 'SUPERSEDED'
            conn.execute('UPDATE emergency_grants SET ended_at = ?, end_reason = ? WHERE id = ?', (moment, reason, gid))
            name = conn.execute('SELECT username FROM users WHERE id = ?', (uid,)).fetchone()
            audit(conn, {'username': 'system'}, 'EMERGENCY_ACCESS_EXPIRED', project_id=pid, target=name[0] if name else str(uid),
                  old={'role': role}, new={'role': previous if reason == 'EXPIRED' else (current[0] if current else None), 'end': reason})
            ended += 1
    return ended


def emergency_grants(conn: sqlite3.Connection, active_only: bool = True) -> list[dict]:
    keys = ('id', 'username', 'project_id', 'role', 'previous_role', 'reason', 'granted_at', 'expires_at', 'ended_at', 'end_reason',
            'reviewed_by', 'reviewed_at', 'review_note', 'policy_max_hours')
    rows = conn.execute('SELECT g.id, u.username, g.project_id, g.role, g.previous_role, g.reason, g.granted_at, g.expires_at, g.ended_at, g.end_reason, '
                        'g.reviewed_by, g.reviewed_at, g.review_note, g.policy_max_hours '
                        'FROM emergency_grants g JOIN users u ON u.id = g.user_id' + (' WHERE g.ended_at IS NULL' if active_only else '')
                        + ' ORDER BY g.id DESC LIMIT 100').fetchall()
    out = []
    for r in rows:
        g = dict(zip(keys, r))
        hours = (datetime.fromisoformat(g['expires_at'].replace('Z', '+00:00')) - datetime.fromisoformat(g['granted_at'].replace('Z', '+00:00'))).total_seconds() / 3600
        g['legacy_policy'] = hours > EMERGENCY_MAX_HOURS + 0.01  # issued under the earlier 72 h limit: kept, but shown as such
        out.append(g)
    return out


def grants_to_review(conn: sqlite3.Connection) -> list[dict]:
    """Ended break-glass grants nobody has reviewed yet (Sprint 10: a review after the fact is part of the policy)."""
    return [g for g in emergency_grants(conn, active_only=False) if g['ended_at'] and not g['reviewed_at']]


def review_emergency(conn: sqlite3.Connection, actor: dict, grant_id: int, note: str) -> None:
    """An administrator records the review of an ended grant — never the person who used the grant."""
    require_admin(actor)
    note = (note or '').strip()
    if len(note) < 10:
        raise ControlError('Opisz przegląd dostępu awaryjnego (co najmniej 10 znaków): co zrobiono i czy dostęp był uzasadniony.')
    with _tx(conn, actor):
        row = conn.execute('SELECT g.ended_at, g.reviewed_at, u.username, g.project_id FROM emergency_grants g JOIN users u ON u.id = g.user_id '
                           'WHERE g.id = ?', (grant_id,)).fetchone()
        if row is None or row[0] is None:
            raise ControlError('Przegląd dotyczy zakończonego dostępu awaryjnego.')
        if row[1] is not None:
            raise ControlError('Ten dostęp awaryjny ma już przegląd.')
        if row[2] == actor.get('username'):
            raise ControlError('Przeglądu nie wykonuje osoba, która korzystała z dostępu awaryjnego.')
        conn.execute('UPDATE emergency_grants SET reviewed_by = ?, reviewed_at = ?, review_note = ? WHERE id = ?',
                     (actor['username'], _now(), note[:1000], grant_id))
        audit(conn, actor, 'EMERGENCY_ACCESS_REVIEWED', project_id=row[3], target=row[2], new={'grant': grant_id, 'note': note[:300]})
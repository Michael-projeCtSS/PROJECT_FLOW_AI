"""Sprint 09 / ETAP D: starting templates and resumable drafts of the new-project wizard.

A template is an EDITABLE set of wizard values (departments, suggested participants' roles, suggested sources, typical
duration) — not a separate architecture: the project is created by the existing control.create_project and roles are
granted by control.set_project_role, so duty separation (BOOTSTRAP/ENFORCED, access requests) applies unchanged.
Drafts live in the control database (project_drafts) and belong to the administrator who started them.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone

from . import control

STEPS = ('Nazwa i numer', 'Klient i informacje', 'Kierownik i uczestnicy', 'Działy', 'Pierwsze źródło danych', 'Podsumowanie')
SOURCE_LABELS = {'Documents': 'rejestr dokumentacji', 'Materials': 'lista materiałowa', 'Equipment': 'lista urządzeń', 'IO List': 'lista I/O',
                 'Commissioning': 'lista testów FAT/SAT', 'Changes': 'rejestr zmian', 'Handoffs': 'przekazania', 'Dependencies': 'zależności',
                 'Schedule': 'harmonogram (daty planu zadań)'}
TEMPLATES = {
    'automation': {'name': 'Automatyka przemysłowa', 'weeks': 16,
                   'departments': ('Kierownictwo projektu', 'Elektryka', 'Automatyka', 'AKPiA', 'Zaopatrzenie', 'Montaż', 'Rozruch'),
                   'sources': ('IO List', 'Equipment', 'Documents', 'Materials', 'Commissioning', 'Changes'),
                   'hint': 'PLC/HMI/SCADA, lista I/O, aparatura, FAT/SAT i rozruch.'},
    'electrical': {'name': 'Projekt elektryczny', 'weeks': 10,
                   'departments': ('Kierownictwo projektu', 'Elektryka', 'Zaopatrzenie', 'Montaż'),
                   'sources': ('Documents', 'Materials', 'Changes'),
                   'hint': 'Dokumentacja elektryczna i rewizje, materiały, montaż szaf.'},
    'machine': {'name': 'Budowa maszyny', 'weeks': 24,
                'departments': ('Kierownictwo projektu', 'Elektryka', 'Automatyka', 'Zaopatrzenie', 'Montaż', 'Rozruch'),
                'sources': ('Equipment', 'IO List', 'Materials', 'Documents', 'Commissioning', 'Changes'),
                'hint': 'Konstrukcja, elektryka i automatyka maszyny, testy FAT w zakładzie i SAT u klienta.'},
    'retrofit': {'name': 'Modernizacja instalacji', 'weeks': 12,
                 'departments': ('Kierownictwo projektu', 'Elektryka', 'Automatyka', 'AKPiA', 'Montaż', 'Rozruch'),
                 'sources': ('Equipment', 'IO List', 'Documents', 'Changes', 'Commissioning'),
                 'hint': 'Inwentaryzacja istniejącej instalacji, zmiany projektowe, przełączenia i rozruch.'},
    'custom': {'name': 'Projekt niestandardowy', 'weeks': 0, 'departments': ('Kierownictwo projektu',), 'sources': (),
               'hint': 'Bez ustawień początkowych — wybierasz wszystko samodzielnie.'},
}
FIELDS = ('template', 'project_id', 'name', 'customer', 'description', 'planned_start', 'planned_end', 'manager_user_id',
          'participants', 'departments', 'source_path', 'status')


class DraftError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def defaults(conn: sqlite3.Connection, template: str, today: date) -> dict:
    """Wizard values a template proposes: only departments that exist (active) in the organisation are preselected."""
    tpl = TEMPLATES.get(template) or TEMPLATES['custom']
    by_name = {d['name'].casefold(): d for d in control.departments(conn, active_only=True)}
    chosen = [by_name[n.casefold()]['id'] for n in tpl['departments'] if n.casefold() in by_name]
    return {'template': template if template in TEMPLATES else 'custom', 'project_id': '', 'name': '', 'customer': '', 'description': '',
            'planned_start': today.isoformat() if tpl['weeks'] else '',
            'planned_end': (today + timedelta(weeks=tpl['weeks'])).isoformat() if tpl['weeks'] else '',
            'manager_user_id': '', 'participants': [], 'departments': chosen, 'source_path': '', 'status': _default_status(conn)}


def _default_status(conn: sqlite3.Connection) -> str:
    from . import org_settings
    return org_settings.get(conn, 'default_status')


def missing_departments(conn: sqlite3.Connection, template: str) -> list[str]:
    names = {d['name'].casefold() for d in control.departments(conn, active_only=True)}
    return [n for n in (TEMPLATES.get(template) or TEMPLATES['custom'])['departments'] if n.casefold() not in names]


def save(conn: sqlite3.Connection, actor: dict, draft_id: int | None, step: int, values: dict) -> int:
    control.require_admin(actor)
    clean = {k: values.get(k) for k in FIELDS}
    payload = json.dumps(clean, ensure_ascii=False)
    if len(payload) > 20000:
        raise DraftError('Szkic jest zbyt duży.')
    step = min(max(int(step), 1), len(STEPS))
    stamp = _now()
    if draft_id:
        cur = conn.execute("UPDATE project_drafts SET step = ?, data_json = ?, template = ?, updated_at = ? WHERE id = ? AND created_by = ? "
                           "AND state = 'OPEN'", (step, payload, clean.get('template') or 'custom', stamp, draft_id, actor['id']))
        if cur.rowcount != 1:
            raise DraftError('Nie znaleziono otwartego szkicu.')
        return draft_id
    cur = conn.execute('INSERT INTO project_drafts (created_by, template, step, data_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)',
                       (actor['id'], clean.get('template') or 'custom', step, payload, stamp, stamp))
    return cur.lastrowid


def load(conn: sqlite3.Connection, actor: dict, draft_id: int) -> dict:
    row = conn.execute("SELECT id, step, data_json, updated_at FROM project_drafts WHERE id = ? AND created_by = ? AND state = 'OPEN'",
                       (draft_id, actor['id'])).fetchone()
    if row is None:
        raise DraftError('Nie znaleziono otwartego szkicu.')
    return {'id': row[0], 'step': row[1], 'values': json.loads(row[2]), 'updated_at': row[3]}


def drafts(conn: sqlite3.Connection, actor: dict) -> list[dict]:
    rows = conn.execute("SELECT id, step, data_json, updated_at, template FROM project_drafts WHERE created_by = ? AND state = 'OPEN' "
                        'ORDER BY updated_at DESC LIMIT 20', (actor['id'],)).fetchall()
    out = []
    for i, step, data, at, template in rows:
        v = json.loads(data)
        out.append({'id': i, 'step': step, 'step_name': STEPS[step - 1], 'updated_at': at, 'label': v.get('name') or v.get('project_id') or 'bez nazwy',
                    'template': (TEMPLATES.get(template) or TEMPLATES['custom'])['name']})
    return out


def discard(conn: sqlite3.Connection, actor: dict, draft_id: int) -> None:
    conn.execute("UPDATE project_drafts SET state = 'DISCARDED', updated_at = ? WHERE id = ? AND created_by = ? AND state = 'OPEN'",
                 (_now(), draft_id, actor['id']))


def create(conn: sqlite3.Connection, actor: dict, root, draft_id: int | None, values: dict) -> dict:
    """Create the project with the EXISTING API, then the participants' roles (each may become an access request in
    ENFORCED mode). Returns the project id and per participant what happened."""
    form = {k: str(values.get(k) or '') for k in ('project_id', 'name', 'customer', 'description', 'planned_start', 'planned_end',
                                                   'manager_user_id', 'status')}
    form['status'] = form['status'] or 'PLANNED'
    form['source_path'] = values.get('source_path') or ''
    form['departments'] = [str(d) for d in values.get('departments') or []]
    pid = control.create_project(conn, actor, root, form)
    results = []
    for p in values.get('participants') or []:
        try:
            uid, role = int(p['user_id']), p['role']
            control.set_project_role(conn, actor, uid, pid, role)
            results.append({'user_id': uid, 'role': role, 'result': 'GRANTED'})
        except control.AccessRequested as exc:
            results.append({'user_id': p.get('user_id'), 'role': p.get('role'), 'result': 'REQUESTED', 'detail': str(exc)})
        except (control.ControlError, KeyError, TypeError, ValueError) as exc:
            results.append({'user_id': p.get('user_id'), 'role': p.get('role'), 'result': 'REFUSED', 'detail': str(exc)})
    if draft_id:
        conn.execute("UPDATE project_drafts SET state = 'CREATED', project_id = ?, updated_at = ? WHERE id = ? AND created_by = ?",
                     (pid, _now(), draft_id, actor['id']))
    return {'project_id': pid, 'participants': results}

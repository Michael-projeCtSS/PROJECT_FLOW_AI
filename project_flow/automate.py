"""ProjectFlow Automate Foundation (Sprint 05, etap D): rule editor and simulator.

A rule is data, never code: event type, conditions from a fixed operator set (no eval, no regular expressions),
department scope, logical recipients (roles and the existing workflow selectors), priority, one planned action
from a closed list, optional escalation. Versions are immutable; at most one version per rule is approved for
activation. The simulator replays project events through the existing workflow.route and compares the result
with the project's current routing. Nothing is written to the project data store and nothing is sent; activating
rules in the engine is a later stage (review cases: P05, reminders and transport: P09).
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone

from . import control
from .workflow import EVENT_TYPES, PRIORITIES, ROLES, SELECTORS, Event, State, _departments, route

ACTIONS = {'INTERNAL_NOTIFICATION': 'Powiadomienie wewnętrzne', 'REVIEW_CASE': 'Sprawa do przeglądu (P05)',
           'REMINDER_PROPOSAL': 'Propozycja przypomnienia (P09)', 'REPORT_INCLUDE': 'Uwzględnienie w raporcie'}
OPERATORS = {'eq': 'równa się', 'ne': 'różne od', 'in': 'jedna z (lista po przecinku)', 'contains': 'zawiera',
             'gt': 'większe niż (tekst/data RRRR-MM-DD)', 'lt': 'mniejsze niż (tekst/data RRRR-MM-DD)',
             'empty': 'jest puste', 'not_empty': 'nie jest puste'}
EVENT_FIELDS = ('field', 'old', 'new', 'entity_kind', 'entity_key')
ENTITY_FIELD = re.compile(r'entity\.[a-z][a-z0-9_]{0,39}')
STATUSES = ('DRAFT', 'APPROVED', 'RETIRED')
MAX_CONDITIONS, MAX_VALUE, MAX_RECIPIENTS = 10, 200, 12


class AutomateError(ValueError):
    """User-facing (Polish) rule validation problem."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _recipients(values, label: str) -> list[str]:
    out = sorted({str(v) for v in values or [] if str(v)})
    bad = [v for v in out if v not in ROLES and v not in SELECTORS]
    if bad:
        raise AutomateError(f'{label}: nieznani odbiorcy logiczni ({", ".join(bad)}). Dozwolone są role i selektory workflow.')
    if len(out) > MAX_RECIPIENTS:
        raise AutomateError(f'{label}: zbyt wielu odbiorców.')
    return out


def validate(form: dict, known_projects: set[str], known_departments: set[str]) -> dict:
    """Normalised rule definition; anything outside the closed vocabulary is rejected (fail closed)."""
    name = str(form.get('name', '')).strip()
    if not 3 <= len(name) <= 80:
        raise AutomateError('Nazwa reguły musi mieć od 3 do 80 znaków.')
    project = str(form.get('project_id', '') or '').strip()
    if project and project not in known_projects:
        raise AutomateError('Nieznany projekt.')
    event_type = str(form.get('event_type', ''))
    if event_type not in EVENT_TYPES:
        raise AutomateError('Wybierz zdarzenie z listy.')
    conditions = []
    for c in form.get('conditions') or []:
        field, op, value = str(c.get('field', '')).strip(), str(c.get('op', '')), str(c.get('value', '')).strip()
        if not field and not value:
            continue
        if field not in EVENT_FIELDS and not ENTITY_FIELD.fullmatch(field):
            raise AutomateError(f'Warunek: pole „{field}” — dozwolone {", ".join(EVENT_FIELDS)} lub entity.<pole>.')
        if op not in OPERATORS:
            raise AutomateError('Warunek: nieznany operator.')
        if len(value) > MAX_VALUE:
            raise AutomateError(f'Warunek: wartość dłuższa niż {MAX_VALUE} znaków.')
        if op not in ('empty', 'not_empty') and not value:
            raise AutomateError(f'Warunek dla pola „{field}” wymaga wartości.')
        conditions.append({'field': field, 'op': op, 'value': '' if op in ('empty', 'not_empty') else value})
    if len(conditions) > MAX_CONDITIONS:
        raise AutomateError('Zbyt wiele warunków.')
    departments = sorted({str(d) for d in form.get('departments') or [] if str(d)})
    if any(d not in known_departments for d in departments):
        raise AutomateError('Zakres: nieznany dział.')
    recipients = _recipients(form.get('recipients'), 'Odbiorcy')
    action = str(form.get('action', ''))
    if action not in ACTIONS:
        raise AutomateError('Wybierz planowaną akcję z listy (bez wysyłki, poleceń systemowych i adresów URL).')
    if action == 'INTERNAL_NOTIFICATION' and not recipients:
        raise AutomateError('Powiadomienie wewnętrzne wymaga co najmniej jednego odbiorcy logicznego.')
    priority = str(form.get('priority', 'NORMAL'))
    if priority not in PRIORITIES:
        raise AutomateError('Nieznany priorytet.')
    escalation = None
    hours = str(form.get('escalation_hours', '') or '').strip()
    if hours:
        if not hours.isdigit() or not 1 <= int(hours) <= 720:
            raise AutomateError('Eskalacja: liczba godzin od 1 do 720.')
        to = _recipients(form.get('escalation_to'), 'Eskalacja')
        if not to:
            raise AutomateError('Eskalacja wymaga odbiorcy.')
        escalation = {'after_hours': int(hours), 'to': to}
    return {'name': name, 'project_id': project or None, 'event_type': event_type,
            'definition': {'conditions': conditions, 'departments': departments, 'recipients': recipients,
                           'priority': priority, 'action': action, 'escalation': escalation}}


def _known(conn: sqlite3.Connection) -> tuple[set[str], set[str]]:
    return ({p for (p,) in conn.execute("SELECT project_id FROM projects WHERE status <> 'ARCHIVED'")},
            {d for (d,) in conn.execute('SELECT name FROM departments WHERE active = 1')})


def save(conn: sqlite3.Connection, actor: dict, form: dict, rule_key: str | None = None) -> tuple[str, int]:
    """Create a rule or a new version of an existing one (versions are immutable, new version = DRAFT)."""
    control.require_admin(actor)
    rule = validate(form, *_known(conn))
    with control._tx(conn, actor):
        if rule_key is None:
            last = conn.execute("SELECT max(CAST(substr(rule_key, 3) AS INTEGER)) FROM automation_rules").fetchone()[0] or 0
            rule_key, version = f'R-{last + 1:04d}', 1
        else:
            current = conn.execute('SELECT max(version) FROM automation_rules WHERE rule_key = ?', (rule_key,)).fetchone()[0]
            if current is None:
                raise AutomateError('Nie znaleziono reguły.')
            version = current + 1
        conn.execute('INSERT INTO automation_rules (rule_key, version, name, project_id, event_type, definition_json, created_at, '
                     'created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                     (rule_key, version, rule['name'], rule['project_id'], rule['event_type'],
                      json.dumps(rule['definition'], ensure_ascii=False, sort_keys=True), _now(), actor['username']))
        control.audit(conn, actor, 'AUTOMATION_RULE_SAVED', project_id=rule['project_id'], target=f'{rule_key} v{version}',
                      new={'event_type': rule['event_type'], **rule['definition']})
    return rule_key, version


def set_status(conn: sqlite3.Connection, actor: dict, rule_key: str, version: int, status: str) -> None:
    """APPROVED marks the version selected for activation (one per rule; the previous one returns to DRAFT)."""
    control.require_admin(actor)
    if status not in STATUSES:
        raise AutomateError('Nieznany status.')
    row = conn.execute('SELECT status, project_id FROM automation_rules WHERE rule_key = ? AND version = ?', (rule_key, version)).fetchone()
    if row is None:
        raise AutomateError('Nie znaleziono wersji reguły.')
    with control._tx(conn, actor):
        if status == 'APPROVED':
            conn.execute("UPDATE automation_rules SET status = 'DRAFT' WHERE rule_key = ? AND status = 'APPROVED'", (rule_key,))
        conn.execute('UPDATE automation_rules SET status = ? WHERE rule_key = ? AND version = ?', (status, rule_key, version))
        control.audit(conn, actor, 'AUTOMATION_RULE_STATUS', project_id=row[1], target=f'{rule_key} v{version}',
                      old={'status': row[0]}, new={'status': status})


def _row(r) -> dict:
    return {'rule_key': r[0], 'version': r[1], 'name': r[2], 'project_id': r[3], 'event_type': r[4],
            'definition': json.loads(r[5]), 'status': r[6], 'created_at': r[7], 'created_by': r[8]}


COLUMNS = 'rule_key, version, name, project_id, event_type, definition_json, status, created_at, created_by'


def versions(conn: sqlite3.Connection, rule_key: str) -> list[dict]:
    return [_row(r) for r in conn.execute(f'SELECT {COLUMNS} FROM automation_rules WHERE rule_key = ? ORDER BY version DESC',
                                          (rule_key,))]


def rules(conn: sqlite3.Connection) -> list[dict]:
    """Latest version of each rule plus the version approved for activation (if any)."""
    out = []
    for (key,) in conn.execute('SELECT DISTINCT rule_key FROM automation_rules ORDER BY rule_key').fetchall():
        all_versions = versions(conn, key)
        out.append({**all_versions[0], 'versions': len(all_versions),
                    'approved': next((v['version'] for v in all_versions if v['status'] == 'APPROVED'), None)})
    return out


def rule_version(conn: sqlite3.Connection, rule_key: str, version: int) -> dict:
    row = conn.execute(f'SELECT {COLUMNS} FROM automation_rules WHERE rule_key = ? AND version = ?', (rule_key, version)).fetchone()
    if row is None:
        raise AutomateError('Nie znaleziono wersji reguły.')
    return _row(row)


# --- evaluation (pure) -------------------------------------------------------------------------------------

def _value(field: str, ev: Event, look: State) -> str:
    if field in EVENT_FIELDS:
        return getattr(ev, field) or ''
    return look.get((ev.entity_kind, ev.entity_key), {}).get(field.split('.', 1)[1], '')


def condition_holds(c: dict, ev: Event, look: State) -> bool:
    actual, expected, op = _value(c['field'], ev, look), c['value'], c['op']
    if op == 'eq':
        return actual == expected
    if op == 'ne':
        return actual != expected
    if op == 'in':
        return actual in {x.strip() for x in expected.split(',')}
    if op == 'contains':
        return expected.casefold() in actual.casefold()
    if op == 'gt':
        return bool(actual) and actual > expected
    if op == 'lt':
        return bool(actual) and actual < expected
    if op == 'empty':
        return not actual
    return bool(actual)  # not_empty


def applies(rule: dict, ev: Event, look: State, project_id: str) -> bool:
    d = rule['definition']
    if rule['event_type'] != ev.event_type or (rule['project_id'] and rule['project_id'] != project_id):
        return False
    if d['departments'] and not (_departments('owner', ev, look) & set(d['departments'])):
        return False
    return all(condition_holds(c, ev, look) for c in d['conditions'])


def _roles(selectors: list[str], ev: Event, look: State, workflow: dict, priority: str) -> tuple[list[str], list[str]]:
    cfg = {'coordinator': workflow.get('coordinator', 'PROJECT_MANAGER'), 'departments': workflow.get('departments', {}),
           'rules': {ev.event_type: selectors}, 'priorities': {ev.event_type: priority}}
    notes = route([ev], look, look, cfg)
    return sorted({n.recipient_role for n in notes if not n.issue}), sorted({f'{n.issue} {n.detail}'.strip() for n in notes if n.issue})


def simulate(candidates: list[dict], events: list[Event], look: State, workflow: dict, project_id: str) -> list[dict]:
    """For each event: the project's current routing (baseline) and every matching rule with its recipients,
    planned action and escalation. Pure: no writes, no transport."""
    results = []
    for ev in events:
        baseline_cfg = workflow if workflow.get('rules') else {**workflow, 'rules': {}}
        base = route([ev], look, look, {'coordinator': baseline_cfg.get('coordinator', 'PROJECT_MANAGER'),
                                        'departments': baseline_cfg.get('departments', {}), 'rules': baseline_cfg.get('rules', {}),
                                        'priorities': baseline_cfg.get('priorities', {})})
        baseline = sorted({n.recipient_role for n in base if not n.issue})
        matched = []
        for rule in candidates:
            if not applies(rule, ev, look, project_id):
                continue
            d = rule['definition']
            roles, issues = _roles(d['recipients'], ev, look, workflow, d['priority']) if d['recipients'] else ([], [])
            escalation = None
            if d['escalation']:
                esc_roles, esc_issues = _roles(d['escalation']['to'], ev, look, workflow, 'HIGH')
                escalation = {'after_hours': d['escalation']['after_hours'], 'roles': esc_roles, 'issues': esc_issues}
            matched.append({'rule_key': rule['rule_key'], 'version': rule['version'], 'name': rule['name'], 'action': d['action'],
                            'action_label': ACTIONS[d['action']], 'priority': d['priority'], 'roles': roles, 'issues': issues,
                            'added': sorted(set(roles) - set(baseline)), 'escalation': escalation})
        results.append({'event': ev, 'baseline': baseline, 'rules': matched})
    return results


def history_events(conn_data: sqlite3.Connection, project_id: str, moment: str, limit: int = 50) -> list[Event]:
    rows = conn_data.execute("SELECT event_type, entity_kind, entity_key, coalesce(field, ''), coalesce(old_value, ''), "
                             "coalesce(new_value, '') FROM change_events WHERE project_id = ? AND created_at <= ? "
                             'ORDER BY id DESC LIMIT ?', (project_id, moment, max(1, min(limit, 500)))).fetchall()
    return [Event(*r) for r in rows if r[0] in EVENT_TYPES]

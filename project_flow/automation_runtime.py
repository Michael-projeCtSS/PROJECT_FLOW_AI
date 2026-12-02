"""ProjectFlow Automate Activation (Sprint 07): controlled execution of approved internal rules.

A rule version runs in a project only while ALL of these hold: the global kill switch is off; the rule is not blocked;
the version is "approved for activation" in the editor; an AUTOMATION_ACTIVATION case for (rule, version, project) is
APPROVED by the project manager, not expired and its binding (workflow configuration + rule definition) is unchanged.
Allowed actions are internal only: a PLANNED notification, a case for review, a reminder proposal (case), inclusion in
reports. Nothing is sent, no code, command, URL or PLC operation exists here. Every execution is recorded once
(dedup: event, rule version, action, recipient) in the data store; limits cap a run and a rule per day; rules
conflicting on the same event/action/recipient are resolved by priority; actions never create change events, so a
rule can never trigger itself (loop protection), and only events existing at the start of a run are processed.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

from . import approvals, automate, connect, control, store
from .workflow import ROLES, Event

ACTIVATION_DAYS = 30
PRIORITY_RANK = {'HIGH': 0, 'NORMAL': 1, 'LOW': 2}
MAX_FAILED_ATTEMPTS = 3
SCAN_LIMIT = 1000


class ActivationError(ValueError):
    """User-facing (Polish) activation problem."""


def settings(conn_ctl) -> dict:
    row = conn_ctl.execute('SELECT kill_switch, max_actions_per_run, max_actions_per_rule_day, updated_at, updated_by '
                           'FROM automation_settings WHERE id = 1').fetchone()
    return dict(zip(('kill_switch', 'max_actions_per_run', 'max_actions_per_rule_day', 'updated_at', 'updated_by'), row))


def set_settings(conn_ctl, actor: dict, kill_switch: bool, max_run: int, max_day: int, now: datetime) -> None:
    control.require_admin(actor)
    if not 1 <= max_run <= 1000 or not 1 <= max_day <= 10000:
        raise ActivationError('Limity: 1–1000 operacji na przebieg i 1–10000 na regułę dziennie.')
    old = settings(conn_ctl)
    with control._tx(conn_ctl, actor):
        conn_ctl.execute('UPDATE automation_settings SET kill_switch = ?, max_actions_per_run = ?, max_actions_per_rule_day = ?, '
                         'updated_at = ?, updated_by = ? WHERE id = 1', (int(kill_switch), max_run, max_day, store.utc_stamp(now), actor['username']))
        control.audit(conn_ctl, actor, 'AUTOMATION_SETTINGS', old={k: old[k] for k in ('kill_switch', 'max_actions_per_run', 'max_actions_per_rule_day')},
                      new={'kill_switch': bool(kill_switch), 'max_actions_per_run': max_run, 'max_actions_per_rule_day': max_day})


def set_block(conn_ctl, actor: dict, rule_key: str, blocked: bool, now: datetime) -> None:
    control.require_admin(actor)
    if not automate.versions(conn_ctl, rule_key):
        raise ActivationError('Nie znaleziono reguły.')
    with control._tx(conn_ctl, actor):
        conn_ctl.execute('INSERT INTO automation_blocks VALUES (?, ?, ?, ?) ON CONFLICT (rule_key) DO UPDATE SET blocked = excluded.blocked, '
                         'updated_at = excluded.updated_at, updated_by = excluded.updated_by',
                         (rule_key, int(blocked), store.utc_stamp(now), actor['username']))
        control.audit(conn_ctl, actor, 'AUTOMATION_RULE_BLOCKED' if blocked else 'AUTOMATION_RULE_UNBLOCKED', target=rule_key)


def blocked(conn_ctl, rule_key: str) -> bool:
    row = conn_ctl.execute('SELECT blocked FROM automation_blocks WHERE rule_key = ?', (rule_key,)).fetchone()
    return bool(row and row[0])


def _definition_hash(rule: dict) -> str:
    return hashlib.sha256(json.dumps([rule['rule_key'], rule['version'], rule['event_type'], rule['project_id'], rule['definition']],
                                     sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def request_activation(conn_ctl, conn_data, actor: dict, rule_key: str, version: int, project_id: str, now: datetime) -> str:
    """Administrator asks; the project manager decides in the approval centre (four eyes). The case carries an impact
    preview computed on the project's recent history."""
    control.require_admin(actor)
    rule = automate.rule_version(conn_ctl, rule_key, version)
    if rule['status'] != 'APPROVED':
        raise ActivationError('Aktywować można tylko wersję zatwierdzoną do aktywacji w edytorze reguł.')
    if rule['project_id'] and rule['project_id'] != project_id:
        raise ActivationError('Reguła dotyczy innego projektu.')
    if blocked(conn_ctl, rule_key):
        raise ActivationError('Reguła jest zablokowana.')
    entry = approvals.project_entry(conn_ctl, project_id)
    moment = store.utc_stamp(now)
    look = connect.project_state(conn_data, entry, moment)['state'] or {}
    events = automate.history_events(conn_data, project_id, moment, 100)
    preview = automate.simulate([rule], events, look, entry.get('workflow') or {}, project_id)
    matched = [r for r in preview if r['rules']]
    roles = sorted({role for r in matched for m in r['rules'] for role in m['roles']})
    prefix = store.key('activation', project_id, rule_key, version)[:-1] + ','
    existing = conn_ctl.execute("SELECT state FROM approval_cases WHERE case_type = 'AUTOMATION_ACTIVATION' AND substr(dedup_key, 1, length(?)) = ?",
                                (prefix, prefix)).fetchall()
    if any(s in ('DRAFT', 'PENDING_REVIEW', 'CHANGES_REQUESTED', 'APPROVED') for (s,) in existing):
        raise ActivationError('Dla tej wersji reguły w tym projekcie istnieje już otwarta lub zatwierdzona sprawa aktywacji.')
    body = (f"Reguła {rule_key} v{version} „{rule['name']}” — zdarzenie {rule['event_type']}, akcja {automate.ACTIONS[rule['definition']['action']]}, "
            f"priorytet {rule['definition']['priority']}.\nPodgląd wpływu (ostatnie {len(events)} zdarzeń projektu): dopasowania {len(matched)}, "
            f"role odbiorców: {', '.join(roles) or 'brak'}.\nWniosek złożył: {actor['username']}. Aktywacja nie wysyła wiadomości; "
            'eskalacje czasowe czekają na harmonogram (P09).')
    key = approvals.create(conn_ctl, conn_data, project_id=project_id, case_type='AUTOMATION_ACTIVATION', origin='system:automation',
                           title=f'Aktywacja reguły {rule_key} v{version} w {project_id}', body=body,
                           rationale='Reguła zatwierdzona do aktywacji w edytorze; decyzja kierownika projektu włącza jej wykonywanie.',
                           operation={'type': 'ACTIVATE_RULE', 'rule_key': rule_key, 'version': version},
                           config={'rule_key': rule_key, 'version': version, 'definition': _definition_hash(rule)},
                           approver_roles=['PROJECT_MANAGER'], days=ACTIVATION_DAYS, dedup_key=store.key('activation', project_id, rule_key, version, len(existing)),
                           now=now)
    control.audit(conn_ctl, actor, 'AUTOMATION_ACTIVATION_REQUESTED', project_id=project_id, target=f'{rule_key} v{version}', new={'case': key})
    return key


def active_rules(conn_ctl, conn_data, project_id: str, now: datetime) -> list[tuple[dict, dict]]:
    """Rule versions currently allowed to run in the project, each with its approval (re-checked on every run)."""
    moment = store.utc_stamp(now)
    out = []
    for (key,) in conn_ctl.execute("SELECT case_key FROM approval_cases WHERE case_type = 'AUTOMATION_ACTIVATION' AND state = 'APPROVED' "
                                   'AND project_id = ?', (project_id,)).fetchall():
        case = approvals.details(conn_ctl, key)
        op = case['current']['proposal']['operation']
        rule = automate.rule_version(conn_ctl, op['rule_key'], op['version'])
        if case['expires_at'] and case['expires_at'] < moment:
            continue  # the consent expired: a new activation decision is needed
        if rule['status'] != 'APPROVED' or blocked(conn_ctl, rule['rule_key']):
            continue
        if case['current']['config'].get('definition') != _definition_hash(rule):
            continue
        live = approvals.current_binding(conn_ctl, conn_data, case, case['current'], now)
        if approvals._hash(live) != case['current']['binding_hash']:
            continue  # configuration changed: revalidation will invalidate the consent
        approved_at = next((h['at'] for h in reversed(case['history']) if h['action'] == 'APPROVE'), moment)
        out.append((rule, {'case_key': key, 'approved_at': approved_at}))
    return out


def _resolve(rule: dict, ev: Event, look: dict, workflow: dict) -> list[str]:
    roles, _ = automate._roles(rule['definition']['recipients'], ev, look, workflow, rule['definition']['priority']) \
        if rule['definition']['recipients'] else ([], [])
    return roles


def process(conn_ctl, conn_data, now: datetime, project_ids: set[str] | None = None) -> dict:
    """One automation run (scheduler job AUTOMATION_PROCESSING). Idempotent: re-running creates nothing new."""
    cfg = settings(conn_ctl)
    report = {'killed': bool(cfg['kill_switch']), 'created': 0, 'superseded': 0, 'limited': 0, 'failed': 0, 'skipped': 0, 'projects': []}
    if cfg['kill_switch']:
        return report
    moment = store.utc_stamp(now)
    day = moment[:10]
    for entry in control.registry(conn_ctl):
        pid = entry['project_id']
        if project_ids is not None and pid not in project_ids:
            continue
        active = active_rules(conn_ctl, conn_data, pid, now)
        if not active:
            continue
        report['projects'].append(pid)
        look = connect.project_state(conn_data, entry, moment)['state'] or {}
        workflow = entry.get('workflow') or {}
        start = min(a['approved_at'] for _, a in active)
        events = conn_data.execute("SELECT id, event_type, entity_kind, entity_key, coalesce(field, ''), coalesce(old_value, ''), "
                                   "coalesce(new_value, ''), created_at FROM change_events WHERE project_id = ? AND created_at >= ? "
                                   'AND created_at <= ? ORDER BY id LIMIT ?', (pid, start, moment, SCAN_LIMIT)).fetchall()
        for row in events:
            eid, ev = row[0], Event(*row[1:7])
            planned = []
            for rule, act in active:
                if row[7] < act['approved_at'] or not automate.applies(rule, ev, look, pid):
                    continue
                action = rule['definition']['action']
                roles = _resolve(rule, ev, look, workflow)
                targets = [(r,) for r in roles] if action == 'INTERNAL_NOTIFICATION' else [(','.join(roles) or 'PROJECT_MANAGER',)] \
                    if action in ('REVIEW_CASE', 'REMINDER_PROPOSAL') else [('report',)]
                planned += [(rule, act, action, t[0]) for t in targets]
            winners = {}
            for item in sorted(planned, key=lambda p: (PRIORITY_RANK[p[0]['definition']['priority']], p[0]['rule_key'], -p[0]['version'])):
                winners.setdefault((item[2], item[3]), item)
            for rule, act, action, recipient in planned:
                base = store.key('automation', eid, rule['rule_key'], rule['version'], action, recipient)
                if conn_data.execute('SELECT 1 FROM automation_runs WHERE dedup_key = ?', (base,)).fetchone():
                    report['skipped'] += 1
                    continue
                if winners[(action, recipient)][0] is not rule:
                    _run(conn_data, pid, rule, eid, ev, action, recipient, 'SUPERSEDED', base, moment,
                         detail=f"wygrywa {winners[(action, recipient)][0]['rule_key']} (priorytet)")
                    report['superseded'] += 1
                    continue
                today = conn_data.execute("SELECT count(*) FROM automation_runs WHERE rule_key = ? AND outcome = 'CREATED' AND substr(at, 1, 10) = ?",
                                          (rule['rule_key'], day)).fetchone()[0]
                if report['created'] >= cfg['max_actions_per_run'] or today >= cfg['max_actions_per_rule_day']:
                    _run(conn_data, pid, rule, eid, ev, action, recipient, 'LIMITED', base, moment, detail='limit operacji')
                    report['limited'] += 1
                    continue
                failures = conn_data.execute('SELECT count(*) FROM automation_runs WHERE substr(dedup_key, 1, length(?)) = ?',
                                             (base + '#failed', base + '#failed')).fetchone()[0]
                if failures >= MAX_FAILED_ATTEMPTS:
                    report['skipped'] += 1
                    continue
                try:
                    target = _execute(conn_ctl, conn_data, entry, rule, act, eid, ev, action, recipient, now)
                    _run(conn_data, pid, rule, eid, ev, action, recipient, 'CREATED', base, moment, target=target)
                    report['created'] += 1
                except Exception as exc:  # recorded and retried on a later run (max MAX_FAILED_ATTEMPTS)
                    _run(conn_data, pid, rule, eid, ev, action, recipient, 'FAILED', f'{base}#failed{failures + 1}', moment,
                         detail=type(exc).__name__ + (f': {exc}' if isinstance(exc, (approvals.ApprovalError, ActivationError)) else ''))
                    report['failed'] += 1
    return report


def _run(conn_data, pid, rule, eid, ev, action, recipient, outcome, dedup, moment, target='', detail='') -> None:
    with store.transaction(conn_data):
        conn_data.execute('INSERT INTO automation_runs (project_id, rule_key, version, change_event_id, event_type, action, recipient, outcome, '
                          'target, detail, dedup_key, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (dedup_key) DO NOTHING',
                          (pid, rule['rule_key'], rule['version'], eid, ev.event_type, action, recipient, outcome, target, detail[:300], dedup, moment))


def _execute(conn_ctl, conn_data, entry, rule, act, eid, ev, action, recipient, now) -> str:
    pid = entry['project_id']
    if action == 'INTERNAL_NOTIFICATION':
        source = {'automation': {'rule_key': rule['rule_key'], 'version': rule['version'], 'activation_case': act['case_key']},
                  'change_event_id': eid, 'entity_kind': ev.entity_kind, 'entity_key': ev.entity_key, 'field': ev.field,
                  'old': ev.old, 'new': ev.new}
        nkey = store.key('automation-notification', eid, rule['rule_key'], rule['version'], recipient)
        with store.transaction(conn_data):
            conn_data.execute('INSERT INTO notifications (notification_key, project_id, change_event_id, recipient_role, event_type, priority, '
                              'source_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (notification_key) DO NOTHING',
                              (nkey, pid, eid, recipient, ev.event_type, rule['definition']['priority'],
                               json.dumps(source, sort_keys=True, ensure_ascii=False), store.utc_stamp(now)))
            return str(conn_data.execute('SELECT id FROM notifications WHERE notification_key = ?', (nkey,)).fetchone()[0])
    if action in ('REVIEW_CASE', 'REMINDER_PROPOSAL'):
        kind, key = ('Task', ev.entity_key) if ev.entity_kind in ('Readiness', 'Task') else (ev.entity_kind, ev.entity_key)
        raw = connect.project_state(conn_data, entry, store.utc_stamp(now))['raw']
        items = [(kind, key, [f for f in ('status', 'due_date', 'eta', 'revision', 'department') if f in raw.get((kind, key), {})] or ['department'])] \
            if (kind, key) in raw else []
        roles = [r for r in recipient.split(',') if r in ROLES] or ['PROJECT_MANAGER']
        return approvals.create(conn_ctl, conn_data, project_id=pid, case_type='PROJECT_DECISION' if action == 'REVIEW_CASE' else 'REMINDER_PROPOSAL',
                                origin=f"rule:{rule['rule_key']} v{rule['version']}",
                                title=f"{rule['name']}: {ev.event_type} {ev.entity_kind} {ev.entity_key}",
                                body=f'Zdarzenie {ev.event_type} ({ev.field}: {ev.old} → {ev.new}). Utworzone przez regułę — wymaga decyzji człowieka.'
                                     + (' Przypomnienie zostanie zaplanowane dopiero przez harmonogram (P09).' if action == 'REMINDER_PROPOSAL' else ''),
                                rationale=f"Reguła {rule['rule_key']} v{rule['version']} aktywowana sprawą {act['case_key']}.", items=items,
                                approver_roles=roles, priority=rule['definition']['priority'],
                                dedup_key=store.key('automation-case', eid, rule['rule_key'], rule['version'], action), now=now)
    return 'report'  # REPORT_INCLUDE: the run record itself marks the event for reports


def runs(conn_data, limit: int = 200) -> list[dict]:
    keys = ('project_id', 'rule_key', 'version', 'change_event_id', 'event_type', 'action', 'recipient', 'outcome', 'target', 'detail', 'at')
    return [dict(zip(keys, r)) for r in conn_data.execute(f'SELECT {", ".join(keys)} FROM automation_runs ORDER BY id DESC LIMIT ?', (limit,))]


def report_highlights(conn_data, project_id: str, since: str, until: str) -> list[dict]:
    """Events a rule marked for reports (REPORT_INCLUDE) within the report window."""
    return [dict(zip(('rule', 'event_type', 'entity', 'field', 'old', 'new', 'at'), r)) for r in conn_data.execute(
        "SELECT r.rule_key || ' v' || r.version, c.event_type, c.entity_kind || ' ' || c.entity_key, coalesce(c.field, ''), "
        "coalesce(c.old_value, ''), coalesce(c.new_value, ''), c.created_at FROM automation_runs r JOIN change_events c ON c.id = r.change_event_id "
        "WHERE r.project_id = ? AND r.action = 'REPORT_INCLUDE' AND r.outcome = 'CREATED' AND c.created_at > ? AND c.created_at <= ? ORDER BY c.id",
        (project_id, since, until))]


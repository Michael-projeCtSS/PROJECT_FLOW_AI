"""Internal reminders and escalations (Sprint 08 / S09) — computed by the REMINDER_CHECK job, never sent.

Stages (one reminder per stage, dedup key): a task due within `before_due_days` (TASK_DUE_SOON, owner role), a task past
its due date (TASK_OVERDUE, owner role) and after `escalate_after_days` (TASK_ESCALATION, project manager); a handoff past
its due date and not accepted (HANDOFF_WAITING, receiver role; HANDOFF_ESCALATION, project manager); an approval case
waiting longer than `approval_wait_hours` (APPROVAL_PENDING, approver roles; APPROVAL_ESCALATION after
`escalate_after_days`). Data come from the consolidated model; an incomplete model creates no reminders (no data is
not "no problem"). Mutes (per record, until a time) suppress reminders and are audited.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from . import connect, control, reports, store, org_settings

KINDS = ('TASK_DUE_SOON', 'TASK_OVERDUE', 'TASK_ESCALATION', 'HANDOFF_WAITING', 'HANDOFF_ESCALATION', 'APPROVAL_PENDING',
         'APPROVAL_ESCALATION')


class ReminderError(ValueError):
    """User-facing (Polish) reminder problem."""


def settings(conn_ctl) -> dict:
    return dict(zip(('before_due_days', 'escalate_after_days', 'approval_wait_hours', 'updated_at', 'updated_by'), conn_ctl.execute(
        'SELECT before_due_days, escalate_after_days, approval_wait_hours, updated_at, updated_by FROM reminder_settings WHERE id = 1').fetchone()))


def set_settings(conn_ctl, actor: dict, before: int, escalate: int, approval_hours: int, now: datetime) -> None:
    control.require_admin(actor)
    if not (0 <= before <= 30 and 1 <= escalate <= 60 and 1 <= approval_hours <= 720):
        raise ReminderError('Progi: przed terminem 0–30 dni, eskalacja 1–60 dni, sprawy 1–720 h.')
    with control._tx(conn_ctl, actor):
        conn_ctl.execute('UPDATE reminder_settings SET before_due_days = ?, escalate_after_days = ?, approval_wait_hours = ?, updated_at = ?, '
                         'updated_by = ? WHERE id = 1', (before, escalate, approval_hours, store.utc_stamp(now), actor['username']))
        control.audit(conn_ctl, actor, 'REMINDER_SETTINGS', new={'before_due_days': before, 'escalate_after_days': escalate,
                                                                 'approval_wait_hours': approval_hours})


def mute(conn_ctl, user: dict, project_id: str, entity_kind: str, entity_key: str, hours: int, now: datetime) -> None:
    """A project member silences reminders about one record for a while (audited)."""
    role = conn_ctl.execute('SELECT p.role FROM user_projects p JOIN users u ON u.id = p.user_id WHERE p.user_id = ? AND p.project_id = ? '
                            'AND u.active = 1', (user.get('id'), project_id)).fetchone()
    if role is None:
        raise ReminderError('Brak dostępu do projektu.')
    if not 1 <= hours <= 24 * 14:
        raise ReminderError('Wyciszenie: od 1 godziny do 14 dni.')
    until = store.utc_stamp(now + timedelta(hours=hours))
    with control._tx(conn_ctl):
        conn_ctl.execute('INSERT INTO reminder_mutes VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (project_id, entity_kind, entity_key) DO UPDATE SET '
                         'muted_until = excluded.muted_until, muted_by = excluded.muted_by, created_at = excluded.created_at',
                         (project_id, entity_kind, entity_key[:80], until, user['username'], store.utc_stamp(now)))
        control.audit(conn_ctl, user, 'REMINDER_MUTED', project_id=project_id, target=f'{entity_kind} {entity_key[:80]}', new={'until': until})


def _muted(conn_ctl, project_id: str, kind: str, key: str, moment: str) -> bool:
    return conn_ctl.execute('SELECT 1 FROM reminder_mutes WHERE project_id = ? AND entity_kind = ? AND entity_key = ? AND muted_until > ?',
                            (project_id, kind, key, moment)).fetchone() is not None


def plan(conn_ctl, conn_data, entry: dict, now: datetime) -> list[dict]:
    """Pure computation of the reminders due now (before dedup and mutes)."""
    cfg = settings(conn_ctl)
    pid, moment = entry['project_id'], store.utc_stamp(now)
    ps = connect.project_state(conn_data, entry, moment)
    # task and handoff reminders need a complete model; approval cases live in the control database
    state, today = (ps['state'] or {}) if ps['status'] == 'FULL' else {}, reports.warsaw(now).date()
    roles = (entry.get('workflow') or {}).get('departments', {})
    workdays = org_settings.explicit(conn_ctl, 'working_days')  # Sprint 10: working days once the organisation set them
    out = []

    def add(kind, ekind, key, role, stage, **detail):
        if role:
            out.append({'kind': kind, 'entity_kind': ekind, 'entity_key': key, 'recipient_role': role,
                        'dedup': store.key('reminder', pid, kind, ekind, key, role, stage), 'detail': detail})

    for (kind, tid), t in sorted(state.items()):
        if kind != 'Task' or t.get('status') == 'DONE' or not t.get('due_date'):
            continue
        due = datetime.fromisoformat(t['due_date']).date()
        owner = roles.get(t.get('department', ''))
        if today <= due and (org_settings.working_days_until(today, due, workdays) if workdays else (due - today).days) <= cfg['before_due_days']:
            add('TASK_DUE_SOON', 'Task', tid, owner, t['due_date'], due_date=t['due_date'], title=t.get('title', ''))
        elif due < today:
            add('TASK_OVERDUE', 'Task', tid, owner, t['due_date'], due_date=t['due_date'], days=(today - due).days)
            if (today - due).days >= cfg['escalate_after_days']:
                add('TASK_ESCALATION', 'Task', tid, 'PROJECT_MANAGER', t['due_date'], due_date=t['due_date'], days=(today - due).days)
    for (kind, hid), h in sorted(state.items()):
        if kind != 'HandoffState' or h.get('status') == 'ACCEPTED' or not h.get('due_date'):
            continue
        due = datetime.fromisoformat(h['due_date']).date()
        if due < today:
            stage = f"{h['due_date']}:{h.get('revision', '')}"
            add('HANDOFF_WAITING', 'Handoff', hid, roles.get(h.get('to_department', '')), stage, due_date=h['due_date'], status=h.get('status'))
            if (today - due).days >= cfg['escalate_after_days']:
                add('HANDOFF_ESCALATION', 'Handoff', hid, 'PROJECT_MANAGER', stage, due_date=h['due_date'], status=h.get('status'))
    for key, roles_json, updated in conn_ctl.execute("SELECT case_key, approver_roles_json, updated_at FROM approval_cases WHERE project_id = ? "
                                                     "AND state = 'PENDING_REVIEW'", (pid,)).fetchall():
        waited = (now - datetime.fromisoformat(updated.replace('Z', '+00:00'))).total_seconds() / 3600
        if waited >= cfg['approval_wait_hours']:
            for role in json.loads(roles_json):
                add('APPROVAL_PENDING', 'ApprovalCase', key, role, updated, hours=int(waited))
            if waited >= cfg['escalate_after_days'] * 24:
                add('APPROVAL_ESCALATION', 'ApprovalCase', key, 'PROJECT_MANAGER', updated, hours=int(waited))
    return out


def run(conn_ctl, conn_data, entry: dict, now: datetime) -> dict:
    """Store the due reminders once (dedup); muted records are skipped. Status PLANNED: nothing is sent."""
    created = muted = 0
    moment = store.utc_stamp(now)
    for r in plan(conn_ctl, conn_data, entry, now):
        if _muted(conn_ctl, entry['project_id'], r['entity_kind'], r['entity_key'], moment):
            muted += 1
            continue
        with store.transaction(conn_data):
            created += conn_data.execute('INSERT INTO reminders (project_id, kind, entity_kind, entity_key, recipient_role, detail_json, dedup_key, '
                                         'created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (dedup_key) DO NOTHING',
                                         (entry['project_id'], r['kind'], r['entity_kind'], r['entity_key'], r['recipient_role'],
                                          json.dumps(r['detail'], ensure_ascii=False), r['dedup'], moment)).rowcount
    return {'created': created, 'muted': muted}


def for_role(conn_data, project_id: str, role: str | None, limit: int = 100) -> list[dict]:
    if role is None:
        return []
    keys = ('kind', 'entity_kind', 'entity_key', 'recipient_role', 'detail_json', 'created_at')
    rows = conn_data.execute(f'SELECT {", ".join(keys)} FROM reminders WHERE project_id = ? AND recipient_role = ? ORDER BY id DESC LIMIT ?',
                             (project_id, role, limit)).fetchall()
    return [{**dict(zip(keys, r)), 'detail': json.loads(r[4])} for r in rows]

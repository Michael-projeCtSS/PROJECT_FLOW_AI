"""P05 Approval Engine (Sprint 06 / ETAP B): one engine for every matter that needs a human decision.

A case has a stable key, project, type, origin, priority, approver roles, expiry and immutable versions (title,
proposal, rationale, evidence with provenance, binding). Decisions move the case only along TRANSITIONS; there is no
generic status setter. An approval is bound to one version: content, recipients, project, the evidence values read
from the consolidated project model, the configuration and the policy version. When any of them changes the approval
is invalidated and a new approval is required. Approving never sends or executes anything: the only effect recorded
here is the in-app handoff confirmation (DOCUMENT_HANDOFF), written to the data store as an application decision
that the consolidated model overlays — source workbooks are never modified.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone

from . import connect, control, store
from .workflow import PRIORITIES, ROLES

CASE_TYPES = {'CLIENT_REPLY': 'Odpowiedź do klienta', 'INTERNAL_NOTIFICATION': 'Powiadomienie wewnętrzne',
              'DOCUMENT_HANDOFF': 'Potwierdzenie odbioru dokumentacji', 'CHANGE_REQUEST': 'Wniosek o zmianę',
              'PROJECT_DECISION': 'Decyzja projektowa', 'AUTOMATION_ACTIVATION': 'Aktywacja reguły automatyzacji',
              'DATA_CONFLICT': 'Konflikt danych', 'REMINDER_PROPOSAL': 'Propozycja przypomnienia'}
MANUAL_TYPES = ('PROJECT_DECISION', 'CHANGE_REQUEST')
STATES = {'DRAFT': 'Szkic', 'PENDING_REVIEW': 'Oczekuje na decyzję', 'CHANGES_REQUESTED': 'Do poprawy', 'APPROVED': 'Zatwierdzona',
          'REJECTED': 'Odrzucona', 'EXPIRED': 'Wygasła', 'INVALIDATED': 'Unieważniona', 'CANCELLED': 'Anulowana'}
TRANSITIONS = {
    ('DRAFT', 'SUBMIT'): 'PENDING_REVIEW', ('DRAFT', 'EDIT'): 'DRAFT', ('DRAFT', 'CANCEL'): 'CANCELLED', ('DRAFT', 'EXPIRE'): 'EXPIRED',
    ('PENDING_REVIEW', 'APPROVE'): 'APPROVED', ('PENDING_REVIEW', 'REJECT'): 'REJECTED',
    ('PENDING_REVIEW', 'REQUEST_CHANGES'): 'CHANGES_REQUESTED', ('PENDING_REVIEW', 'EDIT'): 'DRAFT',
    ('PENDING_REVIEW', 'CANCEL'): 'CANCELLED', ('PENDING_REVIEW', 'EXPIRE'): 'EXPIRED', ('PENDING_REVIEW', 'INVALIDATE'): 'INVALIDATED',
    ('CHANGES_REQUESTED', 'EDIT'): 'DRAFT', ('CHANGES_REQUESTED', 'CANCEL'): 'CANCELLED', ('CHANGES_REQUESTED', 'EXPIRE'): 'EXPIRED',
    ('APPROVED', 'INVALIDATE'): 'INVALIDATED', ('APPROVED', 'EXPIRE'): 'EXPIRED', ('APPROVED', 'CANCEL'): 'CANCELLED',
    ('INVALIDATED', 'EDIT'): 'DRAFT', ('INVALIDATED', 'CANCEL'): 'CANCELLED',
}
DECIDER_ACTIONS = ('APPROVE', 'REJECT', 'REQUEST_CHANGES')
POLICY_VERSION = 'approval-policy-v1'
DEFAULT_APPROVERS = {t: ['PROJECT_MANAGER'] for t in CASE_TYPES}
SYSTEM = {'id': None, 'username': 'system'}


class ApprovalError(ValueError):
    """User-facing (Polish) approval problem."""


def _stamp(dt: datetime) -> str:
    return store.utc_stamp(dt)


def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def project_entry(conn_ctl: sqlite3.Connection, project_id: str) -> dict:
    entry = next((e for e in control.registry(conn_ctl) if e['project_id'] == project_id), None)
    if entry is None:
        raise ApprovalError('Projekt nie istnieje lub jest zarchiwizowany.')
    return entry


def evidence(conn_data, entry: dict, items: list, moment: str) -> list[dict]:
    """Evidence values read from the consolidated model, each with an id and provenance (source, snapshot)."""
    ps = connect.project_state(conn_data, entry, moment)
    snapshots = {u['source_id']: u.get('snapshot_id') for u in ps['used']}
    out = []
    for kind, key, fields in items:
        rec = ps['raw'].get((kind, key))
        src = ps['origin'].get((kind, key))
        for field in fields:
            out.append({'id': f'E{len(out) + 1}', 'kind': kind, 'key': key, 'field': field,
                        'value': None if rec is None else rec.get(field, ''), 'source_id': src, 'snapshot_id': snapshots.get(src),
                        'freshness': ps['status']})
    return out


def _binding(project_id: str, version: int, proposal: dict, evidence_items: list[dict], config_hash: str) -> dict:
    return {'project_id': project_id, 'version': version, 'policy': POLICY_VERSION, 'config': config_hash,
            'content': _hash({k: proposal.get(k) for k in ('title', 'body', 'operation', 'language')}),
            'recipients': sorted(proposal.get('recipients') or []),
            'evidence': [[e['kind'], e['key'], e['field'], e['value']] for e in evidence_items]}


def _config_hash(entry: dict, extra: dict | None) -> str:
    return _hash({'workflow': entry.get('workflow') or {}, 'extra': extra or {}})


def _validate(case_type: str, title: str, body: str, rationale: str, recipients, priority: str, roles) -> None:
    if case_type not in CASE_TYPES:
        raise ApprovalError('Nieznany typ sprawy.')
    if not 3 <= len(title.strip()) <= 200:
        raise ApprovalError('Tytuł sprawy musi mieć od 3 do 200 znaków.')
    if len(body) > 8000 or len(rationale) > 4000:
        raise ApprovalError('Treść lub uzasadnienie są zbyt długie.')
    if len(recipients) > 20 or any(not isinstance(r, str) or not r or len(r) > 200 for r in recipients):
        raise ApprovalError('Nieprawidłowa lista odbiorców.')
    if priority not in PRIORITIES:
        raise ApprovalError('Nieznany priorytet.')
    if not roles or any(r not in ROLES for r in roles):
        raise ApprovalError('Osoby uprawnione do decyzji: wskaż role projektowe.')


def create(conn_ctl, conn_data, *, project_id: str, case_type: str, origin: str, title: str, body: str = '', rationale: str = '',
           items: list | None = None, recipients: list | None = None, operation: dict | None = None, language: str = 'pl',
           approver_roles: list | None = None, priority: str = 'NORMAL', days: int = 7, submit: bool = True,
           dedup_key: str | None = None, actor: dict | None = None, config: dict | None = None, now: datetime) -> str:
    """Create a case (idempotent by dedup_key). A human author must belong to the project."""
    entry = project_entry(conn_ctl, project_id)
    recipients, roles = list(recipients or []), list(approver_roles or DEFAULT_APPROVERS[case_type] if case_type in CASE_TYPES else [])
    _validate(case_type, title, body, rationale, recipients, priority, roles)
    if dedup_key:
        found = conn_ctl.execute('SELECT case_key FROM approval_cases WHERE dedup_key = ?', (dedup_key,)).fetchone()
        if found:
            return found[0]
    actor = actor or SYSTEM
    if actor.get('id') is not None and not conn_ctl.execute(
            'SELECT 1 FROM user_projects p JOIN users u ON u.id = p.user_id WHERE p.user_id = ? AND p.project_id = ? AND u.active = 1',
            (actor['id'], project_id)).fetchone():
        raise ApprovalError('Sprawę może utworzyć tylko uczestnik projektu.')
    moment = _stamp(now)
    proof = evidence(conn_data, entry, items or [], moment)
    if any(e['value'] is None for e in proof):
        raise ApprovalError('Brak informacji dla wskazanych dowodów — sprawa nie może powstać bez źródła.')
    proposal = {'title': title.strip(), 'body': body, 'recipients': recipients, 'operation': operation or {'type': 'NONE'},
                'language': language}
    cfg_hash = _config_hash(entry, config)
    binding = _binding(project_id, 1, proposal, proof, cfg_hash)
    with control._tx(conn_ctl):
        number = (conn_ctl.execute('SELECT coalesce(max(id), 0) FROM approval_cases').fetchone()[0] or 0) + 1
        key = f'AC-{number:06d}'
        cid = conn_ctl.execute('INSERT INTO approval_cases (case_key, project_id, case_type, origin, state, version, priority, '
                               'approver_roles_json, expires_at, dedup_key, created_at, created_by, updated_at) '
                               "VALUES (?, ?, ?, ?, 'DRAFT', 1, ?, ?, ?, ?, ?, ?, ?)",
                               (key, project_id, case_type, origin, priority, json.dumps(roles), _stamp(now + timedelta(days=days)),
                                dedup_key, moment, actor['username'], moment)).lastrowid
        _insert_version(conn_ctl, cid, 1, proposal, rationale, proof, items or [], config, binding, actor, moment)
        _log(conn_ctl, cid, 1, 'CREATE', None, 'DRAFT', actor, None, '', binding, moment, project_id, key)
        if submit:
            _move(conn_ctl, cid, 'DRAFT', 'SUBMIT', actor, None, '', binding, moment, project_id, key)
    return key


def _insert_version(conn_ctl, cid, version, proposal, rationale, proof, items, config, binding, actor, moment) -> None:
    conn_ctl.execute('INSERT INTO approval_versions (case_id, version, proposal_json, rationale, evidence_json, items_json, config_json, '
                     'binding_json, binding_hash, created_at, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                     (cid, version, json.dumps(proposal, ensure_ascii=False), rationale, json.dumps(proof, ensure_ascii=False),
                      json.dumps(items, ensure_ascii=False), json.dumps(config or {}, ensure_ascii=False),
                      json.dumps(binding, ensure_ascii=False, sort_keys=True), _hash(binding), moment, actor['username']))


def _log(conn_ctl, cid, version, action, old, new, actor, role, reason, binding, moment, project_id, key) -> None:
    conn_ctl.execute('INSERT INTO approval_decisions (case_id, version, action, from_state, to_state, actor, actor_user_id, role, reason, '
                     'binding_hash, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                     (cid, version, action, old, new, actor['username'], actor.get('id'), role, reason, _hash(binding), moment))
    control.audit(conn_ctl, actor, f'APPROVAL_{action}', project_id=project_id, target=key,
                  new={'version': version, 'state': new, 'reason': reason[:200] if reason else None})


def _move(conn_ctl, cid, state, action, actor, role, reason, binding, moment, project_id, key, version=None) -> str:
    target = TRANSITIONS.get((state, action))
    if target is None:
        raise ApprovalError(f'Operacja {action} jest niedozwolona w stanie {STATES.get(state, state)}.')
    row = conn_ctl.execute('SELECT version, row_version FROM approval_cases WHERE id = ?', (cid,)).fetchone()
    if conn_ctl.execute('UPDATE approval_cases SET state = ?, version = ?, updated_at = ?, row_version = row_version + 1 '
                        'WHERE id = ? AND state = ? AND row_version = ?',
                        (target, version or row[0], moment, cid, state, row[1])).rowcount != 1:
        raise ApprovalError('Sprawa została w międzyczasie zmieniona — odśwież widok.')
    _log(conn_ctl, cid, version or row[0], action, state, target, actor, role, reason, binding, moment, project_id, key)
    return target


# --- reading -------------------------------------------------------------------------------------------------

CASE_COLUMNS = ('id', 'case_key', 'project_id', 'case_type', 'origin', 'state', 'version', 'priority', 'approver_roles_json',
                'expires_at', 'dedup_key', 'created_at', 'created_by', 'updated_at', 'row_version')


def _case(conn_ctl, case_key: str) -> dict:
    row = conn_ctl.execute(f'SELECT {", ".join(CASE_COLUMNS)} FROM approval_cases WHERE case_key = ?', (case_key,)).fetchone()
    if row is None:
        raise ApprovalError('Nie znaleziono sprawy.')
    case = dict(zip(CASE_COLUMNS, row))
    case['approver_roles'] = json.loads(case.pop('approver_roles_json'))
    return case


def _version(conn_ctl, cid: int, version: int) -> dict:
    row = conn_ctl.execute('SELECT proposal_json, rationale, evidence_json, items_json, config_json, binding_json, binding_hash, '
                           'created_at, created_by FROM approval_versions WHERE case_id = ? AND version = ?', (cid, version)).fetchone()
    keys = ('proposal', 'rationale', 'evidence', 'items', 'config', 'binding', 'binding_hash', 'created_at', 'created_by')
    out = dict(zip(keys, row))
    for k in ('proposal', 'evidence', 'items', 'config', 'binding'):
        out[k] = json.loads(out[k])
    return out


def details(conn_ctl, case_key: str) -> dict:
    case = _case(conn_ctl, case_key)
    case['current'] = _version(conn_ctl, case['id'], case['version'])
    case['versions'] = [r[0] for r in conn_ctl.execute('SELECT version FROM approval_versions WHERE case_id = ? ORDER BY version', (case['id'],))]
    case['history'] = [dict(zip(('version', 'action', 'from_state', 'to_state', 'actor', 'role', 'reason', 'at'), r)) for r in conn_ctl.execute(
        'SELECT version, action, from_state, to_state, actor, role, reason, at FROM approval_decisions WHERE case_id = ? ORDER BY id',
        (case['id'],))]
    return case


def _role(conn_ctl, user: dict, project_id: str) -> str | None:
    """Current project role from the database (never from the session or the request)."""
    row = conn_ctl.execute('SELECT p.role FROM user_projects p JOIN users u ON u.id = p.user_id WHERE p.user_id = ? AND p.project_id = ? '
                           'AND u.active = 1', (user.get('id'), project_id)).fetchone()
    return row[0] if row else None


def can_view(conn_ctl, user: dict, case: dict) -> bool:
    role = _role(conn_ctl, user, case['project_id'])
    return case['created_by'] == user.get('username') or (role is not None and (role in case['approver_roles'] or role == 'PROJECT_MANAGER'))


def can_decide(conn_ctl, user: dict, case: dict) -> bool:
    role = _role(conn_ctl, user, case['project_id'])
    own = case['origin'] == f"user:{user.get('username')}"
    return role in case['approver_roles'] and not own


def can_edit(conn_ctl, user: dict, case: dict) -> bool:
    return case['origin'] == f"user:{user.get('username')}" or can_decide(conn_ctl, user, case)


TABS = {'mine': ('PENDING_REVIEW',), 'created': tuple(STATES), 'approved': ('APPROVED',), 'rejected': ('REJECTED',),
        'changes': ('CHANGES_REQUESTED', 'DRAFT', 'INVALIDATED'), 'expired': ('EXPIRED',)}


def listing(conn_ctl, user: dict, tab: str) -> list[dict]:
    states = TABS.get(tab, TABS['mine'])
    rows = conn_ctl.execute(f'SELECT {", ".join(CASE_COLUMNS)} FROM approval_cases WHERE state IN ({",".join("?" * len(states))}) '
                            'ORDER BY id DESC LIMIT 500', states).fetchall()
    out = []
    for row in rows:
        case = dict(zip(CASE_COLUMNS, row))
        case['approver_roles'] = json.loads(case.pop('approver_roles_json'))
        if tab == 'created' and case['created_by'] != user.get('username'):
            continue
        if tab == 'mine' and not can_decide(conn_ctl, user, case):
            continue
        if tab != 'created' and not can_view(conn_ctl, user, case):
            continue
        case['title'] = json.loads(conn_ctl.execute('SELECT proposal_json FROM approval_versions WHERE case_id = ? AND version = ?',
                                                    (case['id'], case['version'])).fetchone()[0])['title']
        out.append(case)
    return out


# --- decisions -----------------------------------------------------------------------------------------------

def current_binding(conn_ctl, conn_data, case: dict, version: dict, now: datetime) -> dict:
    entry = project_entry(conn_ctl, case['project_id'])
    proof = evidence(conn_data, entry, version['items'], _stamp(now))
    return _binding(case['project_id'], case['version'], version['proposal'], proof, _config_hash(entry, version['config']))


def decide(conn_ctl, conn_data, user: dict, case_key: str, action: str, *, version: int, binding_hash: str, reason: str = '',
           now: datetime) -> str:
    """APPROVE / REJECT / REQUEST_CHANGES by an authorised approver, SUBMIT / CANCEL by the author (or an approver).
    The decision applies to exactly the version and binding the user saw; a changed source makes the approval invalid."""
    if action not in DECIDER_ACTIONS + ('SUBMIT', 'CANCEL'):
        raise ApprovalError('Nieznana operacja.')
    reason = reason.strip()
    if action in ('REJECT', 'REQUEST_CHANGES') and len(reason) < 3:
        raise ApprovalError('Podaj uzasadnienie decyzji.')
    case = _case(conn_ctl, case_key)
    seen = _version(conn_ctl, case['id'], case['version'])
    live = current_binding(conn_ctl, conn_data, case, seen, now) if action in ('APPROVE', 'SUBMIT') else None
    moment = _stamp(now)
    invalidated = False
    with control._tx(conn_ctl):
        case = _case(conn_ctl, case_key)  # re-read inside the transaction
        role = _role(conn_ctl, user, case['project_id'])
        if action in DECIDER_ACTIONS and not can_decide(conn_ctl, user, case):
            raise ApprovalError('Nie masz uprawnień do decyzji w tej sprawie.')
        if action in ('SUBMIT', 'CANCEL') and not can_edit(conn_ctl, user, case):
            raise ApprovalError('Nie masz uprawnień do tej operacji.')
        if action == 'CANCEL' and case['case_type'] == 'DOCUMENT_HANDOFF' and case['state'] == 'APPROVED':
            raise ApprovalError('Potwierdzony odbiór jest faktem projektu — nowa rewizja wymaga nowego potwierdzenia.')
        current = _version(conn_ctl, case['id'], case['version'])
        if case['version'] != version or current['binding_hash'] != binding_hash:
            raise ApprovalError('Sprawa ma nowszą wersję niż oglądana — odśwież widok i sprawdź zmiany.')
        if action in DECIDER_ACTIONS and case['expires_at'] and case['expires_at'] < moment:
            _move(conn_ctl, case['id'], case['state'], 'EXPIRE', SYSTEM, None, 'Termin ważności minął.', current['binding'], moment,
                  case['project_id'], case_key)
            invalidated = True
        elif live is not None and _hash(live) != current['binding_hash']:
            if case['state'] in ('PENDING_REVIEW', 'APPROVED'):
                _move(conn_ctl, case['id'], case['state'], 'INVALIDATE', SYSTEM, None, 'Zmieniły się dane źródłowe lub konfiguracja.',
                      current['binding'], moment, case['project_id'], case_key)
                invalidated = True
            else:
                raise ApprovalError('Dane źródłowe zmieniły się od przygotowania wersji — popraw szkic, aby odświeżyć dowody.')
        else:
            new_state = _move(conn_ctl, case['id'], case['state'], action, user, role, reason, current['binding'], moment,
                              case['project_id'], case_key)
    if invalidated:
        raise ApprovalError('Akceptacja niemożliwa: sprawa wygasła lub dane źródłowe zmieniły się po przygotowaniu wersji. '
                            'Wymagana jest nowa wersja i ponowna akceptacja.')
    if action == 'APPROVE' and case['case_type'] == 'DOCUMENT_HANDOFF':
        apply_handoff_decisions(conn_ctl, conn_data, now, case['project_id'])
    return new_state


def edit(conn_ctl, conn_data, user: dict, case_key: str, *, version: int, title: str, body: str, rationale: str,
         recipients: list | None = None, now: datetime) -> int:
    """A new immutable version with refreshed evidence; the case returns to DRAFT and must be submitted again."""
    case = _case(conn_ctl, case_key)
    if not can_edit(conn_ctl, user, case):
        raise ApprovalError('Nie masz uprawnień do poprawiania tej sprawy.')
    if case['case_type'] == 'DOCUMENT_HANDOFF':
        raise ApprovalError('Potwierdzenia odbioru nie edytuje się — zatwierdź, odrzuć albo zwróć do poprawy.')
    old = _version(conn_ctl, case['id'], case['version'])
    recipients = old['proposal']['recipients'] if recipients is None else list(recipients)
    _validate(case['case_type'], title, body, rationale, recipients, case['priority'], case['approver_roles'])
    entry = project_entry(conn_ctl, case['project_id'])
    moment = _stamp(now)
    proof = evidence(conn_data, entry, old['items'], moment)
    if any(e['value'] is None for e in proof):
        raise ApprovalError('Brak informacji dla dowodów tej sprawy w aktualnych danych.')
    proposal = {**old['proposal'], 'title': title.strip(), 'body': body, 'recipients': recipients}
    with control._tx(conn_ctl):
        case = _case(conn_ctl, case_key)
        if case['version'] != version:
            raise ApprovalError('Ktoś zapisał nowszą wersję — odśwież widok.')
        new_version = version + 1
        binding = _binding(case['project_id'], new_version, proposal, proof, _config_hash(entry, old['config']))
        _insert_version(conn_ctl, case['id'], new_version, proposal, rationale, proof, old['items'], old['config'], binding, user, moment)
        _move(conn_ctl, case['id'], case['state'], 'EDIT', user, _role(conn_ctl, user, case['project_id']), '', binding, moment,
              case['project_id'], case_key, version=new_version)
    return new_version


def revalidate(conn_ctl, conn_data, now: datetime, project_id: str | None = None) -> dict:
    """Expire overdue cases; invalidate pending/approved cases whose binding no longer matches the current data."""
    moment = _stamp(now)
    counts = {'expired': 0, 'invalidated': 0}
    rows = conn_ctl.execute("SELECT case_key FROM approval_cases WHERE state IN ('DRAFT', 'PENDING_REVIEW', 'CHANGES_REQUESTED', 'APPROVED')"
                            + (' AND project_id = ?' if project_id else ''), (project_id,) if project_id else ()).fetchall()
    for (key,) in rows:
        case = _case(conn_ctl, key)
        current = _version(conn_ctl, case['id'], case['version'])
        action = None
        if case['expires_at'] and case['expires_at'] < moment:
            action = 'EXPIRE'
        elif case['state'] in ('PENDING_REVIEW', 'APPROVED'):
            try:
                live = current_binding(conn_ctl, conn_data, case, current, now)
            except ApprovalError:
                continue
            if _hash(live) != current['binding_hash']:
                action = 'INVALIDATE'
        if action:
            try:
                with control._tx(conn_ctl):
                    _move(conn_ctl, case['id'], case['state'], action, SYSTEM, None,
                          'Termin ważności minął.' if action == 'EXPIRE' else 'Zmieniły się dane źródłowe lub konfiguracja.',
                          current['binding'], moment, case['project_id'], key)
                counts['expired' if action == 'EXPIRE' else 'invalidated'] += 1
            except ApprovalError:
                continue
    return counts


# --- B5: handoff confirmations in the application -----------------------------------------------------------

def _handoff_binding(state: dict, raw: dict, hid: str) -> dict:
    h = raw[('Handoff', hid)]
    return {'handoff_id': hid, 'doc_id': h.get('doc_id', ''), 'revision': state.get('revision', ''),
            'from_department': h['from_department'], 'to_department': h['to_department']}


def sync_handoffs(conn_ctl, conn_data, entry: dict, now: datetime) -> list[str]:
    """Every handoff READY in the consolidated model gets one confirmation case for the receiving department's role,
    bound to (document, approved revision, sender, receiver). Open cases for an older binding are invalidated."""
    ps = connect.project_state(conn_data, entry, _stamp(now))
    if ps['state'] is None:
        return []
    departments = (entry.get('workflow') or {}).get('departments', {})
    created = []
    for (kind, hid), hs in sorted(ps['state'].items()):
        if kind != 'HandoffState' or ('Handoff', hid) not in ps['raw']:
            continue
        b = _handoff_binding(hs, ps['raw'], hid)
        dedup = store.key('handoff', entry['project_id'], *b.values())
        prefix = store.key('handoff', entry['project_id'], hid)[:-1] + ','
        for key, dk in conn_ctl.execute("SELECT case_key, dedup_key FROM approval_cases WHERE project_id = ? AND case_type = 'DOCUMENT_HANDOFF' "
                                        "AND substr(dedup_key, 1, length(?)) = ? AND state IN ('DRAFT', 'PENDING_REVIEW', 'CHANGES_REQUESTED')",
                                        (entry['project_id'], prefix, prefix)).fetchall():
            if dk != dedup:
                case = _case(conn_ctl, key)
                current = _version(conn_ctl, case['id'], case['version'])
                with control._tx(conn_ctl):
                    _move(conn_ctl, case['id'], case['state'], 'INVALIDATE' if case['state'] == 'PENDING_REVIEW' else 'CANCEL', SYSTEM, None,
                          'Zmieniła się rewizja, nadawca lub odbiorca — wymagane nowe potwierdzenie.', current['binding'],
                          _stamp(now), entry['project_id'], key)
        role = departments.get(b['to_department'])
        if hs['status'] != 'READY' or role not in ROLES:
            continue
        doc = ps['raw'].get(('Document', b['doc_id']), {})
        items = [('Handoff', hid, ['source_task_id', 'from_department', 'to_department', 'doc_id'])]
        if b['doc_id']:
            items.append(('Document', b['doc_id'], ['revision', 'status']))
        title = (f"Potwierdź odbiór: {doc.get('title') or b['doc_id']} rew. {b['revision']}" if b['doc_id']
                 else f"Potwierdź przejęcie rezultatu zadania {hs['source_task_id']}")
        key = create(conn_ctl, conn_data, project_id=entry['project_id'], case_type='DOCUMENT_HANDOFF', origin='system:handoff',
                     title=title, body=f"{b['from_department']} przekazuje do {b['to_department']}. Potwierdzenie zapisuje decyzję w "
                                       f"aplikacji; arkusze źródłowe pozostają bez zmian.",
                     rationale='Przekazanie jest gotowe (zatwierdzona rewizja lub ukończone zadanie źródłowe).', items=items,
                     operation={'type': 'HANDOFF_CONFIRM', 'handoff': b}, approver_roles=[role], priority='HIGH', days=14,
                     dedup_key=dedup, now=now)
        created.append(key)
    return created


def apply_handoff_decisions(conn_ctl, conn_data, now: datetime, project_id: str | None = None) -> int:
    """Idempotent bridge to the data store: every APPROVED handoff case becomes an application decision; then the
    consolidated readiness/handoff events are computed (baseline first for a project's first decision)."""
    rows = conn_ctl.execute("SELECT case_key, project_id FROM approval_cases WHERE case_type = 'DOCUMENT_HANDOFF' AND state = 'APPROVED'"
                            + (' AND project_id = ?' if project_id else ''), (project_id,) if project_id else ()).fetchall()
    written = 0
    for key, pid in rows:
        case = _case(conn_ctl, key)
        version = _version(conn_ctl, case['id'], case['version'])
        approval = conn_ctl.execute("SELECT actor, at FROM approval_decisions WHERE case_id = ? AND action = 'APPROVE' ORDER BY id DESC LIMIT 1",
                                    (case['id'],)).fetchone()
        entry = project_entry(conn_ctl, pid)
        if not store.has_consolidated_marks(conn_data, pid):
            connect.detect_consolidated(conn_data, entry, now, force=True)  # baseline before the first decision
        if store.record_app_decision(conn_data, pid, {**version['proposal']['operation']['handoff'], 'decision': 'ACCEPTED',
                                                      'decided_at': approval[1], 'decided_by': approval[0], 'case_key': key}, now):
            written += 1
            connect.detect_consolidated(conn_data, entry, now)
    return written


def create_manual(conn_ctl, conn_data, user: dict, form: dict, now: datetime) -> str:
    """Project decision or change request raised by a project member; evidence = referenced tasks."""
    if form.get('case_type') not in MANUAL_TYPES:
        raise ApprovalError('Ręcznie można zgłosić decyzję projektową albo wniosek o zmianę.')
    tasks = [t.strip() for t in str(form.get('tasks', '')).split(',') if t.strip()][:20]
    if not tasks or any(not re.fullmatch(r'[A-Za-z0-9_.\-]{1,40}', t) for t in tasks):
        raise ApprovalError('Wskaż identyfikatory zadań, których dotyczy sprawa (np. D-AS-01).')
    return create(conn_ctl, conn_data, project_id=str(form.get('project_id', '')), case_type=form['case_type'],
                  origin=f"user:{user['username']}", title=str(form.get('title', '')), body=str(form.get('body', '')),
                  rationale=str(form.get('rationale', '')), items=[('Task', t, ['status', 'due_date', 'department']) for t in tasks],
                  actor=user, now=now)

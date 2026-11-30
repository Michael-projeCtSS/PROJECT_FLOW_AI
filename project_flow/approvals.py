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

from . import acl, connect, control, store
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
POLICY_VERSION = 'approval-policy-v2'
PERMANENT = ('DOCUMENT_HANDOFF',)  # a recorded receipt/rejection is a historical fact, not a consent that expires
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


def evidence(conn_data, entry: dict, items: list, moment: str, viewer: acl.Scope | None = None) -> list[dict]:
    """Evidence values read from the consolidated model, each with an id and provenance (source, snapshot). Only
    entities visible to `viewer` (None = the system) can be cited: an invisible one looks exactly like a missing one."""
    ps = connect.project_state(conn_data, entry, moment)
    state = ps['state'] or {}
    snapshots = {u['source_id']: u.get('snapshot_id') for u in ps['used']}
    conflicts = {c['entity']: c for c in ps['conflicts']}
    out = []
    for kind, key, fields in items:
        rec = ps['raw'].get((kind, key))
        if rec is not None and not acl.visible(state, kind, key, viewer):
            rec = None
        src = ps['origin'].get((kind, key)) if rec is not None else None
        for field in fields:
            out.append({'id': f'E{len(out) + 1}', 'kind': kind, 'key': key, 'field': field,
                        'value': None if rec is None else rec.get(field, ''), 'source_id': src, 'snapshot_id': snapshots.get(src),
                        'freshness': ps['status'], 'conflict': conflicts.get(f'{kind} {key}')})
    return out


def _source_versions(conn_ctl, entry: dict, proof: list[dict]) -> dict:
    """Configuration and mapping versions of every source an evidence value comes from."""
    used = {e['source_id'] for e in proof if e['source_id']}
    out = {}
    for s in control.sources(conn_ctl, entry['project_id']):
        sid = connect.engine_id(s)
        if sid in used:
            out[sid] = [s['config_version'], s['mapping_version']]
    return out


def _binding(project_id: str, version: int, proposal: dict, evidence_items: list[dict], config_hash: str,
             sources: dict | None = None, activation: int | None = None, mail: list | None = None) -> dict:
    return {'project_id': project_id, 'version': version, 'policy': POLICY_VERSION, 'config': config_hash, 'mail': mail,
            'content': _hash({k: proposal.get(k) for k in ('title', 'body', 'operation', 'language')}),
            'recipients': sorted(proposal.get('recipients') or []),
            'evidence': [[e['kind'], e['key'], e['field'], e['value'], e['source_id']] for e in evidence_items],
            'sources': sources or {}, 'activation': activation,
            'conflicts': sorted({json.dumps(e['conflict'], sort_keys=True) for e in evidence_items if e.get('conflict')})}


def _mail_state(conn_ctl, operation: dict) -> list | None:
    """S05-S07: a reply drafted for a message is bound to the message's CURRENT project, assignment version and sender
    (reassignment or a changed linkage invalidates the draft and its approval)."""
    key = (operation or {}).get('mail')
    if not key:
        return None
    row = conn_ctl.execute('SELECT project_id, assignment_version, sender FROM mail_messages WHERE message_key = ?', (key,)).fetchone()
    return [key, *row] if row else [key, None, None, None]


def _activation(conn_data, project_id: str, operation: dict) -> int | None:
    handoff = (operation or {}).get('handoff')
    return store.handoff_cycles(conn_data, project_id).get(handoff['handoff_id']) if handoff else None


def _scope(conn_ctl, entry: dict, user: dict | None) -> acl.Scope | None:
    if user is None or user.get('id') is None:
        return None
    return acl.scope_for(entry, _role(conn_ctl, user, entry['project_id']))


def _config_hash(entry: dict, extra: dict | None, case_type: str | None = None) -> str:
    """Configuration the approval depends on: the project workflow, the case's own config and — for external
    replies only — the project's CURRENT authorised senders (revoking a sender invalidates an approved reply)."""
    senders = sorted(s.casefold() for s in entry.get('authorized_senders', [])) if case_type == 'CLIENT_REPLY' else None
    return _hash({'workflow': entry.get('workflow') or {}, 'extra': extra or {}, **({'senders': senders} if senders is not None else {})})


def _client_reply_edit_policy(conn_data, entry: dict, old: dict, body: str, recipients: list, moment: str) -> None:
    """Sprint 08 / ETAP E human-edit policy: a person may reword an external reply, but an edit cannot bypass the checks
    the draft passed — recipients stay the re-checked authorised ones, no new contact data, no confidential values or
    internal record identifiers/free text from the project model. Deterministic; a best-effort net, not a guarantee."""
    from .ai import policy as ai_policy
    if sorted(r.casefold() for r in recipients) != sorted(r.casefold() for r in old.get('recipients', [])):
        raise ApprovalError('Zmiana odbiorców odpowiedzi zewnętrznej wymaga nowego szkicu (ponowna kontrola nadawcy).')
    previous = old.get('body', '')
    for pattern in ai_policy.SENSITIVE:
        if any(hit not in previous for hit in pattern.findall(body)):
            raise ApprovalError('Poprawiona treść zawiera nowe dane kontaktowe lub numer rachunku — niedozwolone w odpowiedzi zewnętrznej.')
    ps = connect.project_state(conn_data, entry, moment)
    leaks = set()
    for (kind, key), fields in (ps['state'] or {}).items():
        if len(key) >= 4 and key in body and key not in previous:
            leaks.add(key)
        for name, value in fields.items():
            cls = ai_policy.FIELD_CLASSES.get(name, 'RESTRICTED')
            text = str(value or '').strip()
            if len(text) >= 6 and (cls in ('CONFIDENTIAL', 'RESTRICTED') or name in ai_policy.FREE_TEXT - {'public_summary'})                     and text in body and text not in previous:
                leaks.add(text[:40])
    if leaks:
        raise ApprovalError('Poprawiona treść zawiera dane wewnętrzne lub poufne projektu (' + ', '.join(sorted(leaks)[:5])
                            + ') — w odpowiedzi zewnętrznej dozwolone są tylko zatwierdzone fakty publiczne.')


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
    viewer = _scope(conn_ctl, entry, actor)
    if viewer is not None and viewer.role is None:
        raise ApprovalError('Sprawę może utworzyć tylko uczestnik projektu.')
    moment = _stamp(now)
    proof = evidence(conn_data, entry, items or [], moment, viewer)
    if any(e['value'] is None for e in proof):
        raise ApprovalError('Brak informacji lub brak uprawnień do wskazanych danych — sprawa nie może powstać bez źródła.')
    _check_approvers_can_read(conn_data, entry, items or [], roles, moment)
    proposal = {'title': title.strip(), 'body': body, 'recipients': recipients, 'operation': operation or {'type': 'NONE'},
                'language': language}
    cfg_hash = _config_hash(entry, config, case_type)
    binding = _binding(project_id, 1, proposal, proof, cfg_hash, _source_versions(conn_ctl, entry, proof),
                       _activation(conn_data, project_id, proposal['operation']), _mail_state(conn_ctl, proposal['operation']))
    with control._tx(conn_ctl):
        if viewer is not None and _role(conn_ctl, actor, project_id) is None:  # re-checked inside the transaction
            raise ApprovalError('Sprawę może utworzyć tylko uczestnik projektu.')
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


def _check_approvers_can_read(conn_data, entry: dict, items: list, roles: list, moment: str) -> None:
    """A case must not show evidence to a decision maker who may not read it."""
    for role in roles:
        if any(e['value'] is None for e in evidence(conn_data, entry, items, moment, acl.scope_for(entry, role))):
            raise ApprovalError('Osoba decydująca nie ma uprawnień do części dowodów — wskaż inne dowody lub osoby decydujące.')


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
                'expires_at', 'dedup_key', 'created_at', 'created_by', 'updated_at', 'row_version', 'effect_state')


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
    """P05-01: always requires a CURRENT project role; authorship alone never grants access."""
    role = _role(conn_ctl, user, case['project_id'])
    return role is not None and (role in case['approver_roles'] or role == 'PROJECT_MANAGER' or case['created_by'] == user.get('username'))


def can_decide(conn_ctl, user: dict, case: dict) -> bool:
    role = _role(conn_ctl, user, case['project_id'])
    own = case['origin'] == f"user:{user.get('username')}"
    return role in case['approver_roles'] and not own


def can_edit(conn_ctl, user: dict, case: dict) -> bool:
    if _role(conn_ctl, user, case['project_id']) is None:
        return False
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
        if not can_view(conn_ctl, user, case):
            continue
        case['title'] = json.loads(conn_ctl.execute('SELECT proposal_json FROM approval_versions WHERE case_id = ? AND version = ?',
                                                    (case['id'], case['version'])).fetchone()[0])['title']
        out.append(case)
    return out


# --- decisions -----------------------------------------------------------------------------------------------

def current_binding(conn_ctl, conn_data, case: dict, version: dict, now: datetime) -> dict:
    """The binding as it would be computed now. Unavailable or stale evidence yields None values (never history),
    which can never equal an approved binding."""
    entry = project_entry(conn_ctl, case['project_id'])
    proof = evidence(conn_data, entry, version['items'], _stamp(now))
    return _binding(case['project_id'], case['version'], version['proposal'], proof, _config_hash(entry, version['config'], case['case_type']),
                    _source_versions(conn_ctl, entry, proof), _activation(conn_data, case['project_id'], version['proposal']['operation']),
                    _mail_state(conn_ctl, version['proposal']['operation']))


def decide(conn_ctl, conn_data, user: dict, case_key: str, action: str, *, version: int, binding_hash: str, reason: str = '',
           now: datetime) -> str:
    """APPROVE / REJECT / REQUEST_CHANGES by an authorised approver, SUBMIT / CANCEL by the author (or an approver).
    The decision applies to exactly the version and binding the user saw; authorisation is re-checked inside the
    transaction; after an approval the live binding is verified again (closes the read/approve race)."""
    if action not in DECIDER_ACTIONS + ('SUBMIT', 'CANCEL'):
        raise ApprovalError('Nieznana operacja.')
    reason = reason.strip()
    if action in ('REJECT', 'REQUEST_CHANGES') and len(reason) < 3:
        raise ApprovalError('Podaj uzasadnienie decyzji.')
    case = _case(conn_ctl, case_key)
    seen = _version(conn_ctl, case['id'], case['version'])
    live = current_binding(conn_ctl, conn_data, case, seen, now) if action in ('APPROVE', 'SUBMIT', 'REJECT') else None
    moment = _stamp(now)
    failure = ''
    with control._tx(conn_ctl):
        case = _case(conn_ctl, case_key)  # re-read inside the transaction
        role = _role(conn_ctl, user, case['project_id'])
        if action in DECIDER_ACTIONS and not can_decide(conn_ctl, user, case):
            raise ApprovalError('Nie masz uprawnień do decyzji w tej sprawie.')
        if action in ('SUBMIT', 'CANCEL') and not can_edit(conn_ctl, user, case):
            raise ApprovalError('Nie masz uprawnień do tej operacji.')
        if action == 'CANCEL' and case['case_type'] in PERMANENT and case['state'] == 'APPROVED':
            raise ApprovalError('Potwierdzony odbiór jest faktem projektu — nowa rewizja wymaga nowego potwierdzenia.')
        current = _version(conn_ctl, case['id'], case['version'])
        if case['version'] != version or current['binding_hash'] != binding_hash:
            raise ApprovalError('Sprawa ma nowszą wersję niż oglądana — odśwież widok i sprawdź zmiany.')
        if action in DECIDER_ACTIONS and case['expires_at'] and case['expires_at'] < moment:
            _move(conn_ctl, case['id'], case['state'], 'EXPIRE', SYSTEM, None, 'Termin ważności minął.', current['binding'], moment,
                  case['project_id'], case_key)
            failure = 'Sprawa wygasła — wymagana jest nowa sprawa lub nowa wersja.'
        elif live is not None and _hash(live) != current['binding_hash']:
            if case['state'] in ('PENDING_REVIEW', 'APPROVED'):
                _move(conn_ctl, case['id'], case['state'], 'INVALIDATE', SYSTEM, None, _why(current['binding'], live),
                      current['binding'], moment, case['project_id'], case_key)
                failure = 'Akceptacja niemożliwa: dane źródłowe, konfiguracja lub cykl przekazania zmieniły się po przygotowaniu ' \
                          'wersji. Wymagana jest nowa wersja i ponowna akceptacja.'
            else:
                raise ApprovalError('Dane źródłowe zmieniły się od przygotowania wersji — popraw szkic, aby odświeżyć dowody.')
        else:
            new_state = _move(conn_ctl, case['id'], case['state'], action, user, role, reason, current['binding'], moment,
                              case['project_id'], case_key)
            if case['case_type'] in PERMANENT and action in ('APPROVE', 'REJECT'):
                conn_ctl.execute("UPDATE approval_cases SET effect_state = 'PENDING' WHERE id = ?", (case['id'],))
    if failure:
        raise ApprovalError(failure)
    if action == 'APPROVE' and case['case_type'] not in PERMANENT:
        after = current_binding(conn_ctl, conn_data, case, current, now)  # P05-04: the data may have changed meanwhile
        if _hash(after) != current['binding_hash']:
            with control._tx(conn_ctl):
                _move(conn_ctl, case['id'], 'APPROVED', 'INVALIDATE', SYSTEM, None, _why(current['binding'], after), current['binding'],
                      _stamp(now), case['project_id'], case_key)
            raise ApprovalError('Dane zmieniły się w trakcie zatwierdzania — akceptacja została unieważniona.')
    if case['case_type'] in PERMANENT and action in ('APPROVE', 'REJECT'):
        try:
            recover_effects(conn_ctl, conn_data, now, case['project_id'])
        except Exception as exc:
            raise ApprovalError('Decyzja zapisana, ale jej skutek w danych projektu nie został jeszcze zastosowany — zostanie '
                                'dokończony przez odzyskiwanie (utrzymanie). Do tego czasu sprawa oznaczona jest jako „skutek oczekuje”.') from exc
    return new_state


def _why(old: dict, new: dict) -> str:
    """Human-readable reason of an invalidation (P05-08)."""
    parts = []
    if old.get('activation') != new.get('activation'):
        parts.append('nowy cykl przekazania (zmiana rewizji, dokumentu, zadania, nadawcy lub odbiorcy)')
    changed = [f'{o[0]} {o[1]}.{o[2]}: {o[3]!r} → {n[3]!r}' for o, n in zip(old.get('evidence', []), new.get('evidence', [])) if o[3:] != n[3:]]
    if changed:
        parts.append('zmienione dowody: ' + '; '.join(changed[:5]))
    if old.get('config') != new.get('config') or old.get('sources') != new.get('sources'):
        parts.append('zmiana konfiguracji projektu lub mapowania źródła')
    if old.get('conflicts') != new.get('conflicts'):
        parts.append('zmiana konfliktów danych')
    if old.get('mail') != new.get('mail'):
        parts.append('zmiana przypisania wiadomości, projektu lub nadawcy')
    if old.get('policy') != new.get('policy'):
        parts.append('nowa wersja polityki bezpieczeństwa')
    return 'Zmieniły się dane: ' + ('; '.join(parts) or 'powiązanie wersji')


def edit(conn_ctl, conn_data, user: dict, case_key: str, *, version: int, title: str, body: str, rationale: str,
         recipients: list | None = None, now: datetime) -> int:
    """A new immutable version with refreshed evidence; the case returns to DRAFT and must be submitted again."""
    case = _case(conn_ctl, case_key)
    if not can_edit(conn_ctl, user, case):
        raise ApprovalError('Nie masz uprawnień do poprawiania tej sprawy.')
    if case['case_type'] in PERMANENT:
        raise ApprovalError('Potwierdzenia odbioru nie edytuje się — zatwierdź, odrzuć albo zwróć do poprawy.')
    old = _version(conn_ctl, case['id'], case['version'])
    recipients = old['proposal']['recipients'] if recipients is None else list(recipients)
    _validate(case['case_type'], title, body, rationale, recipients, case['priority'], case['approver_roles'])
    entry = project_entry(conn_ctl, case['project_id'])
    moment = _stamp(now)
    proof = evidence(conn_data, entry, old['items'], moment, _scope(conn_ctl, entry, user))
    if any(e['value'] is None for e in proof):
        raise ApprovalError('Brak informacji lub brak uprawnień do dowodów tej sprawy w aktualnych danych.')
    if case['case_type'] == 'CLIENT_REPLY':
        _client_reply_edit_policy(conn_data, entry, old['proposal'], body, recipients, moment)
    proposal = {**old['proposal'], 'title': title.strip(), 'body': body, 'recipients': recipients}
    with control._tx(conn_ctl):
        case = _case(conn_ctl, case_key)
        if not can_edit(conn_ctl, user, case):  # P05-01: current authorisation inside the transaction
            raise ApprovalError('Nie masz uprawnień do poprawiania tej sprawy.')
        if case['version'] != version:
            raise ApprovalError('Ktoś zapisał nowszą wersję — odśwież widok.')
        new_version = version + 1
        binding = _binding(case['project_id'], new_version, proposal, proof, _config_hash(entry, old['config'], case['case_type']),
                           _source_versions(conn_ctl, entry, proof), _activation(conn_data, case['project_id'], proposal['operation']),
                           _mail_state(conn_ctl, proposal['operation']))
        _insert_version(conn_ctl, case['id'], new_version, proposal, rationale, proof, old['items'], old['config'], binding, user, moment)
        _move(conn_ctl, case['id'], case['state'], 'EDIT', user, _role(conn_ctl, user, case['project_id']), '', binding, moment,
              case['project_id'], case_key, version=new_version)
    return new_version


def revalidate(conn_ctl, conn_data, now: datetime, project_id: str | None = None) -> dict:
    """Expire overdue cases; invalidate pending/approved cases whose binding no longer matches the current data.
    A recorded handoff receipt or rejection (PERMANENT) is history and is neither expired nor invalidated."""
    moment = _stamp(now)
    counts = {'expired': 0, 'invalidated': 0}
    rows = conn_ctl.execute("SELECT case_key FROM approval_cases WHERE state IN ('DRAFT', 'PENDING_REVIEW', 'CHANGES_REQUESTED', 'APPROVED')"
                            + (' AND project_id = ?' if project_id else ''), (project_id,) if project_id else ()).fetchall()
    for (key,) in rows:
        case = _case(conn_ctl, key)
        if case['case_type'] in PERMANENT and case['state'] == 'APPROVED':
            continue
        current = _version(conn_ctl, case['id'], case['version'])
        action, why = None, ''
        if case['expires_at'] and case['expires_at'] < moment:
            action, why = 'EXPIRE', 'Termin ważności minął.'
        elif case['state'] in ('PENDING_REVIEW', 'APPROVED'):
            try:
                live = current_binding(conn_ctl, conn_data, case, current, now)
            except ApprovalError:
                continue
            if _hash(live) != current['binding_hash']:
                action, why = 'INVALIDATE', _why(current['binding'], live)
        if action:
            try:
                with control._tx(conn_ctl):
                    _move(conn_ctl, case['id'], case['state'], action, SYSTEM, None, why, current['binding'], moment, case['project_id'], key)
                counts['expired' if action == 'EXPIRE' else 'invalidated'] += 1
            except ApprovalError:
                continue
    return counts


# --- B5 / P05-03 / P05-05: handoff confirmations bound to an activation cycle -------------------------------

def sync_handoffs(conn_ctl, conn_data, entry: dict, now: datetime) -> list[str]:
    """Every handoff READY in the consolidated model gets one confirmation case per activation cycle for the receiving
    department's role. A new cycle starts on every entry into READY and on every change of task, document, revision,
    sender or receiver (B -> C -> B included). Open cases of an older cycle are invalidated; an expired, cancelled or
    invalidated case of the current cycle does not block a new one."""
    pid = entry['project_id']
    if not store.has_consolidated_marks(conn_data, pid):
        connect.detect_consolidated(conn_data, entry, now, force=True)  # baseline: cycles of the handoffs ready now
    ps = connect.project_state(conn_data, entry, _stamp(now))
    if ps['state'] is None or ps['status'] != 'FULL':
        return []
    cycles = store.handoff_cycles(conn_data, pid)
    departments = (entry.get('workflow') or {}).get('departments', {})
    created = []
    for (kind, hid), hs in sorted(ps['state'].items()):
        if kind != 'HandoffState' or ('Handoff', hid) not in ps['raw']:
            continue
        cycle = cycles.get(hid, 0)
        h = ps['raw'][('Handoff', hid)]
        prefix = store.key('handoff', pid, hid)[:-1] + ','
        same_cycle = store.key('handoff', pid, hid, cycle)[:-1] + ','
        existing = conn_ctl.execute("SELECT case_key, dedup_key, state FROM approval_cases WHERE project_id = ? AND case_type = 'DOCUMENT_HANDOFF' "
                                    'AND substr(dedup_key, 1, length(?)) = ?', (pid, prefix, prefix)).fetchall()
        for key, dk, state in existing:
            if not dk.startswith(same_cycle) and state in ('DRAFT', 'PENDING_REVIEW', 'CHANGES_REQUESTED'):
                case = _case(conn_ctl, key)
                with control._tx(conn_ctl):
                    _move(conn_ctl, case['id'], state, 'INVALIDATE' if state == 'PENDING_REVIEW' else 'CANCEL', SYSTEM, None,
                          'Nowy cykl przekazania (zmiana rewizji, dokumentu, zadania, nadawcy lub odbiorcy) — wymagane nowe potwierdzenie.',
                          _version(conn_ctl, case['id'], case['version'])['binding'], _stamp(now), pid, key)
        role = departments.get(h.get('to_department', ''))
        if hs['status'] != 'READY' or role not in ROLES or cycle < 1:
            continue
        mine = [(k, st) for k, dk, st in existing if dk.startswith(same_cycle)]
        if any(st not in ('EXPIRED', 'INVALIDATED', 'CANCELLED') for _, st in mine):
            continue  # this cycle already has a live case or a recorded decision
        doc_id = h.get('doc_id', '')
        b = {'handoff_id': hid, 'cycle': cycle, 'source_task_id': h.get('source_task_id', ''), 'doc_id': doc_id,
             'revision': hs.get('revision', ''), 'from_department': h['from_department'], 'to_department': h['to_department']}
        doc = ps['raw'].get(('Document', doc_id), {})
        items = [('Handoff', hid, ['source_task_id', 'from_department', 'to_department', 'doc_id'])]
        if doc_id:
            items.append(('Document', doc_id, ['revision', 'status']))
        title = (f"Potwierdź odbiór: {doc.get('title') or doc_id} rew. {b['revision']}" if doc_id
                 else f"Potwierdź przejęcie rezultatu zadania {b['source_task_id']}")
        created.append(create(conn_ctl, conn_data, project_id=pid, case_type='DOCUMENT_HANDOFF', origin='system:handoff', title=title,
                              body=f"{b['from_department']} przekazuje do {b['to_department']} (cykl {cycle}). Potwierdzenie lub odrzucenie "
                                   'zapisuje decyzję w aplikacji; arkusze źródłowe pozostają bez zmian.',
                              rationale='Przekazanie jest gotowe (zatwierdzona rewizja lub ukończone zadanie źródłowe).', items=items,
                              operation={'type': 'HANDOFF_CONFIRM', 'handoff': b}, approver_roles=[role], priority='HIGH', days=14,
                              dedup_key=store.key('handoff', pid, hid, cycle, len(mine)), now=now))
    return created


def recover_effects(conn_ctl, conn_data, now: datetime, project_id: str | None = None) -> int:
    """P05-06: second step of a decision with a business effect (idempotent; safe after a crash or restart). A case
    whose effect is PENDING is applied to the data store, the consolidated events are computed, then marked APPLIED."""
    rows = conn_ctl.execute("SELECT case_key FROM approval_cases WHERE effect_state = 'PENDING'"
                            + (' AND project_id = ?' if project_id else ''), (project_id,) if project_id else ()).fetchall()
    for (key,) in rows:
        case = _case(conn_ctl, key)
        version = _version(conn_ctl, case['id'], case['version'])
        decision = conn_ctl.execute("SELECT action, actor, at, reason FROM approval_decisions WHERE case_id = ? AND action IN ('APPROVE', 'REJECT') "
                                    'ORDER BY id DESC LIMIT 1', (case['id'],)).fetchone()
        entry = project_entry(conn_ctl, case['project_id'])
        if not store.has_consolidated_marks(conn_data, case['project_id']):
            connect.detect_consolidated(conn_data, entry, now, force=True)
        store.record_app_decision(conn_data, case['project_id'], {
            **version['proposal']['operation']['handoff'], 'decision': 'ACCEPTED' if decision[0] == 'APPROVE' else 'REJECTED',
            'reason': decision[3] or '', 'decided_at': decision[2], 'decided_by': decision[1], 'case_key': key}, now)
        connect.detect_consolidated(conn_data, entry, now)
        with control._tx(conn_ctl):
            conn_ctl.execute("UPDATE approval_cases SET effect_state = 'APPLIED' WHERE id = ? AND effect_state = 'PENDING'", (case['id'],))
    return len(rows)


def rehandover(conn_ctl, conn_data, user: dict, case_key: str, *, reason: str, now: datetime) -> None:
    """P05-05: after a rejection the sender (or the coordinator) hands over again once the problem is fixed. The
    rejection stays in history; a new activation cycle — and a new confirmation case — follows."""
    case = _case(conn_ctl, case_key)
    if case['case_type'] != 'DOCUMENT_HANDOFF' or case['state'] != 'REJECTED' or case['effect_state'] != 'APPLIED':
        raise ApprovalError('Ponowne przekazanie dotyczy odrzuconego (i zapisanego) potwierdzenia odbioru.')
    if len(reason.strip()) < 3:
        raise ApprovalError('Opisz, co poprawiono.')
    entry = project_entry(conn_ctl, case['project_id'])
    handoff = _version(conn_ctl, case['id'], case['version'])['proposal']['operation']['handoff']
    sender_role = (entry.get('workflow') or {}).get('departments', {}).get(handoff['from_department'])
    with control._tx(conn_ctl):
        role = _role(conn_ctl, user, case['project_id'])
        if role not in (sender_role, 'PROJECT_MANAGER'):
            raise ApprovalError('Ponownie przekazać może dział nadawcy lub kierownik projektu.')
        _log(conn_ctl, case['id'], case['version'], 'REHANDOVER', 'REJECTED', 'REJECTED', user, role, reason.strip(),
             _version(conn_ctl, case['id'], case['version'])['binding'], _stamp(now), case['project_id'], case_key)
    store.record_app_decision(conn_data, case['project_id'], {**handoff, 'decision': 'REOPENED', 'reason': reason.strip(),
                                                              'decided_at': _stamp(now), 'decided_by': user['username'], 'case_key': case_key}, now)
    connect.detect_consolidated(conn_data, entry, now)
    sync_handoffs(conn_ctl, conn_data, entry, now)


def create_manual(conn_ctl, conn_data, user: dict, form: dict, now: datetime) -> str:
    """Project decision or change request raised by a project member; evidence = referenced tasks the member may see."""
    if form.get('case_type') not in MANUAL_TYPES:
        raise ApprovalError('Ręcznie można zgłosić decyzję projektową albo wniosek o zmianę.')
    tasks = [t.strip() for t in str(form.get('tasks', '')).split(',') if t.strip()][:20]
    if not tasks or any(not re.fullmatch(r'[A-Za-z0-9_.\-]{1,40}', t) for t in tasks):
        raise ApprovalError('Wskaż identyfikatory zadań, których dotyczy sprawa (np. D-AS-01).')
    return create(conn_ctl, conn_data, project_id=str(form.get('project_id', '')), case_type=form['case_type'],
                  origin=f"user:{user['username']}", title=str(form.get('title', '')), body=str(form.get('body', '')),
                  rationale=str(form.get('rationale', '')), items=[('Task', t, ['status', 'due_date', 'department']) for t in tasks],
                  actor=user, now=now)

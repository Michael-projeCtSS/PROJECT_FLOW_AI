"""AI data governance (Sprint 08 continuation / L03): explicit allow-list of fields with information classes, a per-project
policy and a separate user permission to forward data to an external AI provider.

Classes: PUBLIC (approved public facts) < INTERNAL (operational project data) < CONFIDENTIAL (personal data, asset
serials, file locations) < RESTRICTED (everything not on the allow-list — never sent). A field reaches a model only
when it is on the allow-list AND its class is at most the project's limit for that kind of provider. Defaults: external
providers NONE (company data does not leave the application), local model server INTERNAL.

Reading a record (project role + ACL) and forwarding it to an external provider are separate rights: the latter needs
the explicit AI_EXTERNAL permission. Free text (titles, descriptions, the question, mail) is scanned for e-mail
addresses, phone numbers and account numbers and withheld when one is found — a BEST-EFFORT safety net, not a guarantee
that free text contains no confidential information; the class limit is the real control.
"""
from __future__ import annotations

import re
from datetime import datetime

from .. import control, store
from .contract import PROVIDERS

CLASSES = ('PUBLIC', 'INTERNAL', 'CONFIDENTIAL', 'RESTRICTED')
RANK = {c: i for i, c in enumerate(CLASSES)}
LEVELS = ('NONE', 'PUBLIC', 'INTERNAL', 'CONFIDENTIAL')
PERMISSIONS = ('MAIL_TRIAGE', 'AI_EXTERNAL')
_INTERNAL = ('task_id', 'title', 'status', 'due_date', 'department', 'updated_at', 'depends_on_task_id', 'doc_id', 'revision', 'approved_at',
             'tag', 'name', 'cabinet', 'channel', 'device', 'io_tag', 'signal', 'material_id', 'description', 'eta', 'quantity',
             'handoff_id', 'decided_at', 'decision', 'decision_revision', 'from_department', 'to_department', 'source_task_id',
             'handed_over_at', 'readiness', 'waiting_on', 'change_id', 'affected_task_ids', 'code', 'public_approved',
             'test_id', 'test_type', 'planned_date', 'test_result')  # FAT/SAT test list (UAT finding)
FIELD_CLASSES = {**{f: 'INTERNAL' for f in _INTERNAL}, 'public_summary': 'PUBLIC', 'public_status': 'PUBLIC',
                 'owner': 'CONFIDENTIAL', 'serial': 'CONFIDENTIAL', 'locator': 'CONFIDENTIAL'}
FREE_TEXT = frozenset({'title', 'description', 'name', 'public_summary'})
QUESTION_CLASS = MAIL_SUBJECT_CLASS = 'INTERNAL'
MAIL_BODY_CLASS = 'CONFIDENTIAL'
SENSITIVE = (re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+'),                                 # e-mail address
             re.compile(r'(?<![\d-])(?:\+\d{2}[ -]?)?\d{3}[ -]?\d{3}[ -]?\d{3}(?![\d-])'),   # phone (9 digits; not a date)
             re.compile(r'\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b'))                       # IBAN-like account number


def sensitive(text: str) -> bool:
    return any(p.search(text or '') for p in SENSITIVE)


def mask(text: str) -> str:
    """Mail text for a model: e-mail addresses, phone and account numbers replaced (best effort, not a guarantee)."""
    for pattern in SENSITIVE:
        text = pattern.sub('[UKRYTO]', text or '')
    return text


def filter_fields(kind: str, fields: dict, max_class: str) -> tuple[dict, list[str]]:
    """(fields that may be sent, names withheld). Unknown fields are RESTRICTED; values are truncated to 200 chars."""
    limit = RANK[max_class] if max_class in RANK else -1
    sent, withheld = {}, []
    for name, value in sorted(fields.items()):
        if value in (None, ''):
            continue
        cls = FIELD_CLASSES.get(name, 'RESTRICTED')
        text = str(value)[:200]
        if RANK[cls] > limit or cls == 'RESTRICTED' or (name in FREE_TEXT and sensitive(text)):
            withheld.append(name)
        else:
            sent[name] = text
    return sent, withheld


def project_policy(conn_ctl, project_id: str) -> dict:
    row = conn_ctl.execute('SELECT external_max_class, local_max_class, updated_at, updated_by FROM project_ai_policy WHERE project_id = ?',
                           (project_id,)).fetchone()
    return dict(zip(('external', 'local', 'updated_at', 'updated_by'), row or ('NONE', 'INTERNAL', '', '')))


def set_project_policy(conn_ctl, actor: dict, project_id: str, external: str, local: str, now: datetime) -> None:
    control.require_admin(actor)
    if external not in LEVELS or local not in LEVELS:
        raise ValueError('Nieznany poziom polityki danych AI.')
    with control._tx(conn_ctl, actor):
        if not conn_ctl.execute('SELECT 1 FROM projects WHERE project_id = ?', (project_id,)).fetchone():
            raise ValueError('Projekt nie istnieje.')
        old = project_policy(conn_ctl, project_id)
        conn_ctl.execute('INSERT INTO project_ai_policy VALUES (?, ?, ?, ?, ?) ON CONFLICT (project_id) DO UPDATE SET external_max_class = '
                         'excluded.external_max_class, local_max_class = excluded.local_max_class, updated_at = excluded.updated_at, '
                         'updated_by = excluded.updated_by', (project_id, external, local, store.utc_stamp(now), actor['username']))
        control.audit(conn_ctl, actor, 'AI_DATA_POLICY_CHANGED', project_id=project_id, old={'external': old['external'], 'local': old['local']},
                      new={'external': external, 'local': local})


def has_permission(conn_ctl, user: dict, permission: str) -> bool:
    return conn_ctl.execute('SELECT 1 FROM user_permissions p JOIN users u ON u.id = p.user_id WHERE p.user_id = ? AND p.permission = ? '
                            'AND u.active = 1', (user.get('id'), permission)).fetchone() is not None


def set_permission(conn_ctl, actor: dict, user_id: int, permission: str, granted: bool, now: datetime) -> None:
    control.require_admin(actor)
    if permission not in PERMISSIONS:
        raise ValueError('Nieznane uprawnienie.')
    target = control.user(conn_ctl, user_id)
    if granted:  # A01: a second administrator approves it in ENFORCED mode (also for oneself). AI_EXTERNAL adds no
        # content access — it lets data the user can already see reach an external model — so no hard self-ban
        control.gate(conn_ctl, actor, 'PERMISSION', user_id, payload={'permission': permission})
    with control._tx(conn_ctl, actor):
        if granted:
            conn_ctl.execute('INSERT INTO user_permissions VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING',
                             (user_id, permission, store.utc_stamp(now), actor['username']))
        else:
            conn_ctl.execute('DELETE FROM user_permissions WHERE user_id = ? AND permission = ?', (user_id, permission))
        control.audit(conn_ctl, actor, 'PERMISSION_GRANTED' if granted else 'PERMISSION_REVOKED', target=target['username'],
                      new={'permission': permission})


def max_class_for(conn_ctl, user: dict, project_id: str, provider: str) -> tuple[str | None, str]:
    """Highest information class this user may send to this provider for this project, or (None, reason)."""
    info = PROVIDERS.get(provider, PROVIDERS['deterministic'])
    pol = project_policy(conn_ctl, project_id)
    if info['external']:
        if pol['external'] == 'NONE':
            return None, 'polityka danych projektu nie dopuszcza zewnętrznych modeli AI (dane nie opuszczają aplikacji)'
        if not has_permission(conn_ctl, user, 'AI_EXTERNAL'):
            return None, 'brak uprawnienia do przekazywania danych zewnętrznemu dostawcy AI (odczyt danych to osobne uprawnienie)'
        return pol['external'], ''
    if pol['local'] == 'NONE':
        return None, 'polityka danych projektu nie dopuszcza lokalnego modelu'
    return pol['local'], ''


def allows(max_class: str | None, cls: str) -> bool:
    return max_class in RANK and RANK[cls] <= RANK[max_class]

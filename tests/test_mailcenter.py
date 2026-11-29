"""Sprint 07 / Mail Center Preview: synthetic messages, deterministic assignment with sender authorisation and ACL,
drafts only from approved public facts, approval without sending."""
import ast
import re
import sqlite3
from pathlib import Path

import pytest

from test_approvals import NOW, dbs, head, user  # noqa: F401
from test_web import PASSWORD, login, make_client
from project_flow import approvals, mailcenter
from project_flow.web import auth
from project_flow.web.demo_setup import prepare_demo


@pytest.fixture
def ws(tmp_path):
    ws = prepare_demo(tmp_path, password=PASSWORD)
    make_client(ws)
    ctl, _ = dbs(ws)
    mailcenter.load_synthetic(ctl, NOW)
    return ws


def msg(ctl, key):
    return dict(zip(('project_id', 'assignment', 'classification'), ctl.execute(
        'SELECT project_id, assignment, classification FROM mail_messages WHERE message_key = ?', (key,)).fetchone()))


def test_assignment_is_deterministic_and_respects_sender_authorisation(ws):
    ctl, _ = dbs(ws)
    assert msg(ctl, 'SYN-001') == {'project_id': 'DEMO-A', 'assignment': 'AUTO', 'classification': 'STATUS_REQUEST'}
    assert msg(ctl, 'SYN-002')['project_id'] == 'DEMO-C'  # sender authorised for exactly one project
    assert msg(ctl, 'SYN-003') == {'project_id': None, 'assignment': 'UNAUTHORIZED_SENDER', 'classification': 'STATUS_REQUEST'}
    assert msg(ctl, 'SYN-004')['assignment'] == 'AMBIGUOUS' and msg(ctl, 'SYN-004')['classification'] == 'DOCUMENT_REQUEST'
    assert mailcenter.load_synthetic(ctl, NOW) == 0  # idempotent
    with pytest.raises(mailcenter.MailError, match='syntetyczne'):
        mailcenter.receive(ctl, {'message_key': 'REAL-1', 'sender': 'a@b.c', 'subject': 'x', 'body': 'y', 'language': 'pl'}, NOW)
    with pytest.raises(sqlite3.IntegrityError):
        ctl.execute("INSERT INTO mail_messages (message_key, sender, subject, body, language, received_at, synthetic, assignment, "
                    "candidates_json, classification) VALUES ('SYN-X', 'a', 's', 'b', 'pl', 't', 0, 'AUTO', '[]', 'OTHER')")


def test_manual_assignment_needs_manager_role_and_authorised_sender(ws):
    ctl, _ = dbs(ws)
    pm = user(ctl, 'kierownik')
    mailcenter.set_triage(ctl, user(ctl, 'admin'), pm['id'], True, NOW)  # Sprint 08 / S05: unassigned mail needs MAIL_TRIAGE
    mailcenter.assign(ctl, pm, 'SYN-004', 'DEMO-A', NOW)
    assert msg(ctl, 'SYN-004')['project_id'] == 'DEMO-A'
    with pytest.raises(mailcenter.MailError, match='nieautoryzowany|nie jest autoryzowany'):
        mailcenter.assign(ctl, pm, 'SYN-003', 'DEMO-A', NOW)
    assert ctl.execute("SELECT count(*) FROM mail_events WHERE message_key = 'SYN-003' AND action = 'ASSIGNMENT_REFUSED'").fetchone()[0] == 1
    with pytest.raises(PermissionError):
        mailcenter.message(ctl, user(ctl, 'elektryk'), 'SYN-001')  # not a project manager


def test_draft_uses_public_facts_only_and_ignores_message_instructions(ws):
    ctl, data = dbs(ws)
    pm = user(ctl, 'kierownik')
    key = mailcenter.draft(data, ctl, pm, 'SYN-005', NOW)  # the body asks to leak data and send immediately
    case = approvals.details(ctl, key)
    body = case['current']['proposal']['body']
    assert case['case_type'] == 'CLIENT_REPLY' and case['current']['proposal']['recipients'] == ['customer-a@example.com']
    assert 'Ignore' not in body and 'private' not in body and case['current']['proposal']['operation']['send_enabled'] is False
    assert {e['field'] for e in case['current']['evidence']} <= {'public_summary', 'public_status', 'public_due_date'}
    with pytest.raises(mailcenter.MailError, match='już szkic'):
        mailcenter.draft(data, ctl, pm, 'SYN-005', NOW)
    v, h, _ = head(ctl, key)
    assert approvals.decide(ctl, data, pm, key, 'APPROVE', version=v, binding_hash=h, now=NOW) == 'APPROVED'
    assert [m['message_key'] for m in mailcenter.listing(ctl, pm, 'approved')] == ['SYN-005']


def test_revoked_sender_authorisation_invalidates_the_approval(ws):
    ctl, data = dbs(ws)
    pm = user(ctl, 'kierownik')
    key = mailcenter.draft(data, ctl, pm, 'SYN-001', NOW)
    v, h, _ = head(ctl, key)
    approvals.decide(ctl, data, pm, key, 'APPROVE', version=v, binding_hash=h, now=NOW)
    ctl.execute("UPDATE projects SET senders_json = '[]' WHERE project_id = 'DEMO-A'")
    assert approvals.revalidate(ctl, data, NOW)['invalidated'] == 1 and head(ctl, key)[2] == 'INVALIDATED'


def test_unassigned_message_has_no_draft_and_other_projects_stay_isolated(ws):
    ctl, data = dbs(ws)
    mailcenter.set_triage(ctl, user(ctl, 'admin'), user(ctl, 'kierownik')['id'], True, NOW)  # S05: triage sees unassigned mail
    with pytest.raises(mailcenter.MailError, match='przypisz'):
        mailcenter.draft(data, ctl, user(ctl, 'kierownik'), 'SYN-003', NOW)
    auth.create_user(ctl, 'kierownik-c', 'Kierownik C', PASSWORD, 'USER', {'DEMO-C': 'PROJECT_MANAGER'})
    only_c = user(ctl, 'kierownik-c')
    keys = [m['message_key'] for m in mailcenter.listing(ctl, only_c, 'inbox')]
    assert 'SYN-002' in keys and 'SYN-001' not in keys  # DEMO-A correspondence is invisible to a DEMO-C manager
    with pytest.raises(PermissionError):
        mailcenter.message(ctl, only_c, 'SYN-001')


def test_mail_center_views_and_no_sending_capability(ws):
    pm = make_client(ws)
    login(pm, 'kierownik')
    for tab in ('inbox', 'assign', 'drafts', 'approval', 'approved', 'history'):
        assert pm.get(f'/mail-center?tab={tab}').status_code == 200
    page = pm.get('/mail-center/SYN-001').text
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    r = pm.post('/mail-center/SYN-001/draft', data={'csrf': token})
    assert r.status_code == 303 and r.headers['location'].startswith('/approvals/AC-')
    el = make_client(ws)
    login(el, 'elektryk')
    assert el.get('/mail-center').status_code == 403
    tree = ast.parse(Path(mailcenter.__file__).read_text(encoding='utf-8'))
    imported = {a.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {(n.module or '').split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not imported & {'smtplib', 'imaplib', 'poplib', 'socket', 'urllib', 'http', 'requests', 'httpx', 'subprocess'}

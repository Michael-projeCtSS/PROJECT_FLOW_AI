"""PF-003 (CT-05): sender authentication is classified fail-closed from the trusted receiving server's result only.

Contract cases (offline, synthetic headers): only the Authentication-Results header whose authserv-id is the configured
receiving server counts; VERIFIED needs one such header, dmarc=pass with header.from PRESENT and equal to the sender's
domain and an aligned SPF or DKIM pass. Incomplete, contradictory, repeated, foreign or unaligned metadata never gives
VERIFIED, never allows a client-reply draft, and the case keeps the decision basis without the raw headers.
"""
import json

import pytest

from project_flow import approvals, mail_providers, mailcenter
from project_flow.mail_providers import trust
from test_approvals import NOW, dbs, user  # noqa: F401
from test_web import PASSWORD, make_client
from project_flow.web.demo_setup import prepare_demo

INGRESS = 'mx.example.com'
SENDER = 'customer-a@example.com'
COMPLETE = 'mx.example.com; spf=pass smtp.mailfrom=example.com; dkim=pass header.d=example.com; dmarc=pass header.from=example.com'

CASES = [  # (case, headers, trusted ingress, expected)
    ('complete result of the trusted server', COMPLETE, INGRESS, 'VERIFIED'),
    ('several headers, only the trusted one counts',
     ['evil.example; spf=fail; dkim=fail; dmarc=fail header.from=example.com', COMPLETE], INGRESS, 'VERIFIED'),
    ('comments and a DKIM subdomain are aligned',
     'mx.example.com 1; spf=none (no SPF record) smtp.mailfrom=bounce.example.net; dkim=pass (good signature) header.d=mail.example.com; '
     'dmarc=pass action=none header.from=example.com', INGRESS, 'VERIFIED'),
    ('missing header.from (the audit case)', 'mx.example.com; spf=pass smtp.mailfrom=example.com; dkim=pass header.d=example.com; dmarc=pass',
     INGRESS, 'UNVERIFIED'),
    ('results without domains', 'mx.example.com; spf=pass dkim=pass dmarc=pass', INGRESS, 'UNVERIFIED'),
    ('DMARC missing', 'mx.example.com; spf=pass smtp.mailfrom=example.com; dkim=pass header.d=example.com', INGRESS, 'UNVERIFIED'),
    ('SPF and DKIM pass only for another domain',
     'mx.example.com; spf=pass smtp.mailfrom=attacker.example; dkim=pass header.d=attacker.example; dmarc=pass header.from=example.com',
     INGRESS, 'UNVERIFIED'),
    ('only a header injected before the trusted server', COMPLETE.replace(INGRESS, 'relay.attacker.example'), INGRESS, 'UNVERIFIED'),
    ('trusted server not configured (Graph default)', COMPLETE, '', 'UNVERIFIED'),
    ('header without authserv-id', 'spf=pass smtp.mailfrom=example.com; dkim=pass header.d=example.com; dmarc=pass header.from=example.com',
     INGRESS, 'UNVERIFIED'),
    ('two results of the trusted server', [COMPLETE, COMPLETE], INGRESS, 'UNVERIFIED'),
    ('repeated DMARC result', COMPLETE + '; dmarc=fail header.from=example.com', INGRESS, 'UNVERIFIED'),
    ('no metadata at all', '', INGRESS, 'UNVERIFIED'),
    ('trusted server reports DMARC failure',
     ['relay.attacker.example; dmarc=pass header.from=example.com', 'mx.example.com; spf=fail smtp.mailfrom=attacker.example; dmarc=fail header.from=example.com'],
     INGRESS, 'FAILED'),
    ('trusted server reports another From domain', COMPLETE.replace('header.from=example.com', 'header.from=attacker.example'), INGRESS, 'FAILED'),
]


@pytest.mark.parametrize('case, headers, ingress, expected', CASES, ids=[c[0] for c in CASES])
def test_classification_contract(case, headers, ingress, expected):
    level, detail = trust(SENDER, headers, ingress)
    assert level == expected, (case, detail)
    assert 'sender IP' not in detail and 'good signature' not in detail and len(detail) < 400  # a summary, not the headers


@pytest.fixture
def ws(tmp_path):
    ws = prepare_demo(tmp_path, password=PASSWORD)
    make_client(ws)
    return ws


def receive(ctl, key, auth):
    mailcenter.receive(ctl, {'message_key': key, 'sender': SENDER, 'subject': '[DEMO-A] status', 'language': 'pl', 'auth': auth,
                             'body': 'Dzień dobry, proszę o status.'}, NOW)
    pm = user(ctl, 'kierownik')
    mailcenter.assign(ctl, pm, key, 'DEMO-A', NOW) if ctl.execute('SELECT project_id FROM mail_messages WHERE message_key = ?',
                                                                  (key,)).fetchone()[0] is None else None
    return pm


@pytest.mark.parametrize('auth', [h for _, h, i, e in CASES if e != 'VERIFIED' and i and isinstance(h, str)])
def test_negative_cases_never_produce_a_draft(ws, auth):
    ctl, data = dbs(ws)
    pm = receive(ctl, 'SYN-NEG-1', auth)
    assert ctl.execute("SELECT trust FROM mail_messages WHERE message_key = 'SYN-NEG-1'").fetchone()[0] in ('UNVERIFIED', 'FAILED')
    with pytest.raises(mailcenter.MailError):
        mailcenter.draft(data, ctl, pm, 'SYN-NEG-1', NOW)
    assert ctl.execute("SELECT case_key FROM mail_messages WHERE message_key = 'SYN-NEG-1'").fetchone()[0] is None


def test_verified_draft_keeps_the_decision_basis_without_raw_headers(ws):
    ctl, data = dbs(ws)
    pm = receive(ctl, 'SYN-POS-1', COMPLETE)
    case_key = mailcenter.draft(data, ctl, pm, 'SYN-POS-1', NOW)
    case = approvals.details(ctl, case_key)
    operation = case['current']['proposal']['operation']
    assert operation['sender_trust'] == 'VERIFIED' and 'dmarc=pass (header.from=example.com)' in operation['sender_trust_basis']
    assert 'smtp.mailfrom=' not in operation['sender_trust_basis'] and operation['send_enabled'] is False
    assert json.dumps(case, ensure_ascii=False, default=str).count(COMPLETE) == 0  # the raw header is never stored in the case


def test_graph_messages_stay_unverified_until_the_receiving_server_is_configured(ws):
    ctl, _ = dbs(ws)
    assert mailcenter.settings(ctl)['trusted_authserv_id'] == ''
    item = mail_providers.MailItem('graph', 'projekt@example.com', 'GRAPH-1', '<g1@example.com>', 'C1', SENDER, [], '[DEMO-A] status',
                                   'Dzień dobry', '2026-11-28T09:00:00Z', False, [COMPLETE])
    mailcenter.receive(ctl, item, NOW)
    trust_level, detail = ctl.execute("SELECT trust, trust_detail FROM mail_messages WHERE provider_id = 'GRAPH-1'").fetchone()
    assert trust_level == 'UNVERIFIED' and 'nie wskazano zaufanego serwera' in detail
    with pytest.raises(mailcenter.MailError, match='authserv-id'):
        mailcenter.save_settings(ctl, user(ctl, 'admin'), {'provider': 'graph', 'mailbox': 'projekt@example.com', 'enabled': '1',
                                                           'retention_days': '90', 'trusted_authserv_id': 'mx example; dmarc=pass'}, NOW)

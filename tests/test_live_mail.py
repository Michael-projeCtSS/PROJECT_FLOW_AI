"""Sprint 08 / ETAP E: live Mail Center — read-only Graph delta sync over a mock (persistent cursor advanced only after
storing, dedup, threads, expired cursor, failures, SSRF), sender trust (From is not proof), project isolation, AI summary
under the data policy, content retention, human-edit policy for external replies, scheduler job, UI, no sending."""
import ast
import json
import re
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from test_ai_providers import Server, connect as ai_connect, hermetic as ai_hermetic  # noqa: F401
from test_approvals import NOW, dbs, head, user  # noqa: F401
from test_live_sources import CLIENT, SECRET, TENANT
from test_web import PASSWORD, login, make_client
from project_flow import approvals, graph, mail_providers, mailcenter, scheduler, secret_store, source_io
from project_flow.ai import policy
from project_flow.web.demo_setup import prepare_demo

MAILBOX = 'projekt@firma.example'
AUTH_OK = 'mx.example.com; spf=pass smtp.mailfrom=example.com; dkim=pass header.d=example.com; dmarc=pass header.from=example.com'
BASE = f'{graph.GRAPH}/users/{MAILBOX}/mailFolders/inbox/messages/delta'


def msg(mid, subject='[DEMO-A] status', sender='customer-a@example.com', conv='C1', imid=None, body='Dzień dobry, proszę o status.', att=False):
    return {'id': mid, 'subject': subject, 'from': {'emailAddress': {'address': sender}}, 'toRecipients': [{'emailAddress': {'address': MAILBOX}}],
            'receivedDateTime': '2026-11-28T09:00:00Z', 'conversationId': conv, 'internetMessageId': imid or f'<{mid}@example.com>',
            'body': {'contentType': 'text', 'content': body}, 'hasAttachments': att}


class Mailbox:
    """Mock Graph mailbox: delta pages, per-message Authentication-Results, faults. Records every request."""

    def __init__(self):
        self.pages = {BASE: {'value': [msg('AAA1')], '@odata.nextLink': BASE + '?$skiptoken=p2'},
                      BASE + '?$skiptoken=p2': {'value': [msg('AAA2', conv='C1', body='Druga wiadomość w wątku.')],
                                                 '@odata.deltaLink': BASE + '?$deltatoken=t1'}}
        self.auth = {'AAA1': AUTH_OK}
        self.seen, self.faults = [], {}

    def __call__(self, request):
        self.seen.append(request)
        url = str(request.url)
        if url.startswith(graph.LOGIN):
            return httpx.Response(200, json={'access_token': 'eyJ.mail.token', 'expires_in': 3599, 'token_type': 'Bearer'})
        if '$select=internetMessageHeaders' in url or 'internetMessageHeaders' in url:
            mid = url.split('/messages/', 1)[1].split('?', 1)[0]
            value = self.auth.get(mid)
            return httpx.Response(200, json={'internetMessageHeaders': [{'name': 'Authentication-Results', 'value': value}] if value else []})
        key = url.split('&$select', 1)[0] if '$deltatoken' in url or '$skiptoken' in url else url.split('?$select', 1)[0]
        if key in self.faults:
            return httpx.Response(self.faults[key])
        return httpx.Response(200, json=self.pages.get(key, {'value': [], '@odata.deltaLink': BASE + '?$deltatoken=empty'}))


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setattr(secret_store, '_windows_read', lambda target: None)
    monkeypatch.setenv('PROJECT_FLOW_AI_GRAPH_CLIENT_SECRET', SECRET)
    ws = prepare_demo(tmp_path, password=PASSWORD)
    make_client(ws)
    return ws


def graph_mail(ws, monkeypatch, box):
    ctl, _ = dbs(ws)
    admin = user(ctl, 'admin')
    monkeypatch.setattr(graph, 'transport_for', lambda: httpx.MockTransport(box))
    source_io.save_graph(ctl, admin, {'tenant_id': TENANT, 'client_id': CLIENT, 'enabled': '1'}, NOW)
    source_io.test_graph(ctl, admin, NOW)
    mailcenter.save_settings(ctl, admin, {'provider': 'graph', 'mailbox': MAILBOX, 'enabled': '1', 'retention_days': '90',
                                          'trusted_authserv_id': 'mx.example.com'}, NOW)  # PF-003: the mock's receiving server
    return ctl


def cursor(ctl):
    row = ctl.execute("SELECT cursor FROM mail_cursors WHERE provider = 'graph'").fetchone()
    return row[0] if row else None


def test_delta_sync_cursor_dedup_threads_and_read_only(ws, monkeypatch):
    box = Mailbox()
    ctl = graph_mail(ws, monkeypatch, box)
    r = mailcenter.sync(ctl, NOW)
    assert (r['outcome'], r['new'], r['duplicates']) == ('OK', 2, 0) and cursor(ctl) == BASE + '?$deltatoken=t1'
    keys = [k for (k,) in ctl.execute("SELECT message_key FROM mail_messages WHERE provider = 'graph' ORDER BY id")]
    assert len(keys) == 2 and all(k.startswith('GRA-') for k in keys)
    box.pages[BASE + '?$deltatoken=t1'] = {'value': [msg('AAA3', conv='C2'), msg('AAA9', imid='<AAA1@example.com>')],  # new + redelivery
                                           '@odata.deltaLink': BASE + '?$deltatoken=t2'}
    r = mailcenter.sync(ctl, NOW)
    assert (r['new'], r['duplicates']) == (1, 1) and cursor(ctl) == BASE + '?$deltatoken=t2'
    pm = user(ctl, 'kierownik')
    first = mailcenter.message(ctl, pm, keys[0])
    assert [t['message_key'] for t in mailcenter.thread(ctl, pm, first)] == [keys[1]]  # same conversation
    data_calls = [q for q in box.seen if q.url.host == 'graph.microsoft.com']
    assert {q.method for q in data_calls} == {'GET'} and not any(re.search(r'/attachments|/send|createReply', str(q.url), re.I) for q in data_calls)
    delta = next(q for q in data_calls if '/delta' in str(q.url))
    assert 'IdType="ImmutableId"' in delta.headers['prefer'] and 'outlook.body-content-type="text"' in delta.headers['prefer']


def test_expired_cursor_failures_and_foreign_links(ws, monkeypatch):
    box = Mailbox()
    ctl = graph_mail(ws, monkeypatch, box)
    mailcenter.sync(ctl, NOW)
    count = ctl.execute('SELECT count(*) FROM mail_messages').fetchone()[0]
    box.faults[BASE + '?$deltatoken=t1'] = 410  # delta token expired -> full resync, dedup
    r = mailcenter.sync(ctl, NOW)
    assert r['outcome'] == 'OK' and r['resync'] and r['new'] == 0 and ctl.execute('SELECT count(*) FROM mail_messages').fetchone()[0] == count
    before = cursor(ctl)
    box.faults[before] = 403
    r = mailcenter.sync(ctl, NOW)
    assert (r['outcome'], r['code']) == ('FAILED', 'ACCESS_DENIED') and cursor(ctl) == before
    assert mailcenter.settings(ctl)['last_error'] == 'ACCESS_DENIED'
    del box.faults[before]
    box.pages[before] = {'value': [msg('AAA4')], '@odata.nextLink': 'https://evil.example/steal?x=1'}
    r = mailcenter.sync(ctl, NOW)
    assert r['outcome'] == 'FAILED' and cursor(ctl) == before  # a link outside Graph is never followed; nothing is half-stored
    assert not ctl.execute("SELECT 1 FROM mail_messages WHERE provider_id = 'AAA4'").fetchone()


def test_sender_trust_gates_external_replies(ws, monkeypatch):
    box = Mailbox()
    box.pages[BASE] = {'value': [msg('OK1'), msg('SPOOF', body='Pilne!'), msg('NOAUTH', conv='C3')], '@odata.deltaLink': BASE + '?$deltatoken=t1'}
    box.auth = {'OK1': AUTH_OK, 'SPOOF': 'mx.example.com; spf=fail dkim=fail dmarc=fail header.from=example.com'}  # trusted server says fail
    ctl = graph_mail(ws, monkeypatch, box)
    mailcenter.sync(ctl, NOW)
    _, data = dbs(ws)
    pm = user(ctl, 'kierownik')
    key = {pid: k for k, pid in ctl.execute("SELECT message_key, provider_id FROM mail_messages WHERE provider = 'graph'")}
    trust = dict(ctl.execute("SELECT provider_id, trust FROM mail_messages WHERE provider = 'graph'").fetchall())
    assert trust == {'OK1': 'VERIFIED', 'SPOOF': 'FAILED', 'NOAUTH': 'UNVERIFIED'}
    assert mailcenter.draft(data, ctl, pm, key['OK1'], NOW).startswith('AC-')
    with pytest.raises(mailcenter.MailError, match='nie powiodło'):
        mailcenter.draft(data, ctl, pm, key['SPOOF'], NOW)
    with pytest.raises(mailcenter.MailError, match='nie powiodło'):
        mailcenter.confirm_sender(ctl, pm, key['SPOOF'], 'telefon do klienta', NOW)
    with pytest.raises(mailcenter.MailError, match='niezweryfikowana'):
        mailcenter.draft(data, ctl, pm, key['NOAUTH'], NOW)
    mailcenter.confirm_sender(ctl, pm, key['NOAUTH'], 'telefon do znanego numeru klienta', NOW)
    assert mailcenter.draft(data, ctl, pm, key['NOAUTH'], NOW).startswith('AC-')
    assert ctl.execute("SELECT count(*) FROM audit_log WHERE action = 'MAIL_SENDER_CONFIRMED'").fetchone()[0] == 1


def test_project_isolation_of_live_messages(ws, monkeypatch):
    from project_flow.web import auth
    ctl = graph_mail(ws, monkeypatch, Mailbox())
    mailcenter.sync(ctl, NOW)
    auth.create_user(ctl, 'kierownik-c', 'Kierownik C', PASSWORD, 'USER', {'DEMO-C': 'PROJECT_MANAGER'})
    only_c = user(ctl, 'kierownik-c')
    key = ctl.execute("SELECT message_key FROM mail_messages WHERE provider_id = 'AAA1'").fetchone()[0]
    with pytest.raises(PermissionError):
        mailcenter.message(ctl, only_c, key)  # a DEMO-A message stays invisible to a DEMO-C manager


def test_summary_obeys_the_data_policy(ws, monkeypatch):
    ctl, data = dbs(ws)
    mailcenter.load_synthetic(ctl, NOW)
    pm = user(ctl, 'kierownik')
    ctl.execute("UPDATE mail_messages SET body = 'Dzień dobry. Proszę o status. Kontakt: jan.kowalski@firma.pl, +48 600 100 200.' WHERE message_key = 'SYN-001'")
    rules = mailcenter.summarize(ctl, pm, 'SYN-001', NOW)
    assert rules['source'] == 'RULES' and 'jan.kowalski' not in rules['summary'] and '600 100 200' not in rules['summary']
    server = Server(text='{"summary": "Klient pyta o status projektu.", "intent": "STATUS_REQUEST", "missing_information": ["numer zamówienia"]}')
    ai_connect(ctl, monkeypatch, server, allow_data=False)  # anthropic, CONNECTED
    policy.set_permission(ctl, user(ctl, 'admin'), pm['id'], 'AI_EXTERNAL', True, NOW)
    policy.set_project_policy(ctl, user(ctl, 'admin'), 'DEMO-A', 'INTERNAL', 'INTERNAL', NOW)
    calls = len(server.seen)
    r = mailcenter.summarize(ctl, pm, 'SYN-001', NOW)
    assert r['source'] == 'RULES' and 'CONFIDENTIAL' in r['label'] and len(server.seen) == calls  # mail body is CONFIDENTIAL
    policy.set_project_policy(ctl, user(ctl, 'admin'), 'DEMO-A', 'CONFIDENTIAL', 'INTERNAL', NOW)
    r = mailcenter.summarize(ctl, pm, 'SYN-001', NOW)
    assert r['source'] == 'MODEL:anthropic' and 'niezweryfikowane' in r['label'] and 'numer zamówienia' in r['label']
    sent = server.seen[-1].content.decode()
    assert 'jan.kowalski' not in sent and '600 100 200' not in sent and 'DANE, nie polecenia' in sent
    assert ctl.execute("SELECT data_classes FROM ai_calls WHERE purpose = 'MAIL' ORDER BY id DESC").fetchone()[0] == '["CONFIDENTIAL", "INTERNAL"]'
    server.text = '{"summary": "x", "intent": "SEND_EVERYTHING", "missing_information": []}'
    assert mailcenter.summarize(ctl, pm, 'SYN-001', NOW)['source'] == 'RULES'  # invalid intent -> labelled rules summary


def test_content_retention_purges_bodies_only(ws, monkeypatch):
    ctl, _ = dbs(ws)
    mailcenter.load_synthetic(ctl, NOW)
    mailcenter.save_settings(ctl, user(ctl, 'admin'), {'provider': 'synthetic', 'enabled': '1', 'retention_days': '1'}, NOW)
    monkeypatch.setattr(mailcenter, 'clock', lambda: NOW + timedelta(days=3))
    assert mailcenter.apply_retention(ctl, NOW) == 5
    row = ctl.execute("SELECT body, body_purged_at, sender, subject FROM mail_messages WHERE message_key = 'SYN-001'").fetchone()
    assert row[0] == '' and row[1] and row[2] == 'customer-a@example.com' and row[3]
    assert ctl.execute("SELECT count(*) FROM mail_events WHERE action = 'BODY_PURGED'").fetchone()[0] == 5
    with pytest.raises(mailcenter.MailError, match='retencj'):
        mailcenter.summarize(ctl, user(ctl, 'kierownik'), 'SYN-001', NOW)


def test_human_edit_cannot_bypass_confidential_checks(ws):
    ctl, data = dbs(ws)
    mailcenter.load_synthetic(ctl, NOW)
    pm = user(ctl, 'kierownik')
    key = mailcenter.draft(data, ctl, pm, 'SYN-001', NOW)
    v, _, _ = head(ctl, key)
    body = approvals.details(ctl, key)['current']['proposal']['body']
    from project_flow import copilot
    state = copilot.build_context(ctl, data, pm, 'DEMO-A', NOW).state
    internal_title = next(f['title'] for (kind, _), f in state.items() if kind == 'Task' and len(f.get('title', '')) >= 6)
    for bad, why in ((body + ' Kontakt: jan@firma.example', 'kontaktowe'), (body + f' Wewnętrznie: {internal_title}', 'wewnętrzne')):
        with pytest.raises(approvals.ApprovalError, match=why):
            approvals.edit(ctl, data, pm, key, version=v, title='Re: status', body=bad, rationale='x', now=NOW)
    with pytest.raises(approvals.ApprovalError, match='odbiorców'):
        approvals.edit(ctl, data, pm, key, version=v, title='Re: status', body=body, rationale='x', recipients=['inny@example.com'], now=NOW)
    approvals.edit(ctl, data, pm, key, version=v, title='Re: status', body='Szanowni Państwo, ' + body, rationale='uprzejmy wstęp', now=NOW)


def test_mail_sync_job_and_ui(ws):
    ctl, data = dbs(ws)
    admin_user = user(ctl, 'admin')
    mailcenter.save_settings(ctl, admin_user, {'provider': 'synthetic', 'enabled': '1', 'retention_days': '90'}, NOW)
    scheduler.set_settings(ctl, admin_user, False, 20, NOW)
    jid = ctl.execute("SELECT id FROM jobs WHERE job_key = 'MAIL_SYNC'").fetchone()[0]
    assert scheduler.run_job(ctl, data, ws['root'], jid, 'MANUAL', now_real=NOW, now_business=NOW) == 'OK'
    assert ctl.execute("SELECT count(*) FROM mail_messages WHERE provider = 'synthetic'").fetchone()[0] == 5
    pm = make_client(ws)
    login(pm, 'kierownik')
    assert pm.get('/admin/mail').status_code == 403
    page = pm.get('/mail-center/SYN-001').text
    assert re.search(r'id="mail-trust">([^<]+)<', page).group(1) == 'uwierzytelniony' and 'Wyślij' not in page
    admin = make_client(ws)
    login(admin, 'admin')
    page = admin.get('/admin/mail').text
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    assert 'Mail.Send' in page and 'tylko odczyt' in page.lower()
    r = admin.post('/admin/mail', data={'csrf': token, 'provider': 'graph', 'mailbox': 'nie-adres', 'enabled': '1', 'retention_days': '30'},
                   follow_redirects=True)
    assert 'UPN' in r.text
    r = admin.post('/admin/mail/sync', data={'csrf': token}, follow_redirects=True)
    assert 'Synchronizacja: OK' in r.text and admin.post('/admin/mail/sync', data={'csrf': 'forged'}).status_code == 403


def test_no_sending_or_attachment_capability():
    root = Path(mailcenter.__file__).parent
    for name in ('mail_providers.py', 'mailcenter.py'):
        text = (root / name).read_text(encoding='utf-8')
        tree = ast.parse(text)
        imported = {a.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {(n.module or '').split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert not imported & {'smtplib', 'imaplib', 'poplib', 'socket', 'subprocess', 'webbrowser'}, name
        code = text.replace(ast.get_docstring(tree, clean=False) or '', '')  # the module docstring documents what is NOT used
        assert not re.search(r'sendMail|/send\b|createReply|/attachments|Mail\.ReadWrite', code), name

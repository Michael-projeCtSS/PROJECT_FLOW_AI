"""Sprint 08 / ETAP H — DEMO-E: pilot scenario on synthetic data in a PERSISTENT LOCAL environment, plus negative cases.

Pilot (12 steps): LOCAL home + first administrator, project and team (DEMO-D), live Excel sources (approved network
folder, SharePoint), scheduler refresh, delivery change -> assembly risk, Copilot analysis with a language model under
the data policy, a mail-provider message, reply draft, PM approval, proof that nothing was sent, backup, restart and
restore without duplicates. Negative cases: revoked source access, AI provider disabled, budget exceeded, unauthorised
sender, documentation revision change, scheduler failure, application restart, interrupted restore.

The language model (Anthropic API shape) and Microsoft Graph (SharePoint + mailbox) are IN-PROCESS SIMULATORS behind the
real adapters' transport hook — no network connection, no paid request, no company data. Clocks are fixed so the report
is reproducible (CI compares docs/examples/DEMO-E-pilot.md).

Run: python -m project_flow.demo_e [--report docs/examples/DEMO-E-pilot.md]
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

import httpx
import httpx2

from . import (approvals, connect, control, copilot, demo, demo_d, graph, integrations, mailcenter, ops, scheduler, secret_store, source_io,
               store)
from .ai import policy as ai_policy
from .ai import service as ai_service
from .store import connect as connect_data
from .web import auth

CLIENT = 'klient-l2@example.com'
MAILBOX = 'projekt-l2@example.com'
TENANT, APP = '11111111-2222-3333-4444-555555555555', '66666666-7777-8888-9999-000000000000'
DRIVE = 'b!' + 'DemoLibrary0' * 3
AUTH_PASS = 'mx.example.com; spf=pass smtp.mailfrom=example.com; dkim=pass header.d=example.com; dmarc=pass header.from=example.com'
GRAPH_BASE = f'{graph.GRAPH}/users/{MAILBOX}/mailFolders/inbox/messages/delta'
DEMO_SECRETS = {'PROJECT_FLOW_AI_ANTHROPIC_API_KEY': 'demo-not-a-real-key-0000000000', 'PROJECT_FLOW_AI_GRAPH_CLIENT_SECRET': 'demo-not-a-secret-000000'}


class Simulators:
    """Deterministic in-process stand-ins for the Anthropic API and Microsoft Graph (mail + one SharePoint workbook)."""

    def __init__(self, documents: bytes):
        self.documents, self.etag, self.faults, self.seen = documents, 1, {}, []
        self.pages = {GRAPH_BASE: {'value': [self.mail('M1', CLIENT, '[DEMO-D] status', 'Dzień dobry, jaki jest status montażu?')],
                                   '@odata.deltaLink': GRAPH_BASE + '?$deltatoken=t1'}}
        self.auth = {'M1': AUTH_PASS}

    @staticmethod
    def mail(mid, sender, subject, body):
        return {'id': mid, 'subject': subject, 'from': {'emailAddress': {'address': sender}}, 'toRecipients': [{'emailAddress': {'address': MAILBOX}}],
                'receivedDateTime': '2026-11-28T10:00:00Z', 'conversationId': f'C-{mid}', 'internetMessageId': f'<{mid}@example.com>',
                'body': {'contentType': 'text', 'content': body}, 'hasAttachments': False}

    # --- Microsoft Graph -------------------------------------------------------------------------------------------
    def graph(self, request: httpx.Request) -> httpx.Response:
        self.seen.append((request.method, request.url.host, request.url.path))
        url = str(request.url)
        if url.startswith(graph.LOGIN):
            return httpx.Response(200, json={'access_token': 'demo.token', 'expires_in': 3599, 'token_type': 'Bearer'})
        if request.url.host.endswith('.sharepoint.com'):  # the pre-authenticated download host (not a site id in a Graph path)
            return httpx.Response(200, content=self.documents)
        if 'internetMessageHeaders' in url:
            mid = url.split('/messages/', 1)[1].split('?', 1)[0]
            value = self.auth.get(mid)
            return httpx.Response(200, json={'internetMessageHeaders': [{'name': 'Authentication-Results', 'value': value}] if value else []})
        if '/delta' in url:
            key = url.split('&$select', 1)[0] if 'token=' in url else url.split('?$select', 1)[0]
            return httpx.Response(200, json=self.pages.get(key, {'value': [], '@odata.deltaLink': key}))
        if '/sites/' in url:
            return httpx.Response(200, json={'id': 'contoso.sharepoint.com,1111aaaa,2222bbbb', 'displayName': 'Projekty'})
        if url.endswith('/content'):
            if self.faults.get('item'):
                return httpx.Response(self.faults['item'])
            return httpx.Response(302, headers={'location': 'https://contoso.sharepoint.com/_layouts/15/download.aspx?t=demo'})
        if '/drives/' in url and ':' not in request.url.path.split('/drives/', 1)[1]:
            return httpx.Response(200, json={'id': DRIVE, 'name': 'Dokumenty', 'sharePointIds': {'siteId': 'contoso.sharepoint.com,1111aaaa,2222bbbb'}})
        if self.faults.get('item'):
            return httpx.Response(self.faults['item'])
        return httpx.Response(200, json={'id': '01DEMOITEM0001', 'name': 'dokumentacja.xlsx', 'eTag': f'"{{D1}},{self.etag}"', 'size': len(self.documents),
                                         'file': {'hashes': {'quickXorHash': graph.quickxorhash(self.documents)}}})

    # --- Anthropic Messages API --------------------------------------------------------------------------------------
    def anthropic(self, request: httpx2.Request) -> httpx2.Response:
        if request.method == 'GET':
            return httpx2.Response(200, json={'id': 'claude-opus-5-5', 'type': 'model', 'display_name': 'Claude (symulator)', 'created_at': '2026-01-01T00:00:00Z'},
                                   headers={'request-id': 'req_demo_model'})
        body = json.loads(request.content)
        text = body['messages'][-1]['content']
        records = json.loads(text.split('<data>\n', 1)[1].rsplit('\n</data>', 1)[0])['records']
        rec = next((r for r in records if r['kind'] == 'Readiness' and r['key'] == 'D-AS-01'), records[0])
        field, value = next(iter(rec['fields'].items()))
        answer = {'claims': [{'text': f"{rec['key']}: {field} = {value}", 'type': 'FACT', 'evidence_ids': [rec['id']],
                              'checks': [{'evidence_id': rec['id'], 'field': field, 'value': value}]},
                             {'text': f"{rec['key']} może przesunąć montaż, dopóki brakuje materiału", 'type': 'INFERENCE', 'evidence_ids': [rec['id']],
                              'checks': []}],
                  'uncertainty': 'Brak danych o dostępności ekipy montażowej.', 'missing_data': ['obsada montażu'], 'actions': []}
        return httpx2.Response(200, headers={'request-id': 'req_demo_1'}, json={
            'id': 'msg_demo', 'type': 'message', 'role': 'assistant', 'model': 'claude-opus-5-5', 'stop_sequence': None, 'stop_reason': 'end_turn',
            'content': [{'type': 'text', 'text': json.dumps(answer, ensure_ascii=False)}], 'usage': {'input_tokens': 900, 'output_tokens': 120}})


def run(workdir: Path) -> tuple[list[dict], list[dict]]:
    clock = [demo_d.START + timedelta(hours=1)]
    saved = {'ops': ops.clock, 'billing': ai_service.billing_clock, 'real': source_io.real_clock, 'mail': mailcenter.clock,
             'reader': secret_store._windows_read, 'ai': ai_service.transport_for, 'graph': graph.transport_for, 'sleep': ai_service.sleep}
    env = {k: os.environ.get(k) for k in [*DEMO_SECRETS, *[v for vs in __import__('project_flow.ai.endpoints', fromlist=['x']).SDK_ENV_OVERRIDES.values() for v in vs]]}
    ops.clock = ai_service.billing_clock = source_io.real_clock = mailcenter.clock = lambda: clock[0]  # fixed, advancing clock
    secret_store._windows_read = lambda target: None  # never touch the real Credential Manager
    ai_service.sleep = lambda seconds: None
    for k in env:
        os.environ.pop(k, None)
    os.environ.update(DEMO_SECRETS)
    try:
        return scenario(workdir, clock)
    finally:
        ops.clock, ai_service.billing_clock, source_io.real_clock, mailcenter.clock = saved['ops'], saved['billing'], saved['real'], saved['mail']
        secret_store._windows_read, ai_service.transport_for, graph.transport_for, ai_service.sleep = saved['reader'], saved['ai'], saved['graph'], saved['sleep']
        for k, v in env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


def scenario(workdir: Path, clock: list) -> tuple[list[dict], list[dict]]:
    steps, negative = [], []
    pid = demo_d.PROJECT

    def tick(minutes=5):
        clock[0] += timedelta(minutes=minutes)
        return clock[0]

    def step(target, title, **details):
        target.append({'step': len(target) + 1, 'title': title, **details})

    def counts(ctl, data):
        return {'snapshoty': data.execute('SELECT count(*) FROM snapshots WHERE project_id = ?', (pid,)).fetchone()[0],
                'zdarzenia': data.execute('SELECT count(*) FROM change_events WHERE project_id = ?', (pid,)).fetchone()[0],
                'wiadomości': ctl.execute('SELECT count(*) FROM mail_messages').fetchone()[0],
                'sprawy': ctl.execute('SELECT count(*) FROM approval_cases').fetchone()[0]}

    # 1. persistent LOCAL environment and the first administrator
    home, share = workdir / 'home', workdir / 'share'
    lay, _ = ops.prepare(home, 'LOCAL')
    ctl, data = auth.connect(lay.auth_db), connect_data(lay.data_db)
    admin_id = ops.create_first_admin(ctl, 'Zakład demonstracyjny', 'admin', 'Administrator', 'Demo-Admin-Haslo-2026', 'Demo-Admin-Haslo-2026')
    admin = {'id': admin_id, 'username': 'admin', 'system_role': 'ADMIN'}
    control.ensure_defaults(ctl, 'Zakład demonstracyjny')  # default departments (the web start does this too)
    control.install_registry(lay.auth_db, lay.root)
    step(steps, 'Trwałe środowisko LOCAL (127.0.0.1) i pierwszy administrator z kreatora', tryb=ops.load_config(lay)['mode'],
         schemat={k: ops.db_version(p) for k, p in (('dane', lay.data_db), ('kontrola', lay.auth_db))}, kreator_zamknięty=not ops.setup_needed(ctl))

    # 2. project and team (DEMO-D: departments, role-based accounts, four mapped workbooks, relations)
    base = demo_d.build(lay.root, ctl, data, start=demo_d.START, stop_after=10)
    uid = dict(ctl.execute('SELECT username, id FROM users').fetchall())
    who = {u: {'id': uid[u], 'username': u, 'system_role': 'USER'} for u in demo_d.PEOPLE}
    pm = who['kierownik-d']
    step(steps, 'Projekt DEMO-D i zespół (działy, konta ról, cztery zmapowane skoroszyty)', kroki_bazowe=len(base),
         konta=sorted(demo_d.PEOPLE), źródła=[s['source_id'] for s in control.sources(ctl, pid)])

    # 3. live Excel sources: approved network folder (I/O list) and SharePoint (documentation) through the simulator
    sims = Simulators((lay.root / connect.source(ctl, 'DEMO-D:documents')['path']).read_bytes())
    graph.transport_for = lambda: httpx.MockTransport(sims.graph)
    ai_service.transport_for = lambda provider: httpx2.MockTransport(sims.anthropic)
    (share / 'Projekty').mkdir(parents=True)
    shutil.copy(lay.root / connect.source(ctl, 'DEMO-D:io-list')['path'], share / 'Projekty' / 'lista-io.xlsx')
    rid = source_io.add_root(ctl, admin, lay.root, 'Udział projektów (symulowany)', str(share), tick())
    for sid, form in (('DEMO-D:io-list', {'location_kind': 'NETWORK', 'root_id': str(rid), 'relative': 'Projekty/lista-io.xlsx'}),
                      ('DEMO-D:documents', {'location_kind': 'SHAREPOINT', 'drive_id': DRIVE, 'item_path': 'Projekty/DEMO-D/dokumentacja.xlsx'})):
        s = connect.source(ctl, sid)
        connect.update_source(ctl, admin, lay.root, sid, {'name': s['name'], 'owner': s['owner'] or '', 'priority': str(s['priority']), 'active': '1', **form})
    source_io.save_graph(ctl, admin, {'tenant_id': TENANT, 'client_id': APP, 'enabled': '1'}, tick())
    graph_state = source_io.test_graph(ctl, admin, tick())['state']
    access = source_io.verify_access(ctl, admin, 'DEMO-D:documents', tick())['label']
    entry = next(e for e in control.registry(ctl) if e['project_id'] == pid)
    reads = {sid: source_io.refresh(ctl, data, lay.root, connect.source(ctl, sid), demo_d.AS_OF, tick(), entry['workflow'], entry)['outcome']
             for sid in ('DEMO-D:io-list', 'DEMO-D:documents')}
    step(steps, 'Źródła na żywo: lista I/O z zatwierdzonego folderu sieciowego, dokumentacja z SharePoint (symulator Graph)',
         graph=graph_state, dostęp_sharepoint=access, odczyty=reads)

    # 4. scheduler refresh
    scheduler.ensure_default_jobs(ctl, tick())
    scheduler.set_settings(ctl, admin, False, 20, clock[0])
    jid = ctl.execute('SELECT id FROM jobs WHERE job_key = ?', (f'SOURCE_REFRESH:{pid}',)).fetchone()[0]
    scheduler.set_enabled(ctl, admin, jid, True, clock[0])

    def refresh_job():
        outcome = scheduler.run_job(ctl, data, lay.root, jid, 'MANUAL', now_real=tick(), now_business=clock[0], actor=admin)
        result = json.loads(ctl.execute('SELECT result_json FROM job_runs WHERE job_id = ? ORDER BY id DESC', (jid,)).fetchone()[0])
        return outcome, result.get('outcomes', [])
    outcome, details = refresh_job()
    step(steps, 'Harmonogram odświeża wszystkie źródła projektu (kill switch wyłączony świadomie)', wynik=outcome, źródła=details)

    # 5. delivery change -> assembly risk (the manager also publishes approved public facts in the schedule)
    from .demo_e2e import schedule_v2
    demo.write_workbook(lay.root / demo_d.PRIMARY, schedule_v2())
    bom = copy.deepcopy(demo_d.WORKBOOKS['bom'])
    bom['rows'][1][5] = '11.12.2026'
    demo_d.write(lay.root, bom)
    outcome, _ = refresh_job()
    state = connect.project_state(data, entry, store.utc_stamp(clock[0]))['state']
    step(steps, 'Zakupy przesuwają dostawę falownika 004712 na 11.12, kierownik publikuje fakty publiczne — system wykrywa zagrożenie montażu', wynik=outcome,
         gotowość_montażu=state[('Readiness', 'D-AS-01')]['readiness'])

    # 6. Copilot analysis with a language model under the data policy
    ai = {'provider': 'anthropic', 'model': 'claude-opus-5-5', 'external_enabled': '1', 'monthly_budget': '100', 'max_output_tokens': '800',
          'max_retries': '0'}
    copilot.save_settings(ctl, admin, ai, tick())
    ai_state = ai_service.test_connection(ctl, admin, clock[0])['state']
    ai_policy.set_project_policy(ctl, admin, pid, 'INTERNAL', 'INTERNAL', clock[0])
    ai_policy.set_permission(ctl, admin, pm['id'], 'AI_EXTERNAL', True, clock[0])
    answer, _ = copilot.ask(ctl, data, pm, pid, 'Co blokuje montaż?', tick())
    step(steps, 'Kierownik pyta asystenta (model językowy, polityka danych INTERNAL, odpowiedź ugruntowana)', integracja_ai=ai_state,
         dostawca=answer.provider, odpowiedź=answer.lines, uwagi=answer.notes[1:])

    # 7. a message from the mail provider (Graph simulator, read-only)
    control.set_authorized_senders(ctl, admin, pid, [CLIENT])
    mailcenter.save_settings(ctl, admin, {'provider': 'graph', 'mailbox': MAILBOX, 'enabled': '1', 'retention_days': '90',
                                          'trusted_authserv_id': 'mx.example.com'}, tick())  # PF-003: IT-attested ingress (simulated)
    sync = mailcenter.sync(ctl, clock[0])
    key = ctl.execute("SELECT message_key FROM mail_messages WHERE provider_id = 'M1'").fetchone()[0]
    row = ctl.execute('SELECT project_id, assignment, trust FROM mail_messages WHERE message_key = ?', (key,)).fetchone()
    step(steps, 'Wiadomość klienta z dostawcy poczty (Graph, tylko odczyt)', synchronizacja={k: sync[k] for k in ('outcome', 'new', 'duplicates')},
         przypisanie=list(row[:2]), zaufanie_nadawcy=row[2])

    # 8-9. draft and PM approval
    case = mailcenter.draft(data, ctl, pm, key, tick())
    step(steps, 'Szkic odpowiedzi z zatwierdzonych faktów publicznych (sprawa CLIENT_REPLY)', sprawa=case,
         odbiorcy=approvals.details(ctl, case)['current']['proposal']['recipients'])
    c = approvals.details(ctl, case)
    approvals.decide(ctl, data, pm, case, 'APPROVE', version=c['version'], binding_hash=c['current']['binding_hash'], now=tick())
    step(steps, 'Kierownik zatwierdza szkic', stan=approvals.details(ctl, case)['state'])

    # 10. nothing was sent
    graph_methods = sorted({m for m, host, path in sims.seen if host == 'graph.microsoft.com'})
    step(steps, 'Nic nie zostało wysłane', powiadomienia_wysłane=data.execute("SELECT count(*) FROM notifications WHERE status <> 'PLANNED'").fetchone()[0],
         send_enabled=approvals.details(ctl, case)['current']['proposal']['operation']['send_enabled'], metody_graph=graph_methods,
         zapytania_wysyłki=sum('/send' in path for _, _, path in sims.seen))

    # 11. backup (an open session of the manager is in it — the restore must invalidate it)
    auth.new_session(ctl, pm['id'], clock[0], 8)
    backup = ops.backup(lay, 'MANUAL')
    manifest = ops.verify_backup(backup)
    before = counts(ctl, data)
    step(steps, 'Kopia zapasowa obu baz, konfiguracji i plików źródłowych (bez sekretów)', kopia=backup.name, pliki=len(manifest['files']),
         schemat=manifest['schema'], stan=before)

    # 12. restart and restore without duplicates
    ctl.close()
    data.close()
    lay, _ = ops.prepare(home, 'LOCAL')  # restart: no migration, nothing to recover
    ctl, data = auth.connect(lay.auth_db), connect_data(lay.data_db)
    again = (refresh_job()[0], mailcenter.sync(ctl, tick())['new'])
    auth.create_user(ctl, 'po-kopii', 'Konto po kopii', 'Konto-Po-Kopii-2026', 'USER', {})
    ctl.close()
    data.close()
    restored = ops.restore(lay, lay.backups / backup.name)
    ctl, data = auth.connect(lay.auth_db), connect_data(lay.data_db)
    after = counts(ctl, data)
    step(steps, 'Restart i odtworzenie kopii bez duplikatów', po_restarcie={'odświeżenie': again[0], 'nowe_wiadomości': again[1]},
         stan_po_odtworzeniu=after, zgodny_z_kopią=after == before,
         konto_po_kopii_istnieje=ctl.execute("SELECT count(*) FROM users WHERE username = 'po-kopii'").fetchone()[0] == 1,
         sesje_unieważnione=restored['sessions_invalidated'])

    # --- negative scenarios --------------------------------------------------------------------------------------
    uid = dict(ctl.execute('SELECT username, id FROM users').fetchall())
    pm = {'id': uid['kierownik-d'], 'username': 'kierownik-d', 'system_role': 'USER'}
    entry = next(e for e in control.registry(ctl) if e['project_id'] == pid)
    sims.faults['item'] = 403
    r = source_io.refresh(ctl, data, lay.root, connect.source(ctl, 'DEMO-D:documents'), demo_d.AS_OF, tick(), entry['workflow'], entry)
    sections = {s['key']: s['state'] for s in integrations.overview(ctl, data, _Cfg(lay.home), clock[0])}
    step(negative, 'Cofnięcie dostępu do źródła SharePoint', odczyt=f"{r['outcome']} ({r['error_code']})", integration_center=sections['sharepoint'],
         model_projektu=connect.project_state(data, entry, store.utc_stamp(clock[0]))['status'])
    sims.faults.clear()

    copilot.save_settings(ctl, admin, {**ai, 'external_enabled': '0'}, tick())
    answer, _ = copilot.ask(ctl, data, pm, pid, 'Co blokuje montaż?', tick())
    step(negative, 'Wyłączenie dostawcy AI', dostawca=answer.provider, oznaczenie=answer.notes[0])

    copilot.save_settings(ctl, admin, {**ai, 'monthly_budget': '1', 'max_output_tokens': '1200'}, tick())
    ai_service.test_connection(ctl, admin, clock[0])
    answer, _ = copilot.ask(ctl, data, pm, pid, 'Co blokuje montaż?', tick())
    step(negative, 'Przekroczenie budżetu tokenów', dostawca=answer.provider, oznaczenie=answer.notes[0])

    sims.pages[GRAPH_BASE + '?$deltatoken=t1'] = {'value': [Simulators.mail('M2', 'obcy@example.org', '[DEMO-D] status', 'Proszę o dane projektu.')],
                                                  '@odata.deltaLink': GRAPH_BASE + '?$deltatoken=t2'}
    sims.auth['M2'] = AUTH_PASS.replace('example.com', 'example.org')
    mailcenter.sync(ctl, tick())
    key2 = ctl.execute("SELECT message_key FROM mail_messages WHERE provider_id = 'M2'").fetchone()[0]
    try:
        mailcenter.draft(data, ctl, pm, key2, tick())
        refused = 'szkic utworzony (BŁĄD)'
    except mailcenter.MailError as exc:
        refused = f'odmowa: {exc}'
    except PermissionError:
        refused = 'odmowa: wiadomość nieprzypisana do projektu (widzi ją tylko osoba z MAIL_TRIAGE) — szkic odpowiedzi niemożliwy'
    step(negative, 'Nieautoryzowany nadawca', przypisanie=ctl.execute('SELECT assignment FROM mail_messages WHERE message_key = ?', (key2,)).fetchone()[0],
         szkic=refused)

    mark = data.execute('SELECT coalesce(max(id), 0) FROM change_events').fetchone()[0]
    docs = copy.deepcopy(demo_d.WORKBOOKS['docs'])
    docs['rows'][0][2:4] = ['C', 'Zatwierdzony']
    docs['rows'][0][5] = '2026-11-28'
    demo_d.write(workdir / 'docs-c', docs)
    sims.documents, sims.etag = (workdir / 'docs-c' / docs['path']).read_bytes(), 2
    r = source_io.refresh(ctl, data, lay.root, connect.source(ctl, 'DEMO-D:documents'), demo_d.AS_OF, tick(), entry['workflow'], entry)
    events = [f'{t} {k}' for t, k in data.execute('SELECT event_type, entity_key FROM change_events WHERE project_id = ? AND id > ? ORDER BY id',
                                                  (pid, mark))]
    step(negative, 'Zmiana rewizji dokumentacji (E-001 → C) w SharePoint', odczyt=r['outcome'], zdarzenia=events)

    scheduler.set_enabled(ctl, admin, jid, True, clock[0])
    lease = clock[0] + timedelta(minutes=5)
    ctl.execute("UPDATE jobs SET status = 'RUNNING', lease_until = ? WHERE id = ?", (store.utc_stamp(lease), jid))
    ctl.execute("INSERT INTO job_runs (job_id, execution_key, run_key, trigger, started_at, outcome) VALUES (?, 'awaria', 'awaria#1', 'SCHEDULE', ?, 'RUNNING')",
                (jid, store.utc_stamp(clock[0])))
    recovered = scheduler.recover_abandoned(ctl, lease + timedelta(minutes=30))
    clock[0] = lease + timedelta(minutes=30)
    outcome, _ = refresh_job()
    step(negative, 'Awaria harmonogramu (przebieg porzucony przez proces)', odzyskane=recovered,
         przebieg=ctl.execute("SELECT outcome FROM job_runs WHERE run_key = 'awaria#1'").fetchone()[0], kolejny_przebieg=outcome)

    lay.lock.write_text('999999', encoding='utf-8')  # stale lock of a dead process
    ops.mark_running(lay)
    try:
        ops.mark_running(lay)
        second = 'uruchomiona (BŁĄD)'
    except ops.OpsError as exc:
        second = str(exc)
    lay.lock.unlink()
    step(negative, 'Restart aplikacji', nieaktualna_blokada='zignorowana (proces nie żyje)', druga_instancja=second)

    before = counts(ctl, data)
    ctl.close()
    data.close()
    second_backup = ops.backup(lay, 'MANUAL')

    def crash(item):
        if item == 'projects':
            raise KeyboardInterrupt('symulowana awaria zasilania')
    try:
        ops.restore(lay, second_backup, hook=crash)
    except KeyboardInterrupt:
        pass
    journal = lay.journal.exists()
    lay, _ = ops.prepare(home, 'LOCAL')
    ctl, data = auth.connect(lay.auth_db), connect_data(lay.data_db)
    step(negative, 'Odtworzenie kopii przerwane w trakcie zamiany', dziennik_po_awarii=journal, dokończone_przy_starcie=not lay.journal.exists(),
         stan_zgodny_z_kopią=counts(ctl, data) == before)
    ctl.close()
    data.close()
    return steps, negative


class _Cfg:
    def __init__(self, home):
        self.home, self.scheduler_thread, self.bind_host, self.mode = home, False, '127.0.0.1', 'LOCAL'


def markdown(steps: list[dict], negative: list[dict]) -> str:
    out = ['# DEMO-E — scenariusz pilotażowy (Sprint 08)', '',
           'Dane syntetyczne, środowisko LOCAL (127.0.0.1). Model językowy i Microsoft Graph to symulatory w procesie podłączone do prawdziwych '
           'adapterów — bez sieci, płatnych zapytań i danych firmowych. Nic nie jest wysyłane.', '', '## Pilotaż', '']
    for title, items in (('Pilotaż', steps), ('Scenariusze negatywne', negative)):
        if title != 'Pilotaż':
            out += ['', f'## {title}', '']
        for s in items:
            out.append(f"### {s['step']}. {s['title']}")
            for k, v in s.items():
                if k not in ('step', 'title'):
                    out.append(f'- **{k}**: {json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v}')
            out.append('')
    return '\n'.join(out).rstrip() + '\n'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='DEMO-E pilot scenario (synthetic, LOCAL, nothing is sent)')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    with tempfile.TemporaryDirectory(prefix='demo-e-', ignore_cleanup_errors=True) as tmp:
        steps, negative = run(Path(tmp))
    for s in steps + negative:
        print(f"{s['step']:>2}. {s['title']}")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(markdown(steps, negative), encoding='utf-8', newline='\n')
        print(f'Raport: {args.report}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

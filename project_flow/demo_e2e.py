"""Sprint 06 / ETAP F — DEMO-D end to end (synthetic, offline, nothing is sent).

Continues the DEMO-D project (demo_d.build, steps 1-10: project, users, roles, four mapped workbooks, relations, one
project view, dashboard) through: a new document revision with a handoff, an approved internal rule, the handoff
confirmation case and its in-app confirmation, readiness change, a delivery change and the cross-source risk, the
Copilot explanation with evidence, a synthetic client question, a reply draft from public facts, correction and
approval, invalidation by a relevant data change, re-approval — and proof that nothing was sent.

Run: python -m project_flow.demo_e2e [--report docs/examples/DEMO-D-end-to-end.md]
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

from . import approvals, automate, automation_runtime, connect, control, copilot, demo, demo_d, mailcenter, maintenance, store
from .store import connect as connect_data
from .web import auth

CLIENT = 'klient-l2@example.com'


def schedule_v2() -> dict:
    """Electrical design done, handoff of E-001 to automation, two approved public facts for the client."""
    data = copy.deepcopy(demo_d.SCHEDULE)
    for row in data['Tasks']:
        if row[1] == 'D-EL-01':
            row[5] = 'DONE'
        if row[1] in ('D-AS-01', 'D-CO-01'):
            row[8:12] = ['Montaż szaf S1/S2' if row[1] == 'D-AS-01' else 'Rozruch linii', row[5], row[6], 'YES']
    # contract v2: a handoff's document must be in the same workbook — the schedule hands over the RESULT of D-EL-01
    data['Handoffs'] = [['H-D1', 'D-EL-01', 'Elektryka', 'Automatyka', None, '2026-12-04', None, None, None, None]]
    return data


def run(workdir: Path) -> list[dict]:
    root = workdir / 'root'
    (root / 'projects').mkdir(parents=True, exist_ok=True)
    ctl = auth.connect(workdir / 'control.sqlite')
    data = connect_data(workdir / 'data.sqlite')
    try:
        control.ensure_defaults(ctl, 'Organizacja demonstracyjna')
        control.install_registry(workdir / 'control.sqlite', root)
        return scenario(root, ctl, data)
    finally:
        ctl.close()
        data.close()


def scenario(root: Path, ctl, data, start=demo_d.START) -> list[dict]:
    steps: list[dict] = []
    clock = [start + timedelta(hours=2)]
    marks = {'change_events': 0, 'notifications': 0}
    base = demo_d.build(root, ctl, data, start=start, stop_after=10)
    for t in marks:
        marks[t] = data.execute(f'SELECT coalesce(max(id), 0) FROM {t}').fetchone()[0]
    uid = dict(ctl.execute('SELECT username, id FROM users').fetchall())
    who = {u: {'id': uid[u], 'username': u, 'system_role': 'USER'} for u in demo_d.PEOPLE}
    admin = demo_d.ADMIN
    pid = demo_d.PROJECT

    def tick() -> object:
        clock[0] += timedelta(minutes=5)
        return clock[0]

    def entry() -> dict:
        return next(e for e in control.registry(ctl) if e['project_id'] == pid)

    def fresh(table, columns):
        rows = data.execute(f'SELECT id, {columns} FROM {table} WHERE project_id = ? AND id > ? ORDER BY id', (pid, marks[table])).fetchall()
        if rows:
            marks[table] = rows[-1][0]
        return [tuple(r[1:]) for r in rows]

    def step(title, **details):
        events = [f'{t} {k}' for t, k in fresh('change_events', 'event_type, entity_key')]
        notes = sorted({f'{r}: {e}' for r, e in fresh('notifications', 'recipient_role, event_type')})
        steps.append({'step': len(steps) + 1, 'title': title, 'events': events, 'notifications': notes, **details})

    def state():
        return connect.project_state(data, entry(), store.utc_stamp(clock[0]))['state']

    # 1. project with four workbooks (DEMO-D steps 1-10) + client address + approved internal rule
    control.set_authorized_senders(ctl, admin, pid, [CLIENT])
    rule_key, version = automate.save(ctl, admin, {'name': 'Gotowe przekazanie → odbiorca', 'project_id': pid, 'event_type': 'HANDOFF_READY',
                                                   'conditions': [], 'departments': [], 'recipients': ['receivers'], 'priority': 'HIGH',
                                                   'action': 'INTERNAL_NOTIFICATION'})
    automate.set_status(ctl, admin, rule_key, version, 'APPROVED')
    activation = automation_runtime.request_activation(ctl, data, admin, rule_key, version, pid, tick())
    case = approvals.details(ctl, activation)
    approvals.decide(ctl, data, who['kierownik-d'], activation, 'APPROVE', version=case['version'], binding_hash=case['current']['binding_hash'],
                     now=tick())
    automation_runtime.set_settings(ctl, admin, False, 50, 100, clock[0])
    step('Administrator tworzy projekt z czterema Excelami (DEMO-D kroki 1–10), adres klienta i regułę zatwierdzoną przez kierownika',
         base_steps=len(base), rule=f'{rule_key} v{version}', activation=activation)

    # 2-3. new revision + handoff -> the rule creates an internal notification
    now = tick()
    demo.write_workbook(root / demo_d.PRIMARY, schedule_v2())
    store.ingest_project(data, root, pid, demo_d.AS_OF, now)
    docs = copy.deepcopy(demo_d.WORKBOOKS['docs'])
    docs['rows'][0][2:4] = ['B', 'Zatwierdzony']
    docs['rows'][0][5] = '2026-11-28'
    demo_d.write(root, docs)
    e = entry()
    connect.ingest(data, root, connect.source(ctl, 'DEMO-D:documents'), demo_d.AS_OF, now, e['workflow'], e)
    connect.detect_consolidated(data, e, now)
    step('Elektryk publikuje nową rewizję E-001 B i kończy projekt elektryczny', handoff=state()[('HandoffState', 'H-D1')]['status'])
    run = automation_runtime.process(ctl, data, tick())
    step('Reguła tworzy wewnętrzne powiadomienie', created=run['created'])

    # 4-6. confirmation case, confirmation in the application, readiness
    maintenance.run_once(ctl, data, clock[0], {pid})
    key = ctl.execute("SELECT case_key FROM approval_cases WHERE case_type = 'DOCUMENT_HANDOFF' AND state = 'PENDING_REVIEW' AND project_id = ?",
                      (pid,)).fetchone()[0]
    step('Automatyk otrzymuje sprawę do potwierdzenia', case=key, approvers=approvals.details(ctl, key)['approver_roles'])
    before = state()[('Readiness', 'D-AU-01')]['readiness']
    c = approvals.details(ctl, key)
    approvals.decide(ctl, data, who['automatyk-d'], key, 'APPROVE', version=c['version'], binding_hash=c['current']['binding_hash'], now=tick())
    step('Automatyk potwierdza odbiór (Centrum zatwierdzania, /approvals/' + key + ')', handoff=state()[('HandoffState', 'H-D1')]['status'])
    step('Zadanie automatyki zmienia gotowość', task='D-AU-01', before=before, after=state()[('Readiness', 'D-AU-01')]['readiness'])

    # 7-8. delivery change -> risk for the assembly
    now = tick()
    bom = copy.deepcopy(demo_d.WORKBOOKS['bom'])
    bom['rows'][1][5] = '11.12.2026'
    demo_d.write(root, bom)
    e = entry()
    connect.ingest(data, root, connect.source(ctl, 'DEMO-D:materials'), demo_d.AS_OF, now, e['workflow'], e)
    step('Zakupy zmieniają termin dostawy falownika 004712 na 11.12')
    step('System wykrywa zagrożenie dla montażu', readiness=state()[('Readiness', 'D-AS-01')]['readiness'])

    # 9-10. the manager asks the assistant
    answer, ctx = copilot.ask(ctl, data, who['kierownik-d'], pid, 'Co blokuje montaż?', clock[0])
    step('Kierownik pyta asystenta: „Co blokuje montaż?”', intent=answer.intent, provider=answer.provider)
    step('Asystent odpowiada z dowodami', answer=[line for line in answer.lines if 'D-AS-01' in line or '004712' in line][:3],
         evidence=[f"{e['id']} {e['kind']} {e['key']} ← {e['source_id']}" for e in (ctx.evidence[i] for i in answer.evidence_ids)][:6])

    # 11-15. synthetic client question, draft, correction and approval, invalidation, re-approval
    mailcenter.receive(ctl, {'message_key': 'SYN-L2-001', 'sender': CLIENT, 'subject': '[DEMO-D] status', 'language': 'pl',
                             # simulated Authentication-Results of the mock receiving server (ETAP E; complete since PF-003)
                             'auth': 'mx.example.com; spf=pass smtp.mailfrom=example.com; dkim=pass header.d=example.com; dmarc=pass header.from=example.com',
                             'body': 'Dzień dobry, jaki jest status montażu i rozruchu?'}, tick())
    step('Syntetyczny klient pyta o status projektu', assignment=ctl.execute("SELECT project_id, assignment FROM mail_messages WHERE message_key = 'SYN-L2-001'").fetchone())
    reply = mailcenter.draft(data, ctl, who['kierownik-d'], 'SYN-L2-001', clock[0])
    step('System przygotowuje szkic odpowiedzi z zatwierdzonych faktów publicznych', case=reply,
         recipients=approvals.details(ctl, reply)['current']['proposal']['recipients'])
    pm = who['kierownik-d']
    c = approvals.details(ctl, reply)
    approvals.edit(ctl, data, pm, reply, version=c['version'], title=c['current']['proposal']['title'],
                   body=c['current']['proposal']['body'] + '\n\nZ poważaniem,\nKierownik projektu L2', rationale=c['current']['rationale'], now=tick())
    for action in ('SUBMIT', 'APPROVE'):
        c = approvals.details(ctl, reply)
        approvals.decide(ctl, data, pm, reply, action, version=c['version'], binding_hash=c['current']['binding_hash'], now=clock[0])
    step('Kierownik poprawia i zatwierdza szkic', state=approvals.details(ctl, reply)['state'], version=approvals.details(ctl, reply)['version'])
    now = tick()
    changed = schedule_v2()
    for row in changed['Tasks']:
        if row[1] == 'D-AS-01':
            row[5] = row[9] = 'IN_PROGRESS'  # public status follows the internal status (contract)
    demo.write_workbook(root / demo_d.PRIMARY, changed)
    store.ingest_project(data, root, pid, demo_d.AS_OF, now)
    connect.detect_consolidated(data, entry(), now)
    approvals.revalidate(ctl, data, tick())
    c = approvals.details(ctl, reply)
    step('Zmiana istotnych danych (status montażu, także publiczny) unieważnia zatwierdzenie', state=c['state'],
         reason=next(h['reason'] for h in reversed(c['history']) if h['to_state'] == 'INVALIDATED'))
    approvals.edit(ctl, data, pm, reply, version=c['version'], title=c['current']['proposal']['title'], body=c['current']['proposal']['body'],
                   rationale=c['current']['rationale'], now=tick())
    for action in ('SUBMIT', 'APPROVE'):
        c = approvals.details(ctl, reply)
        approvals.decide(ctl, data, pm, reply, action, version=c['version'], binding_hash=c['current']['binding_hash'], now=clock[0])
    c = approvals.details(ctl, reply)
    step('Ponowna akceptacja nowej wersji na aktualnych danych', state=c['state'], version=c['version'],
         evidence=[f"{e['key']}.{e['field']}={e['value']}" for e in c['current']['evidence'] if e['field'] == 'public_status'])

    # 16. nothing was sent
    sent = data.execute("SELECT count(*) FROM notifications WHERE status <> 'PLANNED'").fetchone()[0]
    step('Żadna wiadomość nie została wysłana', notifications_planned=data.execute('SELECT count(*) FROM notifications').fetchone()[0],
         notifications_sent=sent, reply_operation=json.dumps(c['current']['proposal']['operation'], ensure_ascii=False))
    return steps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='DEMO-D end to end (synthetic, offline, nothing is sent)')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    with tempfile.TemporaryDirectory(prefix='demo-e2e-') as tmp:
        steps = run(Path(tmp))
    for s in steps:
        print(f"{s['step']:>2}. {s['title']}")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        text = demo_d.markdown(steps).replace('# DEMO-D — scenariusz wieloźródłowy (Sprint 05)', '# DEMO-D — scenariusz end-to-end (Sprint 06/07)')
        args.report.write_text(text + '\n', encoding='utf-8', newline='\n')
        print(f'Raport: {args.report}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

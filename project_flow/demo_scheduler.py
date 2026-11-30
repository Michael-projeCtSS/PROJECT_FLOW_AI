"""Sprint 07 / ETAP C5 — local scheduler demo (synthetic, offline, nothing is sent).

Run: python -m project_flow.demo_scheduler [--report docs/examples/DEMO-D-harmonogram.md]
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import approvals, automate, automation_runtime, control, copilot, demo, demo_d, demo_e2e, scheduler, store
from .store import connect as connect_data
from .web import auth

T0 = datetime(2026, 11, 28, 11, 0, tzinfo=timezone.utc)  # real (scheduling) clock of the demo


def run(workdir: Path) -> list[dict]:
    root = workdir / 'root'
    (root / 'projects').mkdir(parents=True, exist_ok=True)
    paths = (workdir / 'control.sqlite', workdir / 'data.sqlite')
    ctl, data = auth.connect(paths[0]), connect_data(paths[1])
    control.ensure_defaults(ctl, 'Organizacja demonstracyjna')
    control.install_registry(paths[0], root)
    steps: list[dict] = []
    pid, admin = demo_d.PROJECT, demo_d.ADMIN

    def step(title, **details):
        steps.append({'step': len(steps) + 1, 'title': title, **details})

    def counts(c, d):
        return {'job_runs': c.execute('SELECT count(*) FROM job_runs').fetchone()[0], 'cases': c.execute('SELECT count(*) FROM approval_cases').fetchone()[0],
                'events': d.execute('SELECT count(*) FROM change_events').fetchone()[0], 'notifications': d.execute('SELECT count(*) FROM notifications').fetchone()[0]}

    try:
        demo_d.build(root, ctl, data, stop_after=10)
        who = {u: {'id': i, 'username': u, 'system_role': 'USER'} for u, i in ctl.execute('SELECT username, id FROM users')}
        key, version = automate.save(ctl, admin, {'name': 'Gotowe przekazanie → decyzja kierownika', 'project_id': pid, 'event_type': 'HANDOFF_READY',
                                                  'conditions': [], 'departments': [], 'recipients': ['PROJECT_MANAGER'], 'priority': 'NORMAL',
                                                  'action': 'REVIEW_CASE'})
        automate.set_status(ctl, admin, key, version, 'APPROVED')
        case = automation_runtime.request_activation(ctl, data, admin, key, version, pid, T0)
        c = approvals.details(ctl, case)
        approvals.decide(ctl, data, who['kierownik-d'], case, 'APPROVE', version=c['version'], binding_hash=c['current']['binding_hash'], now=T0)
        automation_runtime.set_settings(ctl, admin, False, 50, 100, T0)
        scheduler.ensure_default_jobs(ctl, T0)
        scheduler.set_settings(ctl, admin, False, 20, T0)
        ids = dict(ctl.execute('SELECT job_key, id FROM jobs'))
        for job in (f'SOURCE_REFRESH:{pid}', 'AUTOMATION_PROCESSING', 'APPROVAL_MAINTENANCE', f'DAILY_BRIEFING:{pid}:manager'):
            scheduler.set_enabled(ctl, admin, ids[job], True, T0)
        step('Administrator włącza odświeżanie źródeł DEMO-D, przetwarzanie reguł, utrzymanie spraw i raport kierownika (07:00)',
             enabled=[j['job_key'] for j in scheduler.jobs(ctl) if j['enabled']], disabled=sum(1 for j in scheduler.jobs(ctl) if not j['enabled']))

        demo.write_workbook(root / demo_d.PRIMARY, demo_e2e.schedule_v2())
        step('Zmienia się Excel: projekt elektryczny ukończony, przekazanie H-D1 do Automatyki')
        t1 = T0 + timedelta(minutes=6)
        report = scheduler.tick(ctl, data, root, now_real=t1, now_business=t1)
        step('Scheduler wykrywa zmianę (odświeżanie co 5 min)', ran=report['ran'],
             refresh=ctl.execute("SELECT result_json FROM job_runs r JOIN jobs j ON j.id = r.job_id WHERE j.job_type = 'SOURCE_REFRESH'").fetchone()[0])
        step('Powstaje zdarzenie', events=[f'{t} {k}' for t, k in data.execute("SELECT event_type, entity_key FROM change_events WHERE event_type IN "
                                                                               "('HANDOFF_READY', 'TASK_STATUS_CHANGED') AND created_at >= ?", (store.utc_stamp(t1),))])
        step('Automate i utrzymanie tworzą sprawy', cases=[f'{t}: {o}' for t, o in ctl.execute(
            "SELECT case_type, origin FROM approval_cases WHERE case_type IN ('PROJECT_DECISION', 'DOCUMENT_HANDOFF') ORDER BY id")])
        hkey = ctl.execute("SELECT case_key FROM approval_cases WHERE case_type = 'DOCUMENT_HANDOFF' AND state = 'PENDING_REVIEW'").fetchone()[0]
        c = approvals.details(ctl, hkey)
        approvals.decide(ctl, data, who['automatyk-d'], hkey, 'APPROVE', version=c['version'], binding_hash=c['current']['binding_hash'], now=t1)
        step('Automatyk zatwierdza przekazanie', case=hkey, state=approvals.details(ctl, hkey)['state'])
        entry = next(e for e in control.registry(ctl) if e['project_id'] == pid)
        readiness = __import__('project_flow.connect', fromlist=['x']).project_state(data, entry, store.utc_stamp(t1))['state'][('Readiness', 'D-AU-01')]
        step('Zmienia się gotowość zadania automatyki', task='D-AU-01', readiness=readiness['readiness'])
        answer, ctx = copilot.ask(ctl, data, who['kierownik-d'], pid, 'Co zmieniło się od ostatniej aktualizacji?', t1)
        step('Copilot przedstawia aktualną sytuację', intent=answer.intent, lines=len(answer.lines), evidence=len(answer.evidence_ids))
        t2 = scheduler.next_run('DAILY', {'time': '07:00'}, t1)
        report = scheduler.tick(ctl, data, root, now_real=t2, now_business=t2)
        step('Scheduler przygotowuje raport kierownika o 07:00 (Europe/Warsaw)', at_utc=store.utc_stamp(t2), ran=report['ran'],
             reports=[f"{r['report_type']} {r['generated_at']}" for r in scheduler.generated(ctl, pid)])
        before = counts(ctl, data)
        ctl.close()
        data.close()
        ctl, data = auth.connect(paths[0]), connect_data(paths[1])  # restart of the application
        report = scheduler.tick(ctl, data, root, now_real=t2, now_business=t2)
        step('Restart aplikacji nie duplikuje wykonanych operacji', ran=report['ran'], before=before, after=counts(ctl, data))
    finally:
        ctl.close()
        data.close()
    return steps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Local scheduler demo (synthetic, offline, nothing is sent)')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    with tempfile.TemporaryDirectory(prefix='demo-scheduler-') as tmp:
        steps = run(Path(tmp))
    for s in steps:
        print(f"{s['step']:>2}. {s['title']}")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        text = demo_d.markdown(steps).replace('# DEMO-D — scenariusz wieloźródłowy (Sprint 05)', '# DEMO-D — lokalny harmonogram (Sprint 07)')
        args.report.write_text(text + '\n', encoding='utf-8', newline='\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

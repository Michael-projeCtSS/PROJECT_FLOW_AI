"""Sprint 07 / Automate Activation: approved internal rules executed under kill switch, consent checks, dedup, limits,
conflict resolution, failure handling and a durable execution log. Nothing is ever sent."""
import ast
import json
from datetime import timedelta
from pathlib import Path

import pytest

from test_approvals import NOW, change_document, dbs, head, user, ws  # noqa: F401
from project_flow import approvals, automate, automation_runtime as runtime, reports

RULE = {'name': 'Nowa rewizja do Montażu', 'project_id': 'DEMO-C', 'event_type': 'DOCUMENT_REVISION_APPROVED', 'conditions': [],
        'departments': [], 'recipients': ['ASSEMBLY'], 'priority': 'NORMAL', 'action': 'INTERNAL_NOTIFICATION'}


def activate(ctl, data, form=None, priority='NORMAL'):
    admin = user(ctl, 'admin')
    key, version = automate.save(ctl, admin, {**RULE, **(form or {}), 'priority': priority})
    automate.set_status(ctl, admin, key, version, 'APPROVED')
    case = runtime.request_activation(ctl, data, admin, key, version, 'DEMO-C', NOW)
    v, h, _ = head(ctl, case)
    with pytest.raises(approvals.ApprovalError, match='uprawnień'):  # the technical administrator cannot approve
        approvals.decide(ctl, data, admin, case, 'APPROVE', version=v, binding_hash=h, now=NOW)
    approvals.decide(ctl, data, user(ctl, 'kierownik'), case, 'APPROVE', version=v, binding_hash=h, now=NOW)
    return key, case


def enable(ctl, max_run=50, max_day=100):
    runtime.set_settings(ctl, user(ctl, 'admin'), False, max_run, max_day, NOW)


def notifications_by_rule(data):
    return [json.loads(s)['automation'] for (s,) in data.execute('SELECT source_json FROM notifications') if 'automation' in json.loads(s)]


def test_kill_switch_is_on_by_default_and_activation_needs_the_manager(ws):
    ctl, data = dbs(ws)
    key, case = activate(ctl, data)
    assert 'Podgląd wpływu' in approvals.details(ctl, case)['current']['proposal']['body']
    change_document(ws, 'D', when=NOW + timedelta(minutes=10))
    assert runtime.process(ctl, data, NOW + timedelta(minutes=20))['killed'] is True
    assert notifications_by_rule(data) == []
    enable(ctl)
    report = runtime.process(ctl, data, NOW + timedelta(minutes=20))
    assert report['created'] == 1 and notifications_by_rule(data)[0]['rule_key'] == key
    assert data.execute("SELECT count(*) FROM notifications WHERE status <> 'PLANNED'").fetchone()[0] == 0  # nothing sent
    again = runtime.process(ctl, data, NOW + timedelta(minutes=25))
    assert again['created'] == 0 and again['skipped'] >= 1  # idempotent: dedup by event, rule version, action, recipient


def test_unapproved_rule_cannot_be_activated(ws):
    ctl, data = dbs(ws)
    key, version = automate.save(ctl, user(ctl, 'admin'), RULE)
    with pytest.raises(runtime.ActivationError, match='zatwierdzoną do aktywacji'):
        runtime.request_activation(ctl, data, user(ctl, 'admin'), key, version, 'DEMO-C', NOW)


def test_blocked_rule_and_expired_consent_stop_execution(ws):
    ctl, data = dbs(ws)
    key, _ = activate(ctl, data)
    enable(ctl)
    runtime.set_block(ctl, user(ctl, 'admin'), key, True, NOW)
    change_document(ws, 'D', when=NOW + timedelta(minutes=10))
    assert runtime.process(ctl, data, NOW + timedelta(minutes=20))['created'] == 0
    runtime.set_block(ctl, user(ctl, 'admin'), key, False, NOW)
    assert runtime.active_rules(ctl, data, 'DEMO-C', NOW + timedelta(days=runtime.ACTIVATION_DAYS + 1)) == []


def test_conflicting_rules_resolved_by_priority_and_limits_apply(ws):
    ctl, data = dbs(ws)
    low, _ = activate(ctl, data, priority='NORMAL')
    high, _ = activate(ctl, data, {'name': 'Ważniejsza reguła'}, priority='HIGH')
    wide, _ = activate(ctl, data, {'name': 'Do dwóch ról', 'recipients': ['PURCHASING', 'WAREHOUSE']})
    enable(ctl, max_run=2)
    change_document(ws, 'D', when=NOW + timedelta(minutes=10))
    report = runtime.process(ctl, data, NOW + timedelta(minutes=20))
    outcomes = {(r['rule_key'], r['recipient']): r['outcome'] for r in runtime.runs(data)}
    assert outcomes[(high, 'ASSEMBLY')] == 'CREATED' and outcomes[(low, 'ASSEMBLY')] == 'SUPERSEDED'
    assert report['limited'] == 1 and sorted(outcomes[(wide, r)] for r in ('PURCHASING', 'WAREHOUSE')) == ['CREATED', 'LIMITED']


def test_rule_can_create_a_review_case_and_mark_events_for_reports(ws):
    ctl, data = dbs(ws)
    activate(ctl, data, {'name': 'Do decyzji', 'action': 'REVIEW_CASE', 'recipients': ['PROJECT_MANAGER']})
    activate(ctl, data, {'name': 'Do raportu', 'action': 'REPORT_INCLUDE', 'recipients': []})
    enable(ctl)
    change_document(ws, 'D', when=NOW + timedelta(minutes=10))
    runtime.process(ctl, data, NOW + timedelta(minutes=20))
    cases = ctl.execute("SELECT origin, state FROM approval_cases WHERE case_type = 'PROJECT_DECISION'").fetchall()
    assert len(cases) == 1 and cases[0][0].startswith('rule:') and cases[0][1] == 'PENDING_REVIEW'
    report = reports.build(data, ws['root'], 'DEMO-C', 'daily', NOW + timedelta(minutes=30))
    assert report['automation_highlights'][0]['event_type'] == 'DOCUMENT_REVISION_APPROVED'


def test_failures_are_recorded_and_retried_a_bounded_number_of_times(ws, monkeypatch):
    ctl, data = dbs(ws)
    activate(ctl, data)
    enable(ctl)
    change_document(ws, 'D', when=NOW + timedelta(minutes=10))
    monkeypatch.setattr(runtime, '_execute', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('db busy')))
    for i in range(5):
        runtime.process(ctl, data, NOW + timedelta(minutes=20 + i))
    assert [r['outcome'] for r in runtime.runs(data)].count('FAILED') == runtime.MAX_FAILED_ATTEMPTS
    monkeypatch.undo()
    assert runtime.process(ctl, data, NOW + timedelta(minutes=30))['created'] == 0  # gave up after bounded retries


def test_runtime_has_no_execution_network_or_mail_capabilities():
    tree = ast.parse(Path(runtime.__file__).read_text(encoding='utf-8'))
    imported = {a.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {(n.module or '').split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not imported & {'subprocess', 'os', 'smtplib', 'urllib', 'http', 'socket', 'requests', 'httpx', 'importlib'}
    assert not {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)} & {'eval', 'exec', 'compile'}

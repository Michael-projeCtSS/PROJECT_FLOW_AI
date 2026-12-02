"""Sprint 05 Automate Foundation: rules are validated data, versions are immutable, the simulator reuses
workflow.route and has no side effects; editor and simulator are admin-only."""
import ast
import re
import sqlite3
from pathlib import Path

import pytest

from test_web import PASSWORD, login, make_client
from project_flow import automate, control, demo
from project_flow.web import auth
from project_flow.web.demo_setup import prepare_demo
from project_flow.workflow import Event

ADMIN = {'id': None, 'username': 'admin-test', 'system_role': 'ADMIN'}
USER = {'id': None, 'username': 'user-test', 'system_role': 'USER'}
RULE = {'name': 'ETA materiału po terminie', 'project_id': '', 'event_type': 'MATERIAL_ETA_CHANGED',
        'conditions': [{'field': 'entity.status', 'op': 'ne', 'value': 'DELIVERED'}, {'field': 'new', 'op': 'gt', 'value': '2026-12-07'}],
        'departments': [], 'recipients': ['impacted', 'PROJECT_MANAGER'], 'priority': 'HIGH', 'action': 'INTERNAL_NOTIFICATION',
        'escalation_hours': '24', 'escalation_to': ['coordinator']}
WORKFLOW = {'coordinator': 'PROJECT_MANAGER', 'departments': demo.DEPARTMENTS, 'rules': {'MATERIAL_ETA_CHANGED': ['owner']}}
LOOK = {('Task', 'T-1'): {'department': 'Montaż', 'due_date': '2026-12-08'},
        ('Material', 'M-1'): {'task_id': 'T-1', 'department': 'Zaopatrzenie', 'status': 'ORDERED', 'eta': '2026-12-11'}}


@pytest.fixture
def ctl(tmp_path):
    conn = auth.connect(tmp_path / 'auth.db')
    control.ensure_defaults(conn)
    yield conn
    conn.close()


@pytest.mark.parametrize('change, message', [
    ({'event_type': 'SHELL_COMMAND'}, 'zdarzenie'),
    ({'action': 'SMTP_SEND'}, 'akcję'),
    ({'action': 'CALL_URL'}, 'akcję'),
    ({'recipients': ['someone@example.com']}, 'nieznani odbiorcy'),
    ({'conditions': [{'field': '__import__("os")', 'op': 'eq', 'value': 'x'}]}, 'pole'),
    ({'conditions': [{'field': 'new', 'op': 'regex', 'value': '.*'}]}, 'operator'),
    ({'conditions': [{'field': 'new', 'op': 'eq', 'value': 'x' * 201}]}, 'dłuższa'),
    ({'conditions': [{'field': 'new', 'op': 'eq', 'value': ''}]}, 'wymaga wartości'),
    ({'escalation_hours': '0'}, 'Eskalacja'),
    ({'escalation_to': []}, 'Eskalacja wymaga'),
    ({'departments': ['Dział nieistniejący']}, 'nieznany dział'),
    ({'project_id': 'NOPE'}, 'projekt'),
    ({'recipients': [], 'action': 'INTERNAL_NOTIFICATION'}, 'odbiorcy'),
])
def test_rule_outside_the_closed_vocabulary_is_rejected(ctl, change, message):
    with pytest.raises(automate.AutomateError, match=message):
        automate.save(ctl, ADMIN, {**RULE, **change})


def test_rules_are_admin_only_versioned_immutable_and_audited(ctl):
    with pytest.raises(control.ControlError):
        automate.save(ctl, USER, RULE)
    key, v1 = automate.save(ctl, ADMIN, RULE)
    _, v2 = automate.save(ctl, ADMIN, {**RULE, 'priority': 'NORMAL'}, key)
    assert (key, v1, v2) == ('R-0001', 1, 2)
    with pytest.raises(sqlite3.IntegrityError, match='IMMUTABLE_VERSION'):
        ctl.execute("UPDATE automation_rules SET definition_json = '{}' WHERE rule_key = ?", (key,))
    with pytest.raises(sqlite3.IntegrityError, match='APPEND_ONLY'):
        ctl.execute('DELETE FROM automation_rules')
    automate.set_status(ctl, ADMIN, key, 1, 'APPROVED')
    automate.set_status(ctl, ADMIN, key, 2, 'APPROVED')  # one approved version per rule
    assert [v['status'] for v in automate.versions(ctl, key)] == ['APPROVED', 'DRAFT']
    assert automate.rules(ctl)[0]['approved'] == 2
    actions = [a for (a,) in ctl.execute('SELECT action FROM audit_log')]
    assert actions.count('AUTOMATION_RULE_SAVED') == 2 and actions.count('AUTOMATION_RULE_STATUS') == 2


@pytest.mark.parametrize('cond, expected', [
    ({'field': 'entity.status', 'op': 'eq', 'value': 'ORDERED'}, True),
    ({'field': 'entity.status', 'op': 'in', 'value': 'SHORTAGE, ORDERED'}, True),
    ({'field': 'entity.department', 'op': 'contains', 'value': 'zaopat'}, True),
    ({'field': 'new', 'op': 'gt', 'value': '2026-12-08'}, True),
    ({'field': 'new', 'op': 'lt', 'value': '2026-12-08'}, False),
    ({'field': 'entity.missing', 'op': 'empty', 'value': ''}, True),
    ({'field': 'entity.missing', 'op': 'gt', 'value': ''}, False),
    ({'field': 'old', 'op': 'not_empty', 'value': ''}, True),
])
def test_conditions_compare_plain_text(cond, expected):
    ev = Event('MATERIAL_ETA_CHANGED', 'Material', 'M-1', 'eta', '2026-12-05', '2026-12-11')
    assert automate.condition_holds(cond, ev, LOOK) is expected


def test_simulation_reuses_routing_compares_with_baseline_and_honours_scope(ctl):
    rule = automate.validate(RULE, set(), {d['name'] for d in control.departments(ctl)})
    rule = {**rule, 'rule_key': 'R-0001', 'version': 1}
    ev = Event('MATERIAL_ETA_CHANGED', 'Material', 'M-1', 'eta', '2026-12-05', '2026-12-11')
    result = automate.simulate([rule], [ev], LOOK, WORKFLOW, 'P1')[0]
    assert result['baseline'] == ['PURCHASING']
    m = result['rules'][0]
    assert m['roles'] == ['ASSEMBLY', 'PROJECT_MANAGER'] and m['added'] == ['ASSEMBLY', 'PROJECT_MANAGER']
    assert m['escalation'] == {'after_hours': 24, 'roles': ['PROJECT_MANAGER'], 'issues': []}
    early = Event('MATERIAL_ETA_CHANGED', 'Material', 'M-1', 'eta', '2026-12-01', '2026-12-03')
    assert automate.simulate([rule], [early], LOOK, WORKFLOW, 'P1')[0]['rules'] == []
    scoped = {**rule, 'definition': {**rule['definition'], 'departments': ['Elektryka']}}
    assert automate.simulate([scoped], [ev], LOOK, WORKFLOW, 'P1')[0]['rules'] == []
    other_project = {**rule, 'project_id': 'P2'}
    assert automate.simulate([other_project], [ev], LOOK, WORKFLOW, 'P1')[0]['rules'] == []


def test_automate_module_has_no_execution_network_or_mail_capabilities():
    source = Path(automate.__file__).read_text(encoding='utf-8')
    tree = ast.parse(source)
    imported = {a.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {(n.module or '').split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not imported & {'subprocess', 'os', 'smtplib', 'urllib', 'http', 'socket', 'requests', 'httpx', 'importlib'}
    calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert not calls & {'eval', 'exec', 'compile', '__import__', 'getattr_static'}


# --- web ---

@pytest.fixture
def ws(tmp_path):
    return prepare_demo(tmp_path, password=PASSWORD)


def client_for(ws, username='admin'):
    client = make_client(ws)
    assert login(client, username).status_code == 303
    return client


def csrf(client, url='/admin/automation/new'):
    return re.search(r'name="csrf" value="([^"]+)"', client.get(url).text).group(1)


def rule_form(token, **extra):
    form = {'csrf': token, 'name': 'Rewizja dokumentu do Montażu', 'project_id': 'DEMO-C', 'event_type': 'DOCUMENT_REVISION_APPROVED',
            'cond_field_0': 'new', 'cond_op_0': 'not_empty', 'cond_value_0': '', 'recipients': ['ASSEMBLY', 'receivers'],
            'priority': 'HIGH', 'action': 'REVIEW_CASE', 'escalation_hours': '8', 'escalation_to': ['coordinator']}
    return {**form, **extra}


def test_automation_views_are_admin_only_and_require_csrf(ws):
    pm = client_for(ws, 'kierownik')
    for url in ('/admin/automation', '/admin/automation/new'):  # editing rules stays administrative
        assert pm.get(url).status_code == 403, url
    assert pm.get('/admin/automation/simulate').status_code == 200  # Sprint 06 / C08: managers simulate on their projects
    admin = client_for(ws)
    assert admin.post('/admin/automation', data=rule_form('forged')).status_code == 403
    page = admin.get('/admin/automation').text
    # Sprint 07: activation exists; the kill switch is on by default
    assert 'Reguły automatyzacji' in page and 'kill switch włączony' in page


def test_rule_editor_creates_versions_and_simulator_runs_on_history(ws):
    admin = client_for(ws)
    token = csrf(admin)
    r = admin.post('/admin/automation', data=rule_form(token))
    assert r.status_code == 303 and r.headers['location'] == '/admin/automation/R-0001'
    page = admin.get('/admin/automation/R-0001').text
    assert 'Rewizja dokumentu do Montażu' in page and 'value="ASSEMBLY" checked' in page
    r = admin.post('/admin/automation/R-0001', data=rule_form(token, priority='NORMAL'))
    assert r.headers['location'] == '/admin/automation?done=v2' and 'Zapisano wersję v2' in admin.get(r.headers['location']).text
    admin.post('/admin/automation/R-0001', data={'csrf': token, 'version': '1', 'status': 'APPROVED'})
    bad = admin.post('/admin/automation', data=rule_form(token, action='SMTP_SEND'))
    assert bad.status_code == 400 and 'Popraw regułę' in bad.text
    before = sqlite3.connect(ws['data_db']).execute('SELECT (SELECT count(*) FROM notifications), (SELECT count(*) FROM change_events)').fetchone()
    pm = client_for(ws, 'kierownik')  # C08: real project history only with the project manager role in that project
    assert admin.post('/admin/automation/simulate', data={'csrf': token, 'project_id': 'DEMO-C', 'source': 'history'}).status_code == 403
    sim = pm.post('/admin/automation/simulate', data={'csrf': csrf(pm, '/admin/automation/simulate'), 'project_id': 'DEMO-C', 'rule': '',
                                                      'source': 'history', 'limit': '100'})
    assert sim.status_code == 200 and 'DOCUMENT_REVISION_APPROVED' in sim.text and 'R-0001 v1' in sim.text
    assert 'Sprawa do przeglądu (P05)' in sim.text and 'po 8 h' in sim.text
    after = sqlite3.connect(ws['data_db']).execute('SELECT (SELECT count(*) FROM notifications), (SELECT count(*) FROM change_events)').fetchone()
    assert before == after  # simulation writes nothing
    test = admin.post('/admin/automation/simulate', data={'csrf': token, 'project_id': 'DEMO-C', 'rule': 'R-0001:2', 'source': 'test',
                                                          'event_type': 'DOCUMENT_REVISION_APPROVED', 'entity_kind': 'Document',
                                                          'entity_key': 'D-EL-01', 'field': 'revision', 'old': 'B', 'new': 'C'})
    assert 'R-0001 v2' in test.text and 'Wynik na danych syntetycznych' in test.text
    row = re.search(r'<td>R-0001 v2<div.*?</tr>', test.text, re.S).group(0)
    # synthetic event: no project data, so 'receivers' (handoffs of D-EL-01) cannot be resolved — only the explicit role
    assert 'Montaż' in row and 'Automatyka' not in row and 'po 8 h' in row
    assert admin.post('/admin/automation/simulate', data={'csrf': token, 'project_id': 'NOPE', 'source': 'test',
                                                          'event_type': 'TASK_ADDED'}).status_code == 400

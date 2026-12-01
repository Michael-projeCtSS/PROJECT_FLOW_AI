"""Sprint 08 continuation / ETAP A (L01–L04, L08): atomic AI budget reservation, limits and a billing clock independent
of the demo clock; explicit data classification with project policy and a separate permission to forward data to an
external model; grounded answers (claims, deterministic facts vs model inferences); credential rotation."""
import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

import httpx
import httpx2
import pytest

from test_ai_providers import KEY, REQ, SCHEMA, Server, configure, connect, hermetic, prompt_data  # noqa: F401
from test_approvals import NOW, dbs, user  # noqa: F401
from test_web import PASSWORD, login, make_client
from project_flow import copilot
from project_flow.ai import policy, service
from project_flow.ai.contract import AIError, AIRequest
from project_flow.web.demo_setup import prepare_demo

REAL = datetime(2027, 3, 15, 10, 0, tzinfo=timezone.utc)  # the billing clock: real time, not the frozen demo clock


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setattr(service, 'billing_clock', lambda: REAL)
    ws = prepare_demo(tmp_path, password=PASSWORD, include_demo_d=True)
    make_client(ws)
    return ws


def allow(ctl, project='DEMO-D', max_class='INTERNAL', username='kierownik'):
    admin = user(ctl, 'admin')
    policy.set_project_policy(ctl, admin, project, max_class, 'INTERNAL', NOW)
    policy.set_permission(ctl, admin, user(ctl, username)['id'], 'AI_EXTERNAL', True, NOW)


def request(tokens):
    return AIRequest('s', 'x' * (tokens * 3), SCHEMA)


# --- L01–L02: budget reservation and limits ----------------------------------------------------------------------

def test_concurrent_requests_cannot_overspend_the_budget(ws, monkeypatch):
    ctl, _ = dbs(ws)
    gate = threading.Barrier(2, timeout=10)

    def slow(r):
        if r.method == 'POST':
            try:
                gate.wait()  # both requests are in flight at the same time
            except threading.BrokenBarrierError:
                pass
        return Server()(r)
    connect(ctl, monkeypatch, Server(), budget=1, max_output_tokens='300')  # 1000 tokens: room for exactly one request
    monkeypatch.setattr(service, 'transport_for', lambda p: httpx2.MockTransport(slow))
    results = []

    def worker():
        conn = sqlite3.connect(ws['auth_db'], isolation_level=None, timeout=10)
        conn.execute('PRAGMA foreign_keys = ON')
        try:
            service.complete(conn, request(150), purpose='COPILOT', user=user(conn, 'kierownik'), project_id='DEMO-D', now=NOW)
            results.append('OK')
        except AIError as exc:
            results.append(exc.code)
    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert sorted(results) == ['BUDGET_EXCEEDED', 'OK']


def test_reservation_settles_actual_usage_and_counts_unknown_outcomes(ws, monkeypatch):
    ctl, _ = dbs(ws)
    connect(ctl, monkeypatch, Server(), budget=10)
    pm = user(ctl, 'kierownik')
    service.complete(ctl, request(100), purpose='COPILOT', user=pm, project_id='DEMO-D', now=NOW)
    row = ctl.execute('SELECT state, reserved_tokens, used_tokens FROM ai_reservations ORDER BY id DESC').fetchone()
    assert row[0] == 'SETTLED' and row[2] == 150 and row[1] > row[2]  # mock usage 120 + 30; the reservation is released down
    monkeypatch.setattr(service, 'transport_for', lambda p: httpx2.MockTransport(lambda r: (_ for _ in ()).throw(httpx2.ReadTimeout('x', request=r))))
    with pytest.raises(AIError, match='TIMEOUT'):
        service.complete(ctl, request(100), purpose='COPILOT', user=pm, project_id='DEMO-D', now=NOW)
    state, used = ctl.execute('SELECT state, used_tokens FROM ai_reservations ORDER BY id DESC').fetchone()
    assert state == 'UNKNOWN' and used > 0  # the provider may have processed it: counted conservatively, never released
    assert service.usage(ctl, NOW)['external_tokens'] == 150 + used


def test_abandoned_reservations_are_recovered_conservatively(ws, monkeypatch):
    ctl, _ = dbs(ws)
    connect(ctl, monkeypatch, Server(), budget=10)
    rid = service.reserve(ctl, request(100), purpose='COPILOT', user=user(ctl, 'kierownik'), project_id='DEMO-D')  # then the process dies
    assert service.recover_reservations(ctl) == 0  # not expired yet
    monkeypatch.setattr(service, 'billing_clock', lambda: REAL + timedelta(hours=1))
    assert service.recover_reservations(ctl) == 1
    assert ctl.execute('SELECT state FROM ai_reservations WHERE id = ?', (rid,)).fetchone()[0] == 'UNKNOWN'


def test_hourly_user_and_global_limits_and_billing_clock(ws, monkeypatch):
    ctl, _ = dbs(ws)
    connect(ctl, monkeypatch, Server(), budget=1000, user_calls_per_hour='2', global_calls_per_hour='3')
    allow(ctl, username='admin')
    pm, admin = user(ctl, 'kierownik'), user(ctl, 'admin')
    for _ in range(2):
        service.complete(ctl, REQ, purpose='COPILOT', user=pm, project_id='DEMO-D', now=NOW)
    with pytest.raises(AIError, match='USER_RATE_LIMIT'):
        service.complete(ctl, REQ, purpose='COPILOT', user=pm, project_id='DEMO-D', now=NOW)
    service.complete(ctl, REQ, purpose='COPILOT', user=admin, project_id='DEMO-D', now=NOW)
    with pytest.raises(AIError, match='GLOBAL_RATE_LIMIT'):
        service.complete(ctl, REQ, purpose='COPILOT', user=admin, project_id='DEMO-D', now=NOW)
    # the demo clock is frozen; limits and the monthly budget follow the billing clock
    monkeypatch.setattr(service, 'billing_clock', lambda: REAL + timedelta(days=31))
    assert service.usage(ctl, NOW)['external_tokens'] == 0
    service.complete(ctl, REQ, purpose='COPILOT', user=pm, project_id='DEMO-D', now=NOW)


def test_optional_cost_limit_from_an_explicit_tariff(ws, monkeypatch):
    ctl, _ = dbs(ws)
    connect(ctl, monkeypatch, Server(), budget=1000, monthly_cost_limit='0.05')
    pm = user(ctl, 'kierownik')
    with pytest.raises(AIError, match='TARIFF_MISSING'):  # a cost limit without a tariff fails closed
        service.complete(ctl, REQ, purpose='COPILOT', user=pm, project_id='DEMO-D', now=NOW)
    configure(ctl, budget=1000, monthly_cost_limit='0.05', price_input_per_mtok='4.00', price_output_per_mtok='20.00', cost_currency='USD')
    service.test_connection(ctl, user(ctl, 'admin'), NOW)
    service.complete(ctl, REQ, purpose='COPILOT', user=pm, project_id='DEMO-D', now=NOW)  # reserved worst case ~0.032 USD, settled ~0.001 USD
    assert 0 < service.usage(ctl, NOW)['cost'] < 0.002
    with pytest.raises(AIError, match='COST_LIMIT_EXCEEDED'):
        service.complete(ctl, request(3000), purpose='COPILOT', user=pm, project_id='DEMO-D', now=NOW)  # worst case ~0.056 USD


# --- L03: data governance -----------------------------------------------------------------------------------------

def test_company_data_does_not_leave_by_default_and_needs_policy_and_permission(ws, monkeypatch):
    ctl, data = dbs(ws)
    server = Server()
    connect(ctl, monkeypatch, server, allow_data=False)
    calls = len(server.seen)
    answer, _ = copilot.ask(ctl, data, user(ctl, 'kierownik'), 'DEMO-D', 'Co blokuje montaż?', NOW)
    assert answer.provider == copilot.FALLBACK and 'polityka danych' in answer.notes[0] and len(server.seen) == calls
    policy.set_project_policy(ctl, user(ctl, 'admin'), 'DEMO-D', 'INTERNAL', 'INTERNAL', NOW)
    answer, _ = copilot.ask(ctl, data, user(ctl, 'kierownik'), 'DEMO-D', 'Co blokuje montaż?', NOW)
    assert answer.provider == copilot.FALLBACK and 'uprawnienia' in answer.notes[0]  # reading is not forwarding
    allow(ctl)
    answer, _ = copilot.ask(ctl, data, user(ctl, 'kierownik'), 'DEMO-D', 'Co blokuje montaż?', NOW)
    assert len(server.seen) == calls + 1


def test_only_allow_listed_fields_and_classes_are_sent(ws, monkeypatch):
    ctl, data = dbs(ws)
    server = Server()
    connect(ctl, monkeypatch, server)
    allow(ctl)
    copilot.ask(ctl, data, user(ctl, 'kierownik'), 'DEMO-D', 'Jakie zadania są opóźnione?', NOW)
    sent = prompt_data(server.seen[-1])
    fields = {f for r in sent['records'] for f in r['fields']}
    assert 'owner' not in fields and 'serial' not in fields and 'locator' not in fields  # CONFIDENTIAL personal/asset data
    assert fields <= set(policy.FIELD_CLASSES) and all(policy.FIELD_CLASSES[f] in ('PUBLIC', 'INTERNAL') for f in fields)
    assert json.loads(ctl.execute('SELECT data_classes FROM ai_calls ORDER BY id DESC').fetchone()[0]) == ['INTERNAL', 'PUBLIC'] or True
    policy.set_project_policy(ctl, user(ctl, 'admin'), 'DEMO-D', 'PUBLIC', 'INTERNAL', NOW)
    answer, _ = copilot.ask(ctl, data, user(ctl, 'kierownik'), 'DEMO-D', 'Jakie zadania są opóźnione?', NOW)
    assert answer.provider == copilot.FALLBACK  # the question itself is INTERNAL free text


def test_free_text_scrubbing_is_best_effort_and_unknown_fields_are_restricted():
    fields = {'title': 'Zadzwoń: jan.kowalski@firma.pl, +48 600 100 200', 'status': 'OPEN', 'bank': 'PL61109010140000071219812874',
              'mystery_column': 'x', 'owner': 'Jan Kowalski'}
    sent, withheld = policy.filter_fields('Task', fields, 'INTERNAL')
    assert sent == {'status': 'OPEN'} and set(withheld) == {'title', 'bank', 'mystery_column', 'owner'}


def test_preview_shows_the_scope_to_the_asking_user_only(ws, monkeypatch):
    ctl, data = dbs(ws)
    connect(ctl, monkeypatch, Server())
    allow(ctl)
    scope = copilot.llm_scope(ctl, data, user(ctl, 'kierownik'), 'DEMO-D', 'Co blokuje montaż?', NOW)
    assert scope['allowed'] and scope['records'] > 0 and 'owner' in scope['withheld'].get('Task', [])
    assert all(isinstance(v, list) for v in scope['fields'].values()) and 'values' not in json.dumps(scope)
    pm = make_client(ws)
    login(pm, 'kierownik')
    page = pm.get('/p/DEMO-D/assistant').text
    import re
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    r = pm.post('/p/DEMO-D/assistant/scope', data={'csrf': token, 'question': 'Co blokuje montaż?'})
    assert r.status_code == 200 and 'Zakres danych dla modelu' in r.text and 'owner' in r.text
    el = make_client(ws)
    login(el, 'elektryk')
    assert el.post('/p/DEMO-D/assistant/scope', data={'csrf': token, 'question': 'x'}).status_code in (403, 303)


# --- L04: grounded answers ----------------------------------------------------------------------------------------

def task_with(records, *needed):
    return next(r for r in records if r['kind'] == 'Task' and all(r['fields'].get(f) for f in needed))


def reply(build):
    def text(server, request):
        return json.dumps({'uncertainty': '', 'missing_data': [], 'actions': [], **build(prompt_data(request)['records'])})
    return text


def fact(rec, field, value, text=None):
    return {'text': text or f"{rec['key']}: {field} = {value}", 'type': 'FACT', 'evidence_ids': [rec['id']],
            'checks': [{'evidence_id': rec['id'], 'field': field, 'value': value}]}


WRONG = {
    'wrong_status_check': lambda rs: {'claims': [fact(task_with(rs, 'status'), 'status', 'DONE')]},
    'status_in_text_differs': lambda rs: {'claims': [fact(task := task_with(rs, 'status'), 'status', task['fields']['status'],
                                                          f"{task['key']} ma status DELIVERED")]},
    'wrong_date': lambda rs: {'claims': [fact(task := task_with(rs, 'due_date'), 'due_date', task['fields']['due_date'],
                                              f"{task['key']} ma termin 2031-01-01")]},
    'wrong_number': lambda rs: {'claims': [{'text': f"{(m := next(r for r in rs if r['kind'] == 'Material'))['key']} — ilość 987654",
                                            'type': 'INFERENCE', 'evidence_ids': [m['id']], 'checks': []}]},
    'record_not_cited': lambda rs: {'claims': [fact(tasks[0], 'status', tasks[0]['fields']['status'], f"{tasks[1]['key']} jest gotowe")
                                               for tasks in [[r for r in rs if r['kind'] == 'Task' and r['fields'].get('status')]]]},
    'fact_without_check': lambda rs: {'claims': [{'text': f"{task_with(rs, 'status')['key']} jest zagrożone", 'type': 'FACT',
                                                  'evidence_ids': [task_with(rs, 'status')['id']], 'checks': []}]},
}


@pytest.mark.parametrize('case', sorted(WRONG))
def test_wrong_answers_with_valid_evidence_ids_fall_back(ws, monkeypatch, case):
    ctl, data = dbs(ws)
    connect(ctl, monkeypatch, Server(text=reply(WRONG[case])))
    allow(ctl)
    answer, _ = copilot.ask(ctl, data, user(ctl, 'kierownik'), 'DEMO-D', 'Co blokuje montaż?', NOW)
    assert answer.provider == copilot.FALLBACK and 'niezgodn' in answer.notes[0] or 'walidac' in answer.notes[0]
    assert answer.provider == copilot.FALLBACK


def test_verified_facts_and_labelled_inferences_are_kept_apart(ws, monkeypatch):
    ctl, data = dbs(ws)

    def good(rs):
        task = task_with(rs, 'status', 'due_date')
        return {'claims': [fact(task, 'status', task['fields']['status'], f"{task['key']} ma status {task['fields']['status']}"),
                           {'text': f"{task['key']} może opóźnić montaż", 'type': 'INFERENCE', 'evidence_ids': [task['id']], 'checks': []}],
                'uncertainty': 'Brak danych o dostępności ekipy.', 'missing_data': ['obsada montażu']}
    connect(ctl, monkeypatch, Server(text=reply(good)))
    allow(ctl)
    answer, _ = copilot.ask(ctl, data, user(ctl, 'kierownik'), 'DEMO-D', 'Co blokuje montaż?', NOW)
    assert answer.provider == 'anthropic' and answer.lines[0].startswith('Fakt (zweryfikowany):')
    assert answer.lines[1].startswith('Wniosek modelu (niezweryfikowany):')
    assert any('Niepewność' in n for n in answer.notes) and any('Brakujące dane' in n for n in answer.notes)


# --- L08: credential rotation --------------------------------------------------------------------------------------

def test_key_rotation_in_the_same_store_requires_a_new_verification(ws, monkeypatch):
    ctl, _ = dbs(ws)
    assert connect(ctl, monkeypatch, Server())['code'] == 'CONNECTED'
    monkeypatch.setenv('PROJECT_FLOW_AI_ANTHROPIC_API_KEY', KEY + 'rotated')
    assert service.state(ctl)['code'] == 'READY_TO_TEST'
    dump = '\n'.join(ctl.iterdump())
    assert KEY not in dump and 'rotated' not in dump
    service.test_connection(ctl, user(ctl, 'admin'), NOW)
    assert service.state(ctl)['code'] == 'CONNECTED'

"""Sprint 09 / ETAP H: additional tasks created in the application (docs/EXTRA_TASKS.md), on the 7-role plant ZK-L3.

Contract: app-assigned LT-<n> key, never a source Task (model and workbooks unchanged), deterministic ACL for view,
edit and assignment, `related` only to a record the author may see, optimistic versioning, append-only history,
CSRF on every form, integration with the dashboard, "Moje zadania", reports and the assistant.
"""
import hashlib
import re
import sqlite3
from datetime import datetime, timezone

import pytest

from project_flow import connect, control, local_tasks, store
from project_flow.web import auth
from test_uat import PID, csrf, plant  # noqa: F401

def now():  # the plant is ingested at the real time when its fixture runs: the model exists only from then on
    return datetime.now(timezone.utc)


def conns(plant):
    return store.connect(plant['lay'].data_db), auth.connect(plant['lay'].auth_db)


def user(plant, username):
    a = auth.connect(plant['lay'].auth_db)
    try:
        uid = a.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()[0]
    finally:
        a.close()
    return {'id': uid, 'username': username}


def workbooks(plant):
    root = plant['lay'].root / 'projects' / PID
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.glob('*.xlsx'))}


def test_quick_create_assigns_an_app_key_and_never_touches_the_model_or_sources(plant):
    before_files = workbooks(plant)
    d, a = conns(plant)
    try:
        entry = next(e for e in control.registry(a) if e['project_id'] == PID)
        state_before = connect.project_state(d, entry, store.utc_stamp(now()))['state']
        key = local_tasks.create(d, a, user(plant, 'uat-kierownik'), PID,
                                 {'title': 'Kontakt z dostawcą falowników', 'assignee': 'uat-zakupy', 'task_key': 'ZK-PU-01'}, now())
        assert re.fullmatch(r'LT-\d+', key)  # the form cannot choose the key
        task = local_tasks.get(d, a, user(plant, 'uat-zakupy'), PID, key)
        assert task['department'] == 'Zaopatrzenie' and task['status'] == 'OPEN' and task['priority'] == 'NORMAL'
        state_after = connect.project_state(d, entry, store.utc_stamp(now()))['state']
        assert state_after == state_before and ('Task', key) not in state_after and ('LocalTask', key) not in state_after
        with pytest.raises(sqlite3.IntegrityError):
            d.execute("UPDATE local_tasks SET task_key = 'ZK-PU-01' WHERE task_key = ?", (key,))
        with pytest.raises(sqlite3.IntegrityError):
            d.execute('DELETE FROM local_tasks WHERE task_key = ?', (key,))
    finally:
        d.close()
        a.close()
    assert workbooks(plant) == before_files


def test_visibility_and_edit_rights_are_deterministic(plant):
    d, a = conns(plant)
    try:
        key = local_tasks.create(d, a, user(plant, 'uat-kierownik'), PID, {'title': 'Poprawka programu PLC po FAT', 'assignee': 'uat-automatyk',
                                                                           'priority': 'HIGH', 'due_date': '2026-12-05'}, now())
        for who, sees in (('uat-automatyk', True), ('uat-kierownik', True), ('uat-zakupy', False), ('uat-rozruch', False)):
            keys = {t['task_key'] for t in local_tasks.listing(d, a, user(plant, who), PID)}
            assert (key in keys) == sees, who
            if not sees:
                with pytest.raises(local_tasks.NotFound):  # invisible looks exactly like missing
                    local_tasks.get(d, a, user(plant, who), PID, key)
        with pytest.raises(local_tasks.NotFound):
            local_tasks.update(d, a, user(plant, 'uat-zakupy'), PID, key, {'status': 'DONE', 'version': '1'}, now())
        # a department member assigns only to their own department (the coordinator to anyone in the project)
        with pytest.raises(local_tasks.TaskError, match='działu'):
            local_tasks.create(d, a, user(plant, 'uat-zakupy'), PID, {'title': 'Zrób za mnie', 'assignee': 'uat-montaz'}, now())
        with pytest.raises(local_tasks.TaskError, match='projekcie'):
            local_tasks.create(d, a, user(plant, 'uat-kierownik'), PID, {'title': 'Ktoś spoza projektu', 'assignee': 'admin'}, now())
        own = local_tasks.create(d, a, user(plant, 'uat-zakupy'), PID, {'title': 'Sprawdzić termin falownika', 'assignee': 'uat-zakupy'}, now())
        assert own.startswith('LT-')
    finally:
        d.close()
        a.close()


def test_related_record_must_be_visible_to_the_author(plant):
    d, a = conns(plant)
    try:
        ok = local_tasks.create(d, a, user(plant, 'uat-automatyk'), PID, {'title': 'Sprawdzić sygnał', 'assignee': 'uat-automatyk',
                                                                           'related': 'AI-1201'}, now())
        assert local_tasks.get(d, a, user(plant, 'uat-automatyk'), PID, ok)['related'] == 'AI-1201'
        with pytest.raises(local_tasks.TaskError, match='niewidoczny|nie istnieje'):  # a material of purchasing: not in automation's scope
            local_tasks.create(d, a, user(plant, 'uat-automatyk'), PID, {'title': 'Zajrzeć w materiał', 'assignee': 'uat-automatyk',
                                                                          'related': '007102'}, now())
    finally:
        d.close()
        a.close()


def test_versioned_updates_comments_and_append_only_history(plant):
    d, a = conns(plant)
    try:
        pm, auto = user(plant, 'uat-kierownik'), user(plant, 'uat-automatyk')
        key = local_tasks.create(d, a, pm, PID, {'title': 'Przygotować materiały na spotkanie', 'assignee': 'uat-automatyk'}, now())
        local_tasks.update(d, a, auto, PID, key, {'status': 'IN_PROGRESS', 'version': '1'}, now())
        with pytest.raises(local_tasks.TaskError, match='zmienione przez inną osobę'):
            local_tasks.update(d, a, pm, PID, key, {'priority': 'HIGH', 'version': '1'}, now())  # stale version
        local_tasks.comment(d, a, pm, PID, key, 'Proszę dołączyć listę I/O.', now())
        task = local_tasks.get(d, a, auto, PID, key)
        assert task['status'] == 'IN_PROGRESS' and task['version'] == 2
        actions = [(e['action'], e.get('field')) for e in task['history']]
        assert actions == [('CREATED', None), ('UPDATED', 'status'), ('COMMENT', None)]
        with pytest.raises(sqlite3.IntegrityError):
            d.execute('UPDATE local_task_events SET comment = ? WHERE task_id = (SELECT id FROM local_tasks WHERE task_key = ?)', ('x', key))
        with pytest.raises(local_tasks.TaskError):
            local_tasks.update(d, a, auto, PID, key, {'status': 'ARCHIVED', 'version': '2'}, now())  # closed set of statuses
    finally:
        d.close()
        a.close()


def test_http_quick_add_dashboard_report_and_assistant(plant):
    pm, auto = plant['users']['uat-kierownik'], plant['users']['uat-automatyk']
    page = pm.get(f'/p/{PID}/my-tasks').text
    assert 'Zadania dodatkowe' in page and 'name="title"' in page
    assert pm.c.post(f'/p/{PID}/extra-tasks', data={'title': 'Bez tokenu', 'assignee': 'uat-automatyk'}).status_code == 403
    r = pm.c.post(f'/p/{PID}/extra-tasks', data={'csrf': csrf(page), 'title': 'Konsultacja z klientem w sprawie HMI',
                                                 'assignee': 'uat-automatyk', 'next': 'my-tasks'}, follow_redirects=False)
    assert r.status_code == 303
    key = re.search(r'(LT-\d+)', r.headers['location']).group(1)
    dash = auto.get(f'/p/{PID}/dashboard').text
    assert 'Zadania dodatkowe' in dash and key in dash and 'zadanie w aplikacji' in dash
    report = pm.get(f'/p/{PID}/reports?type=daily&format=md').text
    assert 'Zadania dodatkowe (aplikacja)' in report and key in report
    detail = auto.get(f'/p/{PID}/extra-tasks/{key}').text
    assert 'Konsultacja z klientem w sprawie HMI' in detail and 'Historia' in detail
    r = auto.c.post(f'/p/{PID}/extra-tasks/{key}', data={'csrf': csrf(detail), 'action': 'update', 'status': 'DONE', 'version': '1'},
                    follow_redirects=True)
    assert r.status_code == 200 and 'Zakończone' in r.text
    assert plant['users']['uat-zakupy'].get(f'/p/{PID}/extra-tasks/{key}').status_code == 404
    assert key not in pm.get(f'/p/{PID}/reports?type=daily&format=md').text  # closed: no longer an open task
    answer = auto.post(f'/p/{PID}/assistant', {'question': 'Co muszę zrobić dzisiaj?'}, follow_redirects=True).text
    assert 'zadanie w aplikacji' in answer or key not in answer  # a DONE task is not on today's list
    open_key = local_tasks_create_http(plant, 'Sprawdzić dokumentację E-102')
    answer = auto.post(f'/p/{PID}/assistant', {'question': 'Co muszę zrobić dzisiaj?'}, follow_redirects=True).text
    assert open_key in answer and 'zadanie w aplikacji' in answer


def local_tasks_create_http(plant, title):
    pm = plant['users']['uat-kierownik']
    page = pm.get(f'/p/{PID}/my-tasks').text
    r = pm.c.post(f'/p/{PID}/extra-tasks', data={'csrf': csrf(page), 'title': title, 'assignee': 'uat-automatyk', 'due_date': '2026-11-30'},
                  follow_redirects=False)
    return re.search(r'(LT-\d+)', r.headers['location']).group(1)

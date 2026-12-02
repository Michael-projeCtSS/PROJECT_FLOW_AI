"""Sprint 12 / ETAP H: situations of an industrial automation project, on the synthetic plant ZK-L3 (seven departments,
seven workbooks) through the real forms: the engineers save their Excel files, the sources are refreshed, and every role
finds in its own views what the change means for it. Conclusions: docs/ENGINEERING_VALIDATION.md. No PLC, SCADA, control
system or customer data; ProjectFlow does not approve the safety of an installation and does not replace tests."""
import copy
import html
import re

import pytest

from project_flow import demo, demo_d, uat_project
from project_flow.web import auth
from test_uat import PID, csrf, plant  # noqa: F401  (module fixture)


def text(page: str) -> str:
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', page)))


def view(plant, user, name):
    r = plant['users'][user].get(f'/p/{PID}/{name}')
    assert r.status_code == 200, (user, name, r.status_code)
    return text(r.text)


def save(plant, key, change):
    """The engineer edits one workbook and saves it; then the sources are refreshed."""
    spec = copy.deepcopy(uat_project.WORKBOOKS[key])
    change(spec)
    demo_d.write(plant['lay'].root, spec)
    return refresh(plant)


def save_schedule(plant, change):
    data = uat_project.schedule(True)
    change(data)
    demo.write_workbook(plant['lay'].root / uat_project.PRIMARY, data)
    return refresh(plant)


def refresh(plant):
    r = plant['admin'].post(f'/admin/projects/{PID}/refresh', {}, page_url=f'/admin/sources?project={PID}')
    assert r.status_code == 200
    return text(r.text)


@pytest.fixture(autouse=True)
def restored(plant):
    """Every scenario starts from the same files."""
    uat_project.write_files(plant['lay'].root, electrical_done=True, doc_revision='B')
    refresh(plant)
    yield


def test_e01_a_sensor_is_changed(plant):
    """Another range and signal of PT-1201: device list (AKPiA), I/O list (automation), change register, document, test."""
    save(plant, 'devices', lambda s: s['rows'].__setitem__(1, ['PT-1201', 'Przetwornik ciśnienia 0–25 bar', 'S11', 'SN-104999']))
    save(plant, 'io', lambda s: s['rows'].__setitem__(2, ['AI-1201', 'PT-1201', 'AI 4–20 mA HART', 'S11', 5, 'K-101']))
    save(plant, 'changes', lambda s: s['rows'].append(['ZM-003', 'PT-1201: zakres 0–25 bar, sygnał HART', 'APPROVED', 'PT-1201', 'ZK-AK-01']))
    cards = view(plant, 'uat-akpia', 'cards')
    assert 'Przetwornik ciśnienia 0–25 bar' in cards and 'AI 4–20 mA HART' in cards and 'T-FAT-02' in cards  # device + signal + test in one place
    assert 'ZM-003' in view(plant, 'uat-kierownik', 'changes')
    auto = view(plant, 'uat-automatyk', 'history') + view(plant, 'uat-automatyk', 'dashboard')
    assert 'AI-1201' in auto  # automation sees the change of its own signal
    tests = plant['users']['uat-rozruch'].get(f'/p/{PID}/tests?device=PT-1201').text
    assert 'T-FAT-02' in tests and '#doc-K-101' in tests  # the test leads to the drawing of the signal
    found = text(plant['users']['uat-akpia'].get('/search?q=PT-1201').text)
    assert 'PT-1201' in found


def test_e02_a_new_revision_of_the_drawings(plant):
    """E-101 gets revision C: the register shows it, the electrical department and the coordinator see the event; the
    handoff of the previous revision is no longer enough (bound to the revision: tests/test_workflow.py W02/W03, E10 here)."""
    def revision(spec):
        spec['rows'][0][2], spec['rows'][0][5] = 'C', '2026-12-01'
    save(plant, 'docs', revision)
    docs = plant['users']['uat-elektryk'].get(f'/p/{PID}/documents').text
    row = re.search(r'<tr id="doc-E-101".*?</tr>', docs, re.S).group(0)
    assert '<td>C</td>' in row and 'Zatwierdzona' in row
    assert 'E-101' in view(plant, 'uat-kierownik', 'history') and 'E-101' in view(plant, 'uat-elektryk', 'history')
    assert 'E-101' in view(plant, 'uat-kierownik', 'notifications') + view(plant, 'uat-kierownik', 'dashboard') + view(plant, 'uat-kierownik', 'history')


def test_e03_the_delivery_of_the_drive_is_late(plant):
    """The date of the delivery moves after the assembly deadline: assembly at risk, FAT/SAT and commissioning listed as
    dependent — only because the dependencies are in the sources; no forecast of days."""
    uat_project.write_files(plant['lay'].root, electrical_done=True, doc_revision='B', eta_falownik='15.12.2026')
    refresh(plant)
    assert 'dostawa po terminie zadania' in view(plant, 'uat-zakupy', 'materials')
    page = plant['users']['uat-montaz'].get(f'/p/{PID}/my-tasks').text
    assert 'data-value="AT_RISK"' in re.search(r'<tr id="task-ZK-AS-01".*?</tr>', page, re.S).group(0)
    impact = view(plant, 'uat-kierownik', 'impact?kind=material&key=007101')
    assert 'ZK-AS-01' in impact and 'ZK-CO-01' in impact and 'nie prognozuje liczby dni' in impact
    assert 'po terminie zadania ZK-AS-01' in impact  # the difference of two dates that are both in the sources
    assert 'ZK-AU-01' not in impact.split('Bezpośrednio zależne', 1)[1]  # the program does not depend on the delivery


def test_e04_the_programmer_finds_everything_in_a_few_steps(plant):
    """Drawings, signals, devices and changes for the PLC program — from the dashboard of the project, one click each."""
    user = plant['users']['uat-automatyk']
    dash = user.get(f'/p/{PID}/dashboard').text
    for target in ('documents', 'cards', 'changes', 'schedule'):
        assert f'href="/p/{PID}/{target}"' in dash, target
        assert user.get(f'/p/{PID}/{target}').status_code == 200
    answer = text(user.post(f'/p/{PID}/assistant', {'question': 'Co blokuje rozpoczęcie programowania PLC?'}, follow_redirects=True).text)
    assert 'ZK-AU-01' in answer and 'ZK-AK-01' in answer  # what the program waits for, with the records
    assert 'DI-1101' in view(plant, 'uat-automatyk', 'cards') or 'DI-1101' in text(user.get('/search?q=DI-1101').text)


def test_e05_a_factory_test_fails(plant):
    """NOK in the source list: visible as failed for commissioning and the coordinator, linked with the device, counted as a
    risk, followed up by a task of the application — and never shown as an acceptance."""
    save(plant, 'tests', lambda s: s['rows'].__setitem__(0, ['T-FAT-01', 'M-1101', 'FAT', '2026-12-10', 'NOK']))
    for user in ('uat-rozruch', 'uat-kierownik'):
        page = plant['users'][user].get(f'/p/{PID}/tests').text
        row = re.search(r'<tr id="test-T-FAT-01".*?</tr>', page, re.S).group(0)
        assert 'Niezaliczony' in row and '#card-M-1101' in row, user
        assert 'nie jest odbiorem' in text(page)
    stats = text(plant['users']['uat-kierownik'].get('/stats').text)
    assert 'FAT/SAT po planowanym terminie lub niezaliczone' in stats
    co = plant['users']['uat-rozruch']
    r = co.post(f'/p/{PID}/extra-tasks', {'title': 'Poprawić kierunek obrotów M-1101', 'assignee': 'uat-rozruch', 'due_date': '2026-12-20',
                                          'priority': 'HIGH', 'next': 'extra-tasks'}, page_url=f'/p/{PID}/extra-tasks', follow_redirects=True)
    assert r.status_code == 200 and 'Poprawić kierunek obrotów M-1101' in r.text
    task = re.search(rf'/p/{PID}/extra-tasks/(LT-\d+)', r.text).group(1)
    assert 'zadanie w aplikacji' in text(co.get(f'/p/{PID}/extra-tasks/{task}').text)
    status = re.search(r'<tr id="task-ZK-CO-01".*?</tr>', co.get(f'/p/{PID}/my-tasks').text, re.S).group(0)
    assert 'Zakończone' not in status  # a test result never changes the task


def test_e06_additional_work_during_commissioning(plant):
    """A change found on site: an additional task with a person, a date, a project and its history — outside the plan, never
    written to a workbook; another department neither sees nor edits it."""
    co, before = plant['users']['uat-rozruch'], (plant['lay'].root / uat_project.PRIMARY).read_bytes()
    r = co.post('/tasks/new', {'title': 'Dodatkowy czujnik poziomu w studzience', 'project': PID, 'assignee': 'uat-rozruch', 'due_date': '2027-01-10',
                               'next': '/tasks'}, page_url='/tasks', follow_redirects=True)
    key = re.search(r'Dodano zadanie (LT-\d+)', text(r.text)).group(1)
    page = co.get(f'/p/{PID}/extra-tasks/{key}').text
    assert 'Dodatkowy czujnik poziomu' in page and 'value="2027-01-10"' in page and 'uat-rozruch' in page and 'Historia' in text(page)
    assert 'Dodatkowy czujnik poziomu' in text(plant['users']['uat-kierownik'].get(f'/p/{PID}/extra-tasks').text)
    assert plant['users']['uat-zakupy'].get(f'/p/{PID}/extra-tasks/{key}').status_code in (403, 404)
    assert (plant['lay'].root / uat_project.PRIMARY).read_bytes() == before


def test_e07_an_unreadable_workbook_is_never_silently_replaced_by_older_data(plant):
    """The I/O list is replaced by a file that cannot be read: the source is marked with the reason in words, its records are
    not shown as current, the other sources work on — and the last correct state stays in the history."""
    path = plant['lay'].root / uat_project.WORKBOOKS['io']['path']
    path.write_bytes(b'plik w trakcie zapisu')
    refresh(plant)  # first attempt: the file may just be being saved — the last correct state, marked as such
    waiting = view(plant, 'uat-automatyk', 'data-sources') + text(plant['admin'].get(f'/admin/sources?project={PID}').text)
    assert 'odroczona' in waiting and 'ostatni poprawny stan' in waiting and 'AI-1201' in view(plant, 'uat-akpia', 'cards')
    refresh(plant)
    refresh(plant)  # still unreadable: no longer shown as current
    admin = text(plant['admin'].get(f'/admin/sources?project={PID}').text)
    assert 'Źródło niedostępne' in admin and 'Plik jest w trakcie zapisu lub niekompletny' in admin and 'Traceback' not in admin
    sources = view(plant, 'uat-automatyk', 'data-sources')
    assert 'Lista I/O' in sources and ('niedostępne' in sources.lower() or 'błąd' in sources.lower())
    cards = view(plant, 'uat-akpia', 'cards')
    assert 'brak danych' in cards and 'AI-1201' not in cards
    assert 'ZK-AK-01' in view(plant, 'uat-akpia', 'my-tasks')  # the schedule is another source: it works on
    uat_project.write_files(plant['lay'].root, electrical_done=True, doc_revision='B')
    refresh(plant)
    assert 'AI-1201' in view(plant, 'uat-akpia', 'cards')  # recovered


def test_e09_a_revoked_permission_closes_every_view(plant):
    admin, user = plant['admin'], plant['users']['uat-zakupy']
    conn = auth.connect(plant['lay'].auth_db)
    uid = conn.execute("SELECT id FROM users WHERE username = 'uat-zakupy'").fetchone()[0]
    conn.close()
    assert user.get(f'/p/{PID}/materials').status_code == 200
    r = admin.post(f'/admin/users/{uid}', {'action': 'revoke', 'project_id': PID})
    assert r.status_code == 200 and 'Zmieniono dostęp' in r.text
    try:
        for name in ('dashboard', 'project', 'my-tasks', 'schedule', 'documents', 'materials', 'cards', 'tests', 'changes', 'flow', 'impact', 'history',
                     'reports', 'assistant', 'notifications', 'extra-tasks', 'data-sources', 'reminders', 'reports?format=json'):
            assert user.get(f'/p/{PID}/{name}').status_code in (403, 404), name
        for url in ('/home', '/tasks', '/info', '/projects', '/search?q=007101', '/search?q=ZK-', '/approvals'):
            page = user.get(url)
            assert page.status_code == 200 and '007101' not in text(page.text).replace('Szukaj: 007101', '').replace('„007101”', '') and 'ZK-PU-01' not in page.text, url
        assert user.get(f'/api/p/{PID}/flow').status_code in (403, 404)
        assert user.get('/stats').status_code == 403 and user.get(f'/stats/records?metric=overdue&project={PID}').status_code == 403
    finally:
        admin.post(f'/admin/users/{uid}', {'action': 'grant', 'project_id': PID, 'role': 'PURCHASING'})


def test_e10_handed_over_rejected_corrected_and_confirmed_again(plant):
    """The state always follows the CURRENT revision: rejection of B stays a rejection, C asks again, confirming C counts."""
    def handoff(decision=None, revision=None, at=None, reason=None, rev='B'):
        def change(data):
            data['Documents'] = [['D-EL-9', 'Schemat szafy S10', 'Elektryka', rev, 'APPROVED', '2026-11-20', 'EPLAN/L3/S10']]
            data['Handoffs'] = [['H-ZK9', 'ZK-EL-01', 'Elektryka', 'Automatyka', 'D-EL-9', '2026-12-04', decision, revision, at, reason]]
        return change

    def state():
        page = plant['users']['uat-automatyk'].get(f'/p/{PID}/documents').text
        row = re.search(r'<tr id="doc-D-EL-9".*?</tr>', page, re.S)
        return text(row.group(0)) if row else ''
    save_schedule(plant, handoff())
    assert 'Do potwierdzenia' in state() and 'rew. B' in state()
    save_schedule(plant, handoff('REJECTED', 'B', '2026-11-25', 'brak listy zacisków'))
    assert 'Odrzucone' in state() and 'brak listy zacisków' in state()
    save_schedule(plant, handoff('REJECTED', 'B', '2026-11-25', 'brak listy zacisków', rev='C'))
    assert 'Odrzucone' not in state() and 'Do potwierdzenia' in state()  # the decision about B says nothing about C
    save_schedule(plant, handoff('ACCEPTED', 'C', '2026-11-26', None, rev='C'))
    assert 'Potwierdzone' in state()
    save_schedule(plant, handoff('ACCEPTED', 'C', '2026-11-26', None, rev='D'))
    assert 'Potwierdzone' not in state() and 'Do potwierdzenia' in state()


def test_e08_one_engineer_in_three_projects(tmp_path):
    """The dashboard and the task list join three projects, order by urgency, search and switching stay within the ACL."""
    from test_web import PASSWORD, login, make_client
    from project_flow.web.demo_setup import prepare_demo
    ws = prepare_demo(tmp_path, password=PASSWORD, include_demo_d=True)
    conn = auth.connect(ws['auth_db'])
    uid = conn.execute("SELECT id FROM users WHERE username = 'automatyk'").fetchone()[0]
    roles = dict(conn.execute('SELECT project_id, role FROM user_projects WHERE user_id = ?', (uid,)).fetchall())
    for pid in ('DEMO-A', 'DEMO-C', 'DEMO-D'):
        if pid not in roles:
            conn.execute('INSERT INTO user_projects (user_id, project_id, role) VALUES (?, ?, ?)', (uid, pid, 'AUTOMATION_ENGINEERING'))
    conn.commit()
    conn.close()
    client = make_client(ws)
    assert login(client, 'automatyk').status_code == 303
    home = client.get('/home').text
    assert all(f'>{pid}</summary>' in home for pid in ('DEMO-A', 'DEMO-C', 'DEMO-D'))  # three projects: chips, not three rows of links
    tasks = client.get('/tasks').text
    order = re.findall(r'<tbody id="tasks-(\w+)">', tasks)
    assert order == [g for g in ('overdue', 'today', 'week', 'blocked', 'rest', 'closed') if g in order] and order
    due = [d for block in re.findall(r'<tbody id="tasks-(?:overdue|week)">(.*?)</tbody>', tasks, re.S) for d in re.findall(r'\d{4}-\d\d-\d\d', text(block))]
    assert due == sorted(due)
    assert 'DEMO-C' in tasks and 'DEMO-D' in tasks
    assert client.get('/tasks?project=DEMO-D').status_code == 200 and 'href="/p/DEMO-C/dashboard"' not in \
        client.get('/tasks?project=DEMO-D').text.split('class="card task-list"', 1)[1]
    assert client.get('/search?q=D-').status_code == 200

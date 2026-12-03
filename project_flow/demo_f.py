"""Sprint 09 / ETAP K — DEMO-F: a realistic industrial-automation project, run THROUGH THE WEB FORMS of a LOCAL
installation (HTTP, CSRF, sessions), on synthetic data only.

Plant (fictional): "Pompownia wody technologicznej P1" — PLC, HMI panel, control cabinet SZ-01, two variable-frequency
drives, motors, a flowmeter, pressure and temperature transmitters, valves, a remote I/O island; electrical
documentation, PLC/HMI software, assembly, FAT, SAT and commissioning. Seven independent workbooks with DIFFERENT
structures (Polish and English headers, title rows, Polish status words) are connected with the simple Excel Connect.

Scenario: project from the wizard template -> sources with automatic mapping proposals -> documentation update ->
I/O list change -> delayed VFD delivery and its impact on assembly -> additional task for the automation engineer ->
design change -> FAT results -> assistant questions -> client reply draft (approval case, nothing sent) -> weekly
report for the manager. The business clock is fixed, so docs/examples/DEMO-F.md is reproducible (CI compares it).

Run: python -m project_flow.demo_f [--report docs/examples/DEMO-F.md]
"""
from __future__ import annotations

import argparse
import copy
import html
import json
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import demo, demo_d, ops
from .web import auth

PROJECT = 'WTP-P1'
NAME = 'Pompownia wody technologicznej P1 (projekt syntetyczny)'
NOW = datetime(2026, 12, 2, 7, 30, tzinfo=timezone.utc)  # 08:30 Europe/Warsaw
ADMIN_PASSWORD, USER_PASSWORD = 'DemoF-Admin-Haslo-2026', 'DemoF-Uzytkownik-2026'
USERS = {  # username: (display name, department, role) — role accounts, no real people
    'f-kierownik': ('Kierownik projektu P1', 'Kierownictwo projektu', 'PROJECT_MANAGER'),
    'f-elektryk': ('Projektant elektryk P1', 'Elektryka', 'ELECTRICAL_ENGINEERING'),
    'f-automatyk': ('Programista PLC/HMI P1', 'Automatyka', 'AUTOMATION_ENGINEERING'),
    'f-akpia': ('Inżynier AKPiA P1', 'AKPiA', 'INSTRUMENTATION_ENGINEERING'),
    'f-zakupy': ('Kupiec P1', 'Zaopatrzenie', 'PURCHASING'),
    'f-montaz': ('Brygadzista montażu P1', 'Montaż', 'ASSEMBLY'),
    'f-rozruch': ('Inżynier rozruchu P1', 'Rozruch', 'COMMISSIONING'),
}
OPERATOR = 'f-operator'


def accounts() -> dict[str, str]:
    """Every account of the scenario with the password the scenario sets (administrator, seven roles, data operator).
    The login page of the management demo lists them only after checking each one against the account database."""
    return {'admin': ADMIN_PASSWORD, **{u: USER_PASSWORD for u in USERS}, OPERATOR: ADMIN_PASSWORD}


def _task(tid, title, dept, status, due, public=None):
    summary, pstatus, pdue, approved = public or (None, None, None, 'NO')
    return [PROJECT, tid, title, dept, f'Lider: {dept}', status, due, '2026-12-01', summary, pstatus, pdue, approved]


def schedule(electrical_done: bool = False) -> dict:
    return {'Tasks': [
        _task('P1-PM-01', 'Koordynacja projektu pompowni', 'Kierownictwo projektu', 'IN_PROGRESS', None),
        _task('P1-EL-01', 'Schematy szafy SZ-01 i zasilania falowników', 'Elektryka', 'DONE' if electrical_done else 'IN_PROGRESS', '2026-12-04'),
        _task('P1-AK-01', 'Karty aparatury: przepływ, ciśnienie, temperatura', 'AKPiA', 'IN_PROGRESS', '2026-12-05'),
        _task('P1-PU-01', 'Zakup falowników FC-101/FC-102 i aparatury', 'Zaopatrzenie', 'IN_PROGRESS', '2026-12-03'),
        _task('P1-AU-01', 'Program PLC i ekrany HMI pompowni', 'Automatyka', 'TODO', '2026-12-16'),
        _task('P1-AS-01', 'Montaż szafy SZ-01 i okablowanie obiektowe', 'Montaż', 'TODO', '2026-12-10',
              ('Montaż szafy sterowniczej pompowni', 'TODO', '2026-12-10', 'YES')),
        _task('P1-CO-01', 'FAT w zakładzie, SAT i rozruch pompowni', 'Rozruch', 'TODO', '2026-12-22',
              ('Testy i rozruch pompowni', 'TODO', '2026-12-22', 'YES'))],
        'Dependencies': [['P1-AU-01', 'P1-EL-01'], ['P1-AU-01', 'P1-AK-01'], ['P1-AS-01', 'P1-PU-01'], ['P1-AS-01', 'P1-EL-01'],
                         ['P1-CO-01', 'P1-AU-01'], ['P1-CO-01', 'P1-AS-01']],
        'Handoffs': [['H-P1-1', 'P1-EL-01', 'Elektryka', 'Automatyka', None, '2026-12-05', None, None, None, None]]}


BASE = f'projects/{PROJECT}'
WORKBOOKS = {  # seven independent files, deliberately different layouts (the simple mode has to cope with them)
    'devices': {'type': 'Equipment', 'name': 'Lista urządzeń', 'owner': 'AKPiA', 'path': f'{BASE}/lista-urzadzen.xlsx', 'sheet': 'Urządzenia',
                'headers': ['Oznaczenie', 'Nazwa urządzenia', 'Szafa', 'Nr seryjny', 'Lokalizacja'],
                'rows': [['M-101', 'Silnik pompy P-101, 30 kW', 'SZ-01', 'SN-90101', 'hala pomp'], ['M-102', 'Silnik pompy P-102, 30 kW', 'SZ-01', 'SN-90102', 'hala pomp'],
                         ['FC-101', 'Falownik pompy P-101', 'SZ-01', 'SN-80101', 'szafa SZ-01'], ['FC-102', 'Falownik pompy P-102', 'SZ-01', 'SN-80102', 'szafa SZ-01'],
                         ['FT-201', 'Przepływomierz elektromagnetyczny DN150', 'SZ-01', 'SN-70201', 'rurociąg tłoczny'],
                         ['PT-202', 'Przetwornik ciśnienia 0–10 bar', 'SZ-01', 'SN-70202', 'kolektor tłoczny'],
                         ['TT-203', 'Przetwornik temperatury Pt100', 'SZ-01', 'SN-70203', 'kolektor tłoczny'],
                         ['XV-301', 'Zawór odcinający z napędem', 'SZ-01', 'SN-60301', 'zasuwa ssawna'],
                         ['FCV-302', 'Zawór regulacyjny przepływu', 'SZ-01', 'SN-60302', 'rurociąg tłoczny'],
                         ['IO-01', 'Wyspa I/O rozproszonych', 'SZ-01', 'SN-50001', 'szafa SZ-01'],
                         ['HMI-01', 'Panel operatorski HMI', 'SZ-01', 'SN-40001', 'drzwi szafy SZ-01'],
                         ['PLC-01', 'Sterownik PLC (CPU)', 'SZ-01', 'SN-30001', 'szafa SZ-01']]},
    'io': {'type': 'IO List', 'name': 'Lista I/O', 'owner': 'Automatyka', 'path': f'{BASE}/io-list.xlsx', 'sheet': 'Signals',
           'title': ['P1 pumping station — signal list (synthetic)'],
           'headers': ['Signal tag', 'Device', 'Signal type', 'Cabinet', 'Channel', 'Drawing'],
           'rows': [['DI-1011', 'M-101', 'DI', 'SZ-01', 1, 'E-101'], ['DO-1012', 'M-101', 'DO', 'SZ-01', 2, 'E-101'],
                    ['DI-1021', 'M-102', 'DI', 'SZ-01', 3, 'E-101'], ['AO-1101', 'FC-101', 'AO', 'SZ-01', 1, 'E-102'],
                    ['AO-1102', 'FC-102', 'AO', 'SZ-01', 2, 'E-102'], ['AI-2011', 'FT-201', 'AI', 'SZ-01', 1, 'K-201'],
                    ['AI-2021', 'PT-202', 'AI', 'SZ-01', 2, 'K-201'], ['AI-2031', 'TT-203', 'AI', 'SZ-01', 3, 'K-201'],
                    ['DO-3011', 'XV-301', 'DO', 'SZ-01', 4, 'E-102'], ['AO-3021', 'FCV-302', 'AO', 'SZ-01', 3, 'E-102']]},
    'bom': {'type': 'Materials', 'name': 'Lista materiałowa', 'owner': 'Zaopatrzenie', 'path': f'{BASE}/bom.xlsx', 'sheet': 'BOM',
            'title': ['Zestawienie materiałów P1 — stan zamówień'],
            'headers': ['Indeks', 'Opis', 'Zadanie', 'Ilość', 'Status', 'Termin dostawy'],
            'rows': [['009101', 'Falownik 30 kW (FC-101/FC-102)', 'P1-AS-01', 2, 'zamówiony', '04.12.2026'],
                     ['009102', 'Sterownik PLC (CPU) z kartami', 'P1-AS-01', 1, 'dostarczony', '25.11.2026'],
                     ['009103', 'Przepływomierz DN150', 'P1-AS-01', 1, 'zamówiony', '07.12.2026'],
                     ['009104', 'Panel HMI 12"', 'P1-AS-01', 1, 'dostarczony', '28.11.2026']]},
    'docs': {'type': 'Documents', 'name': 'Rejestr dokumentacji', 'owner': 'Elektryka', 'path': f'{BASE}/documents.xlsx', 'sheet': 'Register',
             'headers': ['Document no', 'Title', 'Revision', 'Status', 'Discipline'],
             'rows': [['E-101', 'Schematy zasilania napędów', 'A', 'APPROVED', 'Elektryka'], ['E-102', 'Schematy sterowania szafy SZ-01', 'A', 'DRAFT', 'Elektryka'],
                      ['K-201', 'Karty aparatury pomiarowej', '1', 'APPROVED', 'AKPiA'], ['A-301', 'Opis funkcjonalny programu PLC', '1', 'DRAFT', 'Automatyka']]},
    'tests': {'type': 'Commissioning', 'name': 'Lista testów FAT/SAT', 'owner': 'Rozruch', 'path': f'{BASE}/testy-fat-sat.xlsx', 'sheet': 'Testy',
              'headers': ['Nr testu', 'Urządzenie', 'Rodzaj', 'Planowany termin', 'Wynik', 'Wykonawca', 'Uwagi'],
              'rows': [['T-FAT-01', 'M-101', 'FAT', '2026-12-11', 'oczekuje', '', ''], ['T-FAT-02', 'FC-101', 'FAT', '2026-12-11', 'oczekuje', '', ''],
                       ['T-FAT-03', 'FT-201', 'FAT', '2026-12-12', 'oczekuje', '', ''], ['T-SAT-01', 'XV-301', 'SAT', '2026-12-19', 'oczekuje', '', ''],
                       ['T-SAT-02', 'FCV-302', 'SAT', '2026-12-19', '', '', '']]},
    'changes': {'type': 'Changes', 'name': 'Rejestr zmian', 'owner': 'Kierownictwo projektu', 'path': f'{BASE}/rejestr-zmian.xlsx', 'sheet': 'Zmiany',
                'headers': ['Nr zmiany', 'Opis zmiany', 'Status', 'Urządzenie', 'Zadania'],
                'rows': [['ZM-P1-01', 'Zmiana zakresu pomiaru PT-202 na 0–16 bar', 'APPROVED', 'PT-202', 'P1-AK-01']]},
    # Sprint 11: the project's existing Excel schedule (plan dates) — the Gantt chart is built from it automatically
    'plan': {'type': 'Schedule', 'name': 'Harmonogram Excel (daty planu)', 'owner': 'Kierownictwo projektu', 'path': f'{BASE}/plan-pompowni.xlsx',
             'sheet': 'Plan', 'title': ['Pompownia P1 — harmonogram realizacji (syntetyczny)'],
             'headers': ['Zadanie', 'Nazwa zadania', 'Start', 'Koniec', 'Start rzeczywisty'],
             'rows': [['P1-PM-01', 'Koordynacja projektu', '16.11.2026', '29.01.2027', '16.11.2026'],
                      ['P1-EL-01', 'Schematy SZ-01 i zasilanie falowników', '16.11.2026', '04.12.2026', '16.11.2026'],
                      ['P1-AK-01', 'Karty aparatury', '18.11.2026', '05.12.2026', '19.11.2026'],
                      ['P1-PU-01', 'Zakup falowników i aparatury', '20.11.2026', '03.12.2026', '20.11.2026'],
                      ['P1-AU-01', 'Program PLC i ekrany HMI', '06.12.2026', '16.12.2026', ''],
                      ['P1-AS-01', 'Montaż szafy SZ-01', '05.12.2026', '10.12.2026', ''],
                      ['P1-CO-01', 'FAT, SAT i rozruch', '17.12.2026', '22.12.2026', '']]},
}
RELATIONS = (('Urządzenie → sygnały I/O', 'devices', 'tag', 'io', 'device'), ('Urządzenie → testy FAT/SAT', 'devices', 'tag', 'tests', 'device'),
             ('Urządzenie → zmiany', 'devices', 'tag', 'changes', 'device'))


def write(root: Path, key: str, mutate=None) -> None:
    spec = copy.deepcopy(WORKBOOKS[key])
    if mutate:
        mutate(spec)
    demo_d.write(root, spec)


class Browser:
    def __init__(self, app):
        from fastapi.testclient import TestClient
        self.c = TestClient(app, base_url='http://127.0.0.1')

    def csrf(self, url: str) -> str:
        return re.search(r'name="csrf" value="([^"]+)"', self.c.get(url).text).group(1)

    def login(self, username: str, password: str) -> None:
        r = self.c.post('/login', data={'csrf': self.csrf('/login'), 'username': username, 'password': password}, follow_redirects=False)
        assert r.status_code == 303, r.text[:300]

    def post(self, url: str, data: dict, page: str | None = None, **kw):
        return self.c.post(url, data={'csrf': self.csrf(page or url), **data}, **kw)


def text(page: str) -> str:
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', page)))


def scenario(workdir: Path, home: Path | None = None) -> list[dict]:
    from .web.app import WebConfig, create_app
    lay, _ = ops.prepare(home or workdir / 'home', 'LOCAL')
    root = lay.root
    (root / BASE).mkdir(parents=True, exist_ok=True)
    demo.write_workbook(root / f'{BASE}/harmonogram.xlsx', schedule())
    for key in WORKBOOKS:
        write(root, key)
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=root, mode='LOCAL', home=lay.home, setup_token='demo-f',
                               clock=lambda: NOW))
    steps: list[dict] = []

    def step(title: str, **facts) -> None:
        steps.append({'step': len(steps) + 1, 'title': title, **facts})

    admin = Browser(app)
    admin.c.post('/setup', data={'token': 'demo-f', 'organization': 'Biuro projektowe (syntetyczne)', 'username': 'admin',
                                 'display_name': 'Administrator DEMO-F', 'password': ADMIN_PASSWORD, 'confirm': ADMIN_PASSWORD}, follow_redirects=False)
    admin.login('admin', ADMIN_PASSWORD)
    conn = auth.connect(lay.auth_db)
    depts = dict(conn.execute('SELECT name, id FROM departments').fetchall())
    temporary = {}
    for username, (display, dept, _) in [*USERS.items(), (OPERATOR, ('Operator danych P1', 'Kierownictwo projektu', 'ADMIN'))]:
        page = admin.post('/admin/users', {'username': username, 'display_name': display, 'system_role': 'ADMIN' if username == OPERATOR else 'USER',
                                           'department_id': str(depts[dept])}).text
        temporary[username] = re.search(r'Hasło tymczasowe \(pokazywane jednorazowo\): <code>([^<]+)</code>', page).group(1)
    uid = dict(conn.execute('SELECT username, id FROM users').fetchall())
    conn.close()

    # 1. project from the wizard template, team in the same wizard
    r = admin.post('/admin/projects/wizard', {'step': '1', 'action': 'next', 'template': 'automation', 'project_id': PROJECT, 'name': NAME},
                   page='/admin/projects/wizard?template=automation')
    draft = re.search(r'name="draft_id" value="(\d+)"', r.text).group(1)
    w = lambda data: admin.post('/admin/projects/wizard', {'draft_id': draft, **data}, page='/admin/projects/wizard?template=automation')  # noqa: E731
    w({'step': '2', 'action': 'next', 'customer': 'Zakład wodociągowy (syntetyczny)', 'planned_start': '2026-11-16', 'planned_end': '2027-01-29'})
    team = {f'p_user__{i}': str(uid[u]) for i, u in enumerate(u for u in USERS if u != 'f-kierownik')}
    team.update({f'p_role__{i}': USERS[u][2] for i, u in enumerate(u for u in USERS if u != 'f-kierownik')})
    page = w({'step': '3', 'action': 'next', 'manager_user_id': str(uid['f-kierownik']), **team}).text
    chosen = re.findall(r'name="departments" value="(\d+)" checked', page)
    w({'step': '4', 'action': 'next', 'departments': chosen})
    w({'step': '5', 'action': 'next', 'source_path': f'{BASE}/harmonogram.xlsx'})
    done = w({'step': '6', 'action': 'create'})
    admin.post(f'/admin/projects/{PROJECT}/status', {'status': 'ACTIVE'}, page=f'/admin/projects/{PROJECT}')  # the project is in realisation
    conn = auth.connect(lay.auth_db)
    roles = dict(conn.execute('SELECT u.username, p.role FROM user_projects p JOIN users u ON u.id = p.user_id WHERE p.project_id = ?', (PROJECT,)))
    status = conn.execute('SELECT status FROM projects WHERE project_id = ?', (PROJECT,)).fetchone()[0]
    conn.close()
    step('Projekt z kreatora (szablon „Automatyka przemysłowa”), zespół w tym samym kreatorze',
         utworzono='Utworzono projekt' in done.text, działy=len(chosen), role=dict(sorted(roles.items())), status_projektu=status)

    # data operator designated by the administrator (PF-002), users set their passwords
    admin.post(f"/admin/users/{uid[OPERATOR]}", {'action': 'operator_on', 'project_id': PROJECT})
    operator = Browser(app)
    operator.login(OPERATOR, temporary[OPERATOR])
    operator.post('/account/password', {'current': temporary[OPERATOR], 'new': ADMIN_PASSWORD, 'confirm': ADMIN_PASSWORD}, follow_redirects=False)
    users = {}
    for username in USERS:
        b = Browser(app)
        b.login(username, temporary[username])
        b.post('/account/password', {'current': temporary[username], 'new': USER_PASSWORD, 'confirm': USER_PASSWORD}, page='/account/password',
               follow_redirects=False)
        users[username] = b

    # 2. sources through the simple mode: proposals with confidence, confirmed by the data operator
    proposals, sids = {}, {}
    for key, spec in WORKBOOKS.items():
        r = admin.post('/admin/sources', {'project_id': PROJECT, 'type': spec['type'], 'name': spec['name'], 'owner': spec['owner'], 'path': spec['path'],
                                          'priority': '100', 'location_kind': 'LOCAL', 'refresh_minutes': '0'}, page=f'/admin/sources?project={PROJECT}',
                       follow_redirects=False)
        sids[key] = r.headers['location'].rsplit('/', 1)[1].replace('%3A', ':')
        url = f'/admin/sources/{sids[key]}/import'
        token = operator.csrf(url)
        page = operator.c.post(url, data={'csrf': token, 'step': '3', 'action': 'monitored', 'mode': 'simple'}).text
        levels = re.findall(r'<td><strong>([^<]+)</strong></td>.*?<span class="badge \w+ plain">([^<]+)</span>', page, re.S)
        fields = dict(re.findall(r'name="(field__\d+)"[^>]*>(?:(?!</select>).)*?<option value="([^"]+)" selected', page, re.S))
        key_field = re.search(r'name="key">(?:(?!</select>).)*?<option value="([^"]+)" selected', page, re.S)
        sha = re.search(r'name="sha" value="([^"]+)"', page).group(1)
        proposals[spec['name']] = {html.unescape(h): lvl.split(' —')[0] for h, lvl in levels}
        preview = operator.c.post(url, data={'csrf': token, 'step': '20', 'sha': sha, 'config': '{}', 'key': key_field.group(1) if key_field else '',
                                             'confirm': '1', 'action': 'next', **fields})
        state = {k: html.unescape(v) for k, v in re.findall(r'name="(sha|config)" value="([^"]*)"', preview.text)}
        confirm = operator.c.post(url, data={'csrf': token, 'step': '9', 'action': 'next', **state})
        tok = re.search(r'name="token" value="([^"]+)"', confirm.text).group(1)
        operator.c.post(url, data={'csrf': token, 'step': '10', 'action': 'next', 'token': tok, **state})
    for name, frm, ff, to, tf in RELATIONS:
        admin.post(f'/admin/projects/{PROJECT}/relations', {'name': name, 'cardinality': '1:N', 'from_source': sids[frm], 'from_field': ff,
                                                           'to_source': sids[to], 'to_field': tf}, page=f'/admin/sources?project={PROJECT}')
    refresh = lambda: admin.post(f'/admin/projects/{PROJECT}/refresh', {}, page=f'/admin/sources?project={PROJECT}')  # noqa: E731
    refresh()
    src_page = text(users['f-kierownik'].c.get(f'/p/{PROJECT}/data-sources').text)
    step('Osiem plików Excel o różnych strukturach (w tym harmonogram z datami planu) — tryb prosty Excel Connect (propozycja z pewnością, potwierdzenie operatora danych)',
         propozycje=proposals, źródła_aktualne=src_page.count('Dane aktualne'))

    # 3. documentation update: E-102 approved in revision B
    write(root, 'docs', lambda s: s['rows'][1].__setitem__(slice(2, 4), ['B', 'APPROVED']))
    demo.write_workbook(root / f'{BASE}/harmonogram.xlsx', schedule(electrical_done=True))
    refresh()
    answer = ask(users['f-kierownik'], 'Co zmieniło się w dokumentacji od wczoraj?')
    step('Aktualizacja dokumentacji: E-102 rew. B zatwierdzona, schematy elektryczne zakończone', asystent=answer)

    # 4. I/O list change: a new flow signal and a moved channel
    write(root, 'io', lambda s: (s['rows'].append(['AI-2012', 'FT-201', 'AI', 'SZ-01', 4, 'K-201']), s['rows'][5].__setitem__(4, 5)))
    refresh()
    dash = text(users['f-automatyk'].c.get(f'/p/{PROJECT}/dashboard').text)
    io_panel = dash.split('Zmiany w liście I/O', 1)[1].split('Pokaż wszystko', 1)[0]
    step('Zmiana listy I/O: nowy sygnał AI-2012, zmiana kanału AI-2011 — panel automatyka',
         zmiany=sorted(set(re.findall(r'\b(?:AI|DI|DO|AO)-\d{4}\b', io_panel))))

    # 5. delayed VFD delivery and its impact on assembly
    write(root, 'bom', lambda s: s['rows'][0].__setitem__(5, '14.12.2026'))
    refresh()
    purch = text(users['f-zakupy'].c.get(f'/p/{PROJECT}/dashboard').text)
    assembly = users['f-montaz'].c.get(f'/p/{PROJECT}/my-tasks').text
    row = re.search(r'<tr id="task-P1-AS-01".*?</tr>', assembly, re.S).group(0)
    step('Opóźniona dostawa falownika (ETA 2026-12-14 po terminie montażu 2026-12-10)',
         zakupy_dostawy_zagrożone='009101' in purch.split('Dostawy zagrożone', 1)[1][:600],
         gotowość_montażu=re.search(r'data-value="(\w+)"', row.split('</td>', 3)[3]).group(1),
         montaż_dostępność_materiałów='dostawa po terminie zadania' in text(users['f-montaz'].c.get(f'/p/{PROJECT}/dashboard').text))

    # 6. additional task for the automation engineer (created by the manager, not in any workbook)
    pm = users['f-kierownik']
    r = pm.post(f'/p/{PROJECT}/extra-tasks', {'title': 'Uzgodnić z dostawcą parametry falownika FC-101 dla PLC', 'assignee': 'f-automatyk',
                                              'due_date': '2026-12-04', 'priority': 'HIGH', 'next': 'my-tasks'}, page=f'/p/{PROJECT}/my-tasks',
                follow_redirects=False)
    key = re.search(r'(LT-\d+)', r.headers['location']).group(1)
    auto_dash = text(users['f-automatyk'].c.get(f'/p/{PROJECT}/dashboard').text)
    step('Zadanie dodatkowe dla automatyka (w aplikacji, poza harmonogramem i plikami)', klucz=key,
         na_pulpicie_automatyka=key in auto_dash, w_harmonogramie=key in text(pm.c.get(f'/p/{PROJECT}/project').text))

    # 7. design change: a new proposed change on the flow control valve
    write(root, 'changes', lambda s: s['rows'].append(['ZM-P1-02', 'Zawór FCV-302: zmiana charakterystyki na stałoprocentową', 'PROPOSED', 'FCV-302', 'P1-AU-01']))
    refresh()
    changes = pm.c.get(f'/p/{PROJECT}/changes').text
    row = re.search(r'<tr id="chg-ZM-P1-02".*?</tr>', changes, re.S).group(0)
    step('Zmiana projektowa ZM-P1-02 (PROPOSED) — rejestr zmian: fakty ze źródła i wpływ jako wniosek systemu',
         wpływ=re.findall(r'<span class="badge \w+ plain">([^<]+)</span>', row))

    # 8. FAT results from the commissioning file
    write(root, 'tests', lambda s: (s['rows'][0].__setitem__(slice(4, 7), ['zaliczony', 'Inżynier rozruchu P1', '']),
                                    s['rows'][1].__setitem__(slice(4, 7), ['NOK', 'Inżynier rozruchu P1', 'Błąd kierunku obrotów'])))
    refresh()
    tests = text(users['f-rozruch'].c.get(f'/p/{PROJECT}/tests').text)
    summary = re.search(r'(\d+) zaliczone z (\d+) (\d+) niezaliczone', tests)
    step('Wyniki FAT ze źródła rozruchu (zaliczony, NOK z uwagą) — widok FAT/SAT', zaliczone=f'{summary.group(1)}/{summary.group(2)}',
         niezaliczone=int(summary.group(3)), uwaga_ze_źródła='Błąd kierunku obrotów' in tests)

    # 9. assistant questions
    step('Pytania do asystenta (lokalny, deterministyczny, z dowodami)',
         automatyk_plc=ask(users['f-automatyk'], 'Co blokuje rozpoczęcie programowania PLC?'),
         rozruch_testy=ask(users['f-rozruch'], 'Które testy FAT/SAT są jeszcze otwarte?'),
         automatyk_dzisiaj=ask(users['f-automatyk'], 'Co mam dzisiaj do zrobienia?'))

    # 10. client reply draft: an approval case, nothing sent
    r = pm.post(f'/p/{PROJECT}/assistant/reply-case', {'lang': 'pl'}, page=f'/p/{PROJECT}/assistant', follow_redirects=False)
    case = r.headers.get('location', '')
    case_page = text(pm.c.get(case).text) if case else ''
    step('Szkic odpowiedzi do klienta z faktów publicznych — sprawa do zatwierdzenia, bez wysyłki',
         sprawa=case.rsplit('/', 1)[-1], tylko_fakty_publiczne='Montaż szafy sterowniczej pompowni' in case_page,
         przycisk_wysyłki='Wyślij' in case_page)

    # 11. report for the manager
    report = pm.c.get(f'/p/{PROJECT}/reports?type=weekly&format=md').text
    weekly = ask(pm, 'Przygotuj podsumowanie tygodnia dla kierownika.')
    info = text(pm.c.get(f'/p/{PROJECT}/notifications').text.split('aria-label="Kategorie"', 1)[1].split('</nav>', 1)[0])
    step('Raport tygodniowy i podsumowanie dla kierownika; centrum informacji',
         sekcje_raportu=re.findall(r'^## (.+)$', report, re.M), podsumowanie=weekly[:4],
         centrum_informacji={k: int(v) for v, k in re.findall(r'(\d+) (Wymagane działanie|Zatwierdzenie|Zagrożenie terminowe|Ostrzeżenie|Informacja)', info)})

    # 12. Sprint 11: the automatic Gantt chart from the schedule, the dependencies and the milestones
    gantt = json.loads(html.unescape(re.search(r'<script type="application/json" id="schedule-data">(.*?)</script>',
                                               pm.c.get(f'/p/{PROJECT}/schedule').text, re.S).group(1)))
    step('Harmonogram (wykres Gantta) generowany automatycznie — paski z dat planu, terminy, kamienie milowe, zależności',
         paski=sum(r['k'] == 'bar' for r in gantt['rows']), kamienie_milowe=len(gantt['milestones']), zależności=len(gantt['links']),
         po_terminie=sorted(r['id'] for r in gantt['rows'] if r['c'] == 'late'), zagrożone=sorted(r['id'] for r in gantt['rows'] if r['c'] == 'risk'),
         zakończone_po_aktualizacji=sorted(r['id'] for r in gantt['rows'] if r['c'] == 'done'),
         dostawa_009101=next(m['date'] for m in gantt['milestones'] if m['id'] == '009101'),
         ścieżka_krytyczna=gantt['critical']['tasks'] if gantt['critical']['available'] else gantt['critical']['reason'])

    # 13. Sprint 11: delay impact of the late VFD delivery (facts vs system inferences)
    impact = text(pm.c.get(f'/p/{PROJECT}/impact?kind=material&key=009101').text)
    step('Analiza wpływu opóźnionej dostawy falownika 009101 — bezpośrednio montaż, dalej rozruch',
         bezpośrednio='P1-AS-01' in impact.split('Bezpośrednio zależne', 1)[1].split('Dalsze etapy', 1)[0],
         dalsze_etapy='P1-CO-01' in impact.split('Dalsze etapy', 1)[1] if 'Dalsze etapy' in impact else False,
         porównanie_dat=re.findall(r'ETA [0-9-]+ jest \d+ dni po terminie zadania [A-Z0-9-]+', impact))

    # 14. Sprint 11: manager statistics (every number links to its records)
    stats = text(pm.c.get('/stats').text)
    kpis = dict((k, int(v)) for k, v in re.findall(r'(Projekty w realizacji|Projekty planowane|Projekty zagrożone|Zadania zakończone|Zadania po terminie|Otwarte blokady|Oczekujące decyzje) (\d+)', stats))
    step('Statystyki kierownika — wskaźniki z odnośnikami do rekordów, bez danych fikcyjnych', wskaźniki=kpis,
         zaległe_w_czasie='Brak danych historycznych' not in stats)

    # 15. Sprint 11: the engineer's Pulpit — three questions on one screen, across projects
    home = text(users['f-automatyk'].c.get('/home').text)
    step('Pulpit automatyka: Co mam zrobić? Co mnie blokuje? Co się zmieniło?',
         sekcje=[q for q in ('Co mam zrobić?', 'Co mnie blokuje?', 'Co się zmieniło?') if q in home], zadanie_dodatkowe=key in home)
    return steps


def ask(browser: Browser, question: str) -> list[str]:
    page = browser.post(f'/p/{PROJECT}/assistant', {'question': question}, page=f'/p/{PROJECT}/assistant', follow_redirects=True).text
    last = page.split('id="last"', 1)[1].split('<div class="pf-chat"', 1)[0]  # Sprint 12: the newest answer first, older ones follow
    lines = [text(x).strip() for x in re.findall(r'<p class="pf-pre">(.*?)</p>', last, re.S)]
    return [re.sub(r'\s*\[E\d+(?:, E\d+)*\]', '', x) for x in lines if x][:8]


def markdown(steps: list[dict]) -> str:
    out = ['# DEMO-F — projekt automatyki przemysłowej (Sprint 09)', '',
           f'Projekt **{PROJECT}** — {NAME}. Dane wyłącznie syntetyczne; instalacja LOCAL; wszystkie kroki przez formularze WWW '
           '(HTTP, CSRF, sesje). Zegar biznesowy: 2026-12-02 08:30 (Europe/Warsaw). Nic nie jest wysyłane.', '',
           'Uruchomienie: `python -m project_flow.demo_f --report docs/examples/DEMO-F.md` (CI porównuje raport).', '']
    for s in steps:
        out.append(f"## {s['step']}. {s['title']}")
        for k, v in s.items():
            if k in ('step', 'title'):
                continue
            if isinstance(v, dict):
                out.append(f'- **{k}**:')
                out += [f'  - {a}: {b}' for a, b in v.items()]
            elif isinstance(v, list):
                out.append(f'- **{k}**:')
                out += [f'  - {x}' for x in v] or ['  - —']
            else:
                out.append(f'- **{k}**: {v}')
        out.append('')
    return '\n'.join(out)


def run(workdir: Path) -> list[dict]:
    return scenario(workdir)


MARKER = '.pf-demo'
MARKER_TEXT = 'ProjectFlow AI — katalog demonstracji (dane syntetyczne DEMO-F). Reset usuwa wyłącznie ten katalog.\n'


class DemoError(RuntimeError):
    pass


def is_demo_home(home: Path) -> bool:
    marker = Path(home) / MARKER
    return marker.is_file() and marker.read_text(encoding='utf-8') == MARKER_TEXT


LAUNCHER_LOGS = re.compile(r'(server-console|launcher-server|launcher-demo)\.log(\.1)?')


def _only_launcher_logs(home: Path) -> bool:
    """A directory the launcher has just created for the demo: nothing but its console log (written before the server
    starts). Anything else — a configuration, databases, other logs — is data that must never be overwritten."""
    for entry in home.iterdir():
        if entry.name != 'logs' or not entry.is_dir() or any(not LAUNCHER_LOGS.fullmatch(f.name) for f in entry.iterdir()):
            return False
    return True


def prepare_home(home: Path) -> list[dict]:
    """Sprint 10 / ETAP I: the management demo — DEMO-F built into an ISOLATED directory marked as a demo."""
    home = Path(home)
    if home.exists() and any(home.iterdir()) and not is_demo_home(home) and not _only_launcher_logs(home):
        raise DemoError(f'{home} nie jest pustym katalogiem demonstracji — odmowa (dane lokalne nie mogą zostać nadpisane).')
    home.mkdir(parents=True, exist_ok=True)
    (home / MARKER).write_text(MARKER_TEXT, encoding='utf-8')
    work = Path(tempfile.mkdtemp(prefix='pf-demo-mgmt-'))
    try:
        steps = scenario(work, home=home)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    (home / 'demo-report.md').write_bytes(markdown(steps).encode('utf-8'))
    return steps


def _release_logs(home: Path) -> None:
    """Close this process's log handlers writing into the demo directory (Windows cannot delete open files)."""
    import logging
    root = Path(home).resolve()
    for logger in [logging.getLogger(), *[l for l in logging.root.manager.loggerDict.values() if isinstance(l, logging.Logger)]]:
        for handler in list(logger.handlers):
            target = getattr(handler, 'baseFilename', None)
            if target and Path(target).resolve().is_relative_to(root):
                logger.removeHandler(handler)
                handler.close()


def reset_home(home: Path) -> list[dict]:
    """Delete and rebuild ONLY a directory carrying the demo marker; a running demo or any other directory is refused."""
    home = Path(home)
    if not is_demo_home(home):
        raise DemoError(f'{home} nie jest katalogiem demonstracji (brak znacznika {MARKER}) — reset odrzucony.')
    if (home / 'runtime.json').exists() or ops.running(ops.Layout(home)):
        raise DemoError('Demonstracja działa — zatrzymaj ją przed resetem.')
    _release_logs(home)
    for child in home.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    return prepare_home(home)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description='DEMO-F: industrial automation project through the web forms (synthetic data)')
    p.add_argument('--report', type=Path, default=None)
    p.add_argument('--prepare-home', type=Path, default=None, help='build the management demo into an empty directory')
    p.add_argument('--reset-home', type=Path, default=None, help='rebuild a management demo directory (marker required)')
    args = p.parse_args(argv)
    if args.prepare_home or args.reset_home:
        try:
            steps = prepare_home(args.prepare_home) if args.prepare_home else reset_home(args.reset_home)
        except (DemoError, ops.OpsError) as exc:
            print(f'Błąd: {exc}', file=sys.stderr)
            return 2
        print(f'Demonstracja gotowa ({len(steps)} kroków).')
        return 0
    work = Path(tempfile.mkdtemp(prefix='pf-demo-f-'))
    try:
        steps = run(work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    md = markdown(steps)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_bytes(md.encode('utf-8'))
        print(f'Zapisano {args.report}')
    else:
        sys.stdout.buffer.write(md.encode('utf-8'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

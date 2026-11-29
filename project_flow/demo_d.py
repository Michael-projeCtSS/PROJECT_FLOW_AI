"""DEMO-D (Sprint 05): synthetic multi-source project, end to end and offline.

The administrator sets up the project, users and roles (Control), imports and maps workbooks with different column
layouts (Connect), links them by explicit identifiers and builds one project view; the manager opens the dashboard;
a document revision and a delivery date change become change events, risks and internal (PLANNED) notifications;
one source fails while the others keep working; after recovery a re-import creates no duplicate events.
All names and data are fictional. Nothing is sent; source files are only read.

Run: python -m project_flow.demo_d [--report docs/examples/DEMO-D-scenariusz.md]
"""
from __future__ import annotations

import argparse
import copy
import io
import json
import sqlite3
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from openpyxl import Workbook

from . import connect, control, demo
from .store import connect as connect_data, ingest_project
from .web import auth, data as web_data

PROJECT = 'DEMO-D'
NAME = 'Linia pakowania L2 (projekt syntetyczny)'
AS_OF = date(2026, 11, 28)
START = datetime(2026, 11, 28, 9, 0, tzinfo=timezone.utc)  # before demo.REPORT_NOW, so the web demo shows the end state
ADMIN = {'id': None, 'username': 'demo-admin', 'system_role': 'ADMIN'}
PRIMARY = f'projects/{PROJECT}/harmonogram.xlsx'
DEPARTMENTS = ('Kierownictwo projektu', 'Elektryka', 'Automatyka', 'Zaopatrzenie', 'Magazyn', 'Montaż', 'Rozruch')
PEOPLE = {  # role-based synthetic accounts (no real people)
    'kierownik-d': ('Kierownik projektu L2', 'PROJECT_MANAGER'), 'elektryk-d': ('Projektant elektryk L2', 'ELECTRICAL_ENGINEERING'),
    'automatyk-d': ('Programista PLC L2', 'AUTOMATION_ENGINEERING'), 'zakupy-d': ('Kupiec L2', 'PURCHASING'),
    'magazyn-d': ('Magazynier L2', 'WAREHOUSE'), 'monter-d': ('Brygadzista montażu L2', 'ASSEMBLY'),
    'rozruch-d': ('Inżynier rozruchu L2', 'COMMISSIONING')}


def _task(tid, title, dept, status, due):
    return [PROJECT, tid, title, dept, f'Lider {dept}', status, due, '2026-11-27', None, None, None, 'NO']


SCHEDULE = {'Tasks': [_task('D-PM-01', 'Koordynacja projektu', 'Kierownictwo projektu', 'IN_PROGRESS', None),
                      _task('D-EL-01', 'Projekt elektryczny szaf S1/S2', 'Elektryka', 'IN_PROGRESS', '2026-12-03'),
                      _task('D-PU-01', 'Zakup aparatury', 'Zaopatrzenie', 'IN_PROGRESS', '2026-12-01'),
                      _task('D-WH-01', 'Przyjęcie dostaw', 'Magazyn', 'TODO', '2026-12-04'),
                      _task('D-AU-01', 'Program PLC linii', 'Automatyka', 'TODO', '2026-12-12'),
                      _task('D-AS-01', 'Montaż szaf S1/S2', 'Montaż', 'TODO', '2026-12-08'),
                      _task('D-CO-01', 'Rozruch linii', 'Rozruch', 'TODO', '2026-12-16')],
            'Dependencies': [['D-AU-01', 'D-EL-01'], ['D-WH-01', 'D-PU-01'], ['D-AS-01', 'D-WH-01'], ['D-AS-01', 'D-EL-01'],
                             ['D-CO-01', 'D-AU-01'], ['D-CO-01', 'D-AS-01']]}

# Four mapped workbooks, each with its own layout (PL/EN headers, title rows, leading zeros, local status words).
WORKBOOKS = {
    'io': {'type': 'IO List', 'name': 'Lista I/O', 'owner': 'Automatyka', 'path': f'projects/{PROJECT}/lista-io.xlsx',
           'sheet': 'IO list', 'title': ['L2 packaging line — IO list (synthetic)'], 'blank': True,
           'headers': ['IO Tag', 'Device', 'Signal type', 'Cabinet', 'Channel', 'Schematic'],
           'rows': [['DI-101', 'M-101', 'DI', 'S1', 1, 'E-001'], ['DI-102', 'M-101', 'DI', 'S1', 2, 'E-001'],
                    ['DI-103', 'M-102', 'DI', 'S1', 3, 'E-001'], ['AO-201', 'FV-201', 'AO', 'S2', 1, 'E-002']],
           'config': {'sheet': 'IO list', 'header_row': 3, 'key': 'io_tag', 'columns': {
               'IO Tag': {'field': 'io_tag', 'type': 'text', 'required': True}, 'Device': {'field': 'device', 'type': 'text', 'required': True},
               'Signal type': {'field': 'signal', 'type': 'text'}, 'Cabinet': {'field': 'cabinet', 'type': 'text'},
               'Channel': {'field': 'channel', 'type': 'number'}, 'Schematic': {'field': 'doc_id', 'type': 'text'}}}},
    'docs': {'type': 'Documents', 'name': 'Rejestr dokumentacji', 'owner': 'Elektryka', 'path': f'projects/{PROJECT}/dokumentacja.xlsx',
             'sheet': 'Rejestr', 'headers': ['Nr dokumentu', 'Tytuł', 'Rewizja', 'Status dokumentu', 'Branża', 'Data zatwierdzenia'],
             'rows': [['E-001', 'Schematy szafy S1', 'A', 'Zatwierdzony', 'Elektryka', '2026-11-20'],
                      ['E-002', 'Schematy szafy S2', 'A', 'W opracowaniu', 'Elektryka', None],
                      ['A-001', 'Specyfikacja programu PLC', '1', 'Zatwierdzony', 'Automatyka', '2026-11-21']],
             'config': {'sheet': 'Rejestr', 'header_row': 1, 'key': 'doc_id', 'columns': {
                 'Nr dokumentu': {'field': 'doc_id', 'type': 'text', 'required': True}, 'Tytuł': {'field': 'title', 'type': 'text', 'required': True},
                 'Rewizja': {'field': 'revision', 'type': 'text', 'required': True}, 'Status dokumentu': {'field': 'status', 'type': 'text', 'required': True},
                 'Branża': {'field': 'department', 'type': 'text'}, 'Data zatwierdzenia': {'field': 'approved_at', 'type': 'date'}},
                 'status_map': {'Zatwierdzony': 'APPROVED', 'W opracowaniu': 'DRAFT'}}},
    'bom': {'type': 'Materials', 'name': 'Lista materiałowa', 'owner': 'Zaopatrzenie', 'path': f'projects/{PROJECT}/lista-materialowa.xlsx',
            'sheet': 'BOM', 'title': ['Lista materiałowa L2 — stan zamówień'],
            'headers': ['Indeks', 'Opis', 'Zadanie', 'Ilość', 'Status', 'Termin dostawy'],
            'rows': [['004711', 'Sterownik PLC (CPU)', 'D-AS-01', 2, 'Zamówione', '02.12.2026'],
                     ['004712', 'Falownik 7,5 kW', 'D-AS-01', 4, 'Zamówione', '05.12.2026'],
                     ['004713', 'Kabel sterowniczy 12x1', 'D-AS-01', 500, 'Dostarczone', '25.11.2026']],
            'config': {'sheet': 'BOM', 'header_row': 2, 'key': 'material_id', 'columns': {
                'Indeks': {'field': 'material_id', 'type': 'text', 'required': True}, 'Opis': {'field': 'description', 'type': 'text', 'required': True},
                'Zadanie': {'field': 'task_id', 'type': 'text'}, 'Ilość': {'field': 'quantity', 'type': 'number'},
                'Status': {'field': 'status', 'type': 'text', 'required': True}, 'Termin dostawy': {'field': 'eta', 'type': 'date'}},
                'status_map': {'Zamówione': 'ORDERED', 'Dostarczone': 'DELIVERED', 'Brak': 'SHORTAGE'}}},
    'devices': {'type': 'Equipment', 'name': 'Lista urządzeń', 'owner': 'Automatyka', 'path': f'projects/{PROJECT}/lista-urzadzen.xlsx',
                'sheet': 'Urządzenia', 'headers': ['Oznaczenie', 'Nazwa urządzenia', 'Szafa', 'Nr seryjny'],
                'rows': [['M-101', 'Silnik przenośnika 1', 'S1', '000731'], ['M-102', 'Silnik przenośnika 2', 'S1', '000732'],
                         ['FV-201', 'Zawór regulacyjny', 'S2', '010455']],
                'config': {'sheet': 'Urządzenia', 'header_row': 1, 'key': 'tag', 'columns': {
                    'Oznaczenie': {'field': 'tag', 'type': 'text', 'required': True}, 'Nazwa urządzenia': {'field': 'name', 'type': 'text'},
                    'Szafa': {'field': 'cabinet', 'type': 'text'}, 'Nr seryjny': {'field': 'serial', 'type': 'text'}}}},
}
RELATIONS = ({'name': 'Urządzenie → sygnały I/O', 'from': 'devices', 'from_field': 'tag', 'to': 'io', 'to_field': 'device', 'cardinality': '1:N'},
             {'name': 'Schemat → sygnały I/O', 'from': 'docs', 'from_field': 'doc_id', 'to': 'io', 'to_field': 'doc_id', 'cardinality': '1:N'})


def workbook_bytes(spec: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = spec['sheet']
    if spec.get('title'):
        ws.append(spec['title'])
    if spec.get('blank'):
        ws.append([])
    ws.append(spec['headers'])
    for row in spec['rows']:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return demo._deterministic(buf.getvalue())


def write(root: Path, spec: dict) -> None:
    path = root / spec['path']
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(workbook_bytes(spec))


def build(root: Path, ctl: sqlite3.Connection, data: sqlite3.Connection, people: dict[str, int] | None = None,
          start: datetime = START, stop_after: int | None = None) -> list[dict]:
    """Run the 16 steps. `people` maps existing user ids to roles (web demo); otherwise accounts are created."""
    clock = [start]
    marks = {'change_events': data.execute('SELECT coalesce(max(id), 0) FROM change_events').fetchone()[0],
             'notifications': data.execute('SELECT coalesce(max(id), 0) FROM notifications').fetchone()[0]}
    steps: list[dict] = []
    specs = copy.deepcopy(WORKBOOKS)
    ids: dict[str, str] = {}

    def tick() -> datetime:
        clock[0] += timedelta(minutes=10)
        return clock[0]

    def fresh(table: str, columns: str) -> list[tuple]:
        rows = data.execute(f'SELECT id, {columns} FROM {table} WHERE project_id = ? AND id > ? ORDER BY id',
                            (PROJECT, marks[table])).fetchall()
        if rows:
            marks[table] = rows[-1][0]
        return [tuple(r[1:]) for r in rows]

    def step(title: str, **details) -> None:
        events = [f'{t} {k}' for t, k in fresh('change_events', 'event_type, entity_key')]
        notes = sorted({f'{role}: {etype}' for role, etype in fresh('notifications', 'recipient_role, event_type')})
        steps.append({'step': len(steps) + 1, 'title': title, 'events': events, 'notifications': notes, **details})

    def entry() -> dict:
        return next(e for e in control.registry(ctl) if e['project_id'] == PROJECT)

    def ingest_all() -> dict[str, str]:
        now, out = tick(), {}
        out['Harmonogram'] = ingest_project(data, root, PROJECT, AS_OF, now)['outcome']
        e = entry()
        connect.detect_consolidated(data, e, now)
        for key in ('io', 'docs', 'bom', 'devices'):
            r = connect.ingest(data, root, connect.source(ctl, ids[key]), AS_OF, now, e['workflow'], e)
            out[specs[key]['name']] = r['outcome'] + (f" ({r['error_code']})" if r.get('error_code') else '')
        return out

    def view() -> tuple[dict, list, list]:
        return connect.consolidated_state(data, entry(), connect.utc_stamp(clock[0]))

    # 1-3: Control
    depts = {d['name']: d['id'] for d in control.departments(ctl)}
    pid = control.create_project(ctl, ADMIN, root, {'project_id': PROJECT, 'name': NAME, 'status': 'ACTIVE', 'source_path': PRIMARY,
                                                    'departments': [str(depts[n]) for n in DEPARTMENTS],
                                                    'planned_start': '2026-11-02', 'planned_end': '2026-12-18'})
    step('Administrator zakłada projekt DEMO-D', departments=len(DEPARTMENTS))
    created = {}
    if people is None:
        people = {}
        for username, (display, role) in PEOPLE.items():
            dept = next(n for n, r in control.DEFAULT_DEPARTMENTS if r == role)
            uid, _temporary = control.create_user(ctl, ADMIN, username, display, 'USER', depts[dept])  # one-time password, not printed
            people[uid] = role
            created[username] = role
    step('Administrator dodaje użytkowników', users=sorted(created) or 'istniejące konta demo')
    for uid, role in people.items():
        control.set_project_role(ctl, ADMIN, uid, pid, role)
    step('Administrator przypisuje role w projekcie', roles=sorted(set(people.values())))

    # 4-7: four workbooks with different layouts
    demo.write_workbook(root / PRIMARY, SCHEDULE)
    result = ingest_project(data, root, PROJECT, AS_OF, tick())
    step('Import harmonogramu (źródło główne, kontrakt Tasks)', outcome=result['outcome'])

    def import_mapped(key: str) -> dict:
        spec = specs[key]
        ids[key] = connect.add_source(ctl, ADMIN, root, PROJECT, {k: spec[k] for k in ('type', 'name', 'owner', 'path')})
        write(root, spec)
        src = connect.source(ctl, ids[key])
        raw = connect.read_monitored(root, src)
        now = tick()
        preview = connect.preview(data, ctl, src, raw, spec['config'], now, actor=ADMIN)
        if preview['invalid']:
            raise RuntimeError(f'DEMO-D: {key} has invalid rows: {preview["errors"]}')
        e = entry()
        outcome = connect.commit(data, ctl, root, src, preview['token'], raw, ADMIN, AS_OF, now, e['workflow'], e)['outcome']
        return {'outcome': outcome, 'records': preview['valid'], 'sheet': spec['sheet'], 'header_row': spec['config']['header_row']}

    step('Import i mapowanie listy I/O (nagłówki EN, tytuł i pusty wiersz nad nagłówkiem)', **import_mapped('io'))
    step('Import i mapowanie rejestru dokumentacji (nagłówki PL, normalizacja statusów)', **import_mapped('docs'))
    step('Import i mapowanie listy materiałowej (indeksy z zerami wiodącymi, daty DD.MM.RRRR)', **import_mapped('bom'))

    # 8-10: link, one view, manager dashboard
    devices = import_mapped('devices')
    for rel in RELATIONS:
        connect.add_relation(ctl, ADMIN, PROJECT, {'name': rel['name'], 'cardinality': rel['cardinality'], 'from_source': ids[rel['from']],
                                                   'from_field': rel['from_field'], 'to_source': ids[rel['to']], 'to_field': rel['to_field']})
    cards = connect.device_cards(data, ctl, entry(), connect.utc_stamp(clock[0]))
    m101 = next(c for c in cards['cards'] if c['key'] == 'M-101')
    step('Łączenie źródeł po identyfikatorach (lista urządzeń + jawne relacje 1:N)', devices=devices['records'],
         relations=[r['name'] for r in RELATIONS], cards=len(cards['cards']), diagnostics=len(cards['diagnostics']),
         m101_io=[m['key'] for m in m101['links']['Urządzenie → sygnały I/O']['matches']])
    state, statuses, conflicts = view()
    kinds = {}
    for kind, _ in state:
        kinds[kind] = kinds.get(kind, 0) + 1
    step('Wspólny widok projektu (konsolidacja według priorytetów źródeł)',
         records={k: kinds.get(k, 0) for k in ('Task', 'Document', 'Material', 'IOPoint', 'Equipment')},
         sources_available=sum(s['available'] for s in statuses), conflicts=len(conflicts),
         readiness_assembly=state[('Readiness', 'D-AS-01')]['readiness'])
    manager = next(uid for uid, role in people.items() if role == 'PROJECT_MANAGER')
    user = {'id': manager, 'username': 'kierownik', 'system_role': 'USER', 'projects': {PROJECT: 'PROJECT_MANAGER'}}
    dash = web_data.dashboard(data, root, web_data.access_for(user, PROJECT, root), clock[0])
    step('Kierownik otwiera pulpit projektu', available=dash['available'], tasks=dash.get('task_total'))
    if stop_after is not None and len(steps) >= stop_after:
        return steps  # the end-to-end scenario (demo_e2e) continues from here

    # 11-13: changes become events, risks and internal notifications
    specs['docs']['rows'][0][2:4] = ['B', 'Zatwierdzony']
    specs['docs']['rows'][0][5] = '2026-11-28'
    write(root, specs['docs'])
    step('Zmiana rewizji dokumentacji E-001: A → B', outcomes=ingest_all())
    specs['bom']['rows'][1][5] = '11.12.2026'
    write(root, specs['bom'])
    outcomes = ingest_all()
    state, _, _ = view()
    step('Zmiana terminu dostawy falownika 004712: 05.12 → 11.12 (po terminie montażu)', outcomes=outcomes,
         readiness_assembly=state[('Readiness', 'D-AS-01')]['readiness'])
    planned = data.execute("SELECT recipient_role, event_type FROM notifications WHERE project_id = ? AND event_type IN "
                           "('DOCUMENT_REVISION_APPROVED', 'MATERIAL_ETA_CHANGED') ORDER BY id", (PROJECT,)).fetchall()
    step('Wewnętrzne powiadomienia (status PLANNED, bez wysyłki)', planned=[f'{r}: {e}' for r, e in planned],
         sent=data.execute("SELECT count(*) FROM notifications WHERE project_id = ? AND status <> 'PLANNED'", (PROJECT,)).fetchone()[0])

    # 14-16: one source fails, recovers, re-import without duplicates
    saved = (root / specs['io']['path']).read_bytes()
    (root / specs['io']['path']).unlink()
    outcomes = ingest_all()
    state, statuses, _ = view()
    cards = connect.device_cards(data, ctl, entry(), connect.utc_stamp(clock[0]))
    step('Lista I/O niedostępna — pozostałe źródła działają', outcomes=outcomes,
         sources_available=sum(s['available'] for s in statuses), io_points=sum(1 for k, _ in state if k == 'IOPoint'),
         documents=sum(1 for k, _ in state if k == 'Document'),
         unavailable_diagnostics=sum(d['kind'] == 'SOURCE_UNAVAILABLE' for d in cards['diagnostics']))
    (root / specs['io']['path']).write_bytes(saved)
    step('Przywrócenie listy I/O', outcomes=ingest_all())
    before = data.execute('SELECT count(*) FROM change_events WHERE project_id = ?', (PROJECT,)).fetchone()[0]
    outcomes = ingest_all()
    after = data.execute('SELECT count(*) FROM change_events WHERE project_id = ?', (PROJECT,)).fetchone()[0]
    step('Ponowny import wszystkich źródeł — bez duplikatów zdarzeń', outcomes=outcomes, new_events=after - before)
    return steps


def run(workdir: Path) -> list[dict]:
    root = workdir / 'root'
    (root / 'projects').mkdir(parents=True, exist_ok=True)
    ctl = auth.connect(workdir / 'control.sqlite')
    data = connect_data(workdir / 'data.sqlite')
    try:
        control.ensure_defaults(ctl, 'Organizacja demonstracyjna')
        control.install_registry(workdir / 'control.sqlite', root)
        return build(root, ctl, data)
    finally:
        ctl.close()
        data.close()


def markdown(steps: list[dict]) -> str:
    lines = ['# DEMO-D — scenariusz wieloźródłowy (Sprint 05)', '',
             'Projekt syntetyczny, bez danych firmowych i prawdziwych osób. Powiadomienia mają status PLANNED — nic nie jest wysyłane.', '']
    for s in steps:
        lines.append(f"## {s['step']}. {s['title']}")
        for key, value in s.items():
            if key in ('step', 'title') or value in ([], None):
                continue
            lines.append(f'- **{key}**: {json.dumps(value, ensure_ascii=False)}')
        lines.append('')
    return '\n'.join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='DEMO-D: offline multi-source scenario (synthetic data)')
    parser.add_argument('--report', type=Path, help='write the step log as Markdown')
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')  # legacy Windows console code pages lack some symbols (e.g. arrows)
    with tempfile.TemporaryDirectory(prefix='demo-d-') as tmp:
        steps = run(Path(tmp))
    for s in steps:
        print(f"{s['step']:>2}. {s['title']}")
        for key in ('events', 'notifications'):
            if s.get(key):
                print(f'    {key}: ' + '; '.join(s[key][:8]) + (' …' if len(s[key]) > 8 else ''))
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(markdown(steps) + '\n', encoding='utf-8', newline='\n')
        print(f'Raport: {args.report}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

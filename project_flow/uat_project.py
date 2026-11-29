"""Sprint 08 / ETAP C (UAT): a realistic SYNTHETIC industrial plant project for user acceptance testing.

Project ZK-L3 — "Linia montażu sprężarek L3" (fictional plant, no real company, people or customers). Departments:
Kierownictwo projektu, Elektryka, Automatyka, AKPiA, Zaopatrzenie (zakupy), Montaż, Rozruch. Seven workbooks: schedule
(Tasks contract P00/P02 with dependencies and a handoff), I/O list, equipment list, bill of materials, documentation
register, FAT/SAT test list, change register — each with its own layout, imported through the import wizard.

Write the files for a manual UAT into a LOCAL home: python -m project_flow.uat_project --home <katalog>
(the files land in <home>/projects/ZK-L3/; then follow UAT.md in the browser).
"""
from __future__ import annotations

import argparse
import copy
from pathlib import Path

from . import demo, demo_d

PROJECT = 'ZK-L3'
NAME = 'Linia montażu sprężarek L3 (projekt syntetyczny UAT)'
PRIMARY = f'projects/{PROJECT}/harmonogram.xlsx'
CLIENT = 'odbiorca-l3@example.com'
USERS = {  # username: (display name, department, project role) — role-based synthetic accounts
    'uat-kierownik': ('Kierownik projektu L3', 'Kierownictwo projektu', 'PROJECT_MANAGER'),
    'uat-elektryk': ('Projektant elektryk L3', 'Elektryka', 'ELECTRICAL_ENGINEERING'),
    'uat-automatyk': ('Programista PLC L3', 'Automatyka', 'AUTOMATION_ENGINEERING'),
    'uat-akpia': ('Inżynier AKPiA L3', 'AKPiA', 'INSTRUMENTATION_ENGINEERING'),
    'uat-zakupy': ('Kupiec L3', 'Zaopatrzenie', 'PURCHASING'),
    'uat-montaz': ('Brygadzista montażu L3', 'Montaż', 'ASSEMBLY'),
    'uat-rozruch': ('Inżynier rozruchu L3', 'Rozruch', 'COMMISSIONING'),
}


def _task(tid, title, dept, status, due, public=None):
    summary, pstatus, pdue, approved = public or (None, None, None, 'NO')
    return [PROJECT, tid, title, dept, f'Lider: {dept}', status, due, '2026-11-27', summary, pstatus, pdue, approved]


def schedule(electrical_done: bool = False) -> dict:
    tasks = [_task('ZK-PM-01', 'Koordynacja projektu L3', 'Kierownictwo projektu', 'IN_PROGRESS', None),
             _task('ZK-EL-01', 'Projekt elektryczny szaf S10/S11', 'Elektryka', 'DONE' if electrical_done else 'IN_PROGRESS', '2026-12-03'),
             _task('ZK-AK-01', 'Dobór i karty aparatury AKPiA', 'AKPiA', 'IN_PROGRESS', '2026-12-04'),
             _task('ZK-PU-01', 'Zakup falowników i aparatury', 'Zaopatrzenie', 'IN_PROGRESS', '2026-12-02'),
             _task('ZK-AU-01', 'Program PLC i HMI linii', 'Automatyka', 'TODO', '2026-12-14'),
             _task('ZK-AS-01', 'Montaż szaf S10/S11 i okablowanie', 'Montaż', 'TODO', '2026-12-09',
                   ('Montaż szaf sterowniczych linii L3', 'TODO', '2026-12-09', 'YES')),
             _task('ZK-CO-01', 'Testy FAT/SAT i rozruch linii', 'Rozruch', 'TODO', '2026-12-18',
                   ('Rozruch i odbiory linii L3', 'TODO', '2026-12-18', 'YES'))]
    return {'Tasks': tasks,
            'Dependencies': [['ZK-AU-01', 'ZK-EL-01'], ['ZK-AS-01', 'ZK-PU-01'], ['ZK-AS-01', 'ZK-EL-01'], ['ZK-AU-01', 'ZK-AK-01'],
                             ['ZK-CO-01', 'ZK-AU-01'], ['ZK-CO-01', 'ZK-AS-01']],
            'Handoffs': [['H-ZK1', 'ZK-EL-01', 'Elektryka', 'Automatyka', None, '2026-12-04', None, None, None, None]]}


def _cols(*specs):
    return {h: {'field': f, 'type': t, **({'required': True} if req else {})} for h, f, t, req in specs}


WORKBOOKS = {
    'io': {'type': 'IO List', 'name': 'Lista I/O', 'owner': 'Automatyka', 'path': f'projects/{PROJECT}/lista-io.xlsx', 'sheet': 'IO',
           'title': ['Linia L3 — lista sygnałów (syntetyczna)'],
           'headers': ['Tag sygnału', 'Urządzenie', 'Typ sygnału', 'Szafa', 'Kanał', 'Schemat'],
           'rows': [['DI-1101', 'M-1101', 'DI', 'S10', 1, 'E-101'], ['DO-1102', 'M-1101', 'DO', 'S10', 2, 'E-101'],
                    ['AI-1201', 'PT-1201', 'AI', 'S11', 1, 'K-101'], ['AI-1202', 'TT-1202', 'AI', 'S11', 2, 'K-101'],
                    ['AO-1301', 'FV-1301', 'AO', 'S11', 3, 'E-102']],
           'config': {'sheet': 'IO', 'header_row': 2, 'key': 'io_tag', 'columns': _cols(
               ('Tag sygnału', 'io_tag', 'text', True), ('Urządzenie', 'device', 'text', True), ('Typ sygnału', 'signal', 'text', False),
               ('Szafa', 'cabinet', 'text', False), ('Kanał', 'channel', 'number', False), ('Schemat', 'doc_id', 'text', False))}},
    'devices': {'type': 'Equipment', 'name': 'Lista urządzeń', 'owner': 'AKPiA', 'path': f'projects/{PROJECT}/lista-urzadzen.xlsx',
                'sheet': 'Urządzenia', 'headers': ['Oznaczenie', 'Nazwa urządzenia', 'Szafa', 'Nr seryjny'],
                'rows': [['M-1101', 'Silnik przenośnika sprężarek', 'S10', 'SN-000731'], ['PT-1201', 'Przetwornik ciśnienia 0–16 bar', 'S11', 'SN-104455'],
                         ['TT-1202', 'Przetwornik temperatury Pt100', 'S11', 'SN-104456'], ['FV-1301', 'Zawór regulacyjny powietrza', 'S11', 'SN-010455']],
                'config': {'sheet': 'Urządzenia', 'header_row': 1, 'key': 'tag', 'columns': _cols(
                    ('Oznaczenie', 'tag', 'text', True), ('Nazwa urządzenia', 'name', 'text', False), ('Szafa', 'cabinet', 'text', False),
                    ('Nr seryjny', 'serial', 'text', False))}},
    'bom': {'type': 'Materials', 'name': 'Lista materiałowa', 'owner': 'Zaopatrzenie', 'path': f'projects/{PROJECT}/lista-materialowa.xlsx',
            'sheet': 'BOM', 'title': ['Lista materiałowa L3 — stan zamówień'],
            'headers': ['Indeks', 'Opis', 'Zadanie', 'Ilość', 'Status', 'Termin dostawy'],
            'rows': [['007101', 'Falownik 11 kW', 'ZK-AS-01', 2, 'ORDERED', '04.12.2026'],
                     ['007102', 'Sterownik PLC (CPU)', 'ZK-AS-01', 1, 'DELIVERED', '25.11.2026'],
                     ['007103', 'Przetwornik ciśnienia', 'ZK-AS-01', 2, 'ORDERED', '03.12.2026']],
            'config': {'sheet': 'BOM', 'header_row': 2, 'key': 'material_id', 'columns': _cols(
                ('Indeks', 'material_id', 'text', True), ('Opis', 'description', 'text', True), ('Zadanie', 'task_id', 'text', False),
                ('Ilość', 'quantity', 'number', False), ('Status', 'status', 'text', True), ('Termin dostawy', 'eta', 'date', False))}},
    'docs': {'type': 'Documents', 'name': 'Rejestr dokumentacji', 'owner': 'Elektryka', 'path': f'projects/{PROJECT}/dokumentacja.xlsx',
             'sheet': 'Rejestr', 'headers': ['Nr dokumentu', 'Tytuł', 'Rewizja', 'Status dokumentu', 'Branża', 'Data zatwierdzenia'],
             'rows': [['E-101', 'Schematy szafy S10', 'A', 'APPROVED', 'Elektryka', '2026-11-20'],
                      ['E-102', 'Schematy szafy S11', 'A', 'DRAFT', 'Elektryka', None],
                      ['K-101', 'Karty aparatury AKPiA', '1', 'APPROVED', 'AKPiA', '2026-11-21'],
                      ['A-101', 'Specyfikacja programu PLC', '1', 'DRAFT', 'Automatyka', None]],
             'config': {'sheet': 'Rejestr', 'header_row': 1, 'key': 'doc_id', 'columns': _cols(
                 ('Nr dokumentu', 'doc_id', 'text', True), ('Tytuł', 'title', 'text', True), ('Rewizja', 'revision', 'text', True),
                 ('Status dokumentu', 'status', 'text', True), ('Branża', 'department', 'text', False), ('Data zatwierdzenia', 'approved_at', 'date', False))}},
    'tests': {'type': 'Commissioning', 'name': 'Lista testów FAT/SAT', 'owner': 'Rozruch', 'path': f'projects/{PROJECT}/testy-fat-sat.xlsx',
              'sheet': 'Testy', 'headers': ['Nr testu', 'Urządzenie', 'Rodzaj', 'Planowany termin', 'Wynik'],
              'rows': [['T-FAT-01', 'M-1101', 'FAT', '2026-12-10', 'oczekuje'], ['T-FAT-02', 'PT-1201', 'FAT', '2026-12-10', 'oczekuje'],
                       ['T-SAT-01', 'FV-1301', 'SAT', '2026-12-17', 'oczekuje']],
              'config': {'sheet': 'Testy', 'header_row': 1, 'key': 'test_id', 'columns': _cols(
                  ('Nr testu', 'test_id', 'text', True), ('Urządzenie', 'device', 'text', True), ('Rodzaj', 'test_type', 'text', False),
                  ('Planowany termin', 'planned_date', 'date', False), ('Wynik', 'test_result', 'text', False))}},
    'changes': {'type': 'Changes', 'name': 'Rejestr zmian', 'owner': 'Kierownictwo projektu', 'path': f'projects/{PROJECT}/rejestr-zmian.xlsx',
                'sheet': 'Zmiany', 'headers': ['Nr zmiany', 'Opis zmiany', 'Status', 'Urządzenie', 'Zadania'],
                'rows': [['ZM-001', 'Zamiana falownika 7,5 kW na 11 kW', 'APPROVED', 'M-1101', 'ZK-AS-01'],
                         ['ZM-002', 'Dodatkowy przetwornik temperatury', 'PROPOSED', 'TT-1202', 'ZK-AK-01']],
                'config': {'sheet': 'Zmiany', 'header_row': 1, 'key': 'change_id', 'columns': _cols(
                    ('Nr zmiany', 'change_id', 'text', True), ('Opis zmiany', 'title', 'text', True), ('Status', 'status', 'text', True),
                    ('Urządzenie', 'device', 'text', False), ('Zadania', 'affected_task_ids', 'text', False))}},
}
RELATIONS = (
    {'name': 'Urządzenie → sygnały I/O', 'from': 'devices', 'from_field': 'tag', 'to': 'io', 'to_field': 'device', 'cardinality': '1:N'},
    {'name': 'Urządzenie → testy FAT/SAT', 'from': 'devices', 'from_field': 'tag', 'to': 'tests', 'to_field': 'device', 'cardinality': '1:N'},
    {'name': 'Urządzenie → zmiany', 'from': 'devices', 'from_field': 'tag', 'to': 'changes', 'to_field': 'device', 'cardinality': '1:N'},
)


def workbook_bytes(spec: dict) -> bytes:
    return demo_d.workbook_bytes(spec)


def write_files(root: Path, electrical_done: bool = False, eta_falownik: str | None = None, doc_revision: str | None = None) -> None:
    """Write all seven workbooks under root/projects/ZK-L3/ (root = the directory that contains projects/)."""
    (root / 'projects' / PROJECT).mkdir(parents=True, exist_ok=True)
    demo.write_workbook(root / PRIMARY, schedule(electrical_done))
    for key, spec in WORKBOOKS.items():
        spec = copy.deepcopy(spec)
        if key == 'bom' and eta_falownik:
            spec['rows'][0][5] = eta_falownik
        if key == 'docs' and doc_revision:
            spec['rows'][0][2] = doc_revision
            spec['rows'][0][5] = '2026-11-28'
        demo_d.write(root, spec)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description='Synthetic plant project ZK-L3 for user acceptance testing')
    p.add_argument('--home', type=Path, required=True, help='LOCAL home (the files go to <home>/projects/ZK-L3/)')
    args = p.parse_args(argv)
    write_files(args.home)
    print(f'Zapisano 7 skoroszytów w {args.home / "projects" / PROJECT} — dalej według UAT.md.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

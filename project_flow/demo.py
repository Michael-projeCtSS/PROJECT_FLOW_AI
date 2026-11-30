"""Synthetic DEMO-C project (8 departments, roles only) and the P02 end-to-end demonstration.

No real people, customers, e-mail transport, network or LLM. Run: python -m project_flow.demo [--workdir DIR]
"""
from __future__ import annotations

import argparse
import copy
import io
import json
import re
import tempfile
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from openpyxl import Workbook

from .contract import SHEETS
from .core import HEADERS
from .reports import build, render
from .store import connect, ingest_project

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
PROJECT = 'DEMO-C'
SOURCE = 'projects/DEMO-C.xlsx'
AS_OF = date(2026, 11, 28)
START = datetime(2026, 11, 28, 8, 0, tzinfo=timezone.utc)
REPORT_NOW = datetime(2026, 11, 28, 16, 0, tzinfo=timezone.utc)  # 17:00 Europe/Warsaw
DEPARTMENTS = {'Kierownictwo projektu': 'PROJECT_MANAGER', 'Elektryka': 'ELECTRICAL_ENGINEERING',
               'AKPiA': 'INSTRUMENTATION_ENGINEERING', 'Automatyka': 'AUTOMATION_ENGINEERING',
               'Zaopatrzenie': 'PURCHASING', 'Magazyn': 'WAREHOUSE', 'Montaż': 'ASSEMBLY', 'Rozruch': 'COMMISSIONING'}
WORKFLOW = {
    'coordinator': 'PROJECT_MANAGER',
    'departments': DEPARTMENTS,
    'rules': {
        'BASELINE_CREATED': ['PROJECT_MANAGER'],
        'SOURCE_UNAVAILABLE': ['coordinator'], 'SOURCE_RECOVERED': ['coordinator'],
        'TASK_ADDED': ['owner', 'PROJECT_MANAGER'], 'TASK_REMOVED': ['owner', 'dependents', 'PROJECT_MANAGER'],
        'TASK_STATUS_CHANGED': ['owner', 'dependents'], 'TASK_DUE_DATE_CHANGED': ['owner', 'dependents', 'PROJECT_MANAGER'],
        'TASK_OWNER_CHANGED': ['owner', 'PROJECT_MANAGER'], 'TASK_DEPARTMENT_CHANGED': ['owner', 'PROJECT_MANAGER'],
        'TASK_READINESS_CHANGED': ['owner'],
        'DOCUMENT_ADDED': ['owner'], 'DOCUMENT_REMOVED': ['owner', 'receivers', 'PROJECT_MANAGER'],
        'DOCUMENT_REVISION_APPROVED': ['receivers', 'PROJECT_MANAGER'],
        'DEPENDENCY_ADDED': ['owner', 'impacted'], 'DEPENDENCY_REMOVED': ['owner', 'impacted'],
        'HANDOFF_ADDED': ['sender', 'receivers'], 'HANDOFF_REMOVED': ['sender', 'receivers'],
        'HANDOFF_READY': ['receivers'], 'HANDOFF_REACCEPTANCE_REQUIRED': ['receivers', 'sender'],
        'HANDOFF_ACCEPTED': ['sender', 'PROJECT_MANAGER'], 'HANDOFF_REJECTED': ['sender', 'PROJECT_MANAGER'],
        'HANDOFF_WITHDRAWN': ['receivers'],
        'MATERIAL_ADDED': ['owner'], 'MATERIAL_REMOVED': ['owner', 'impacted'],
        'MATERIAL_STATUS_CHANGED': ['owner', 'impacted'], 'MATERIAL_ETA_CHANGED': ['owner', 'impacted'],
        'MATERIAL_SHORTAGE': ['PURCHASING', 'PROJECT_MANAGER', 'impacted'],
        'CHANGE_PROPOSED': ['PROJECT_MANAGER'], 'CHANGE_REMOVED': ['PROJECT_MANAGER'],
        'CHANGE_STATUS_CHANGED': ['owner', 'impacted', 'PROJECT_MANAGER'],
        'FINDING_RAISED': ['coordinator'], 'FINDING_RESOLVED': ['coordinator'],
        'RECORD_ADDED': ['owner'], 'RECORD_REMOVED': ['owner', 'PROJECT_MANAGER'], 'RECORD_CHANGED': ['owner', 'PROJECT_MANAGER'],
    },
    'priorities': {'BASELINE_CREATED': 'LOW', 'FINDING_RESOLVED': 'LOW', 'SOURCE_UNAVAILABLE': 'HIGH',
                   'HANDOFF_REJECTED': 'HIGH', 'HANDOFF_REACCEPTANCE_REQUIRED': 'HIGH', 'MATERIAL_SHORTAGE': 'HIGH'},
}


def _task(tid: str, title: str, dept: str, owner: str, status: str, due: str) -> list:
    return [PROJECT, tid, title, dept, owner, status, due, '2026-11-27', None, None, None, 'NO']


def base_data() -> dict[str, list[list]]:
    return {
        'Tasks': [_task('C-PM-01', 'Koordynacja projektu', 'Kierownictwo projektu', 'PM', 'IN_PROGRESS', None),
                  _task('C-EL-01', 'Schematy elektryczne szafy', 'Elektryka', 'Electrical lead', 'IN_PROGRESS', '2026-12-01'),
                  _task('C-IN-01', 'Dobór aparatury pomiarowej', 'AKPiA', 'Instrumentation lead', 'DONE', '2026-11-25'),
                  _task('C-PU-01', 'Zakup aparatury', 'Zaopatrzenie', 'Purchasing lead', 'IN_PROGRESS', '2026-11-28'),
                  _task('C-WH-01', 'Przyjęcie dostaw', 'Magazyn', 'Warehouse lead', 'TODO', '2026-11-27'),
                  _task('C-AU-01', 'Program PLC i wizualizacja', 'Automatyka', 'Automation lead', 'TODO', '2026-12-10'),
                  _task('C-AS-01', 'Montaż szafy sterowniczej', 'Montaż', 'Assembly lead', 'TODO', '2026-12-08'),
                  _task('C-CO-01', 'Uruchomienie instalacji', 'Rozruch', 'Commissioning lead', 'TODO', '2026-12-15')],
        'Documents': [['D-EL-01', 'Schematy szafy sterowniczej', 'Elektryka', 'A', 'DRAFT', None, 'DMS/EL/D-EL-01']],
        'Dependencies': [['C-PU-01', 'C-IN-01'], ['C-WH-01', 'C-PU-01'], ['C-AU-01', 'C-EL-01'], ['C-AU-01', 'C-IN-01'],
                         ['C-AS-01', 'C-EL-01'], ['C-AS-01', 'C-WH-01'], ['C-CO-01', 'C-AU-01'], ['C-CO-01', 'C-AS-01']],
        'Handoffs': [['H-01', 'C-EL-01', 'Elektryka', 'Automatyka', 'D-EL-01', '2026-12-02', None, None, None, None],
                     ['H-02', 'C-EL-01', 'Elektryka', 'Montaż', 'D-EL-01', '2026-12-02', None, None, None, None],
                     ['H-03', 'C-IN-01', 'AKPiA', 'Zaopatrzenie', None, '2026-11-26', 'ACCEPTED', None, '2026-11-26', None]],
        'Materials': [['M-01', 'C-AS-01', 'Obudowa szafy 2000x800', 'Zaopatrzenie', 'ORDERED', '2026-12-04']],
        'Changes': [['CH-01', 'Dodatkowy czujnik ciśnienia', 'Kierownictwo projektu', 'PROPOSED', 'C-AU-01']],
    }


def write_workbook(path: Path, data: dict[str, list[list]]) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = 'Tasks'
    ws.append(list(HEADERS))
    for row in data['Tasks']:
        ws.append(row)
    for name, spec in SHEETS.items():
        if name in data:
            sheet = wb.create_sheet(name)
            columns = spec['headers'] + spec.get('optional', ())
            sheet.append(list(columns[:len(data[name][0])] if data[name] else spec['headers']))
            for row in data[name]:
                sheet.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_deterministic(buffer.getvalue()))


def _deterministic(raw: bytes) -> bytes:
    """Same data -> same bytes: openpyxl stamps zip entries and docProps with the current time, which would
    turn an identical re-import into a NEW snapshot depending on the wall clock."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == 'docProps/core.xml':
                data = re.sub(rb'(<dcterms:(created|modified)[^>]*>)[^<]*(</dcterms:)', rb'\g<1>2026-01-01T00:00:00Z\g<3>', data)
            dst.writestr(zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME), data, compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


def prepare(root: Path, data: dict | None = None) -> None:
    registry = {'projects': [{'project_id': PROJECT, 'workbook': SOURCE, 'authorized_senders': ['customer-c@example.com'],
                              'workflow': WORKFLOW}]}
    root.mkdir(parents=True, exist_ok=True)
    (root / 'registry.json').write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding='utf-8')
    write_workbook(root / SOURCE, data or base_data())


def run_demo(workdir: Path) -> list[dict]:
    """Ten steps of the P02 scenario; each step reports only what it newly produced."""
    root = workdir / 'fixtures'
    data = base_data()
    prepare(root, data)
    conn = connect(workdir / 'demo.sqlite')
    marks = {'change_events': 0, 'notifications': 0}
    steps: list[dict] = []
    clock = [START]

    def new_rows(table: str, columns: str) -> list[list]:
        rows = conn.execute(f'SELECT id, {columns} FROM {table} WHERE id > ? ORDER BY id', (marks[table],)).fetchall()
        if rows:
            marks[table] = rows[-1][0]
        return [list(r[1:]) for r in rows]

    def record(step: int, title: str, ingest: dict | None) -> None:
        events = [r[0] for r in new_rows('change_events', 'event_type')]
        notes = sorted(new_rows('notifications', 'recipient_role, event_type'))
        steps.append({'step': step, 'title': title, 'ingest': ingest, 'events': events, 'notifications': notes,
                      'snapshots': conn.execute('SELECT count(*) FROM snapshots').fetchone()[0],
                      'facts': conn.execute('SELECT count(*) FROM facts').fetchone()[0]})

    def ingest(changed: dict | None = None) -> dict:
        if changed is not None:
            write_workbook(root / SOURCE, changed)
        clock[0] += timedelta(minutes=10)
        r = ingest_project(conn, root, PROJECT, AS_OF, clock[0])
        return {k: r[k] for k in ('outcome', 'snapshot_id', 'activated', 'recovered', 'error_code')}

    def summary(step: int, title: str, of_step: int) -> None:
        steps.append({'step': step, 'title': title, 'see_step': of_step})

    try:
        record(1, 'Import początkowego Excela (baseline)', ingest())
        data = copy.deepcopy(data)
        data['Documents'][0][3:6] = ['B', 'APPROVED', '2026-11-27']
        data['Tasks'][1][5] = 'DONE'
        record(2, 'Elektryka zatwierdza rewizję B dokumentacji', ingest(data))
        summary(3, 'Odbiorcy: Automatyka i Montaż (routing z konfiguracji)', 2)
        summary(4, 'Powiadomienia i przekazania READY', 2)
        data = copy.deepcopy(data)
        data['Handoffs'][0][6:9] = ['ACCEPTED', 'B', '2026-11-28']
        record(5, 'Automatyka potwierdza odbiór rewizji B', ingest(data))
        summary(6, 'Gotowość zadania C-AU-01 zmienia się na READY', 5)
        record(7, 'Ponowny import bez zmian', ingest())
        data = copy.deepcopy(data)
        data['Documents'][0][3:6] = ['C', 'APPROVED', '2026-11-28']
        record(8, 'Rewizja C wymaga ponownego potwierdzenia', ingest(data))
        saved = (root / SOURCE).read_bytes()
        (root / SOURCE).unlink()
        record(9, 'Awaria źródła (brak pliku) — dane nie są usuwane', ingest())
        (root / SOURCE).write_bytes(saved)
        record(10, 'Odzyskanie źródła', ingest())
        data = copy.deepcopy(data)
        data['Materials'][0][4] = 'SHORTAGE'
        record(11, 'Zaopatrzenie zgłasza brak obudowy szafy (raportowanie)', ingest(data))
    finally:
        conn.close()
    return steps


EXAMPLES = (('daily', None, 'raport-dzienny-kierownika'), ('department', 'AUTOMATION_ENGINEERING', 'raport-automatyka'),
            ('department', 'PURCHASING', 'raport-zaopatrzenie'), ('weekly', None, 'raport-tygodniowy'),
            ('analytics', None, 'analityka-przeplywu'))


def write_reports(workdir: Path, out_dir: Path) -> list[Path]:
    """Example P03 reports (Markdown; HTML for the daily briefing) from the finished demo database."""
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = connect(workdir / 'demo.sqlite')
    written = []
    try:
        for report_type, role, name in EXAMPLES:
            report = build(conn, workdir / 'fixtures', PROJECT, report_type, REPORT_NOW, role=role)
            for fmt in ('md', 'html') if report_type == 'daily' else ('md',):
                path = out_dir / f'{name}.{fmt}'
                path.write_text(render(report, fmt), encoding='utf-8', newline='\n')
                written.append(path)
    finally:
        conn.close()
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='P02/P03 end-to-end demo on synthetic DEMO-C (offline, no sending)')
    parser.add_argument('--workdir', type=Path, default=None)
    parser.add_argument('--reports-dir', type=Path, default=None, help='also write example reports (Markdown/HTML)')
    args = parser.parse_args(argv)
    workdir = args.workdir or Path(tempfile.mkdtemp(prefix='project_flow_demo_'))
    steps = run_demo(workdir)
    reports = [str(p) for p in write_reports(workdir, args.reports_dir)] if args.reports_dir else []
    print(json.dumps({'workdir': str(workdir), 'steps': steps, 'reports': reports}, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

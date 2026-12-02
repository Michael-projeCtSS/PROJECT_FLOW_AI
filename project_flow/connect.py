"""ProjectFlow Connect: local multi-source XLSX integration on top of the existing engine (docs/CONNECT.md).

Mapped rows become entities of a per-source snapshot recorded by store.record_source, so idempotency, history,
change events, routing and SOURCE_UNAVAILABLE/RECOVERED work exactly as for the primary workbook. Excel content
is data only: it is never evaluated or interpreted as instructions.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
import secrets
import sqlite3
import time
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from openpyxl.utils import get_column_letter as openpyxl_letter, range_boundaries

from . import acl, control, model, reports
from .core import MAX_FILE, InputError, Snapshot, day, safe_workbook
from .store import (begin_observation, is_consolidated, raw_state_at, record_consolidated, record_source, record_source_failure,
                    utc_stamp)
from .workflow import derive

KIND_BY_TYPE = {'Documents': 'Document', 'Materials': 'Material', 'Dependencies': 'Dependency', 'Handoffs': 'Handoff',
                'Changes': 'Change', 'Equipment': 'Equipment', 'IO List': 'IOPoint', 'Commissioning': 'Commissioning',
                'Schedule': 'TaskPlan'}  # Sprint 11: an existing Excel schedule (plan dates of the project's tasks)
REQUIRED_FIELDS = {'Document': ('title', 'revision', 'status'), 'Material': ('description', 'status'),
                   'Dependency': ('task_id', 'depends_on_task_id'),
                   'Handoff': ('source_task_id', 'from_department', 'to_department')}
ENUMS = {('Document', 'status'): ('DRAFT', 'APPROVED'), ('Material', 'status'): ('REQUESTED', 'ORDERED', 'DELIVERED', 'SHORTAGE'),
         ('Change', 'status'): ('PROPOSED', 'APPROVED', 'REJECTED', 'IMPLEMENTED')}
FIELD_TYPES = ('text', 'number', 'date', 'bool')
TYPE_HINTS = {'number': 'wpisz liczbę, np. 12,5', 'date': 'wpisz datę jako RRRR-MM-DD, DD.MM.RRRR albo datę Excela', 'bool': 'wpisz tak albo nie',
              'text': 'wpisz tekst'}
PLAN_ORDER = {'TaskPlan': (('planned_start', 'planned_finish'), ('actual_start', 'actual_finish'))}  # Sprint 11: end never before start
FIELD_NAME = re.compile(r'[a-z][a-z0-9_]{0,39}')
TRUE, FALSE = {'1', 'true', 'tak', 'yes', 'y', 't', 'x', 'prawda'}, {'0', 'false', 'nie', 'no', 'n', 'f', 'fałsz'}
MAX_DATA_ROWS, MAX_HEADER_ROW, PREVIEW_ROWS = 10000, 50, 20


# PL/EN header suggestions per target field (a suggestion only: the administrator approves every mapping).
SYNONYMS = {'doc_id': ('nr dokumentu', 'numer dokumentu', 'dokument', 'document no', 'document id', 'doc id', 'doc_id'),
            'title': ('tytuł', 'tytul', 'nazwa', 'title', 'name'), 'revision': ('rewizja', 'rev', 'revision', 'wersja'),
            'status': ('status', 'stan', 'state'), 'department': ('dział', 'dzial', 'branża', 'department', 'discipline'),
            'approved_at': ('data zatwierdzenia', 'zatwierdzono', 'approved at', 'approval date'),
            'locator': ('lokalizacja', 'ścieżka', 'link', 'location', 'path'),
            'material_id': ('nr materiału', 'indeks', 'kod materiału', 'material id', 'item no', 'part no'),
            'description': ('opis', 'description', 'nazwa materiału'), 'task_id': ('zadanie', 'nr zadania', 'task', 'task id'),
            'eta': ('eta', 'termin dostawy', 'data dostawy', 'delivery date', 'expected delivery'),
            'quantity': ('ilość', 'ilosc', 'qty', 'quantity'), 'tag': ('tag', 'oznaczenie', 'kks', 'device tag', 'equipment tag'),
            'device': ('urządzenie', 'urzadzenie', 'device', 'equipment'), 'io_tag': ('io tag', 'sygnał', 'sygnal', 'signal', 'io'),
            'address': ('adres', 'address'), 'cabinet': ('szafa', 'cabinet', 'panel'),
            'depends_on_task_id': ('poprzednik', 'zależy od', 'depends on', 'predecessor'),
            'source_task_id': ('zadanie źródłowe', 'source task'), 'from_department': ('od działu', 'from department'),
            'to_department': ('do działu', 'to department'), 'affected_task_ids': ('zadania objęte', 'affected tasks')}
PL = str.maketrans('ąćęłńóśźż', 'acelnoszz')


def suggest(headers: list[str], current: dict | None = None) -> dict[str, str]:
    """Header -> suggested field: the approved mapping first, then PL/EN synonyms, then a safe slug."""
    current = {h.casefold(): spec['field'] for h, spec in ((current or {}).get('columns') or {}).items()}
    by_synonym = {syn: field for field, syns in SYNONYMS.items() for syn in syns}
    out = {}
    for h in headers:
        if not h:
            continue
        low = h.strip().casefold()
        slug = re.sub(r'[^a-z0-9]+', '_', low.translate(PL)).strip('_')[:40]
        out[h] = current.get(low) or by_synonym.get(low) or (slug if FIELD_NAME.fullmatch(slug or '') else '')
    return out


# --- Sprint 09 / ETAP E: simple mode — a deterministic PROPOSAL (sheet, header row, mapping with confidence) ---------
# The proposal is never applied silently: the user confirms it, ambiguous columns stay empty (manual choice), and the
# confirmed configuration goes through the SAME validate_config -> preview -> commit (file + mapping hash) as the wizard.
FIELDS_BY_KIND = {
    'Document': ('doc_id', 'title', 'revision', 'status', 'department', 'approved_at', 'locator', 'owner', 'updated_at'),
    'Material': ('material_id', 'description', 'task_id', 'quantity', 'status', 'eta', 'department', 'owner', 'updated_at'),
    'Equipment': ('tag', 'name', 'description', 'cabinet', 'serial', 'status', 'location', 'owner', 'updated_at'),
    'IOPoint': ('io_tag', 'device', 'signal', 'cabinet', 'channel', 'address', 'doc_id', 'description', 'updated_at'),
    'Commissioning': ('test_id', 'device', 'test_type', 'planned_date', 'test_result', 'performed_by', 'executed_date', 'remarks',
                      'protocol', 'nonconformity', 'updated_at'),
    'Change': ('change_id', 'title', 'status', 'device', 'affected_task_ids', 'department', 'owner', 'updated_at'),
    'Dependency': ('task_id', 'depends_on_task_id'),
    'Handoff': ('handoff_id', 'source_task_id', 'from_department', 'to_department', 'doc_id', 'revision', 'due_date'),
    'TaskPlan': ('task_id', 'title', 'planned_start', 'planned_finish', 'actual_start', 'actual_finish', 'milestone', 'owner', 'updated_at'),
}
KEY_FIELD = {'Document': 'doc_id', 'Material': 'material_id', 'Equipment': 'tag', 'IOPoint': 'io_tag', 'Commissioning': 'test_id',
             'Change': 'change_id', 'Handoff': 'handoff_id', 'Dependency': 'task_id', 'TaskPlan': 'task_id'}
FIELD_TYPE = {'eta': 'date', 'due_date': 'date', 'planned_date': 'date', 'executed_date': 'date', 'approved_at': 'date', 'updated_at': 'date',
              'quantity': 'number', 'channel': 'number', 'planned_start': 'date', 'planned_finish': 'date', 'actual_start': 'date',
              'actual_finish': 'date', 'milestone': 'bool'}
# per kind: the same header can mean different fields ("Nazwa" = title of a document, name of a device, description of
# a material); kind-specific synonyms win over the shared SYNONYMS
KIND_SYNONYMS = {
    'Equipment': {'name': ('nazwa', 'nazwa urządzenia', 'nazwa urzadzenia', 'device name', 'name', 'opis urządzenia'),
                  'tag': ('tag', 'oznaczenie', 'kks', 'device', 'device tag', 'equipment tag', 'urządzenie', 'urzadzenie', 'nr urządzenia'),
                  'serial': ('nr seryjny', 'numer seryjny', 'serial', 'serial no', 'serial number', 's/n'),
                  'location': ('lokalizacja', 'miejsce', 'location', 'area')},
    'Material': {'description': ('opis', 'description', 'nazwa', 'nazwa materiału', 'name', 'item')},
    'IOPoint': {'io_tag': ('tag sygnału', 'tag sygnalu', 'sygnał', 'sygnal', 'signal tag', 'io tag', 'tag'),
                'signal': ('typ sygnału', 'typ sygnalu', 'signal type', 'typ', 'type'), 'device': ('urządzenie', 'urzadzenie', 'device', 'equipment'),
                'doc_id': ('schemat', 'nr schematu', 'dokument', 'drawing', 'document', 'doc'), 'channel': ('kanał', 'kanal', 'channel', 'ch', 'nr kanału')},
    'Commissioning': {'test_id': ('nr testu', 'test', 'test id', 'test no', 'id testu'), 'test_type': ('rodzaj', 'typ testu', 'test type', 'fat/sat', 'rodzaj testu'),
                      'planned_date': ('planowany termin', 'termin', 'plan', 'planned date', 'due date', 'data planowana'),
                      'test_result': ('wynik', 'rezultat', 'result', 'status testu', 'status'), 'performed_by': ('wykonawca', 'wykonał', 'tester', 'performed by', 'executed by'),
                      'executed_date': ('data wykonania', 'data testu', 'test date', 'executed', 'performed on'),
                      'remarks': ('uwagi', 'komentarz', 'remarks', 'notes', 'comments'), 'protocol': ('protokół', 'protokol', 'nr protokołu', 'protocol', 'report no'),
                      'nonconformity': ('niezgodności', 'niezgodnosci', 'niezgodność', 'nonconformity', 'ncr'), 'device': ('urządzenie', 'urzadzenie', 'device', 'tag')},
    'Change': {'change_id': ('nr zmiany', 'zmiana', 'change', 'change id', 'change no', 'ecr', 'eco'), 'title': ('opis zmiany', 'opis', 'tytuł', 'tytul', 'title', 'description'),
               'affected_task_ids': ('zadania', 'zadania objęte', 'affected tasks', 'tasks'), 'device': ('urządzenie', 'urzadzenie', 'device', 'tag')},
    'Document': {'title': ('tytuł', 'tytul', 'nazwa', 'title', 'name', 'description', 'opis'),
                 'status': ('status', 'status dokumentu', 'stan', 'document status')},
    'Handoff': {'handoff_id': ('id', 'nr przekazania', 'handoff', 'handoff id'), 'due_date': ('termin', 'due date', 'deadline')},
    'TaskPlan': {'task_id': ('zadanie', 'nr zadania', 'id zadania', 'kod zadania', 'task', 'task id', 'task no', 'wbs', 'id'),
                 'title': ('nazwa', 'nazwa zadania', 'opis', 'opis zadania', 'title', 'name', 'task name'),
                 'planned_start': ('start', 'początek', 'poczatek', 'rozpoczęcie', 'rozpoczecie', 'data rozpoczęcia', 'data rozpoczecia',
                                   'planowany start', 'start planowany', 'planowane rozpoczęcie', 'planned start', 'start date', 'begin'),
                 'planned_finish': ('koniec', 'zakończenie', 'zakonczenie', 'data zakończenia', 'data zakonczenia', 'planowany koniec',
                                    'koniec planowany', 'planowane zakończenie', 'finish', 'end', 'planned finish', 'finish date', 'end date'),
                 'actual_start': ('start rzeczywisty', 'rzeczywisty start', 'rozpoczęto', 'actual start'),
                 'actual_finish': ('koniec rzeczywisty', 'rzeczywisty koniec', 'zakończono', 'actual finish', 'actual end'),
                 'milestone': ('kamień milowy', 'kamien milowy', 'milestone', 'km')},
}
COMMON_EXTRA = {'owner': ('osoba odpowiedzialna', 'odpowiedzialny', 'owner', 'responsible', 'właściciel', 'wlasciciel'),
                'status': ('status', 'stan', 'state'), 'updated_at': ('aktualizacja', 'data aktualizacji', 'updated', 'last update', 'zmodyfikowano'),
                'due_date': ('termin', 'due date', 'deadline', 'data realizacji')}
STATUS_WORDS = {'zamówiony': 'ORDERED', 'zamowiony': 'ORDERED', 'zamówione': 'ORDERED', 'ordered': 'ORDERED', 'dostarczony': 'DELIVERED',
                'dostarczone': 'DELIVERED', 'delivered': 'DELIVERED', 'brak': 'SHORTAGE', 'braki': 'SHORTAGE', 'shortage': 'SHORTAGE',
                'zapotrzebowanie': 'REQUESTED', 'requested': 'REQUESTED', 'zatwierdzony': 'APPROVED', 'zatwierdzona': 'APPROVED',
                'approved': 'APPROVED', 'roboczy': 'DRAFT', 'robocza': 'DRAFT', 'draft': 'DRAFT', 'proponowana': 'PROPOSED',
                'proposed': 'PROPOSED', 'wdrożona': 'IMPLEMENTED', 'wdrozona': 'IMPLEMENTED', 'implemented': 'IMPLEMENTED',
                'odrzucona': 'REJECTED', 'rejected': 'REJECTED'}
CONFIDENCE = {'APPROVED': 'z zatwierdzonego mapowania', 'EXACT': 'pewne — znany nagłówek', 'PARTIAL': 'prawdopodobne — częściowe dopasowanie',
              'AMBIGUOUS': 'niejednoznaczne — wybierz ręcznie', 'NONE': 'brak propozycji'}


def _norm(text: str) -> str:
    return re.sub(r'[^a-z0-9/ ]+', ' ', text.casefold().translate(PL)).strip()


def _vocabulary(kind: str, org: dict | None = None) -> dict[str, tuple[str, ...]]:
    fields = FIELDS_BY_KIND.get(kind, ())
    vocab = {f: tuple(SYNONYMS.get(f, ())) + tuple(COMMON_EXTRA.get(f, ())) for f in fields}
    for f, syns in KIND_SYNONYMS.get(kind, {}).items():
        vocab[f] = tuple(syns)  # the kind's own meaning of a header wins
    if org:  # Sprint 10: organisation dictionary (validated: no conflicts with built-ins unless explicitly overridden)
        from .dictionaries import header_synonyms, norm
        overrides = set(org.get('overrides') or [])
        for f, syns in header_synonyms(org, kind).items():
            for syn in syns:
                if f'headers:{kind}:{norm(syn)}' in overrides:
                    vocab = {g: tuple(x for x in s if _norm(x) != _norm(syn)) for g, s in vocab.items()}
            vocab[f] = tuple(vocab.get(f, ())) + tuple(syns)
    return {f: tuple({_norm(x) for x in syns} | {_norm(f.replace('_', ' '))}) for f, syns in vocab.items()}


def _match(header: str, vocab: dict) -> tuple[str, list[str]]:
    h = _norm(header)
    if not h:
        return 'NONE', []
    exact = [f for f, syns in vocab.items() if h in syns]
    if exact:
        return ('EXACT' if len(exact) == 1 else 'AMBIGUOUS'), exact
    words = set(h.split())
    partial = [f for f, syns in vocab.items() if any(s and (set(s.split()) <= words or (len(s) > 3 and s in h)) for s in syns)]
    if partial:
        return ('PARTIAL' if len(partial) == 1 else 'AMBIGUOUS'), partial
    return 'NONE', []


def _rows_of(raw: bytes, sheet: str, limit: int = 30) -> list[list[str]]:
    wb = _workbook(raw)
    try:
        out = []
        for index, cells in enumerate(wb[sheet].iter_rows(values_only=True), 1):
            if index > limit:
                break
            out.append([_header(v) for v in cells])
        return out
    finally:
        wb.close()


def propose(raw: bytes, source_type: str, current: dict | None = None, dictionary: dict | None = None) -> dict:
    """Deterministic proposal for the simple mode. Header row = the row (of the first 30) with the most cells matching
    the vocabulary of the source's kind (ties: more filled text cells, then the earlier row). Never final."""
    kind = KIND_BY_TYPE.get(source_type, '')
    vocab = _vocabulary(kind, dictionary)
    from .dictionaries import department_aliases, norm as _dict_norm, status_words
    org_status = status_words(dictionary or {}, kind)
    aliases = department_aliases(dictionary or {})
    names = sheets(raw)
    approved = (current or {}).get('columns') or {}
    best = None
    for sheet in ([current['sheet']] if current and current.get('sheet') in names else []) + [n for n in names if not current or n != current.get('sheet')]:
        for i, row in enumerate(_rows_of(raw, sheet), 1):
            cells = [c for c in row if c]
            hits = sum(_match(c, vocab)[0] in ('EXACT', 'PARTIAL') for c in cells)
            score = (hits, len(cells) if len(set(cells)) == len(cells) else 0, -i)
            if hits and (best is None or score > best[0]):
                best = (score, sheet, i)
    if best is None:
        sheet, header_row = (current or {}).get('sheet') if (current or {}).get('sheet') in names else names[0], 1
    else:
        _, sheet, header_row = best
    try:
        headers, rows, total = preview_table(raw, sheet, header_row)
    except ConnectError:
        headers, rows, total = [], [], 0
    columns, claimed = [], {}
    for h in headers:
        if not h:
            continue
        if h in approved:
            level, options = 'APPROVED', [approved[h]['field']]
        else:
            level, options = _match(h, vocab)
        columns.append({'header': h, 'level': level, 'options': options, 'field': options[0] if level in ('APPROVED', 'EXACT', 'PARTIAL') else '',
                        'type': FIELD_TYPE.get(options[0], 'text') if options else 'text'})
        if columns[-1]['field']:
            claimed.setdefault(columns[-1]['field'], []).append(columns[-1])
    for field_name, cols in claimed.items():  # two columns proposing the same field: both ambiguous, the user decides
        if len(cols) > 1:
            for c in cols:
                c.update(level='AMBIGUOUS', field='')
    key = (current or {}).get('key') or KEY_FIELD.get(kind, '')
    mapped = {c['field'] for c in columns if c['field']}
    status_col = next((c['header'] for c in columns if c['field'] == 'status'), None)
    status_map = {}
    allowed = ENUMS.get((kind, 'status'), ())
    if status_col and allowed:
        idx = headers.index(status_col)
        for r in rows:
            v = r[idx] if idx < len(r) else ''
            word = org_status.get(_dict_norm(v)) or STATUS_WORDS.get(v.casefold())
            if v and v.upper() not in allowed and word in allowed:
                status_map[v] = word
    department_map = {}
    dept_col = next((c['header'] for c in columns if c['field'] == 'department'), None)
    if dept_col and aliases:
        idx = headers.index(dept_col)
        for r in rows:
            v = r[idx] if idx < len(r) else ''
            if v and aliases.get(_dict_norm(v)) and aliases[_dict_norm(v)] != v:
                department_map[v] = aliases[_dict_norm(v)]
    return {'kind': kind, 'sheets': names, 'sheet': sheet, 'header_row': header_row, 'headers': headers, 'rows': rows[:8], 'total': total,
            'department_map': department_map,
            'columns': columns, 'key': key if key in mapped else '', 'required': REQUIRED_FIELDS.get(kind, ()), 'status_map': status_map,
            'fields': FIELDS_BY_KIND.get(kind, ()), 'detected': best is not None}


def config_from_proposal(proposal: dict, chosen: dict[str, str], key: str, status_map: dict | None = None) -> dict:
    """The configuration the user CONFIRMED in the simple mode (header -> field as chosen; empty = not imported)."""
    required = set(REQUIRED_FIELDS.get(proposal['kind'], ())) | {key}
    columns = {}
    for c in proposal['columns']:
        field = (chosen.get(c['header']) or '').strip()
        if field:
            columns[c['header']] = {'field': field, 'type': FIELD_TYPE.get(field, 'text'), 'required': field in required}
    return {'sheet': proposal['sheet'], 'header_row': proposal['header_row'], 'key': key, 'columns': columns,
            'status_map': dict(status_map if status_map is not None else proposal['status_map']),
            'department_map': dict(proposal.get('department_map') or {})}


def engine_id(source: dict) -> str:
    """Source identifier in the data store: the primary workbook keeps its path (P00 contract), others their id."""
    return source['path'] if source['is_primary'] else source['source_id']


class ConnectError(ValueError):
    """User-facing (Polish) import/configuration problem."""


def file_sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def mapping_hash(config: dict) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _workbook(raw: bytes) -> Any:
    try:
        return safe_workbook(raw)
    except InputError as exc:
        from .web.i18n import error_text
        raise ConnectError(f'Plik odrzucony: {error_text(exc)} ({exc}). Wymagany jest skoroszyt .xlsx bez makr i połączeń.') from exc
    except Exception as exc:
        raise ConnectError('Plik nie jest poprawnym skoroszytem XLSX — zapisz go ponownie w Excelu jako .xlsx.') from exc


class Padded(int):
    """A whole number shown with leading zeros by its cell format (004712 kept as 4712 with the format 000000): as text it
    is what the user sees in Excel, as a number it stays a number."""
    shown: str


def _padded(cell) -> Any:
    value = cell.value
    if type(value) not in (int, float):
        return value
    fmt = getattr(cell, 'number_format', '') or ''
    if len(fmt) > 1 and not fmt.strip('0') and float(value).is_integer() and value >= 0:
        out = Padded(int(value))
        out.shown = f'{int(value):0{len(fmt)}d}'
        return out
    return value


def _header(value: Any) -> str:
    return ' '.join(_text(value).split())  # line breaks (Alt+Enter) and repeated spaces inside a header


def _text(value: Any) -> str:
    if value is None:
        return ''
    if isinstance(value, Padded):
        return value.shown
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip()


def sheets(raw: bytes) -> list[str]:
    wb = _workbook(raw)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def table(raw: bytes, sheet: str, header_row: int) -> tuple[list[str], list[tuple[int, list[Any]]]]:
    if not 1 <= header_row <= MAX_HEADER_ROW:
        raise ConnectError(f'Wiersz nagłówków musi być liczbą od 1 do {MAX_HEADER_ROW}.')
    wb = _workbook(raw)
    try:
        if sheet not in wb.sheetnames:
            raise ConnectError('Wybrany arkusz nie istnieje w pliku.')
        headers: list[str] | None = None
        rows: list[tuple[int, list[Any]]] = []
        for index, cells in enumerate(wb[sheet].iter_rows(), 1):
            if index > header_row + MAX_DATA_ROWS:
                raise ConnectError(f'Arkusz ma więcej niż {MAX_DATA_ROWS} wierszy danych.')
            bad = next((c for c in cells if c.data_type in ('f', 'e')), None)
            if bad is not None:
                letter = getattr(bad, 'column_letter', '') or openpyxl_letter(cells.index(bad) + 1)
                raise ConnectError(f'Wiersz {index}, kolumna {letter}: formuły i komórki z błędem są niedozwolone (dane nie są przeliczane). '
                                   'Wklej w to miejsce wartości (Wklej specjalnie → Wartości) i zapisz plik.')
            values = [_padded(c) for c in cells]
            if index == header_row:
                headers = [_header(v) for v in values]
            elif index > header_row and any(_text(v) for v in values):
                rows.append((index, values))
    finally:
        wb.close()
    if not headers or not any(headers):
        raise ConnectError('Wybrany wiersz nagłówków jest pusty.')
    named = [h.casefold() for h in headers if h]
    dupes = sorted({h for h in named if named.count(h) > 1})
    if dupes:
        raise ConnectError('Powtórzone nagłówki kolumn: ' + ', '.join(dupes))
    return headers, rows


def structure_notes(raw: bytes, config: dict) -> list[str]:
    """What the user should know about the sheet although its rows can be read: cells merged over several data rows (Excel
    keeps the value only in the first one) and columns that are not part of the approved mapping."""
    notes = []
    headers, _ = table(raw, config['sheet'], config['header_row'])
    mapped = {_header(h).casefold() for h in config['columns']}
    new = [h for h in headers if h and h.casefold() not in mapped]
    if new:
        notes.append('Kolumny spoza przypisania (nie są importowane): ' + ', '.join(new[:12]) + ('…' if len(new) > 12 else ''))
    wb = _workbook(raw)
    try:
        path = str(getattr(wb[config['sheet']], '_worksheet_path', '') or '').lstrip('/')
    finally:
        wb.close()
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            xml = z.read(path)
    except (KeyError, zipfile.BadZipFile):
        return notes
    positions = {i for i, h in enumerate(headers, 1) if h.casefold() in mapped}
    merged = []
    for ref in re.findall(rb'<(?:\w+:)?mergeCell\s+ref="([A-Z]+\d+:[A-Z]+\d+)"', xml):
        left, top, right, bottom = range_boundaries(ref.decode())
        if bottom > top and bottom > config['header_row'] and positions & set(range(left, right + 1)):
            merged.append(ref.decode())
    if merged:
        notes.append('Scalone komórki w wierszach danych: ' + ', '.join(merged[:8]) + ('…' if len(merged) > 8 else '')
                     + ' — Excel trzyma wartość tylko w pierwszym wierszu, pozostałe są puste. Rozdziel komórki i powtórz wartość.')
    return notes


def preview_table(raw: bytes, sheet: str, header_row: int) -> tuple[list[str], list[list[str]], int]:
    headers, rows = table(raw, sheet, header_row)
    return headers, [[_text(v) for v in values][:len(headers)] for _, values in rows[:PREVIEW_ROWS]], len(rows)


def validate_config(config: dict, source_type: str) -> dict:
    kind = KIND_BY_TYPE.get(source_type)
    if kind is None:
        raise ConnectError('Źródło główne Tasks używa kontraktu arkusza P00/P02; mapowanie dotyczy źródeł dodatkowych.')
    try:
        header_row = int(config.get('header_row', 1))
    except (TypeError, ValueError) as exc:
        raise ConnectError('Wiersz nagłówków musi być liczbą.') from exc
    columns, fields = {}, []
    for header, spec in (config.get('columns') or {}).items():
        field = str(spec.get('field', '')).strip()
        if not field:
            continue  # ignored column
        if not FIELD_NAME.fullmatch(field):
            raise ConnectError(f'Pole „{field}”: małe litery, cyfry i podkreślenia, zaczynając od litery.')
        if spec.get('type', 'text') not in FIELD_TYPES:
            raise ConnectError(f'Kolumna „{header}”: nieznany typ danych.')
        columns[str(header)] = {'field': field, 'type': spec.get('type', 'text'), 'required': bool(spec.get('required'))}
        fields.append(field)
    if not columns:
        raise ConnectError('Zmapuj co najmniej jedną kolumnę.')
    dupes = sorted({f for f in fields if fields.count(f) > 1})
    if dupes:
        raise ConnectError('Kilka kolumn wskazuje to samo pole: ' + ', '.join(dupes))
    key = str(config.get('key', ''))
    if key not in fields:
        raise ConnectError('Wybierz identyfikator biznesowy spośród zmapowanych pól.')
    missing = [f for f in REQUIRED_FIELDS.get(kind, ()) if f not in fields]
    if missing:
        raise ConnectError(f'Dla typu {source_type} wymagane są pola: ' + ', '.join(missing))
    status_map = {str(k).strip(): str(v).strip() for k, v in (config.get('status_map') or {}).items() if str(k).strip()}
    if len(status_map) > 200:
        raise ConnectError('Zbyt wiele reguł normalizacji statusów.')
    department_map = {str(k).strip(): str(v).strip() for k, v in (config.get('department_map') or {}).items() if str(k).strip()}
    if len(department_map) > 200:
        raise ConnectError('Zbyt wiele reguł zamiany nazw działów.')
    out = {'sheet': str(config.get('sheet', '')), 'header_row': header_row, 'kind': kind, 'key': key,
           'columns': columns, 'status_map': status_map}
    if department_map:  # Sprint 10: organisation department aliases, approved with the mapping
        out['department_map'] = department_map
    return out


def _convert(value: Any, ftype: str) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        return ''
    if ftype == 'text':
        return _text(value)  # text cells keep leading zeros (e.g. "007")
    if ftype == 'number':
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return _text(int(value) if isinstance(value, Padded) else value)
        text = re.sub(r'\s', '', str(value)).replace(',', '.')  # also the non-breaking space of thousands
        if not math.isfinite(float(text)):  # float() accepts "nan" and "inf"
            raise ValueError('number')
        return text
    if ftype == 'date':
        if isinstance(value, str) and re.fullmatch(r'\d{1,2}\.\d{1,2}\.\d{4}', value.strip()):
            d, m, y = value.strip().split('.')
            return date(int(y), int(m), int(d)).isoformat()
        try:
            return day(value, optional=True).isoformat()
        except (InputError, AttributeError) as exc:
            raise ValueError('date') from exc
    text = _text(value).casefold()
    if text in TRUE:
        return 'true'
    if text in FALSE:
        return 'false'
    raise ValueError('bool')


def parse(raw: bytes, config: dict, owner_department: str = '') -> tuple[list[tuple], list[dict]]:
    headers, rows = table(raw, config['sheet'], config['header_row'])
    index = {h.casefold(): i for i, h in enumerate(headers) if h}
    absent = [h for h in config['columns'] if _header(h).casefold() not in index]
    if absent:
        raise ConnectError('Brak kolumn w arkuszu: ' + ', '.join(absent))
    status_map = {k.casefold(): v for k, v in config.get('status_map', {}).items()}
    department_map = {k.casefold(): v for k, v in config.get('department_map', {}).items()}
    entities, errors, seen = [], [], {}
    for row_index, values in rows:
        fields, problems = {}, []
        for header, spec in config['columns'].items():
            position = index[_header(header).casefold()]
            try:
                value = _convert(values[position] if position < len(values) else None, spec['type'])
            except (ValueError, OverflowError):
                problems.append(f'{header}: niepoprawna wartość ({spec["type"]}) — {TYPE_HINTS[spec["type"]]}')
                continue
            if spec['field'] == 'status' and value:
                value = status_map.get(value.casefold(), value)
            if spec['field'] == 'department' and value:
                value = department_map.get(value.casefold(), value)
            if not value and spec['required']:
                problems.append(f'{header}: pole wymagane')
            elif value:
                fields[spec['field']] = value
        key = fields.get(config['key'], '')
        if not key:
            problems.append('brak identyfikatora biznesowego')
        elif key in seen:
            problems.append(f'duplikat identyfikatora {key} (pierwszy w wierszu {seen[key]})')
        for first, last in PLAN_ORDER.get(config['kind'], ()):
            if fields.get(first) and fields.get(last) and fields[last] < fields[first]:
                problems.append(f'{last}: data {fields[last]} wcześniejsza niż {first} {fields[first]}')
        for (kind, field), allowed in ENUMS.items():
            if kind == config['kind'] and fields.get(field) and fields[field] not in allowed:
                from .web.i18n import t
                problems.append(f'{field}: wartość „{fields[field]}” spoza dozwolonych ({", ".join(f"{t(a)} = {a}" for a in allowed)}) — '
                                'popraw ją w pliku albo przypisz w kroku normalizacji statusów')
        if problems:
            errors.append({'row': row_index, 'key': key, 'errors': problems})
            continue
        seen[key] = row_index
        if owner_department and 'department' not in fields:
            fields['department'] = owner_department
        entities.append((config['kind'], key, row_index, fields))
    return entities, errors


def _records(conn_data: sqlite3.Connection, project_id: str, source_id: str, kind: str, moment: str) -> dict[str, dict] | None:
    got = raw_state_at(conn_data, project_id, source_id, moment)
    return None if got is None else {k: f for (kd, k), f in got[0].items() if kd == kind}


def _relation_issues(conn_ctl, conn_data, source: dict, incoming: dict[str, dict], moment: str) -> list[str]:
    """Impact of the incoming rows on explicit relations: records that would become orphans or lose their links."""
    issues = []
    kinds = {s['source_id']: KIND_BY_TYPE.get(s['type']) for s in control.sources(conn_ctl, source['project_id'])}
    for name, fsrc, ffield, tsrc, tfield, _card in conn_ctl.execute(
            'SELECT name, from_source_id, from_field, to_source_id, to_field, cardinality FROM source_relations '
            'WHERE project_id = ? AND active = 1 AND (from_source_id = ? OR to_source_id = ?)',
            (source['project_id'], source['source_id'], source['source_id'])).fetchall():
        anchor_side = fsrc == source['source_id']
        other_id, mine, theirs = (tsrc, ffield, tfield) if anchor_side else (fsrc, tfield, ffield)
        other_rows = _records(conn_data, source['project_id'], other_id, kinds.get(other_id) or '', moment) \
            if kinds.get(other_id) else None
        if other_rows is None:
            issues.append(f'{name}: źródło {other_id} jest niedostępne lub nie było importowane — relacji nie sprawdzono')
            continue
        mine_values = {f.get(mine) for f in incoming.values() if f.get(mine)}
        their_values = {f.get(theirs) for f in other_rows.values() if f.get(theirs)}
        if anchor_side:
            lost = sorted(their_values - mine_values)
            if lost:
                issues.append(f'{name}: {len(lost)} rekordów w {other_id} straci powiązanie (np. {lost[0]})')
        else:
            orphans = sorted(mine_values - their_values)
            if orphans:
                issues.append(f'{name}: {len(orphans)} wartości bez rekordu w {other_id} (np. {orphans[0]})')
    return issues


PREVIEW_TTL = timedelta(minutes=30)
UPLOAD_GRACE_SECONDS = 24 * 3600


def snapshot_identity(file_hash: str, cfg_hash: str, owner: str, source_type: str) -> str:
    """C01: one normalised snapshot per (file, mapping, interpretation parameters such as owner and type)."""
    return hashlib.sha256(json.dumps(['connect-snapshot-v1', file_hash, cfg_hash, owner or '', source_type],
                                     ensure_ascii=False).encode()).hexdigest()


def _activation(conn_data, project_id: str, source_id: str) -> int:
    return conn_data.execute('SELECT coalesce(max(id), 0) FROM snapshot_activations WHERE project_id = ? AND source_id = ?',
                             (project_id, source_id)).fetchone()[0]


def _next_mapping_version(source: dict, cfg: dict) -> int:
    old = source.get('config') or {}
    return source['mapping_version'] if old == cfg or not old else source['mapping_version'] + 1


def preview(conn_data, conn_ctl, source: dict, raw: bytes, config: dict, now: datetime, actor: dict | None = None,
            security_now: datetime | None = None) -> dict:
    """Validation and impact without touching the active project state. Returns a one-time approval token bound to
    the user, the source settings version, the mapping version, the source state used for the impact and a TTL.
    PF-002: only the project's data operator (a system actor when `actor` is None)."""
    if actor is not None:
        control.require_source_operator(conn_ctl, actor, source['project_id'])
    cfg = validate_config(config, source['type'])
    entities, errors = parse(raw, cfg, source.get('owner') or '')
    moment = utc_stamp(now)
    current = _records(conn_data, source['project_id'], source['source_id'], cfg['kind'], moment) or {}
    incoming = {k: f for _, k, _, f in entities}
    added = sorted(set(incoming) - set(current))
    removed = sorted(set(current) - set(incoming))
    modified = sorted(k for k in set(incoming) & set(current) if incoming[k] != current[k])
    summary = {'valid': len(entities), 'invalid': len(errors), 'errors': errors[:50], 'added': added[:50], 'added_count': len(added),
               'modified': modified[:50], 'modified_count': len(modified), 'removed': removed[:50], 'removed_count': len(removed),
               'conflicts': [e for e in errors if any('duplikat' in p for p in e['errors'])][:50],
               'relation_issues': _relation_issues(conn_ctl, conn_data, source, incoming, moment), 'structure_notes': structure_notes(raw, cfg),
               'sample': [{'key': k, **f} for _, k, _, f in entities[:10]]}
    token, sha, mh = secrets.token_urlsafe(24), file_sha(raw), mapping_hash(cfg)
    expires = utc_stamp((security_now or datetime.now(timezone.utc)) + PREVIEW_TTL)
    version = _next_mapping_version(source, cfg)
    conn_ctl.execute('INSERT INTO import_previews (token, project_id, source_id, sha256, mapping_hash, config_json, summary_json, '
                     'created_at, state, actor, source_version, mapping_version, state_ref, identity, expires_at) '
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?, ?, ?, ?)",
                     (token, source['project_id'], source['source_id'], sha, mh, json.dumps(cfg, ensure_ascii=False),
                      json.dumps(summary, ensure_ascii=False), moment, (actor or {}).get('username', ''), source['config_version'],
                      version, _activation(conn_data, source['project_id'], source['source_id']),
                      snapshot_identity(sha, mh, source.get('owner') or '', source['type']), expires))
    return {**summary, 'token': token, 'sha256': sha, 'mapping_hash': mh, 'config': cfg, 'mapping_version': version, 'expires_at': expires}


UPLOAD_NAME = 32  # hex characters of the SHA-256 in the file name: keeps Windows paths under 260 characters


def upload_path(root: Path, project_id: str, sha: str) -> Path:
    """Content-addressed copy; the name is a SHA-256 prefix (the full hash is verified on every read)."""
    return root / 'projects' / project_id / 'uploads' / f'{sha[:UPLOAD_NAME]}.xlsx'


def store_upload(root: Path, project_id: str, raw: bytes) -> str:
    """Keep a copy of an uploaded file in the project's upload folder; the name is the content hash."""
    if len(raw) > MAX_FILE:
        raise ConnectError('Plik jest większy niż dopuszczalne 5 MB.')
    _workbook(raw).close()  # reject unsafe packages before storing anything
    sha = file_sha(raw)
    target = upload_path(root, project_id, sha)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_bytes(raw)
    return sha


def read_upload(root: Path, project_id: str, sha: str) -> bytes:
    if not re.fullmatch(r'[0-9a-f]{64}', sha or ''):
        raise ConnectError('Nieprawidłowy identyfikator pliku.')
    path = upload_path(root, project_id, sha)
    if not path.is_file() or path.is_symlink():
        raise ConnectError('Nie znaleziono przesłanego pliku — prześlij go ponownie.')
    raw = path.read_bytes()
    if file_sha(raw) != sha:  # integrity: the stored copy must be exactly the file that was approved
        raise ConnectError('Kopia przesłanego pliku jest niezgodna z oczekiwaną sumą kontrolną — prześlij plik ponownie.')
    return raw


def read_monitored(root: Path, source: dict) -> bytes:
    rel = control.validate_source_path(root, source['path'])
    path = root / rel
    if path.is_symlink():
        raise ConnectError('Źródło jest dowiązaniem — odrzucono.')
    with path.open('rb') as stream:
        raw = stream.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise ConnectError('Plik źródła przekracza 5 MB.')
    return raw


def routing_context(conn_data, entry: dict | None, source_id: str, moment: str) -> dict:
    """Raw entities of the project's other usable (active, available, fresh) sources, used only for recipient routing."""
    if not entry:
        return {}
    return project_state(conn_data, entry, moment, exclude=source_id)['raw']


def _finalize(conn_ctl, token: str, actor: dict, result: dict, recovered: bool) -> None:
    """Control-database half of an import in ONE transaction: mapping/config, token use and audit together."""
    with control._tx(conn_ctl, actor):
        row = conn_ctl.execute("SELECT project_id, source_id, sha256, mapping_version, config_json, identity FROM import_previews "
                               "WHERE token = ? AND state = 'COMMITTING'", (token,)).fetchone()
        if row is None:
            raise ConnectError('Import nie jest w toku.')
        cfg = json.loads(row[4])
        current = conn_ctl.execute('SELECT config_json, config_version FROM data_sources WHERE source_id = ?', (row[1],)).fetchone()
        expected = conn_ctl.execute('SELECT source_version FROM import_previews WHERE token = ?', (token,)).fetchone()[0]
        if json.loads(current[0]) != cfg:
            if current[1] == expected:  # A03: only on top of the settings the preview was made with — never over newer ones
                conn_ctl.execute('UPDATE data_sources SET config_json = ?, mapping_version = ?, config_version = config_version + 1 '
                                 'WHERE source_id = ? AND config_version = ?', (json.dumps(cfg, ensure_ascii=False), row[3], row[1], expected))
            else:
                control.audit(conn_ctl, actor, 'SOURCE_IMPORT_CONFIG_KEPT', project_id=row[0], target=row[1],
                              new={'kept_config_version': current[1], 'preview_config_version': expected})
        conn_ctl.execute("UPDATE import_previews SET state = 'USED', used = 1 WHERE token = ?", (token,))
        control.audit(conn_ctl, actor, 'SOURCE_IMPORTED', project_id=row[0], target=row[1],
                      new={'sha256': row[2], 'snapshot_identity': row[5], 'mapping_version': row[3],
                           'outcome': result.get('outcome'), 'recovered': recovered})


def recover_imports(conn_data, conn_ctl) -> int:
    """C02: finish or release imports interrupted between the two databases. An import whose snapshot identity is the
    source's active snapshot is completed in the control database; otherwise its approval is released for retry."""
    rows = conn_ctl.execute("SELECT token, project_id, source_id, identity, actor FROM import_previews WHERE state = 'COMMITTING'").fetchall()
    for token, pid, sid, identity, who in rows:
        latest = conn_data.execute('SELECT s.sha256 FROM snapshot_activations a JOIN snapshots s ON s.id = a.snapshot_id '
                                   'WHERE a.project_id = ? AND a.source_id = ? ORDER BY a.id DESC LIMIT 1', (pid, sid)).fetchone()
        system = {'id': None, 'username': who or 'system'}
        if latest and latest[0] == identity:
            _finalize(conn_ctl, token, system, {'outcome': 'RECOVERED'}, recovered=True)
        else:
            with control._tx(conn_ctl):
                conn_ctl.execute("UPDATE import_previews SET state = 'PENDING' WHERE token = ? AND state = 'COMMITTING'", (token,))
                control.audit(conn_ctl, system, 'SOURCE_IMPORT_RELEASED', project_id=pid, target=sid, result='ERROR')
    return len(rows)


def commit(conn_data, conn_ctl, root: Path, source: dict, token: str, raw: bytes, actor: dict, as_of: date,
           now: datetime, workflow: dict | None, entry: dict | None = None, security_now: datetime | None = None) -> dict:
    """Saga across the control and data databases: validate the approval -> keep the file copy -> reserve the token ->
    record the snapshot (idempotent by identity) -> finalize config + token + audit in one control transaction.
    A failure is never reported as success; an interrupted import is completed or released by recover_imports()."""
    control.require_admin(actor)
    control.require_source_operator(conn_ctl, actor, source['project_id'])  # PF-002 (again in the reservation below)
    recover_imports(conn_data, conn_ctl)
    row = conn_ctl.execute('SELECT sha256, mapping_hash, config_json, state, actor, source_version, mapping_version, state_ref, '
                           'expires_at, identity, project_id FROM import_previews WHERE token = ? AND source_id = ?',
                           (token, source['source_id'])).fetchone()
    if row is None or row[3] == 'USED':
        raise ConnectError('Podgląd wygasł lub został już użyty — wykonaj nowy podgląd.')
    if row[3] == 'COMMITTING':
        raise ConnectError('Import tego podglądu jest w toku.')
    if row[4] != actor.get('username'):
        raise ConnectError('Podgląd przygotował inny użytkownik — wykonaj własny podgląd.')
    if not row[8] or row[8] < utc_stamp(security_now or datetime.now(timezone.utc)):
        raise ConnectError('Podgląd wygasł — wykonaj nowy podgląd.')
    cfg = json.loads(row[2])
    if file_sha(raw) != row[0] or mapping_hash(cfg) != row[1]:
        raise ConnectError('Plik lub mapowanie zmieniły się od podglądu — wykonaj nowy podgląd.')
    fresh = _load_source(conn_ctl, source['source_id'])
    if fresh['config_version'] != row[5] or not fresh['active'] or fresh['project_id'] != row[10]:
        raise ConnectError('Zmieniły się ustawienia źródła od podglądu — wykonaj nowy podgląd.')
    if _activation(conn_data, fresh['project_id'], fresh['source_id']) != row[7]:
        raise ConnectError('Zmienił się stan źródła od podglądu (inny import) — wykonaj nowy podgląd.')
    entities, errors = parse(raw, cfg, fresh.get('owner') or '')
    if errors:
        raise ConnectError(f'Import zatrzymany: {len(errors)} błędnych wierszy. Popraw plik i wykonaj nowy podgląd.')
    try:
        store_upload(root, fresh['project_id'], raw)
    except (OSError, ConnectError) as exc:
        raise ConnectError('Import nie został zapisany: nie udało się zachować kopii pliku. Stan projektu bez zmian.') from exc
    with control._tx(conn_ctl, actor):
        # PF-002: a designation withdrawn after the preview wins — checked in the same transaction as the reservation
        control.require_source_operator(conn_ctl, actor, fresh['project_id'])
        now_cfg = conn_ctl.execute('SELECT config_version, active FROM data_sources WHERE source_id = ?', (fresh['source_id'],)).fetchone()
        if now_cfg is None or now_cfg[0] != row[5] or not now_cfg[1]:  # A03: settings changed while the file was parsed
            raise ConnectError('Zmieniły się ustawienia źródła od podglądu — wykonaj nowy podgląd.')
        if conn_ctl.execute("UPDATE import_previews SET state = 'COMMITTING' WHERE token = ? AND state = 'PENDING'", (token,)).rowcount != 1:
            raise ConnectError('Podgląd został już użyty — wykonaj nowy podgląd.')
    snapshot = Snapshot(fresh['project_id'], fresh['source_id'], row[9], (), tuple(entities), row[0], row[6], row[1])
    try:  # A03: the preview's source state (state_ref) is re-checked inside the data transaction that records it
        result = record_source(conn_data, snapshot, as_of, now, workflow, routing_context(conn_data, entry, fresh['source_id'], utc_stamp(now)),
                               expected_activation=row[7])
    except Exception as exc:
        stale = getattr(exc, 'code', '') == 'STALE_PREVIEW'
        with control._tx(conn_ctl):  # release without re-checking the actor: the approval must never stay reserved
            conn_ctl.execute("UPDATE import_previews SET state = 'PENDING' WHERE token = ? AND state = 'COMMITTING'", (token,))
            control.audit(conn_ctl, actor, 'SOURCE_IMPORT_STALE' if stale else 'SOURCE_IMPORT_FAILED', project_id=fresh['project_id'],
                          target=fresh['source_id'], new={'sha256': row[0]}, result='ERROR')
        if stale:
            raise ConnectError('Zmienił się stan źródła od podglądu (inny import zapisał nowsze dane) — wykonaj nowy podgląd.') from exc
        raise ConnectError('Import nie został zapisany (błąd zapisu danych). Stan projektu bez zmian — możesz ponowić zatwierdzenie.') from exc
    try:
        _finalize(conn_ctl, token, actor, result, recovered=False)
    except Exception as exc:
        raise ConnectError('Import niedokończony: dane zapisano, a konfiguracja zostanie uzgodniona przy odzyskiwaniu. '
                           'Nie traktuj go jako zakończonego.') from exc
    detect_consolidated(conn_data, entry, now)
    return result


def ingest(conn_data, root: Path, source: dict, as_of: date, now: datetime, workflow: dict | None,
           entry: dict | None = None, raw: bytes | None = None, observation: int | None = None) -> dict:
    """Re-read a monitored source with its approved mapping. A failure never removes the source's history.
    `raw`: content already fetched and checked by a source adapter (source_io); otherwise the local file is read.
    PF-004: `observation` is reserved before the read (by the adapter when it fetched `raw`); a result older than an
    already persisted read of the source has no effect (outcome SUPERSEDED)."""
    if observation is None:
        observation = begin_observation(conn_data, source['project_id'], source['source_id'])
    try:
        raw = read_monitored(root, source) if raw is None else raw
        cfg = validate_config(source.get('config') or {}, source['type'])
        entities, errors = parse(raw, cfg, source.get('owner') or '')
        code = 'IMPORT_INVALID_ROWS' if errors else None
    except FileNotFoundError:
        code = 'SOURCE_UNAVAILABLE'
    except (OSError, ConnectError, control.ControlError):
        code = 'IMPORT_REJECTED'
    if code:
        if not record_source_failure(conn_data, source['project_id'], source['source_id'], code, as_of, now, workflow, observation):
            return {'outcome': 'SUPERSEDED', 'error_code': None}
        return {'outcome': 'FAILED', 'error_code': code}
    sha, mh = file_sha(raw), mapping_hash(cfg)
    snapshot = Snapshot(source['project_id'], source['source_id'], snapshot_identity(sha, mh, source.get('owner') or '', source['type']),
                        (), tuple(entities), sha, source['mapping_version'], mh)
    result = record_source(conn_data, snapshot, as_of, now, workflow, routing_context(conn_data, entry, source['source_id'], utc_stamp(now)),
                           observation=observation)
    if result['outcome'] != 'SUPERSEDED':
        detect_consolidated(conn_data, entry, now)
    return result


def _freshness(entry: dict, moment: str) -> tuple[date, int]:
    max_age = reports.thresholds_for(entry.get('workflow') or {})['source_max_age_days']
    return reports.warsaw(datetime.fromisoformat(moment.replace('Z', '+00:00'))).date(), max_age


def project_state(conn_data, entry: dict, moment: str, usable: set[str] | None = None, exclude: str | None = None) -> dict:
    """The authoritative consolidated project model (project_flow/model.py) with the project's freshness threshold."""
    today, max_age = _freshness(entry, moment)
    return model.project_state(conn_data, entry, moment, today, max_age, usable, exclude)


def consolidated_state(conn_data, entry: dict, moment: str, usable: set[str] | None = None
                       ) -> tuple[dict | None, list[dict], list[dict]]:
    """Compatibility view of project_state(): (derived state or None, additional source statuses, conflicts)."""
    ps = project_state(conn_data, entry, moment, usable)
    return ps['state'], [{**s, 'available': s['usable']} for s in ps['sources']], ps['conflicts']


def detect_consolidated(conn_data, entry: dict | None, now: datetime, force: bool = False) -> list[str]:
    """C09 + P05: readiness and handoff-state changes of the consolidated model (several sources and/or application
    decisions), only on a complete (FULL) model. `force` establishes the baseline of a single-source project before
    its first application decision."""
    if not entry or not (force or is_consolidated(conn_data, entry['project_id'], entry)):
        return []
    ps = project_state(conn_data, entry, utc_stamp(now))
    if ps['status'] != 'FULL' or ps['state'] is None:
        return []
    return record_consolidated(conn_data, entry['project_id'], ps['state'], ps['state'], {'sources': ps['used']},
                               entry.get('workflow'), now)


def cleanup(conn_ctl, root: Path, now: datetime) -> dict:
    """C03 retention: expired unused previews; upload copies referenced by no open preview and by no source's latest
    import, older than a grace period (wizard steps before the preview keep their fresh upload)."""
    stamp = utc_stamp(now)
    with control._tx(conn_ctl):
        previews = conn_ctl.execute("DELETE FROM import_previews WHERE state = 'PENDING' AND expires_at <> '' AND expires_at < ?",
                                    (stamp,)).rowcount
    keep = {sha for (sha,) in conn_ctl.execute("SELECT sha256 FROM import_previews WHERE state IN ('PENDING', 'COMMITTING')")}
    keep |= {sha for (sha,) in conn_ctl.execute(
        "SELECT sha256 FROM import_previews p WHERE state = 'USED' AND rowid = (SELECT max(rowid) FROM import_previews q "
        "WHERE q.source_id = p.source_id AND q.state = 'USED')")}
    files = 0
    limit = time.time() - UPLOAD_GRACE_SECONDS
    for path in (root / 'projects').glob('*/uploads/*.xlsx'):
        if path.stem not in {k[:UPLOAD_NAME] for k in keep} and not path.is_symlink() and path.stat().st_mtime < limit:
            path.unlink()
            files += 1
    return {'previews': previews, 'files': files}


def device_cards(conn_data, conn_ctl, entry: dict, moment: str, scope: acl.Scope | None = None, ps: dict | None = None) -> dict:
    """Cards joined only through explicitly configured relations; diagnostics for missing keys, duplicates,
    ambiguous 1:1 matches and orphans. Unavailable sources are reported, never filled with older data.

    PF-006: every record carries its provenance (`meta`: source, kind, record key) and, when the consolidated model keeps
    another source's record for the same key (source priority), that winning source — a card never silently shows a
    value other screens do not use. With a department `scope` the cards are projected record by record by
    acl.project_cards (diagnostics are for the coordinator only)."""
    ps = ps if ps is not None else project_state(conn_data, entry, moment)  # Sprint 09: a page reuses its one projection
    usable = {s['source_id'] for s in ps['sources'] if s['usable']}
    every = control.sources(conn_ctl, entry['project_id'])
    kinds = {s['source_id']: KIND_BY_TYPE.get(s['type'], '') for s in every}
    srcs = {s['source_id']: s for s in every if s['active'] and s['source_id'] in usable}
    origin = ps.get('origin') or {}

    def provenance(sid: str, kind: str, key: str, join: str) -> dict:
        winner = origin.get((kind, key))
        return {'source_id': sid, 'kind': kind, 'record_key': key, 'join_field': join,
                'model_source': winner if winner and winner != sid else None}
    relations = conn_ctl.execute('SELECT name, from_source_id, from_field, to_source_id, to_field, cardinality FROM source_relations '
                                 'WHERE project_id = ? AND active = 1 ORDER BY id', (entry['project_id'],)).fetchall()
    cache: dict[str, dict | None] = {}

    def rows_of(sid: str) -> dict | None:
        if sid not in cache:
            src = srcs.get(sid)
            cache[sid] = None if src is None or src['type'] not in KIND_BY_TYPE else \
                _records(conn_data, entry['project_id'], sid, KIND_BY_TYPE[src['type']], moment)
        return cache[sid]

    cards: dict[str, dict] = {}
    diagnostics: list[dict] = []
    for name, fsrc, ffield, tsrc, tfield, card in relations:
        anchors, targets = rows_of(fsrc), rows_of(tsrc)
        for sid, rows in ((fsrc, anchors), (tsrc, targets)):
            if rows is None:
                diagnostics.append({'kind': 'SOURCE_UNAVAILABLE', 'relation': name, 'detail': f'{sid}: brak aktualnych danych'})
        if anchors is None:
            continue
        by_value: dict[str, list[str]] = {}
        for key, f in anchors.items():
            value = f.get(ffield, '')
            if not value:
                diagnostics.append({'kind': 'MISSING_KEY', 'relation': name, 'detail': f'{fsrc} {key}: brak pola {ffield}'})
                continue
            by_value.setdefault(value, []).append(key)
        for value, keys in by_value.items():
            if len(keys) > 1:
                diagnostics.append({'kind': 'DUPLICATE', 'relation': name, 'detail': f'{fsrc}: {value} w rekordach {", ".join(keys)}'})
            c = cards.setdefault(value, {'key': value, 'records': {}, 'meta': {}, 'links': {}})
            if fsrc not in c['records']:
                c['records'][fsrc] = anchors[keys[0]]
                c['meta'][fsrc] = provenance(fsrc, kinds.get(fsrc, ''), keys[0], ffield)
            matches = [] if targets is None else [{'key': k, **f} for k, f in sorted(targets.items()) if f.get(tfield) == value]
            if card == '1:1' and len(matches) > 1:
                diagnostics.append({'kind': 'AMBIGUOUS', 'relation': name, 'detail': f'{value}: {len(matches)} dopasowania w {tsrc}'})
            c['links'][name] = {'source': tsrc, 'kind': kinds.get(tsrc, ''), 'field': tfield, 'available': targets is not None,
                                'matches': matches,
                                'meta': {m['key']: provenance(tsrc, kinds.get(tsrc, ''), m['key'], tfield) for m in matches}}
        if targets is not None:
            for key, f in sorted(targets.items()):
                if f.get(tfield) and f.get(tfield) not in by_value:
                    diagnostics.append({'kind': 'ORPHAN', 'relation': name, 'detail': f'{tsrc} {key}: {tfield}={f.get(tfield)} bez rekordu w {fsrc}'})
    result = [cards[k] for k in sorted(cards)]
    if scope is not None and not scope.is_pm:
        result, diagnostics = acl.project_cards(result, ps['state'] or {}, scope), []
    return {'cards': result, 'diagnostics': diagnostics,
            'relations': [{'name': r[0], 'from': f'{r[1]}.{r[2]}', 'to': f'{r[3]}.{r[4]}', 'cardinality': r[5]} for r in relations]}


def save_template(conn_ctl, actor: dict, name: str, source_type: str, config: dict) -> int:
    control.require_admin(actor)
    name = name.strip()
    if not 2 <= len(name) <= 80:
        raise ConnectError('Nazwa szablonu musi mieć od 2 do 80 znaków.')
    cfg = validate_config(config, source_type)
    version = (conn_ctl.execute('SELECT max(version) FROM mapping_templates WHERE name = ?', (name,)).fetchone()[0] or 0) + 1
    conn_ctl.execute('INSERT INTO mapping_templates (name, source_type, version, config_json, created_at, created_by) VALUES (?, ?, ?, ?, ?, ?)',
                     (name, source_type, version, json.dumps(cfg, ensure_ascii=False), utc_stamp(datetime.now(timezone.utc)), actor['username']))
    control.audit(conn_ctl, actor, 'MAPPING_TEMPLATE_SAVED', target=f'{name} v{version}', new={'type': source_type})
    return version


def templates(conn_ctl, source_type: str | None = None) -> list[dict]:
    rows = conn_ctl.execute('SELECT id, name, source_type, version, config_json, created_at, created_by FROM mapping_templates'
                            + (' WHERE source_type = ?' if source_type else '') + ' ORDER BY name, version DESC',
                            (source_type,) if source_type else ()).fetchall()
    return [{'id': r[0], 'name': r[1], 'type': r[2], 'version': r[3], 'config': json.loads(r[4]), 'created_at': r[5], 'by': r[6]}
            for r in rows]


# --- source and relation administration (admin only, audited) ---------------------------------------------

def _department_id(conn_ctl, name: str) -> int | None:
    if not name:
        return None
    row = conn_ctl.execute('SELECT id FROM departments WHERE name = ?', (name,)).fetchone()
    if row is None:
        raise ConnectError('Nieznany dział właściciela źródła.')
    return row[0]


def _source_fields(conn_ctl, root: Path, form: dict) -> dict:
    name = form.get('name', '').strip()
    if not 2 <= len(name) <= 80:
        raise ConnectError('Nazwa źródła musi mieć od 2 do 80 znaków.')
    try:
        priority = int(form.get('priority') or 100)
    except ValueError as exc:
        raise ConnectError('Priorytet musi być liczbą.') from exc
    if not 1 <= priority <= 999:
        raise ConnectError('Priorytet musi być liczbą od 1 do 999 (niższy wygrywa przy konflikcie).')
    kind = form.get('location_kind') or 'LOCAL'
    try:
        refresh = int(form.get('refresh_minutes') or 0)
    except ValueError as exc:
        raise ConnectError('Interwał odświeżania musi być liczbą minut.') from exc
    if not 0 <= refresh <= 1440:
        raise ConnectError('Interwał odświeżania: 0–1440 minut (0 = przy każdym przebiegu zadania odświeżania).')
    path, location = form.get('path', '').strip(), {}
    if kind == 'LOCAL':
        try:
            path = control.validate_source_path(root, path) if path else ''
        except control.ControlError as exc:
            raise ConnectError(str(exc)) from exc
    else:
        from . import source_io  # live sources (Sprint 08 / ETAP D)
        try:
            location, path = source_io.location_from_form(conn_ctl, kind, form), ''
        except source_io.SourceError as exc:
            raise ConnectError(exc.message) from exc
    return {'name': name, 'priority': priority, 'path': path, 'location_kind': kind, 'location_json': json.dumps(location, sort_keys=True),
            'refresh_minutes': refresh, 'owner_department_id': _department_id(conn_ctl, form.get('owner', '').strip())}


def add_source(conn_ctl, actor: dict, root: Path, project_id: str, form: dict) -> str:
    """Additional (non-primary) source. Path empty = upload-only; otherwise a monitored local XLSX under projects/."""
    control.require_admin(actor)
    if not conn_ctl.execute("SELECT 1 FROM projects WHERE project_id = ? AND status <> 'ARCHIVED'", (project_id,)).fetchone():
        raise ConnectError('Projekt nie istnieje lub jest zarchiwizowany.')
    stype = form.get('type', '')
    if stype not in KIND_BY_TYPE:
        raise ConnectError('Wybierz typ źródła (harmonogram Tasks jest źródłem głównym projektu).')
    f = _source_fields(conn_ctl, root, form)
    base = f"{project_id}:{re.sub(r'[^a-z0-9]+', '-', stype.lower()).strip('-')}"
    sid, n = base, 1
    while conn_ctl.execute('SELECT 1 FROM data_sources WHERE source_id = ?', (sid,)).fetchone():
        n += 1
        sid = f'{base}-{n}'
    with control._tx(conn_ctl, actor):
        conn_ctl.execute('INSERT INTO data_sources (source_id, project_id, name, type, owner_department_id, path, priority, created_at, '
                         'location_kind, location_json, refresh_minutes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                         (sid, project_id, f['name'], stype, f['owner_department_id'], f['path'], f['priority'],
                          utc_stamp(datetime.now(timezone.utc)), f['location_kind'], f['location_json'], f['refresh_minutes']))
        control.audit(conn_ctl, actor, 'SOURCE_CREATED', project_id=project_id, target=sid,
                      new={'type': stype, 'path': f['path'], 'priority': f['priority'], 'location_kind': f['location_kind'],
                           'location': json.loads(f['location_json']), 'refresh_minutes': f['refresh_minutes']})
    return sid


def source(conn_ctl, source_id: str) -> dict:
    found = next((s for s in control.sources(conn_ctl) if s['source_id'] == source_id), None)
    if found is None:
        raise ConnectError('Nie znaleziono źródła danych.')
    return found


def _load_source(conn_ctl, source_id: str) -> dict:
    return source(conn_ctl, source_id)


def update_source(conn_ctl, actor: dict, root: Path, source_id: str, form: dict) -> None:
    control.require_admin(actor)
    old = source(conn_ctl, source_id)
    if conn_ctl.execute("SELECT 1 FROM import_previews WHERE source_id = ? AND state = 'COMMITTING'", (source_id,)).fetchone():
        raise ConnectError('Trwa zatwierdzanie importu tego źródła — zmień ustawienia po jego zakończeniu.')  # A03
    if old['is_primary']:
        # Sprint 08 / L09: the primary Tasks workbook may be read from an approved network folder or SharePoint; its
        # identity (the registry path, used by snapshots, events and reports) never changes here
        form = {**form, 'path': '', 'name': form.get('name') or old['name'], 'priority': form.get('priority') or old['priority']}
        if (form.get('location_kind') or 'LOCAL') == 'LOCAL':
            form = {**form, 'location_kind': 'LOCAL'}
    f = _source_fields(conn_ctl, root, form)
    if old['is_primary']:
        f['path'], f['priority'] = old['path'], old['priority']
    active = 1 if form.get('active', '1') == '1' or old['is_primary'] else 0  # the primary source is never switched off here
    with control._tx(conn_ctl, actor):
        conn_ctl.execute('UPDATE data_sources SET name = ?, owner_department_id = ?, path = ?, priority = ?, active = ?, location_kind = ?, '
                         'location_json = ?, refresh_minutes = ?, config_version = config_version + 1 WHERE source_id = ?',
                         (f['name'], f['owner_department_id'], f['path'], f['priority'], active, f['location_kind'], f['location_json'],
                          f['refresh_minutes'], source_id))
        control.audit(conn_ctl, actor, 'SOURCE_UPDATED', project_id=old['project_id'], target=source_id,
                      old={k: old[k] for k in ('name', 'path', 'priority', 'active', 'location_kind', 'location', 'refresh_minutes')},
                      new={'name': f['name'], 'path': f['path'], 'priority': f['priority'], 'active': bool(active),
                           'location_kind': f['location_kind'], 'location': json.loads(f['location_json']), 'refresh_minutes': f['refresh_minutes']})


def relations(conn_ctl, project_id: str) -> list[dict]:
    rows = conn_ctl.execute('SELECT id, name, from_source_id, from_field, to_source_id, to_field, cardinality, active '
                            'FROM source_relations WHERE project_id = ? ORDER BY id', (project_id,)).fetchall()
    keys = ('id', 'name', 'from_source', 'from_field', 'to_source', 'to_field', 'cardinality', 'active')
    return [{**dict(zip(keys, r)), 'active': bool(r[7])} for r in rows]


def add_relation(conn_ctl, actor: dict, project_id: str, form: dict) -> int:
    """Explicit relation between two mapped sources of the project; fields must exist in their approved mappings."""
    control.require_admin(actor)
    name = form.get('name', '').strip()
    if not 2 <= len(name) <= 80:
        raise ConnectError('Nazwa relacji musi mieć od 2 do 80 znaków.')
    if form.get('cardinality') not in ('1:1', '1:N'):
        raise ConnectError('Krotność relacji: 1:1 lub 1:N.')
    ends = []
    for side in ('from', 'to'):
        src = source(conn_ctl, form.get(f'{side}_source', ''))
        field = form.get(f'{side}_field', '').strip()
        if src['project_id'] != project_id or src['type'] not in KIND_BY_TYPE:
            raise ConnectError('Relacja łączy tylko zmapowane źródła tego projektu.')
        mapped = {c['field'] for c in (src['config'].get('columns') or {}).values()}
        if field not in mapped:
            raise ConnectError(f'Pole „{field}” nie występuje w zatwierdzonym mapowaniu źródła {src["name"]}.')
        kind = KIND_BY_TYPE[src['type']]
        if not acl.relation_field_allowed(kind, field):  # A06: device cards show the join field to other departments
            allowed = ', '.join(acl.RELATION_FIELDS.get(kind, ())) or 'brak — ten rodzaj rekordu nie jest współdzielony'
            raise ConnectError(f'Relacja może łączyć tylko pola współdzielone rodzaju {kind} ({allowed}); „{field}” nim nie jest.')
        ends += [src['source_id'], field]
    if ends[0] == ends[2]:
        raise ConnectError('Relacja musi łączyć dwa różne źródła.')
    with control._tx(conn_ctl, actor):
        rid = conn_ctl.execute('INSERT INTO source_relations (project_id, name, from_source_id, from_field, to_source_id, to_field, '
                               'cardinality) VALUES (?, ?, ?, ?, ?, ?, ?)', (project_id, name, *ends, form['cardinality'])).lastrowid
        control.audit(conn_ctl, actor, 'RELATION_CREATED', project_id=project_id, target=name,
                      new={'from': f'{ends[0]}.{ends[1]}', 'to': f'{ends[2]}.{ends[3]}', 'cardinality': form['cardinality']})
    return rid


def set_relation_active(conn_ctl, actor: dict, project_id: str, relation_id: int, active: bool) -> None:
    control.require_admin(actor)
    with control._tx(conn_ctl, actor):
        if conn_ctl.execute('UPDATE source_relations SET active = ? WHERE id = ? AND project_id = ?',
                            (int(active), relation_id, project_id)).rowcount != 1:
            raise ConnectError('Nie znaleziono relacji.')
        control.audit(conn_ctl, actor, 'RELATION_ACTIVATED' if active else 'RELATION_DEACTIVATED', project_id=project_id,
                      target=str(relation_id))

"""Deterministic offline status workflow; no transport or model calls."""
from __future__ import annotations

import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from openpyxl import load_workbook

HEADERS = ('project_id', 'task_id', 'title', 'department', 'owner', 'status',
           'due_date', 'updated_at', 'public_summary', 'public_status',
           'public_due_date', 'public_approved')
STATUSES = {'TODO': ('do wykonania', 'not started'), 'IN_PROGRESS': ('w realizacji', 'in progress'),
            'BLOCKED': ('zablokowane', 'blocked'), 'DONE': ('zakończone', 'completed')}
MAX_FILE = 5 * 1024 * 1024
MAX_UNPACKED = 30 * 1024 * 1024
# OPC part names are case-insensitive: compare lower-cased names only.
ACTIVE_PARTS = ('xl/macrosheets/', 'xl/activex/', 'xl/embeddings/')
EXTERNAL_PARTS = ('xl/externallinks/', 'xl/connections.xml', 'xl/querytables/', 'xl/model/')
CT_NS = '{http://schemas.openxmlformats.org/package/2006/content-types}'
MAIN_WORKBOOK_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml'
ACTIVE_TYPES = ('macroenabled', 'vbaproject', 'activex', 'oleobject', 'macrosheet', 'sheet.binary')
EXTERNAL_TYPES = ('externallink', 'connections+xml', 'querytable')
ACTIVE_RELS = {'vbaproject', 'activexcontrol', 'activexcontrolbinary', 'oleobject', 'package', 'xlmacrosheet',
               'xlintlmacrosheet'}  # last segment of the relationship type URI
EXTERNAL_RELS = {'externallink', 'externallinkpath', 'connections', 'querytable', 'attachedtemplate'}
HYPERLINK_REL = 'http://schemas.openxmlformats.org/officedocument/2006/relationships/hyperlink'
SUBJECT = re.compile(r'\[([A-Z0-9-]+)\] (?i:status|status projektu)')


class InputError(ValueError):
    """Safe, non-sensitive reason code."""


@dataclass(frozen=True)
class PublicFact:
    """Approved external fact plus provenance; the only input of the external draft composer."""
    task_id: str
    row: int
    summary: str
    status: str
    due: str | None
    updated_at: str


@dataclass(frozen=True)
class Snapshot:
    """Validated workbook content: all rows (internal + public) and the hash of the exact bytes."""
    project_id: str
    source_id: str
    sha256: str
    rows: tuple[dict, ...]
    entities: tuple = ()  # contract v2 optional sheets: (kind, key, row, fields)
    # Sprint 06 / C01: `sha256` is the snapshot identity. For the primary workbook it equals the file hash; for a
    # mapped source it covers the file, the mapping and every parameter that changes the interpretation.
    file_sha256: str = ''
    mapping_version: int | None = None
    mapping_hash: str = ''

    @property
    def business_updated_at(self) -> str:
        """The owner's latest update: the schedule's `updated_at`, or (PF-013) the latest `updated_at` field of a mapped
        source's records when its mapping has one; '' = the source carries no business date."""
        dates = [r['updated_at'] for r in self.rows]
        if not dates:
            dates = [str(f['updated_at'])[:10] for _, _, _, f in self.entities if isinstance(f, dict) and f.get('updated_at')]
        return max(dates, default='')

    def public_facts(self) -> list[PublicFact]:
        return [PublicFact(r['task_id'], r['row'], r['public_summary'], r['public_status'],
                           r['public_due_date'], r['updated_at'])
                for r in self.rows if r['public_approved'] == 'YES']


def day(value: Any, optional: bool = False) -> date | None:
    if value is None or value == '':
        if optional:
            return None
        raise InputError('MISSING_DATE')
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise InputError('INVALID_DATE')
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise InputError('INVALID_DATE') from exc


def confined(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or path.suffix.lower() != '.xlsx':
        raise InputError('INVALID_SOURCE_PATH')
    return path


def _xml(data: bytes) -> ET.Element:
    """Parse small OPC metadata parts; DTDs/entities are rejected (no entity expansion)."""
    if b'<!doctype' in data.lower() or b'<!entity' in data.lower():
        raise InputError('INVALID_PACKAGE')
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise InputError('INVALID_PACKAGE') from exc


def _check_names(archive: zipfile.ZipFile) -> None:
    seen = set()
    for info in archive.infolist():
        name = info.filename
        segments = name.rstrip('/').split('/')
        if (info.flag_bits & 0x1 or name.startswith('/') or '\\' in name or ':' in name or '\x00' in name
                or any(s in ('', '.', '..') for s in segments) or name.lower() in seen):
            raise InputError('INVALID_PACKAGE')
        seen.add(name.lower())


def reject_active_or_external(archive: zipfile.ZipFile) -> None:
    """Fail-closed package inspection: names, part paths, content types and relationships.

    Macros/ActiveX/OLE -> ACTIVE_CONTENT; links, connections, Power Query, data model, any external
    relationship except hyperlinks -> EXTERNAL_DATA; malformed or ambiguous package -> INVALID_PACKAGE.
    This is a deny-list over package metadata, not a full OPC/parser security proof.
    """
    _check_names(archive)
    for info in archive.infolist():
        name = info.filename.lower()
        if 'vbaproject' in name or name.startswith(ACTIVE_PARTS):
            raise InputError('ACTIVE_CONTENT')
        if name.startswith(EXTERNAL_PARTS) or (name.startswith('customxml/') and b'DataMashup' in archive.read(info)):
            raise InputError('EXTERNAL_DATA')
    try:
        types = _xml(archive.read('[Content_Types].xml'))
    except KeyError as exc:
        raise InputError('INVALID_PACKAGE') from exc
    content_types = [e.get('ContentType', '').lower() for e in types if e.tag in (CT_NS + 'Default', CT_NS + 'Override')]
    if any(t in ct for ct in content_types for t in ACTIVE_TYPES):
        raise InputError('ACTIVE_CONTENT')
    if any(t in ct for ct in content_types for t in EXTERNAL_TYPES):
        raise InputError('EXTERNAL_DATA')
    if MAIN_WORKBOOK_TYPE not in content_types:
        raise InputError('INVALID_PACKAGE')
    for info in archive.infolist():
        if not info.filename.lower().endswith('.rels'):
            continue
        for r in _xml(archive.read(info)):
            rel_type = r.get('Type', '').lower()
            kind = rel_type.rsplit('/', 1)[-1]
            if kind in ACTIVE_RELS:
                raise InputError('ACTIVE_CONTENT')
            if kind in EXTERNAL_RELS or (r.get('TargetMode') == 'External' and rel_type != HYPERLINK_REL):
                raise InputError('EXTERNAL_DATA')


def safe_workbook(raw: bytes) -> Any:
    """P00.1 package checks (size, decompression, metadata, active content, external data), then a read-only
    workbook without formula evaluation or external links. Shared by every XLSX reader (primary and imports)."""
    if len(raw) > MAX_FILE:
        raise InputError('SOURCE_TOO_LARGE')
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if sum(x.file_size for x in archive.infolist()) > MAX_UNPACKED:
            raise InputError('SOURCE_TOO_LARGE')
        reject_active_or_external(archive)
    return load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)


def read_snapshot(root: Path, project: dict, as_of: date, raw: bytes | None = None) -> Snapshot:
    """`raw`: workbook bytes already fetched and checked by a source adapter (Sprint 08 / L09 — network folder or
    SharePoint); the registry path stays the source identity. Otherwise the local registry path is read."""
    try:
        if raw is None:
            with confined(root, project['workbook']).open('rb') as stream:
                raw = stream.read(MAX_FILE + 1)
        if len(raw) > MAX_FILE:
            raise InputError('SOURCE_TOO_LARGE')
        wb = safe_workbook(raw)
    except InputError:
        raise
    except Exception as exc:
        raise InputError('SOURCE_UNAVAILABLE') from exc
    try:
        if 'Tasks' not in wb.sheetnames:
            raise InputError('MISSING_SHEET')
        ws = wb['Tasks']
        if (ws.max_row or 0) > 10001 or (ws.max_column is not None and ws.max_column != len(HEADERS)):
            raise InputError('SCHEMA_MISMATCH')
        rows = ws.iter_rows()
        header = next(rows, ())
        if tuple(c.value for c in header) != HEADERS:
            raise InputError('SCHEMA_MISMATCH')
        validated, seen = [], set()
        for index, cells in enumerate(rows, 2):
            if index > 10001:
                raise InputError('SOURCE_TOO_LARGE')
            if any(c.data_type in ('f', 'e') for c in cells):
                raise InputError('UNSUPPORTED_CELL')
            vals = [c.value for c in cells]
            if len(vals) > len(HEADERS):
                raise InputError('SCHEMA_MISMATCH')
            vals += [None] * (len(HEADERS) - len(vals))
            if all(v is None for v in vals):
                continue
            row = dict(zip(HEADERS, vals))
            for field in ('project_id', 'task_id', 'title', 'department', 'owner', 'status'):
                if not isinstance(row[field], str) or not row[field].strip():
                    raise InputError('INVALID_ROW')
            if row['project_id'] != project['project_id']:
                raise InputError('CROSS_PROJECT_ROW')
            if row['task_id'] in seen:
                raise InputError('DUPLICATE_TASK')
            seen.add(row['task_id'])
            if row['status'] not in STATUSES or row['public_approved'] not in ('YES', 'NO'):
                raise InputError('INVALID_STATUS')
            updated = day(row['updated_at'])
            if not 0 <= (as_of - updated).days <= 7:
                raise InputError('STALE_OR_FUTURE_DATA')
            due = day(row['due_date'], True)
            public_due = day(row['public_due_date'], True)
            if row['public_status'] not in (None, '', row['status']) or (public_due and public_due != due):
                raise InputError('PUBLIC_DATA_CONFLICT')
            if row['public_approved'] == 'YES':
                summary = row['public_summary']
                if not isinstance(summary, str) or not summary.strip() or len(summary) > 300:
                    raise InputError('INVALID_PUBLIC_SUMMARY')
                if row['public_status'] not in STATUSES:
                    raise InputError('MISSING_PUBLIC_STATUS')
            validated.append({**row, 'row': index, 'updated_at': updated.isoformat(),
                              'due_date': due.isoformat() if due else None,
                              'public_due_date': public_due.isoformat() if public_due else None})
        if not seen:
            raise InputError('EMPTY_SNAPSHOT')
        from .contract import parse_extra_sheets  # local import: contract depends on core
        entities = parse_extra_sheets(wb, {r['task_id']: r for r in validated}, as_of)
        return Snapshot(project['project_id'], project['workbook'], hashlib.sha256(raw).hexdigest(), tuple(validated),
                        entities)
    finally:
        wb.close()


def manual(reason: str) -> dict:
    return {'decision': 'MANUAL_REVIEW', 'reason': reason, 'draft': None,
            'evidence': [], 'coordinator_issue': reason, 'send_enabled': False}


REGISTRY_PROVIDERS: dict[str, Any] = {}  # resolved data root -> callable returning registry entries


def register_registry_provider(root: Path, provider: Any) -> None:
    """Make a data root use an operational registry (e.g. the control database) instead of registry.json."""
    REGISTRY_PROVIDERS[str(Path(root).resolve())] = provider


def registry_entries(root: Path) -> list[dict]:
    provider = REGISTRY_PROVIDERS.get(str(Path(root).resolve()))
    if provider is not None:
        return provider()
    return json.loads((root / 'registry.json').read_text(encoding='utf-8'))['projects']


def registered(root: Path, project_id: str) -> list[dict]:
    """Registry entries with exactly this project_id (callers require exactly one)."""
    return [p for p in registry_entries(root) if p['project_id'] == project_id]


def resolve(root: Path, mail: Any) -> dict:
    """Deterministic project + sender authorization; raises InputError with a reason code."""
    if not isinstance(mail, dict) or any(not isinstance(mail.get(k), str) or not mail[k].strip()
            for k in ('message_id', 'sender', 'subject', 'body', 'language')):
        raise InputError('INVALID_MAIL')
    if mail['language'] not in ('pl', 'en'):
        raise InputError('UNSUPPORTED_LANGUAGE')
    match = SUBJECT.fullmatch(mail['subject'].strip())
    if not match:
        raise InputError('UNSUPPORTED_OR_AMBIGUOUS_SUBJECT')
    matches = registered(root, match[1])
    if len(matches) != 1 or mail['sender'].casefold() not in {s.casefold() for s in matches[0]['authorized_senders']}:
        raise InputError('UNAUTHORIZED_OR_UNKNOWN_PROJECT')
    return matches[0]


def compose(project: dict, sha: str, facts: list[PublicFact], mail: dict, as_of: date) -> dict:
    """External draft from approved public facts only (never internal rows)."""
    if not facts:
        return manual('NO_APPROVED_PUBLIC_FACTS')
    en = mail['language'] == 'en'
    lines = ['Hello,' if en else 'Dzień dobry,', '',
             'Current approved project status:' if en else 'Aktualny zatwierdzony status projektu:']
    evidence = []
    for f in facts:
        lines.append(f"- {f.summary}: {STATUSES[f.status][int(en)]}." +
                     (f" {'Approved deadline' if en else 'Zatwierdzony termin'}: {f.due}." if f.due else ''))
        fields = {'I': f.summary, 'J': f.status}
        if f.due:
            fields['K'] = f.due
        for col, value in fields.items():
            evidence.append({'project_id': project['project_id'], 'source': project['workbook'],
                             'sheet': 'Tasks', 'cell': f"{col}{f.row}", 'task_id': f.task_id,
                             'value': value, 'sha256': sha, 'business_updated_at': f.updated_at,
                             'as_of': as_of.isoformat()})
    lines += ['', 'Best regards' if en else 'Pozdrawiam']
    return {'decision': 'DRAFT_REVIEW', 'project_id': project['project_id'],
            'message_id': mail['message_id'], 'draft': '\n'.join(lines), 'evidence': evidence,
            'coordinator_issue': 'VERIFY_REPLY_AGAINST_ORIGINAL_MAIL', 'send_enabled': False}


def process(root: Path, mail: Any, as_of: date) -> dict:
    """Always return draft or review; never sends. Fixture sender is simulated."""
    try:
        project = resolve(root, mail)
        snapshot = read_snapshot(root, project, as_of)
        return compose(project, snapshot.sha256, snapshot.public_facts(), mail, as_of)
    except InputError as exc:
        return manual(str(exc))
    except Exception:
        return manual('INPUT_OR_SOURCE_ERROR')

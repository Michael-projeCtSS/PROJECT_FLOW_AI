"""Versioned project workbook contract.

v1 (P00): sheet `Tasks` with the exact 12 columns from core.HEADERS — unchanged.
v2 (P02): optional sheets below. A v1 workbook is a valid v2 workbook (absent sheet = no data of that type).
Every present sheet must match its headers exactly; values are literals only (no formulas/errors).
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from .core import InputError, day

CONTRACT_VERSION = 2
MAX_ROWS = 10000
SHEETS: dict[str, dict[str, Any]] = {
    'Documents': {'kind': 'Document', 'key': ('doc_id',),
                  'headers': ('doc_id', 'title', 'department', 'revision', 'status', 'approved_at'),
                  'optional': ('locator',),  # v2.1: safe document locator (text only, never opened)
                  'required': ('doc_id', 'title', 'department', 'revision', 'status'),
                  'enums': {'status': ('DRAFT', 'APPROVED')}, 'dates': ('approved_at',)},
    'Dependencies': {'kind': 'Dependency', 'key': ('task_id', 'depends_on_task_id'),
                     'headers': ('task_id', 'depends_on_task_id'),
                     'required': ('task_id', 'depends_on_task_id'), 'enums': {}, 'dates': ()},
    'Handoffs': {'kind': 'Handoff', 'key': ('handoff_id',),
                 'headers': ('handoff_id', 'source_task_id', 'from_department', 'to_department', 'doc_id', 'due_date',
                             'decision', 'decision_revision', 'decided_at', 'reject_reason'),
                 'optional': ('decision_ref',),  # v2.2: identifies a new decision (e.g. same-day re-acceptance)
                 'required': ('handoff_id', 'source_task_id', 'from_department', 'to_department'),
                 'enums': {'decision': ('ACCEPTED', 'REJECTED')}, 'dates': ('due_date', 'decided_at')},
    'Materials': {'kind': 'Material', 'key': ('material_id',),
                  'headers': ('material_id', 'task_id', 'description', 'department', 'status', 'eta'),
                  'required': ('material_id', 'task_id', 'description', 'department', 'status'),
                  'enums': {'status': ('REQUESTED', 'ORDERED', 'DELIVERED', 'SHORTAGE')}, 'dates': ('eta',)},
    'Changes': {'kind': 'Change', 'key': ('change_id',),
                'headers': ('change_id', 'title', 'department', 'status', 'affected_task_ids'),
                'required': ('change_id', 'title', 'department', 'status'),
                'enums': {'status': ('PROPOSED', 'APPROVED', 'REJECTED', 'IMPLEMENTED')}, 'dates': ()},
}
Entity = tuple[str, str, int, dict[str, str]]  # (kind, stable key, row index, non-empty fields)
NO_FUTURE = ('approved_at', 'decided_at')  # facts that cannot happen after the business date
# Safe locator: https URL without credentials, or a document-system ID / relative path without traversal.
LOCATOR = re.compile(r"https://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~%!$&'()*+,;=:/-]*)?(\?[A-Za-z0-9._~%!$&'()*+,;=:/?-]*)?"
                     r"|[A-Za-z0-9][A-Za-z0-9._ /-]{0,199}")


def safe_locator(value: str) -> bool:
    return (len(value) <= 500 and bool(LOCATOR.fullmatch(value)) and '..' not in value.split('/')
            and '//' not in value.split('://', 1)[-1])


def entity_key(parts: list[str]) -> str:
    """Single-column keys stay readable; composite keys are unambiguous JSON arrays."""
    return parts[0] if len(parts) == 1 else json.dumps(parts, separators=(',', ':'), ensure_ascii=False)


def parse_sheet(ws: Any, name: str, spec: dict[str, Any]) -> list[Entity]:
    prefix = name.upper()

    def fail(code: str) -> None:
        raise InputError(f'{prefix}_{code}')

    rows = ws.iter_rows()
    found = tuple(c.value for c in next(rows, ()))
    allowed = (spec['headers'], spec['headers'] + spec.get('optional', ()))
    headers = found if found in allowed else spec['headers']
    if (found not in allowed or (ws.max_row or 0) > MAX_ROWS + 1
            or (ws.max_column is not None and ws.max_column != len(headers))):
        fail('SCHEMA_MISMATCH')
    out: list[Entity] = []
    seen: set[str] = set()
    for index, cells in enumerate(rows, 2):
        if index > MAX_ROWS + 1:
            fail('TOO_LARGE')
        if any(c.data_type in ('f', 'e') for c in cells):
            fail('UNSUPPORTED_CELL')
        values = [c.value for c in cells]
        if len(values) > len(headers):
            fail('SCHEMA_MISMATCH')
        values += [None] * (len(headers) - len(values))
        if all(v is None or (isinstance(v, str) and not v.strip()) for v in values):
            continue
        row: dict[str, str] = {}
        for header, value in zip(headers, values):
            if header in spec['dates']:
                try:
                    parsed = day(value, optional=True)
                except InputError:
                    fail('INVALID_DATE')
                row[header] = parsed.isoformat() if parsed else ''
            elif value is None:
                row[header] = ''
            elif isinstance(value, str):
                row[header] = value.strip()
            elif isinstance(value, int) and not isinstance(value, bool):
                row[header] = str(value)
            else:
                fail('INVALID_VALUE')
        if any(not row[c] for c in spec['required']):
            fail('INVALID_ROW')
        if any(row[c] and row[c] not in allowed for c, allowed in spec['enums'].items()):
            fail('INVALID_VALUE')
        key = entity_key([row[c] for c in spec['key']])
        if key in seen:
            fail('DUPLICATE_KEY')
        seen.add(key)
        out.append((spec['kind'], key, index, {k: v for k, v in row.items() if v}))
    return out


def parse_extra_sheets(wb: Any, tasks: dict[str, dict], as_of: date | None = None) -> tuple[Entity, ...]:
    entities: list[Entity] = []
    for name, spec in SHEETS.items():
        if name in wb.sheetnames:
            entities += parse_sheet(wb[name], name, spec)
    for kind, _, _, f in entities:
        if as_of and any(f.get(c, '') > as_of.isoformat() for c in NO_FUTURE):
            raise InputError(f'{kind.upper()}S_FUTURE_DATE')
        if kind == 'Document' and f.get('locator') and not safe_locator(f['locator']):
            raise InputError('DOCUMENTS_INVALID_LOCATOR')
    _cross_validate(entities, tasks)
    return tuple(entities)


def _cross_validate(entities: list[Entity], tasks: dict[str, dict]) -> None:
    """Referential integrity is fail-closed; unknown dependency targets are findings (workflow), not errors."""
    docs = {key: f for kind, key, _, f in entities if kind == 'Document'}
    for kind, _, _, f in entities:
        if kind == 'Document' and (f['status'] == 'APPROVED') != bool(f.get('approved_at')):
            raise InputError('DOCUMENTS_INVALID_APPROVAL')
        if kind == 'Handoff':
            source = tasks.get(f['source_task_id'])
            if source is None:
                raise InputError('HANDOFFS_UNKNOWN_TASK')
            doc = docs.get(f.get('doc_id', ''))
            if f.get('doc_id') and doc is None:
                raise InputError('HANDOFFS_UNKNOWN_DOCUMENT')
            if f['from_department'] != source['department'] or (doc and doc['department'] != f['from_department']):
                raise InputError('HANDOFFS_DEPARTMENT_MISMATCH')
            if f['from_department'] == f['to_department']:
                raise InputError('HANDOFFS_SAME_DEPARTMENT')
            decision = f.get('decision')
            needed = ('decided_at', 'decision_revision') if f.get('doc_id') else ('decided_at',)
            valid = (all(f.get(x) for x in needed) and (decision == 'REJECTED') == bool(f.get('reject_reason'))
                     and (f.get('doc_id') or not f.get('decision_revision'))) if decision else \
                not any(f.get(x) for x in ('decision_revision', 'decided_at', 'reject_reason', 'decision_ref'))
            if not valid:
                raise InputError('HANDOFFS_INVALID_DECISION')
        if kind == 'Material' and f['task_id'] not in tasks:
            raise InputError('MATERIALS_UNKNOWN_TASK')
        if kind == 'Change' and any(t.strip() not in tasks for t in f.get('affected_task_ids', '').split(',') if t.strip()):
            raise InputError('CHANGES_UNKNOWN_TASK')

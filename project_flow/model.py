"""The one authoritative consolidated project model (Sprint 06 / C04-C06).

Every consumer — web views, dashboard, reports, exports, API, device cards, routing context, automation simulator
and the Copilot context — reads the project through project_state(). It combines the primary workbook with every
active additional source that is itself available and fresh, merged by explicit priority (the primary workbook
always wins), and reports provenance, conflicts and completeness:
FULL (all sources usable), PARTIAL (primary usable, some additional source not), STALE / UNAVAILABLE /
NOT_INGESTED (primary not usable: no current state at all — older snapshots are never shown as current).
Pure reads; no writes, no clock (the caller passes `moment`, `today` and the freshness threshold).
"""
from __future__ import annotations

import sqlite3
from datetime import date

from .store import current_activations, raw_state_at
from .workflow import derive


def source_status(conn: sqlite3.Connection, project_id: str, source_id: str, today: date, max_age: int, moment: str) -> dict:
    rows = conn.execute('SELECT outcome, as_of, checked_at, error_code FROM source_checks WHERE project_id = ? '
                        'AND source_id = ? AND checked_at <= ? ORDER BY id DESC', (project_id, source_id, moment)).fetchall()
    last_ok = next((r for r in rows if r[0] != 'FAILED'), None)
    out = {'source_id': source_id, 'status': 'AVAILABLE', 'error_code': None,
           'last_checked_utc': rows[0][2] if rows else None, 'last_valid_as_of': last_ok[1] if last_ok else None}
    if not rows:
        out['status'] = 'NOT_INGESTED'
    elif rows[0][0] == 'FAILED':
        out.update(status='UNAVAILABLE', error_code=rows[0][3])
    elif not 0 <= (today - date.fromisoformat(rows[0][1])).days <= max_age:
        out['status'] = 'STALE'
    return out


def project_state(conn: sqlite3.Connection, entry: dict, moment: str, today: date, max_age: int,
                  usable: set[str] | None = None, exclude: str | None = None) -> dict:
    """`usable` overrides the freshness decision for additional sources (tests, explicit selections);
    `exclude` leaves one source out (routing context of the source being recorded)."""
    pid = entry['project_id']
    primary = source_status(conn, pid, entry['workbook'], today, max_age, moment)
    activations = current_activations(conn, pid, moment)
    raw: dict = {}
    origin: dict = {}
    stale: set[str] = set()
    used: list[dict] = []
    loaded = False
    if primary['status'] == 'AVAILABLE' and entry['workbook'] != exclude:
        got = raw_state_at(conn, pid, entry['workbook'], moment)
        if got:
            loaded = True
            raw, stale = dict(got[0]), got[1]
            origin = {k: entry['workbook'] for k in raw}
            used.append({'source_id': entry['workbook'], 'snapshot_id': activations.get(entry['workbook'], (None, None))[1]})
    sources, conflicts = [], []
    for s in entry.get('extra_sources') or []:
        sid = s['source_id']
        st = source_status(conn, pid, sid, today, max_age, moment)
        ok = (st['status'] == 'AVAILABLE' if usable is None else sid in usable) and sid != exclude
        got = raw_state_at(conn, pid, sid, moment) if ok else None
        sources.append({**s, **st, 'usable': got is not None})
        if got is None:
            continue
        used.append({'source_id': sid, 'snapshot_id': activations.get(sid, (None, None))[1]})
        for k, fields in got[0].items():
            if k in raw:
                if raw[k] != fields:
                    conflicts.append({'entity': f'{k[0]} {k[1]}', 'kept_from': origin[k], 'ignored_from': sid})
                continue
            raw[k], origin[k] = fields, sid
    if primary['status'] != 'AVAILABLE':
        status = primary['status'] if primary['status'] in ('STALE', 'UNAVAILABLE', 'NOT_INGESTED') else 'UNAVAILABLE'
    else:
        status = 'FULL' if all(s['usable'] for s in sources if s['source_id'] != exclude) else 'PARTIAL'
    state = derive(raw, stale) if loaded else None
    return {'project_id': pid, 'status': status, 'primary': primary, 'sources': sources, 'raw': raw, 'state': state,
            'origin': origin, 'conflicts': conflicts, 'used': used}

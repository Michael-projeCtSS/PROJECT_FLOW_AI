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

from .store import HANDOFF_BINDING, app_decisions, current_activations, handoff_cycles, raw_state_at
from .workflow import derive


def source_status(conn: sqlite3.Connection, project_id: str, source_id: str, today: date, max_age: int, moment: str) -> dict:
    # PF-008: the latest check and the latest successful one only (not the whole check history of the source)
    rows = conn.execute('SELECT outcome, as_of, checked_at, error_code FROM source_checks WHERE project_id = ? '
                        'AND source_id = ? AND checked_at <= ? ORDER BY id DESC LIMIT 1', (project_id, source_id, moment)).fetchall()
    last_ok = rows[0] if rows and rows[0][0] != 'FAILED' else conn.execute(
        "SELECT outcome, as_of, checked_at, error_code FROM source_checks WHERE project_id = ? AND source_id = ? AND checked_at <= ? "
        "AND outcome <> 'FAILED' ORDER BY id DESC LIMIT 1", (project_id, source_id, moment)).fetchone()
    out = {'source_id': source_id, 'status': 'AVAILABLE', 'error_code': None,
           'last_checked_utc': rows[0][2] if rows else None, 'last_valid_as_of': last_ok[1] if last_ok else None}
    if not rows:
        out['status'] = 'NOT_INGESTED'
    elif rows[0][0] == 'FAILED':
        out.update(status='UNAVAILABLE', error_code=rows[0][3])
    elif not 0 <= (today - date.fromisoformat(rows[0][1])).days <= max_age:
        out['status'] = 'STALE'
    return out


BUSINESS_MAX_AGE_DAYS = 14  # PF-013 default policy: business data older than this needs confirmation by its owner


def business_max_age(entry: dict) -> int:
    """Per-project policy `workflow.freshness.business_max_age_days` (0-365), default BUSINESS_MAX_AGE_DAYS."""
    default = entry.get('org_business_max_age', BUSINESS_MAX_AGE_DAYS)  # Sprint 10: the organisation default (org settings)
    value = ((entry.get('workflow') or {}).get('freshness') or {}).get('business_max_age_days', default)
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 365 else BUSINESS_MAX_AGE_DAYS


def business_freshness(conn: sqlite3.Connection, project_id: str, source_id: str, today: date, max_age: int, moment: str) -> dict:
    """PF-013: when the OWNER last updated the data — distinct from when the file was last read correctly (source_status).
    The primary schedule carries `updated_at` per task (the snapshot keeps the latest); mapped sources carry no business
    date. CURRENT / OLD (older than the policy: confirm with the owner) / NO_BUSINESS_DATE / NOT_INGESTED."""
    row = conn.execute("SELECT s.business_updated_at FROM source_checks c JOIN snapshots s ON s.id = c.snapshot_id "
                       "WHERE c.project_id = ? AND c.source_id = ? AND c.checked_at <= ? AND c.outcome <> 'FAILED' "
                       'ORDER BY c.id DESC LIMIT 1', (project_id, source_id, moment)).fetchone()
    if row is None:
        return {'business_updated_at': None, 'business_age_days': None, 'business_state': 'NOT_INGESTED', 'business_max_age_days': max_age}
    if not row[0]:
        return {'business_updated_at': None, 'business_age_days': None, 'business_state': 'NO_BUSINESS_DATE', 'business_max_age_days': max_age}
    age = (today - date.fromisoformat(row[0][:10])).days
    return {'business_updated_at': row[0][:10], 'business_age_days': age, 'business_state': 'OLD' if age > max_age else 'CURRENT',
            'business_max_age_days': max_age}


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
            raw, stale = dict(got[0]), set(got[1])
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
    applied = apply_decisions(raw, app_decisions(conn, pid, moment), stale, handoff_cycles(conn, pid))
    if applied:
        used.append({'source_id': 'app-decisions', 'cases': applied})
    if primary['status'] != 'AVAILABLE':
        status = primary['status'] if primary['status'] in ('STALE', 'UNAVAILABLE', 'NOT_INGESTED') else 'UNAVAILABLE'
    else:
        status = 'FULL' if all(s['usable'] for s in sources if s['source_id'] != exclude) else 'PARTIAL'
    state = derive(raw, stale) if loaded else None
    return {'project_id': pid, 'status': status, 'primary': primary, 'sources': sources, 'raw': raw, 'state': state,
            'origin': origin, 'conflicts': conflicts, 'used': used}


def apply_decisions(raw: dict, decisions: list[dict], stale: set[str], cycles: dict[str, int]) -> list[str]:
    """P05 / P05-03 / P05-05: handoff decisions taken in the application overlay the workbook decisions — never the
    workbook itself. A decision applies only to the handoff's CURRENT activation cycle and binding (source task,
    document, approved revision, sender, receiver): B -> C -> B starts new cycles, so an earlier decision is never
    restored. For the same cycle the newest application decision is in effect (REOPENED clears an earlier decision for
    a re-handover); a newer workbook decision for the same binding wins over an older application one (a workbook date
    covers its whole day, so on the same day the timestamped application decision wins)."""
    latest: dict[str, dict] = {}
    for d in decisions:  # oldest first
        k = ('Handoff', d['handoff_id'])
        h = raw.get(k)
        if not h or cycles.get(d['handoff_id']) != d['cycle']:
            continue
        doc = raw.get(('Document', h.get('doc_id', '')), {})
        current = {**{f: h.get(f, '') for f in HANDOFF_BINDING},
                   'revision': doc.get('revision', '') if h.get('doc_id') and doc.get('status') == 'APPROVED' else ''}
        if any((d[f] or '') != (current[f] or '') for f in HANDOFF_BINDING):
            continue
        latest[d['handoff_id']] = {**d, 'revision': current['revision']}
    applied = []
    for hid, d in latest.items():
        k = ('Handoff', hid)
        h = raw[k]
        workbook_applies = bool(h.get('decision')) and h.get('decision_revision', '') == d['revision'] and hid not in stale
        if workbook_applies and h.get('decided_at', '')[:10] > d['decided_at'][:10]:
            continue
        if d['decision'] == 'REOPENED':
            raw[k] = {**h, 'decision': '', 'decision_revision': '', 'decided_at': '', 'reject_reason': '',
                      'decision_source': f"APP:{d['case_key']}:REOPENED"}
        else:
            raw[k] = {**h, 'decision': d['decision'], 'decision_revision': d['revision'], 'decided_at': d['decided_at'],
                      'reject_reason': d.get('reason', '') if d['decision'] == 'REJECTED' else '',
                      'decision_source': f"APP:{d['case_key']}"}
        stale.discard(hid)
        applied.append(d['case_key'])
    return applied

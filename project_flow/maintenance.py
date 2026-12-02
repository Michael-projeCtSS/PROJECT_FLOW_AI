"""Maintenance service (Sprint 07 / P05-07): handoff confirmation cases, expiry, invalidation, recovery of decision
effects and interrupted imports. GET requests never run it; the local scheduler (APPROVAL_MAINTENANCE / IMPORT_RECOVERY)
and explicit POST actions of the affected project call run_once()."""
from __future__ import annotations

from datetime import datetime, timezone

from . import approvals, connect, control


def run_once(conn_ctl, conn_data, now: datetime, project_ids: set[str] | None = None) -> dict:
    report = {'imports_recovered': connect.recover_imports(conn_data, conn_ctl), 'effects_applied': 0, 'handoff_cases': 0,
              'expired': 0, 'invalidated': 0, 'projects': []}
    # Sprint 09: break-glass grants end on the REAL clock (security), never on a frozen business/demo clock
    report['emergency_expired'] = control.expire_emergency(conn_ctl, datetime.now(timezone.utc))
    for entry in control.registry(conn_ctl):
        pid = entry['project_id']
        if project_ids is not None and pid not in project_ids:
            continue
        report['effects_applied'] += approvals.recover_effects(conn_ctl, conn_data, now, pid)
        counts = approvals.revalidate(conn_ctl, conn_data, now, pid)  # first: an expired case must not block a new one
        report['expired'] += counts['expired']
        report['invalidated'] += counts['invalidated']
        report['handoff_cases'] += len(approvals.sync_handoffs(conn_ctl, conn_data, entry, now))
        report['projects'].append(pid)
    return report

"""A02 (Alpha 2 final hardening): the integration status in the control database follows the observation order.

Observation numbers (PF-004) already protect snapshots in the data database; the control database's source status
(OK / UNCHANGED / FAILED / DEFERRED, next_retry_at, deferrals, last read metadata) and SharePoint access status are
written after that, by every attempt. Two real connections with a barrier inside the fetch: an older attempt that ends
DEFERRED (or FAILED, or OK) after a newer one finished must not overwrite the newer status.
"""
import threading
from pathlib import Path

import pytest

from project_flow import connect, source_io
from test_approvals import NOW, dbs  # noqa: F401
from test_live_sources import SID, hermetic, ws  # noqa: F401  (DEMO-D with the monitored I/O list)


def run_pair(ws, monkeypatch, older_error=None, older_ok=False, newer_error=None):
    """The older attempt reserves its observation first, then waits inside fetch until the newer attempt is done."""
    original = source_io.fetch
    entered, release = threading.Event(), threading.Event()

    def fetch(conn_ctl, root, src, *args, **kwargs):
        name = threading.current_thread().name
        if name == 'older':
            entered.set()
            assert release.wait(10)
            if older_error:
                raise source_io.SourceError(older_error, 'symulacja')
            return original(conn_ctl, root, src, *args, **kwargs)
        if name == 'newer' and newer_error:
            raise source_io.SourceError(newer_error, 'symulacja')
        return original(conn_ctl, root, src, *args, **kwargs)

    monkeypatch.setattr(source_io, 'fetch', fetch)
    results = {}

    def attempt(label):
        ctl, data = dbs(ws)
        try:
            results[label] = source_io.refresh(ctl, data, Path(ws['root']), connect.source(ctl, SID), NOW.date(), NOW, None, None)
        finally:
            ctl.close()
            data.close()

    older = threading.Thread(target=attempt, args=('older',), name='older')
    older.start()
    assert entered.wait(10)
    newer = threading.Thread(target=attempt, args=('newer',), name='newer')
    newer.start()
    newer.join(30)
    after_newer = source_io.status(dbs(ws)[0], SID)
    release.set()
    older.join(30)
    return results, after_newer, source_io.status(dbs(ws)[0], SID)


def test_late_deferred_attempt_does_not_overwrite_a_newer_success(ws, monkeypatch):
    results, after_newer, final = run_pair(ws, monkeypatch, older_error='SOURCE_LOCKED')
    assert results['newer']['outcome'] in ('NEW', 'UNCHANGED', 'REACTIVATED') and after_newer['outcome'] in ('OK', 'UNCHANGED')
    assert final['outcome'] == after_newer['outcome'] and final['deferrals'] == 0 and final['next_retry_at'] == ''
    assert final['attempted_at'] == after_newer['attempted_at'] and final['sha'] == after_newer['sha']


def test_late_success_does_not_overwrite_a_newer_failure(ws, monkeypatch):
    results, after_newer, final = run_pair(ws, monkeypatch, older_ok=True, newer_error='NETWORK_UNAVAILABLE')
    assert after_newer['outcome'] == 'FAILED' and final['outcome'] == 'FAILED' and final['code'] == 'NETWORK_UNAVAILABLE'
    assert results['older']['outcome'] == 'SUPERSEDED'


def test_late_failure_does_not_overwrite_a_newer_success(ws, monkeypatch):
    results, after_newer, final = run_pair(ws, monkeypatch, older_error='NETWORK_UNAVAILABLE')
    assert after_newer['outcome'] in ('OK', 'UNCHANGED') and final['outcome'] == after_newer['outcome'] and final['code'] == ''


def test_access_level_and_status_writes_are_monotonic_by_observation(ws):
    ctl, _ = dbs(ws)
    src = connect.source(ctl, SID)
    source_io._set_access(ctl, src, 'SOURCE', observation=5)
    source_io._set_access(ctl, src, 'DENIED', 'SOURCE', 'ACCESS_DENIED', observation=3)  # older: ignored
    assert ctl.execute('SELECT level, observation FROM source_access WHERE source_id = ?', (SID,)).fetchone() == ('SOURCE', 5)
    source_io._set_access(ctl, src, 'SITE')  # manual verification: applies at the current observation
    assert ctl.execute('SELECT level, observation FROM source_access WHERE source_id = ?', (SID,)).fetchone() == ('SITE', 5)
    source_io._set_status(ctl, SID, 'OK', observation=7)
    source_io._set_status(ctl, SID, 'DEFERRED', 'SOURCE_LOCKED', deferrals=2, next_retry_at='2026-11-28T09:00:00Z', observation=6)
    st = source_io.status(ctl, SID)
    assert (st['outcome'], st['deferrals'], st['next_retry_at']) == ('OK', 0, '')
    source_io._set_status(ctl, SID, 'FAILED', 'NETWORK_UNAVAILABLE', observation=8)
    st2 = source_io.status(ctl, SID)
    assert st2['outcome'] == 'FAILED' and st2['succeeded_at'] == st['succeeded_at']  # last success carried over in SQL

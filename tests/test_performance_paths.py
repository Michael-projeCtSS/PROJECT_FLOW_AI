"""PF-008 (CT-08): the read path computes the project model once per request, heavy operations do not block the event
loop, and the source status no longer depends on the length of the check history.

Measured numbers (before/after, 4 concurrent users, during imports and backups) are in docs/PERFORMANCE.md
(tools/bench_http.py). These tests guard the mechanisms; latency thresholds here are deliberately loose.
"""
import inspect
import re
import socket
import threading
import time
from datetime import date, timedelta

import httpx
import pytest
import uvicorn

from project_flow import demo, model, source_io, store
from project_flow.web.app import WebConfig, create_app
from test_web import PASSWORD, as_user, make_client, workspace  # noqa: F401
from test_store import AS_OF as STORE_AS_OF, NOW as STORE_NOW, ROOT

HEAVY = {('POST', '/admin/sources/{sid}/import'), ('POST', '/admin/sources/{sid}/import/upload'), ('POST', '/admin/sources/{sid}/refresh'),
         ('POST', '/admin/projects/{pid}/refresh'), ('POST', '/admin/sources/{sid}/verify-access'), ('POST', '/admin/source-locations/graph/test'),
         ('POST', '/admin/operations/backup'), ('POST', '/admin/mail/sync'), ('POST', '/mail-center/{key}/summarize'),
         ('POST', '/p/{pid}/assistant'), ('POST', '/admin/ai/test'), ('POST', '/admin/scheduler/jobs/{job_id}/run'),
         ('POST', '/admin/scheduler/tick')}


def test_dashboard_and_project_page_compute_the_model_once_per_request(as_user, monkeypatch):
    calls = []
    original = model.project_state

    def counted(*args, **kwargs):
        calls.append(args[1]['project_id'])
        return original(*args, **kwargs)

    monkeypatch.setattr(model, 'project_state', counted)
    for username, view in (('kierownik', 'dashboard'), ('zakupy', 'dashboard'), ('kierownik', 'project')):
        client = as_user(username)
        calls.clear()
        assert client.get(f'/p/DEMO-C/{view}').status_code == 200
        assert calls == ['DEMO-C'], (username, view, calls)  # was 3 (snapshot, report, source banner) on 5a241cb


def test_blocking_operations_run_in_the_thread_pool(workspace):
    app = create_app(WebConfig(data_db=workspace['data_db'], auth_db=workspace['auth_db'], root=workspace['root'],
                               clock=lambda: demo.REPORT_NOW, allowed_hosts=('testserver',), demo=True))
    routes = {(m, r.path): r.endpoint for r in app.routes if hasattr(r, 'methods') for m in r.methods}
    missing = HEAVY - set(routes)
    assert not missing, missing
    assert not [k for k in HEAVY if inspect.iscoroutinefunction(routes[k])]  # a plain def runs in FastAPI's thread pool


def test_slow_refresh_does_not_delay_other_users(workspace, monkeypatch):
    original = source_io.refresh_primary

    def slow(*args, **kwargs):
        time.sleep(1.5)  # e.g. a large workbook on a slow network share
        return original(*args, **kwargs)

    monkeypatch.setattr(source_io, 'refresh_primary', slow)
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    cfg = WebConfig(data_db=workspace['data_db'], auth_db=workspace['auth_db'], root=workspace['root'], clock=lambda: demo.REPORT_NOW,
                    allowed_hosts=('127.0.0.1',), demo=True)
    server = uvicorn.Server(uvicorn.Config(create_app(cfg), host='127.0.0.1', port=port, log_level='warning'))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    try:
        def client(username):
            c = httpx.Client(base_url=f'http://127.0.0.1:{port}', follow_redirects=False, timeout=30)
            token = re.search(r'name="csrf" value="([^"]+)"', c.get('/login').text).group(1)
            assert c.post('/login', data={'username': username, 'password': PASSWORD, 'csrf': token}).status_code == 303
            return c
        admin, pm = client('admin'), client('kierownik')
        token = re.search(r'name="csrf" value="([^"]+)"', admin.get('/admin/sources?project=DEMO-C').text).group(1)
        refresh = threading.Thread(target=lambda: admin.post('/admin/projects/DEMO-C/refresh', data={'csrf': token}))
        refresh.start()
        time.sleep(0.3)  # the refresh is now sleeping inside its handler
        start = time.perf_counter()
        assert pm.get('/p/DEMO-C/dashboard').status_code == 200
        elapsed = time.perf_counter() - start
        refresh.join(30)
        assert elapsed < 1.0, elapsed  # an async handler blocking the event loop made this wait for the whole refresh
    finally:
        server.should_exit = True


def test_source_status_reads_only_the_latest_checks(tmp_path):
    conn = store.connect(tmp_path / 'data.sqlite')
    first = store.ingest_project(conn, ROOT, 'DEMO-A', STORE_AS_OF, STORE_NOW)
    assert first['outcome'] == 'NEW', first
    source = first['source_id']
    ok = [('DEMO-A', source, '2026-11-21T08:00:00Z', '2026-11-20', 'UNCHANGED', first['snapshot_id'], None)] * 1990
    failed = [('DEMO-A', source, '2026-11-27T08:00:00Z', '2026-11-27', 'FAILED', None, 'X')] * 10
    conn.executemany('INSERT INTO source_checks (project_id, source_id, checked_at, as_of, outcome, snapshot_id, error_code) '
                     'VALUES (?, ?, ?, ?, ?, ?, ?)', ok + failed)
    statements = []
    conn.set_trace_callback(statements.append)
    status = model.source_status(conn, 'DEMO-A', source, date(2026, 11, 28), 7, '2026-12-31T00:00:00Z')
    conn.set_trace_callback(None)
    assert status['status'] == 'UNAVAILABLE' and status['error_code'] == 'X' and status['last_valid_as_of'] == '2026-11-20'
    assert all('LIMIT 1' in sql for sql in statements if 'source_checks' in sql)
    conn.close()

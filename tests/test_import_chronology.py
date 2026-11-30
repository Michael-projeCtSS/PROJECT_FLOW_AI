"""PF-004 (CT-03): results of source reads are persisted in the order the reads STARTED, not the order they finish.

Every read reserves a monotonic observation number of its source before the file is read (store.begin_observation).
A result persisted after a newer observation of the same source was persisted — success or failure — has no business
effect: no snapshot, check, activation, availability change, change event or notification; only an audit event
SOURCE_READ_SUPERSEDED. A deliberate later return to earlier content (B -> C -> B) is a new observation and a new
activation; re-reading the same file stays idempotent.
"""
import threading
from datetime import date, datetime, timedelta, timezone

from project_flow import connect, demo, store
from project_flow.store import current_snapshot, current_state, ingest_project
from test_connect import EQ_CFG, NOW as CONN_NOW, do_import, env, eq_file  # noqa: F401

PID, SOURCE = demo.PROJECT, demo.SOURCE
AS_OF = date(2026, 11, 28)
NOW = datetime(2026, 11, 28, 8, 0, tzinfo=timezone.utc)


def write(root, due: str | None = None):
    data = demo.base_data()
    if due:
        data['Tasks'][1][6] = due  # C-EL-01
    demo.write_workbook(root / SOURCE, data)


def due_now(conn) -> str:
    return current_state(conn, PID, SOURCE)[('Task', 'C-EL-01')]['due_date']


def count(conn, sql, *args) -> int:
    return conn.execute(sql, args).fetchone()[0]


def due_changes(conn) -> int:
    return count(conn, "SELECT count(*) FROM change_events WHERE event_type = 'TASK_DUE_DATE_CHANGED' AND entity_key = 'C-EL-01'")


def setup(tmp_path):
    root = tmp_path / 'root'
    demo.prepare(root)
    db = tmp_path / 'data.sqlite'
    conn = store.connect(db)
    assert ingest_project(conn, root, PID, AS_OF, NOW)['outcome'] == 'NEW'  # baseline: C-EL-01 due 2026-12-01
    return root, db, conn


def test_late_older_read_on_another_connection_does_not_replace_a_newer_one(tmp_path, monkeypatch):
    """The audit's reproduction: two connections, a barrier after parsing, persisted in reverse order."""
    root, db, conn = setup(tmp_path)
    original = store._read
    parsed, release = threading.Event(), threading.Event()

    def read_then_wait(root_, project, as_of, raw=None):
        result = original(root_, project, as_of, raw)
        if threading.current_thread().name == 'older-read':
            parsed.set()
            assert release.wait(10)
        return result

    monkeypatch.setattr(store, '_read', read_then_wait)
    write(root, '2026-12-05')
    results = {}

    def older():
        own = store.connect(db)
        try:
            results['older'] = ingest_project(own, root, PID, AS_OF, NOW + timedelta(minutes=1))
        finally:
            own.close()

    thread = threading.Thread(target=older, name='older-read')
    thread.start()
    assert parsed.wait(10)  # the older read has parsed 05.12 and waits before its transaction
    write(root, '2026-12-08')
    other = store.connect(db)
    newer = ingest_project(other, root, PID, AS_OF, NOW + timedelta(minutes=2))
    release.set()
    thread.join(10)
    assert newer['outcome'] == 'NEW' and results['older']['outcome'] == 'SUPERSEDED'
    assert due_now(other) == '2026-12-08' and due_changes(other) == 1  # one real change, no phantom second one
    assert count(other, "SELECT count(*) FROM events WHERE kind = 'SOURCE_READ_SUPERSEDED'") == 1
    assert count(other, 'SELECT count(*) FROM snapshot_activations') == 2
    other.close()
    conn.close()


def test_late_failure_does_not_mark_a_newer_successful_read_unavailable(tmp_path):
    root, db, conn = setup(tmp_path)
    late = store.begin_observation(conn, PID, SOURCE)  # an older read that will fail
    write(root, '2026-12-08')
    assert ingest_project(conn, root, PID, AS_OF, NOW + timedelta(minutes=2))['outcome'] == 'NEW'
    events = count(conn, 'SELECT count(*) FROM events')
    notifications = count(conn, 'SELECT count(*) FROM notifications')
    assert store.record_source_failure(conn, PID, SOURCE, 'SOURCE_UNAVAILABLE', AS_OF, NOW + timedelta(minutes=3), None, late) is False
    assert current_snapshot(conn, PID, SOURCE) is not None and due_now(conn) == '2026-12-08'
    assert count(conn, "SELECT count(*) FROM source_checks WHERE outcome = 'FAILED'") == 0
    assert count(conn, 'SELECT count(*) FROM events') == events + 1  # only SOURCE_READ_SUPERSEDED
    assert count(conn, 'SELECT count(*) FROM notifications') == notifications
    conn.close()


def test_late_success_does_not_hide_a_newer_failure(tmp_path):
    root, db, conn = setup(tmp_path)
    late = store.begin_observation(conn, PID, SOURCE)
    old_raw = (root / SOURCE).read_bytes()
    (root / SOURCE).unlink()
    assert ingest_project(conn, root, PID, AS_OF, NOW + timedelta(minutes=2))['outcome'] == 'FAILED'  # newer read: file gone
    r = ingest_project(conn, root, PID, AS_OF, NOW + timedelta(minutes=3), raw=old_raw, observation=late)
    assert r['outcome'] == 'SUPERSEDED' and r['error_code'] is None
    assert current_snapshot(conn, PID, SOURCE) is None  # still unavailable: the newest observation decides
    assert count(conn, "SELECT count(*) FROM events WHERE kind = 'SOURCE_RECOVERED'") == 0
    conn.close()


def test_deliberate_return_to_earlier_content_is_a_new_activation_and_rereads_stay_idempotent(tmp_path):
    root, db, conn = setup(tmp_path)
    write(root, '2026-12-05')
    c = ingest_project(conn, root, PID, AS_OF, NOW + timedelta(minutes=1))
    write(root)  # back to the baseline content (B -> C -> B)
    b = ingest_project(conn, root, PID, AS_OF, NOW + timedelta(minutes=2))
    again = ingest_project(conn, root, PID, AS_OF, NOW + timedelta(minutes=3))
    assert [c['outcome'], b['outcome'], again['outcome']] == ['NEW', 'REACTIVATED', 'UNCHANGED']
    assert b['activated'] and not again['activated'] and due_now(conn) == '2026-12-01'
    assert count(conn, 'SELECT count(*) FROM snapshot_activations') == 3 and due_changes(conn) == 2
    assert count(conn, "SELECT count(*) FROM events WHERE kind = 'SOURCE_READ_SUPERSEDED'") == 0
    conn.close()


def test_monitored_additional_source_follows_the_same_order(env):
    do_import(env, 'Equipment', eq_file([['M-01', 'Silnik A', '007', 'tak', '']]), EQ_CFG)
    src = connect.source(env['ctl'], env['ids']['Equipment'])
    late = store.begin_observation(env['data'], src['project_id'], src['source_id'])
    old_raw = eq_file([['M-01', 'Silnik B (starszy odczyt)', '007', 'tak', '']])
    (env['root'] / src['path']).write_bytes(eq_file([['M-01', 'Silnik C (nowszy odczyt)', '007', 'tak', '']]))
    newer = connect.ingest(env['data'], env['root'], src, CONN_NOW.date(), CONN_NOW + timedelta(minutes=1), None)
    older = connect.ingest(env['data'], env['root'], src, CONN_NOW.date(), CONN_NOW + timedelta(minutes=2), None, raw=old_raw, observation=late)
    assert newer['outcome'] == 'NEW' and older['outcome'] == 'SUPERSEDED'
    state = store.current_state(env['data'], src['project_id'], src['source_id'])
    assert state[('Equipment', 'M-01')]['description'] == 'Silnik C (nowszy odczyt)'

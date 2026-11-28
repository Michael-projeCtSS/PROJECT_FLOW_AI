import json
import shutil
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from openpyxl import load_workbook

from project_flow import store
from project_flow.__main__ import main
from project_flow.core import process, read_snapshot
from project_flow.store import StoreError, connect, current_snapshot, handle_message, ingest_project, public_facts

ROOT = Path(__file__).resolve().parents[1] / 'fixtures'
AS_OF = date(2026, 11, 28)
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
SOURCE = 'projects/DEMO-A.xlsx'


def mail(name='status_en'):
    return json.loads((ROOT / 'mail' / (name + '.json')).read_text(encoding='utf-8'))


@pytest.fixture
def root(tmp_path):
    return Path(shutil.copytree(ROOT, tmp_path / 'fixtures'))


@pytest.fixture
def db(tmp_path):
    conn = connect(tmp_path / 'db' / 'flow.sqlite')
    yield conn
    conn.close()


def set_cell(root, cell, value):
    path = root / SOURCE
    wb = load_workbook(path)
    wb['Tasks'][cell] = value
    wb.save(path)
    wb.close()


def count(conn, table, where='1=1', *args):
    return conn.execute(f'SELECT count(*) FROM {table} WHERE {where}', args).fetchone()[0]


def outcomes(conn):
    return [r[0] for r in conn.execute('SELECT outcome FROM source_checks ORDER BY id')]


def activations(conn):
    return [r[0] for r in conn.execute('SELECT snapshot_id FROM snapshot_activations ORDER BY id')]


# --- migrations ---

def test_migrate_fresh_and_idempotent(tmp_path):
    path = tmp_path / 'm.sqlite'
    conn = connect(path)
    assert conn.execute('PRAGMA user_version').fetchone()[0] == len(store.MIGRATIONS)
    assert conn.execute('PRAGMA foreign_keys').fetchone()[0] == 1
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
    assert {'projects', 'snapshots', 'facts', 'source_checks', 'snapshot_activations',
            'messages', 'events', 'public_facts'} <= tables
    conn.close()
    connect(path).close()  # re-running migrations is a no-op


def test_schema_newer_than_code_rejected(tmp_path):
    path = tmp_path / 'new.sqlite'
    raw = sqlite3.connect(path)
    raw.execute('PRAGMA user_version = 99')
    raw.close()
    with pytest.raises(StoreError) as exc:
        connect(path)
    assert exc.value.code == 'DB_SCHEMA_TOO_NEW'


def test_failed_migration_is_atomic(tmp_path, monkeypatch):
    path = tmp_path / 'atomic.sqlite'
    connect(path).close()
    monkeypatch.setattr(store, 'MIGRATIONS', store.MIGRATIONS + ('CREATE TABLE half (x INTEGER); SELECT broken(;',))
    with pytest.raises(StoreError) as exc:
        connect(path)
    assert exc.value.code == 'MIGRATION_FAILED'
    raw = sqlite3.connect(path)
    assert raw.execute('PRAGMA user_version').fetchone()[0] == len(store.MIGRATIONS) - 1
    assert raw.execute("SELECT count(*) FROM sqlite_master WHERE name = 'half'").fetchone()[0] == 0
    raw.close()


def test_busy_database_fails_closed(tmp_path):
    path = tmp_path / 'busy.sqlite'
    connect(path).close()
    holder = sqlite3.connect(path, isolation_level=None)
    holder.execute('BEGIN IMMEDIATE')
    conn = connect(path, timeout=0.1)
    try:
        with pytest.raises(StoreError) as exc:
            ingest_project(conn, ROOT, 'DEMO-A', AS_OF, NOW)
        assert exc.value.code == 'DB_BUSY'
    finally:
        holder.execute('ROLLBACK')
        holder.close()
        conn.close()


# --- snapshots, activations, history ---

def test_identical_hash_creates_no_duplicate(db):
    first = ingest_project(db, ROOT, 'DEMO-A', AS_OF, NOW)
    facts_before = count(db, 'facts')
    second = ingest_project(db, ROOT, 'DEMO-A', AS_OF, NOW)
    assert (first['outcome'], second['outcome']) == ('NEW', 'UNCHANGED')
    assert first['snapshot_id'] == second['snapshot_id'] and second['activated'] is False
    assert count(db, 'snapshots') == 1 and count(db, 'facts') == facts_before
    assert outcomes(db) == ['NEW', 'UNCHANGED'] and len(activations(db)) == 1
    assert count(db, 'events', "kind = 'SNAPSHOT_ACTIVATED'") == 1


def test_identical_hash_is_revalidated_for_freshness(db):
    first = ingest_project(db, ROOT, 'DEMO-A', AS_OF, NOW)
    stale = ingest_project(db, ROOT, 'DEMO-A', date(2026, 12, 10), NOW)
    assert stale['outcome'] == 'FAILED' and stale['error_code'] == 'STALE_OR_FUTURE_DATA'
    assert current_snapshot(db, 'DEMO-A', SOURCE) is None  # no fallback to the older snapshot
    assert count(db, 'snapshots') == 1  # history preserved
    again = ingest_project(db, ROOT, 'DEMO-A', AS_OF, NOW)
    assert again['outcome'] == 'UNCHANGED' and current_snapshot(db, 'DEMO-A', SOURCE) == first['snapshot_id']
    assert len(activations(db)) == 1


def test_a_b_a_keeps_two_snapshots_and_full_history(db, root):
    original = (root / SOURCE).read_bytes()
    a = ingest_project(db, root, 'DEMO-A', AS_OF, NOW)
    set_cell(root, 'I2', 'Communication configuration v2')
    b = ingest_project(db, root, 'DEMO-A', AS_OF, NOW)
    (root / SOURCE).write_bytes(original)
    a2 = ingest_project(db, root, 'DEMO-A', AS_OF, NOW)
    assert [x['outcome'] for x in (a, b, a2)] == ['NEW', 'NEW', 'REACTIVATED']
    assert a2['snapshot_id'] == a['snapshot_id'] != b['snapshot_id']
    assert count(db, 'snapshots') == 2
    assert activations(db) == [a['snapshot_id'], b['snapshot_id'], a['snapshot_id']]
    assert current_snapshot(db, 'DEMO-A', SOURCE) == a['snapshot_id']
    assert count(db, 'events', "kind = 'SNAPSHOT_ACTIVATED'") == 3


def test_source_failure_keeps_history_without_fallback(db, root):
    a = ingest_project(db, root, 'DEMO-A', AS_OF, NOW)
    (root / SOURCE).unlink()
    failed = ingest_project(db, root, 'DEMO-A', AS_OF, NOW)
    assert failed['outcome'] == 'FAILED' and failed['error_code'] == 'SOURCE_UNAVAILABLE'
    assert current_snapshot(db, 'DEMO-A', SOURCE) is None
    assert count(db, 'snapshots') == 1 and activations(db) == [a['snapshot_id']]


def test_unknown_project_ingest_writes_nothing(db):
    r = ingest_project(db, ROOT, 'DEMO-Z', AS_OF, NOW)
    assert r['outcome'] == 'FAILED' and r['error_code'] == 'UNKNOWN_PROJECT'
    assert count(db, 'source_checks') == 0 and count(db, 'projects') == 0


def test_write_failure_rolls_back_everything(db, monkeypatch):
    def boom(*_):
        raise RuntimeError('injected')
    monkeypatch.setattr(store, '_insert_facts', boom)
    with pytest.raises(StoreError) as exc:
        ingest_project(db, ROOT, 'DEMO-A', AS_OF, NOW)
    assert exc.value.code == 'STORE_WRITE_FAILED'
    for table in ('projects', 'snapshots', 'facts', 'source_checks', 'snapshot_activations', 'events'):
        assert count(db, table) == 0, table


def test_append_only_tables(db):
    ingest_project(db, ROOT, 'DEMO-A', AS_OF, NOW)
    for sql in ("UPDATE snapshots SET fetched_at = 'x'", 'DELETE FROM snapshots',
                "UPDATE facts SET value = 'x'", 'DELETE FROM facts',
                "UPDATE source_checks SET as_of = 'x'", 'DELETE FROM source_checks',
                "UPDATE snapshot_activations SET activated_at = 'x'", 'DELETE FROM snapshot_activations',
                "UPDATE events SET created_at = 'x'", 'DELETE FROM events'):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(sql)


# --- project isolation enforced by SQL ---

def test_sql_enforces_project_isolation(db):
    a = ingest_project(db, ROOT, 'DEMO-A', AS_OF, NOW)['snapshot_id']
    ingest_project(db, ROOT, 'DEMO-B', AS_OF, NOW)
    check_a = db.execute('SELECT id FROM source_checks WHERE project_id = ?', ('DEMO-A',)).fetchone()[0]
    bad = [
        ("INSERT INTO facts VALUES (?, 'DEMO-B', 'X', 9, 'title', 'x', 'internal', 'Tasks!C9')", (a,)),
        ("INSERT INTO source_checks (project_id, source_id, checked_at, as_of, outcome, snapshot_id) "
         "VALUES ('DEMO-B', ?, 't', 'd', 'UNCHANGED', ?)", (SOURCE, a)),
        ("INSERT INTO snapshot_activations (project_id, source_id, snapshot_id, check_id, activated_at) "
         "VALUES ('DEMO-B', ?, ?, ?, 't')", (SOURCE, a, check_a)),
        ("INSERT INTO messages VALUES ('m', 'x1', 'DEMO-B', ?, 'PROCESSED', 'DRAFT_REVIEW', NULL, 1, 't', 't')", (a,)),
        ("INSERT INTO messages VALUES ('m', 'x2', NULL, ?, 'PROCESSED', 'DRAFT_REVIEW', NULL, 1, 't', 't')", (a,)),
        ("INSERT INTO facts VALUES (?, 'DEMO-A', 'A-003', 4, 'title', 'x', 'public', 'Tasks!C4')", (a,)),
    ]
    for sql, args in bad:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(sql, args)
    assert public_facts(db, 'DEMO-B', a) == []


# --- public-only interface for external drafts ---

def test_public_interface_returns_only_approved_public_data(db):
    a = ingest_project(db, ROOT, 'DEMO-A', AS_OF, NOW)['snapshot_id']
    assert count(db, 'facts', "visibility = 'internal' AND value LIKE 'INTERNAL-ONLY%'") == 1
    fields = {r[0] for r in db.execute('SELECT DISTINCT field FROM public_facts')}
    assert fields <= {'public_summary', 'public_status', 'public_due_date'}
    facts = public_facts(db, 'DEMO-A', a)
    snapshot = read_snapshot(ROOT, {'project_id': 'DEMO-A', 'workbook': SOURCE}, AS_OF)
    assert facts == snapshot.public_facts()
    assert 'INTERNAL-ONLY' not in repr(facts) and 'PLC lead' not in repr(facts)


def test_external_draft_uses_public_interface(db, monkeypatch):
    monkeypatch.setattr(store, 'public_facts', lambda *_: [])
    r = handle_message(db, ROOT, mail(), AS_OF, NOW)
    assert r['decision'] == 'MANUAL_REVIEW' and r['reason'] == 'NO_APPROVED_PUBLIC_FACTS'


def test_persistent_result_matches_p00(db):
    r = handle_message(db, ROOT, mail(), AS_OF, NOW)
    p00 = process(ROOT, mail(), AS_OF)
    assert {k: v for k, v in r.items() if k != 'store'} == p00


# --- messages: idempotency, failure, retry ---

def test_message_processed_once(db):
    first = handle_message(db, ROOT, mail(), AS_OF, NOW)
    second = handle_message(db, ROOT, mail(), AS_OF, NOW)
    assert first['decision'] == 'DRAFT_REVIEW' and first['store']['already_processed'] is False
    assert second['store']['already_processed'] is True and second['decision'] == 'DRAFT_REVIEW'
    assert second['draft'] is None and second['send_enabled'] is False
    assert count(db, 'messages') == 1 and count(db, 'events', "kind = 'MESSAGE_PROCESSED'") == 1
    assert db.execute('SELECT status, attempts FROM messages').fetchone() == ('PROCESSED', 1)


def test_same_provider_id_in_other_mailbox_is_separate(db):
    handle_message(db, ROOT, mail(), AS_OF, NOW, mailbox_id='box-1')
    handle_message(db, ROOT, mail(), AS_OF, NOW, mailbox_id='box-2')
    assert count(db, 'messages') == 2 and count(db, 'events', "kind = 'MESSAGE_PROCESSED'") == 2


def test_business_manual_review_is_processed_not_failed(db):
    r = handle_message(db, ROOT, mail('unknown'), AS_OF, NOW)
    assert r['decision'] == 'MANUAL_REVIEW' and r['store']['status'] == 'PROCESSED'
    assert db.execute('SELECT project_id, snapshot_id FROM messages').fetchone() == (None, None)
    assert handle_message(db, ROOT, mail('unknown'), AS_OF, NOW)['store']['already_processed'] is True


def test_failed_processing_is_retryable_without_duplicates(db, root):
    original = (root / SOURCE).read_bytes()
    (root / SOURCE).unlink()
    failed = handle_message(db, root, mail(), AS_OF, NOW)
    assert failed['reason'] == 'SOURCE_UNAVAILABLE' and failed['store']['status'] == 'FAILED'
    assert count(db, 'events', "kind = 'MESSAGE_PROCESSED'") == 0 and outcomes(db) == ['FAILED']
    (root / SOURCE).write_bytes(original)
    retried = handle_message(db, root, mail(), AS_OF, NOW)
    assert retried['decision'] == 'DRAFT_REVIEW' and retried['store'] == {
        'persisted': True, 'status': 'PROCESSED', 'already_processed': False, 'attempts': 2,
        'snapshot_id': retried['store']['snapshot_id']}
    assert handle_message(db, root, mail(), AS_OF, NOW)['store']['already_processed'] is True
    assert count(db, 'events', "kind = 'MESSAGE_PROCESSED'") == 1
    assert db.execute('SELECT attempts FROM messages').fetchone()[0] == 2


def test_store_failure_marks_message_failed_and_allows_retry(db, monkeypatch):
    real = store._record_snapshot
    monkeypatch.setattr(store, '_record_snapshot', lambda *a: (_ for _ in ()).throw(RuntimeError('injected')))
    r = handle_message(db, ROOT, mail(), AS_OF, NOW)
    assert r['reason'] == 'STORE_WRITE_FAILED' and r['store']['status'] == 'FAILED'
    assert count(db, 'snapshots') == 0 and count(db, 'events') == 0
    monkeypatch.setattr(store, '_record_snapshot', real)
    assert handle_message(db, ROOT, mail(), AS_OF, NOW)['store']['status'] == 'PROCESSED'


def test_invalid_mail_is_not_persisted(db):
    r = handle_message(db, ROOT, {'sender': 'x'}, AS_OF, NOW)
    assert r['reason'] == 'INVALID_MAIL' and r['store'] == {'persisted': False}
    assert count(db, 'messages') == 0


def test_naive_clock_rejected(db):
    with pytest.raises(ValueError):
        handle_message(db, ROOT, mail(), AS_OF, datetime(2026, 11, 28, 12, 0))


def test_no_message_content_or_sender_stored(db):
    for name in ('status_en', 'injection', 'unknown'):
        handle_message(db, ROOT, mail(name), AS_OF, NOW)
    dump = '\n'.join(db.iterdump())
    for name in ('status_en', 'injection', 'unknown'):
        m = mail(name)
        assert m['body'] not in dump and m['sender'] not in dump and m['subject'] not in dump


# --- CLI compatibility ---

def test_cli_without_db_is_byte_compatible(capsys):
    assert main(['--root', str(ROOT), '--mail', str(ROOT / 'mail/status_en.json'), '--as-of', '2026-11-28']) == 0
    assert capsys.readouterr().out == (ROOT / 'demo_output_en.json').read_text(encoding='utf-8')


def test_cli_db_default_location_and_idempotency(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    args = ['--root', str(ROOT), '--mail', str(ROOT / 'mail/status_en.json'), '--as-of', '2026-11-28',
            '--db', '--now', '2026-11-28T12:00:00Z']
    main(args)
    first = json.loads(capsys.readouterr().out)
    main(args)
    second = json.loads(capsys.readouterr().out)
    assert (tmp_path / 'runtime' / 'project_flow.sqlite').is_file()
    assert first['store']['already_processed'] is False and second['store']['already_processed'] is True


def test_cli_ingest(tmp_path, capsys):
    main(['--root', str(ROOT), '--ingest', 'DEMO-A', '--as-of', '2026-11-28',
          '--db', str(tmp_path / 'i.sqlite'), '--now', '2026-11-28T12:00:00Z'])
    assert json.loads(capsys.readouterr().out)['outcome'] == 'NEW'


# --- Sprint 02 / audit A1-A4, A6, A7 ---

def test_commit_failure_rolls_back_and_connection_stays_usable(db):  # A1
    with pytest.raises(StoreError) as exc:
        with store.transaction(db):
            db.execute('PRAGMA defer_foreign_keys = ON')
            db.execute("INSERT INTO facts VALUES (999, 'NOPE', 'X', 2, 'title', 'x', 'internal', 'Tasks!C2')")
    assert exc.value.code == 'STORE_WRITE_FAILED'
    assert not db.in_transaction and count(db, 'facts') == 0
    assert ingest_project(db, ROOT, 'DEMO-A', AS_OF, NOW)['outcome'] == 'NEW'


def test_recovery_after_failure_emits_event_without_new_snapshot(db, root):  # A2
    original = (root / SOURCE).read_bytes()
    a = ingest_project(db, root, 'DEMO-A', AS_OF, NOW)
    (root / SOURCE).unlink()
    ingest_project(db, root, 'DEMO-A', AS_OF, NOW)
    ingest_project(db, root, 'DEMO-A', AS_OF, NOW)  # still failing: no second unavailability event
    (root / SOURCE).write_bytes(original)
    r = ingest_project(db, root, 'DEMO-A', AS_OF, NOW)
    assert r['outcome'] == 'UNCHANGED' and r['recovered'] is True and r['snapshot_id'] == a['snapshot_id']
    assert count(db, 'snapshots') == 1 and len(activations(db)) == 1
    assert count(db, 'events', "kind = 'SOURCE_UNAVAILABLE'") == 1 and count(db, 'events', "kind = 'SOURCE_RECOVERED'") == 1
    assert db.execute('SELECT recovered FROM source_checks ORDER BY id DESC LIMIT 1').fetchone()[0] == 1
    assert ingest_project(db, root, 'DEMO-A', AS_OF, NOW)['recovered'] is False


def test_dedup_keys_do_not_collide(db):  # A3
    handle_message(db, ROOT, {**mail(), 'message_id': 'c'}, AS_OF, NOW, mailbox_id='a:b')
    handle_message(db, ROOT, {**mail(), 'message_id': 'b:c'}, AS_OF, NOW, mailbox_id='a')
    assert count(db, 'messages') == 2 and count(db, 'events', "kind = 'MESSAGE_PROCESSED'") == 2
    keys = sorted(json.loads(k) for (k,) in db.execute("SELECT dedup_key FROM events WHERE kind = 'MESSAGE_PROCESSED'"))
    assert keys == [['message', 'a', 'b:c'], ['message', 'a:b', 'c']]


def test_v1_database_migrates_preserving_history(tmp_path, monkeypatch):  # A3/A6 migration
    path = tmp_path / 'v1.sqlite'
    monkeypatch.setattr(store, 'MIGRATIONS', store.MIGRATIONS[:1])
    conn = connect(path)
    conn.executescript(f"""
      INSERT INTO projects VALUES ('DEMO-A', 1);
      INSERT INTO snapshots (id, project_id, source_id, sha256, schema_version, business_updated_at, fetched_at)
        VALUES (1, 'DEMO-A', '{SOURCE}', '{'0' * 64}', 1, '2026-11-27', 't');
      INSERT INTO source_checks (id, project_id, source_id, checked_at, as_of, outcome, snapshot_id)
        VALUES (1, 'DEMO-A', '{SOURCE}', 't', '2026-11-28', 'NEW', 1);
      INSERT INTO snapshot_activations VALUES (1, 'DEMO-A', '{SOURCE}', 1, 1, 't');
      INSERT INTO events (project_id, kind, dedup_key, created_at, payload_json)
        VALUES ('DEMO-A', 'SNAPSHOT_ACTIVATED', 'activation:1', 't', '{{}}');
      INSERT INTO events (project_id, kind, dedup_key, created_at, payload_json)
        VALUES (NULL, 'MESSAGE_PROCESSED', 'message:a:b:c', 't', '{{"mailbox_id": "a:b", "provider_id": "c"}}');
    """)
    conn.close()
    monkeypatch.undo()
    conn = connect(path)
    assert conn.execute('PRAGMA user_version').fetchone()[0] == len(store.MIGRATIONS)
    assert sorted(json.loads(k) for (k,) in conn.execute('SELECT dedup_key FROM events')) == [['activation', 1], ['message', 'a:b', 'c']]
    assert activations(conn) == [1] and outcomes(conn) == ['NEW']
    assert conn.execute('PRAGMA foreign_key_check').fetchall() == []
    conn.close()


@pytest.mark.parametrize('registry,code', [('{broken', 'CONFIG_UNAVAILABLE'), ('{"projects": []}', 'UNKNOWN_PROJECT')])
def test_broken_or_changed_configuration_does_not_present_old_data_as_current(db, root, registry, code):  # A4
    ingest_project(db, root, 'DEMO-A', AS_OF, NOW)
    (root / 'registry.json').write_text(registry, encoding='utf-8')
    r = ingest_project(db, root, 'DEMO-A', AS_OF, NOW)
    assert r['outcome'] == 'FAILED' and r['error_code'] == code
    assert current_snapshot(db, 'DEMO-A', SOURCE) is None
    assert count(db, 'snapshots') == 1 and count(db, 'events', "kind = 'SOURCE_UNAVAILABLE'") == 1
    m = handle_message(db, root, mail(), AS_OF, NOW)
    assert m['decision'] == 'MANUAL_REVIEW' and m['draft'] is None


def test_activation_must_reference_matching_successful_check(db, root):  # A6
    a = ingest_project(db, root, 'DEMO-A', AS_OF, NOW)['snapshot_id']
    ingest_project(db, root, 'DEMO-A', AS_OF, NOW)  # UNCHANGED check of snapshot a, not activated
    unchanged = db.execute("SELECT id FROM source_checks WHERE outcome = 'UNCHANGED'").fetchone()[0]
    set_cell(root, 'I2', 'Communication configuration v2')
    b = ingest_project(db, root, 'DEMO-A', AS_OF, NOW)['snapshot_id']
    (root / SOURCE).unlink()
    ingest_project(db, root, 'DEMO-A', AS_OF, NOW)
    failed = db.execute("SELECT id FROM source_checks WHERE outcome = 'FAILED'").fetchone()[0]
    for snapshot_id, check_id in ((b, unchanged), (a, failed)):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute('INSERT INTO snapshot_activations (project_id, source_id, snapshot_id, check_id, activated_at) '
                       "VALUES ('DEMO-A', ?, ?, ?, 't')", (SOURCE, snapshot_id, check_id))


def test_reply_generation_refuses_historical_stale_or_invalidated_snapshot(db, root):  # A7
    a = ingest_project(db, root, 'DEMO-A', AS_OF, NOW)['snapshot_id']
    assert store.current_public_facts(db, 'DEMO-A', SOURCE, AS_OF)[0] == a
    set_cell(root, 'I2', 'Communication configuration v2')
    b = ingest_project(db, root, 'DEMO-A', AS_OF, NOW)['snapshot_id']
    sid, sha, facts = store.current_public_facts(db, 'DEMO-A', SOURCE, AS_OF)
    assert sid == b and facts[0].summary == 'Communication configuration v2'

    def refused(source=SOURCE, as_of=AS_OF):
        with pytest.raises(StoreError) as exc:
            store.current_public_facts(db, 'DEMO-A', source, as_of)
        return exc.value.code
    assert refused(as_of=date(2026, 11, 29)) == 'SNAPSHOT_NOT_VALIDATED_FOR_AS_OF'
    assert refused(source='projects/other.xlsx') == 'SOURCE_NOT_INGESTED'
    (root / SOURCE).unlink()
    ingest_project(db, root, 'DEMO-A', AS_OF, NOW)
    assert refused() == 'SOURCE_UNAVAILABLE'
    db.execute("UPDATE projects SET active = 0 WHERE project_id = 'DEMO-A'")
    assert refused() == 'PROJECT_INACTIVE'

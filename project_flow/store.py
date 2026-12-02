"""P01 SQLite store: immutable snapshots, activation history, idempotent message processing.

Single local writer (CLI). Every unit of work is one explicit transaction; reads and validation of
source files happen outside it. Message bodies, subjects, senders and secrets are never stored.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from openpyxl.utils import get_column_letter

from .core import HEADERS, InputError, PublicFact, Snapshot, compose, manual, read_snapshot, registered, resolve
from .workflow import Event, State, derive, detect, route, validate_config

DEFAULT_DB = Path('runtime/project_flow.sqlite')
DEFAULT_MAILBOX = 'fixture'
SNAPSHOT_SCHEMA = 2  # workbook contract version (contract.CONTRACT_VERSION) stored in snapshots.schema_version
PUBLIC_FIELDS = ('public_summary', 'public_status', 'public_due_date')
RETRYABLE = frozenset({'SOURCE_UNAVAILABLE', 'INPUT_OR_SOURCE_ERROR', 'STORE_WRITE_FAILED', 'DB_BUSY'})
APPEND_ONLY = ('snapshots', 'facts', 'source_checks', 'snapshot_activations', 'events')

SCHEMA_V1 = """
CREATE TABLE projects (
  project_id TEXT PRIMARY KEY CHECK (length(project_id) BETWEEN 1 AND 64),
  active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
) STRICT;
CREATE TABLE snapshots (
  id INTEGER PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id),
  source_id TEXT NOT NULL,
  sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
  schema_version INTEGER NOT NULL,
  business_updated_at TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'VALID' CHECK (status = 'VALID'),
  UNIQUE (project_id, source_id, sha256),
  UNIQUE (id, project_id),
  UNIQUE (id, project_id, source_id)
) STRICT;
CREATE INDEX snapshots_fetched ON snapshots(project_id, fetched_at);
CREATE TABLE facts (
  snapshot_id INTEGER NOT NULL,
  project_id TEXT NOT NULL,
  row_key TEXT NOT NULL,
  row_index INTEGER NOT NULL CHECK (row_index >= 2),
  field TEXT NOT NULL,
  value TEXT NOT NULL,
  visibility TEXT NOT NULL CHECK (visibility IN ('public', 'internal')),
  locator TEXT NOT NULL,
  PRIMARY KEY (snapshot_id, row_key, field),
  FOREIGN KEY (snapshot_id, project_id) REFERENCES snapshots(id, project_id) ON DELETE CASCADE,
  CHECK (visibility = 'internal' OR field IN ('public_summary', 'public_status', 'public_due_date'))
) STRICT;
CREATE TABLE source_checks (
  id INTEGER PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id),
  source_id TEXT NOT NULL,
  checked_at TEXT NOT NULL,
  as_of TEXT NOT NULL,
  outcome TEXT NOT NULL CHECK (outcome IN ('NEW', 'UNCHANGED', 'REACTIVATED', 'FAILED')),
  error_code TEXT,
  snapshot_id INTEGER,
  UNIQUE (id, project_id),
  FOREIGN KEY (snapshot_id, project_id, source_id) REFERENCES snapshots(id, project_id, source_id),
  CHECK ((outcome = 'FAILED') = (snapshot_id IS NULL)),
  CHECK ((outcome = 'FAILED') = (error_code IS NOT NULL))
) STRICT;
CREATE INDEX source_checks_latest ON source_checks(project_id, source_id, id);
CREATE TABLE snapshot_activations (
  id INTEGER PRIMARY KEY,
  project_id TEXT NOT NULL,
  source_id TEXT NOT NULL,
  snapshot_id INTEGER NOT NULL,
  check_id INTEGER NOT NULL UNIQUE,
  activated_at TEXT NOT NULL,
  FOREIGN KEY (snapshot_id, project_id, source_id) REFERENCES snapshots(id, project_id, source_id),
  FOREIGN KEY (check_id, project_id) REFERENCES source_checks(id, project_id)
) STRICT;
CREATE INDEX activations_latest ON snapshot_activations(project_id, source_id, id);
CREATE TABLE messages (
  mailbox_id TEXT NOT NULL,
  provider_id TEXT NOT NULL,
  project_id TEXT REFERENCES projects(project_id),
  snapshot_id INTEGER,
  status TEXT NOT NULL CHECK (status IN ('PROCESSED', 'FAILED')),
  decision TEXT NOT NULL CHECK (decision IN ('DRAFT_REVIEW', 'MANUAL_REVIEW')),
  reason TEXT,
  attempts INTEGER NOT NULL CHECK (attempts >= 1),
  first_seen_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (mailbox_id, provider_id),
  FOREIGN KEY (snapshot_id, project_id) REFERENCES snapshots(id, project_id),
  CHECK (snapshot_id IS NULL OR project_id IS NOT NULL)
) STRICT;
CREATE TABLE events (
  id INTEGER PRIMARY KEY,
  project_id TEXT REFERENCES projects(project_id),
  kind TEXT NOT NULL CHECK (kind IN ('SNAPSHOT_ACTIVATED', 'MESSAGE_PROCESSED')),
  dedup_key TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL,
  payload_json TEXT NOT NULL CHECK (json_valid(payload_json))
) STRICT;
CREATE VIEW public_facts AS
SELECT f.project_id, f.snapshot_id, s.source_id, s.sha256, f.row_key AS task_id, f.row_index,
       f.field, f.value, f.locator,
       (SELECT u.value FROM facts u WHERE u.snapshot_id = f.snapshot_id AND u.row_key = f.row_key
          AND u.field = 'updated_at') AS business_updated_at
FROM facts f JOIN snapshots s ON s.id = f.snapshot_id AND s.project_id = f.project_id
WHERE f.visibility = 'public'
  AND EXISTS (SELECT 1 FROM facts a WHERE a.snapshot_id = f.snapshot_id AND a.row_key = f.row_key
                AND a.field = 'public_approved' AND a.value = 'YES');
"""


def _append_only(*tables: str) -> str:
    """History is append-only; a future retention migration replaces the DELETE guards."""
    return ''.join(f"CREATE TRIGGER {t}_no_{op.lower()} BEFORE {op} ON {t} BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;\n"
                   for t in tables for op in ('UPDATE', 'DELETE'))


SCHEMA_V1 += _append_only(*APPEND_ONLY)

# v2 (audit A2, A3, A6): recovery flag, activation <-> check consistency, structured dedup keys, event kinds.
SCHEMA_V2 = """
CREATE UNIQUE INDEX source_checks_identity ON source_checks(id, project_id, source_id, snapshot_id);
ALTER TABLE source_checks ADD COLUMN recovered INTEGER NOT NULL DEFAULT 0
  CHECK (recovered IN (0, 1) AND (recovered = 0 OR outcome <> 'FAILED'));
CREATE TABLE snapshot_activations_v2 (
  id INTEGER PRIMARY KEY,
  project_id TEXT NOT NULL,
  source_id TEXT NOT NULL,
  snapshot_id INTEGER NOT NULL,
  check_id INTEGER NOT NULL UNIQUE,
  activated_at TEXT NOT NULL,
  UNIQUE (id, project_id),
  FOREIGN KEY (snapshot_id, project_id, source_id) REFERENCES snapshots(id, project_id, source_id),
  FOREIGN KEY (check_id, project_id, source_id, snapshot_id)
    REFERENCES source_checks(id, project_id, source_id, snapshot_id)
) STRICT;
INSERT INTO snapshot_activations_v2 SELECT id, project_id, source_id, snapshot_id, check_id, activated_at
  FROM snapshot_activations;
DROP TABLE snapshot_activations;
ALTER TABLE snapshot_activations_v2 RENAME TO snapshot_activations;
CREATE INDEX activations_latest ON snapshot_activations(project_id, source_id, id);
CREATE TABLE event_kinds (kind TEXT PRIMARY KEY) STRICT;
INSERT INTO event_kinds VALUES ('SNAPSHOT_ACTIVATED'), ('MESSAGE_PROCESSED'), ('SOURCE_UNAVAILABLE'), ('SOURCE_RECOVERED');
CREATE TABLE events_v2 (
  id INTEGER PRIMARY KEY,
  project_id TEXT REFERENCES projects(project_id),
  kind TEXT NOT NULL REFERENCES event_kinds(kind),
  dedup_key TEXT NOT NULL UNIQUE CHECK (json_valid(dedup_key) AND json_type(dedup_key) = 'array'),
  created_at TEXT NOT NULL,
  payload_json TEXT NOT NULL CHECK (json_valid(payload_json))
) STRICT;
INSERT INTO events_v2 SELECT id, project_id, kind,
  CASE kind WHEN 'MESSAGE_PROCESSED' THEN json_array('message', json_extract(payload_json, '$.mailbox_id'),
                                                     json_extract(payload_json, '$.provider_id'))
            WHEN 'SNAPSHOT_ACTIVATED' THEN json_array('activation', CAST(substr(dedup_key, 12) AS INTEGER)) END,
  created_at, payload_json FROM events;
DROP TABLE events;
ALTER TABLE events_v2 RENAME TO events;
""" + _append_only('snapshot_activations', 'events')

# v3 (P02): contract v2 entities, business change events and the planned-notification queue (no transport).
SCHEMA_V3 = """
INSERT INTO event_kinds VALUES ('ROUTING_CONFIG_INVALID');
CREATE TABLE entities (
  snapshot_id INTEGER NOT NULL,
  project_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('Document', 'Dependency', 'Handoff', 'Material', 'Change')),
  entity_key TEXT NOT NULL,
  row_index INTEGER NOT NULL CHECK (row_index >= 2),
  field TEXT NOT NULL,
  value TEXT NOT NULL,
  PRIMARY KEY (snapshot_id, kind, entity_key, field),
  FOREIGN KEY (snapshot_id, project_id) REFERENCES snapshots(id, project_id) ON DELETE CASCADE
) STRICT;
CREATE TABLE change_events (
  id INTEGER PRIMARY KEY,
  project_id TEXT NOT NULL,
  activation_id INTEGER,
  check_id INTEGER,
  event_type TEXT NOT NULL,
  entity_kind TEXT NOT NULL,
  entity_key TEXT NOT NULL,
  field TEXT NOT NULL DEFAULT '',
  old_value TEXT NOT NULL DEFAULT '',
  new_value TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  dedup_key TEXT NOT NULL UNIQUE CHECK (json_valid(dedup_key) AND json_type(dedup_key) = 'array'),
  UNIQUE (id, project_id),
  FOREIGN KEY (activation_id, project_id) REFERENCES snapshot_activations(id, project_id),
  FOREIGN KEY (check_id, project_id) REFERENCES source_checks(id, project_id),
  CHECK ((activation_id IS NULL) <> (check_id IS NULL))
) STRICT;
CREATE TABLE notifications (
  id INTEGER PRIMARY KEY,
  notification_key TEXT NOT NULL UNIQUE CHECK (json_valid(notification_key) AND json_type(notification_key) = 'array'),
  project_id TEXT NOT NULL REFERENCES projects(project_id),
  change_event_id INTEGER NOT NULL,
  recipient_role TEXT NOT NULL,
  event_type TEXT NOT NULL,
  priority TEXT NOT NULL CHECK (priority IN ('LOW', 'NORMAL', 'HIGH')),
  source_json TEXT NOT NULL CHECK (json_valid(source_json)),
  status TEXT NOT NULL DEFAULT 'PLANNED' CHECK (status = 'PLANNED'),
  created_at TEXT NOT NULL,
  FOREIGN KEY (change_event_id, project_id) REFERENCES change_events(id, project_id)
) STRICT;
""" + _append_only('entities', 'change_events', 'notifications')

# v4 (P02.1): per-activation handoff binding history; a decision carried over from another binding
# (revision, sender, receiver, deliverable, project) is not a current acceptance (audit W02/W03).
SCHEMA_V4 = """
CREATE TABLE handoff_bindings (
  activation_id INTEGER NOT NULL,
  project_id TEXT NOT NULL,
  handoff_id TEXT NOT NULL,
  binding_key TEXT NOT NULL CHECK (json_valid(binding_key)),
  decision_key TEXT CHECK (decision_key IS NULL OR json_valid(decision_key)),
  decision_valid INTEGER CHECK (decision_valid IN (0, 1)),
  PRIMARY KEY (activation_id, handoff_id),
  FOREIGN KEY (activation_id, project_id) REFERENCES snapshot_activations(id, project_id),
  CHECK ((decision_key IS NULL) = (decision_valid IS NULL))
) STRICT;
""" + _append_only('handoff_bindings')

# v5 (Sprint 05 Connect): mapped record kinds from additional sources (Equipment, IO list points, commissioning).
SCHEMA_V5 = """
CREATE TABLE entities_v5 (
  snapshot_id INTEGER NOT NULL,
  project_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('Document', 'Dependency', 'Handoff', 'Material', 'Change', 'Equipment', 'IOPoint',
                                     'Commissioning')),
  entity_key TEXT NOT NULL,
  row_index INTEGER NOT NULL CHECK (row_index >= 2),
  field TEXT NOT NULL,
  value TEXT NOT NULL,
  PRIMARY KEY (snapshot_id, kind, entity_key, field),
  FOREIGN KEY (snapshot_id, project_id) REFERENCES snapshots(id, project_id) ON DELETE CASCADE
) STRICT;
INSERT INTO entities_v5 SELECT * FROM entities;
DROP TABLE entities;
ALTER TABLE entities_v5 RENAME TO entities;
""" + _append_only('entities')

# v6 (Sprint 06 / C01, C09): snapshot identity separated from the original file hash and the mapping; last
# consolidated readiness per task (dedup of cross-source readiness/risk events). Existing history is kept.
SCHEMA_V6 = """
ALTER TABLE snapshots ADD COLUMN file_sha256 TEXT;
ALTER TABLE snapshots ADD COLUMN mapping_version INTEGER;
ALTER TABLE snapshots ADD COLUMN mapping_hash TEXT;
DROP TRIGGER snapshots_no_update;
UPDATE snapshots SET file_sha256 = sha256;
CREATE TRIGGER snapshots_no_update BEFORE UPDATE ON snapshots BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
CREATE TABLE consolidated_marks (
  project_id TEXT NOT NULL REFERENCES projects(project_id),
  task_id TEXT NOT NULL,
  readiness TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (project_id, task_id)
) STRICT;
"""

# v7 (Sprint 06 / P05): handoff decisions taken in the application (approval engine) and consolidated marks for
# readiness AND handoff states (one event per real change, also when a decision comes from the application).
SCHEMA_V7 = """
CREATE TABLE app_decisions (
  id INTEGER PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id),
  handoff_id TEXT NOT NULL,
  doc_id TEXT NOT NULL,
  revision TEXT NOT NULL,
  from_department TEXT NOT NULL,
  to_department TEXT NOT NULL,
  decision TEXT NOT NULL CHECK (decision IN ('ACCEPTED', 'REJECTED')),
  decided_at TEXT NOT NULL,
  decided_by TEXT NOT NULL,
  case_key TEXT NOT NULL UNIQUE,
  recorded_at TEXT NOT NULL
) STRICT;
CREATE TABLE consolidated_state_marks (
  project_id TEXT NOT NULL REFERENCES projects(project_id),
  entity_kind TEXT NOT NULL CHECK (entity_kind IN ('Readiness', 'HandoffState')),
  entity_key TEXT NOT NULL,
  fields_json TEXT NOT NULL CHECK (json_valid(fields_json)),
  updated_at TEXT NOT NULL,
  PRIMARY KEY (project_id, entity_kind, entity_key)
) STRICT;
INSERT INTO consolidated_state_marks SELECT project_id, 'Readiness', task_id, json_object('readiness', readiness), updated_at
  FROM consolidated_marks;
DROP TABLE consolidated_marks;
""" + _append_only('app_decisions')

# v8 (Sprint 07 / P05-03, P05-05): application decisions bound to a handoff activation cycle (B -> C -> B never
# restores an earlier decision), the source task, a rejection reason and the re-handover decision (REOPENED).
SCHEMA_V8 = """
DROP TRIGGER app_decisions_no_update;
DROP TRIGGER app_decisions_no_delete;
CREATE TABLE app_decisions_v8 (
  id INTEGER PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id),
  handoff_id TEXT NOT NULL,
  cycle INTEGER NOT NULL CHECK (cycle >= 0),
  source_task_id TEXT NOT NULL,
  doc_id TEXT NOT NULL,
  revision TEXT NOT NULL,
  from_department TEXT NOT NULL,
  to_department TEXT NOT NULL,
  decision TEXT NOT NULL CHECK (decision IN ('ACCEPTED', 'REJECTED', 'REOPENED')),
  reason TEXT NOT NULL DEFAULT '',
  decided_at TEXT NOT NULL,
  decided_by TEXT NOT NULL,
  case_key TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  UNIQUE (case_key, decision)
) STRICT;
INSERT INTO app_decisions_v8 (id, project_id, handoff_id, cycle, source_task_id, doc_id, revision, from_department, to_department,
  decision, reason, decided_at, decided_by, case_key, recorded_at)
  SELECT id, project_id, handoff_id, 0, '', doc_id, revision, from_department, to_department, decision, '', decided_at, decided_by,
         case_key, recorded_at FROM app_decisions;
DROP TABLE app_decisions;
ALTER TABLE app_decisions_v8 RENAME TO app_decisions;
""" + _append_only('app_decisions')

# v9 (Sprint 07 / Automate Activation): durable execution log of approved internal rules (dedup: event, rule version,
# action, recipient); failed attempts are separate rows so a later run may retry a bounded number of times.
SCHEMA_V9 = """
CREATE TABLE automation_runs (
  id INTEGER PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id),
  rule_key TEXT NOT NULL,
  version INTEGER NOT NULL,
  change_event_id INTEGER NOT NULL,
  event_type TEXT NOT NULL,
  action TEXT NOT NULL CHECK (action IN ('INTERNAL_NOTIFICATION', 'REVIEW_CASE', 'REMINDER_PROPOSAL', 'REPORT_INCLUDE')),
  recipient TEXT NOT NULL,
  outcome TEXT NOT NULL CHECK (outcome IN ('CREATED', 'SUPERSEDED', 'LIMITED', 'FAILED')),
  target TEXT NOT NULL DEFAULT '',
  detail TEXT NOT NULL DEFAULT '',
  dedup_key TEXT NOT NULL UNIQUE,
  at TEXT NOT NULL
) STRICT;
""" + _append_only('automation_runs')

# v10 (Sprint 08 / S09): internal reminders and escalations — planned only (no sending), one per stage (dedup key).
SCHEMA_V10 = """
CREATE TABLE reminders (
  id INTEGER PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id),
  kind TEXT NOT NULL CHECK (kind IN ('TASK_DUE_SOON', 'TASK_OVERDUE', 'TASK_ESCALATION', 'HANDOFF_WAITING', 'HANDOFF_ESCALATION',
                                     'APPROVAL_PENDING', 'APPROVAL_ESCALATION')),
  entity_kind TEXT NOT NULL,
  entity_key TEXT NOT NULL,
  recipient_role TEXT NOT NULL,
  detail_json TEXT NOT NULL CHECK (json_valid(detail_json)),
  dedup_key TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT 'PLANNED' CHECK (status = 'PLANNED'),
  created_at TEXT NOT NULL
) STRICT;
""" + _append_only('reminders')

# v11 (audit remediation PF-004): every read of a source gets a monotonic observation number BEFORE the file is read.
# A result (success or failure) persisted after a newer observation of the same source was persisted changes nothing:
# no snapshot, check, activation, availability change or notification — only a SOURCE_READ_SUPERSEDED event.
SCHEMA_V11 = """
CREATE TABLE source_observations (
  project_id TEXT NOT NULL, source_id TEXT NOT NULL, seq INTEGER NOT NULL CHECK (seq > 0), PRIMARY KEY (project_id, source_id)
) STRICT;
ALTER TABLE source_checks ADD COLUMN observation INTEGER;
INSERT INTO event_kinds VALUES ('SOURCE_READ_SUPERSEDED');
"""

# v12 (Sprint 09 / ETAP H): additional tasks created IN the application (never in a source workbook): an app-assigned
# key LT-<n> that cannot collide with or impersonate a source record, an append-only history with comments.
SCHEMA_V12 = """
CREATE TABLE local_tasks (
  id INTEGER PRIMARY KEY, project_id TEXT NOT NULL, task_key TEXT NOT NULL UNIQUE CHECK (task_key GLOB 'LT-[0-9]*'),
  title TEXT NOT NULL CHECK (length(title) BETWEEN 3 AND 200), description TEXT NOT NULL DEFAULT '' CHECK (length(description) <= 4000),
  department TEXT NOT NULL, assignee TEXT NOT NULL, due_date TEXT,
  priority TEXT NOT NULL CHECK (priority IN ('LOW', 'NORMAL', 'HIGH')),
  status TEXT NOT NULL CHECK (status IN ('OPEN', 'IN_PROGRESS', 'DONE', 'CANCELLED')),
  related TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1)
) STRICT;
CREATE INDEX local_tasks_project ON local_tasks (project_id, status);
CREATE TABLE local_task_events (
  id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES local_tasks(id),
  action TEXT NOT NULL CHECK (action IN ('CREATED', 'UPDATED', 'COMMENT')), field TEXT, old_value TEXT, new_value TEXT,
  comment TEXT CHECK (comment IS NULL OR length(comment) <= 2000), actor TEXT NOT NULL, at TEXT NOT NULL
) STRICT;
CREATE TRIGGER local_task_events_no_update BEFORE UPDATE ON local_task_events BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
CREATE TRIGGER local_task_events_no_delete BEFORE DELETE ON local_task_events BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
CREATE TRIGGER local_tasks_no_delete BEFORE DELETE ON local_tasks BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
"""
# v13 (Sprint 11): plan dates of tasks from an existing Excel schedule (Connect source type "Schedule" -> kind TaskPlan).
# The kind list of the append-only entity history is extended; existing rows are copied unchanged (as in v5).
SCHEMA_V13 = """
CREATE TABLE entities_v13 (
  snapshot_id INTEGER NOT NULL,
  project_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('Document', 'Dependency', 'Handoff', 'Material', 'Change', 'Equipment', 'IOPoint',
                                     'Commissioning', 'TaskPlan')),
  entity_key TEXT NOT NULL,
  row_index INTEGER NOT NULL CHECK (row_index >= 2),
  field TEXT NOT NULL,
  value TEXT NOT NULL,
  PRIMARY KEY (snapshot_id, kind, entity_key, field),
  FOREIGN KEY (snapshot_id, project_id) REFERENCES snapshots(id, project_id) ON DELETE CASCADE
) STRICT;
INSERT INTO entities_v13 SELECT * FROM entities;
DROP TABLE entities;
ALTER TABLE entities_v13 RENAME TO entities;
""" + _append_only('entities')
MIGRATIONS: tuple[str, ...] = (SCHEMA_V1, SCHEMA_V2, SCHEMA_V3, SCHEMA_V4, SCHEMA_V5, SCHEMA_V6, SCHEMA_V7, SCHEMA_V8, SCHEMA_V9, SCHEMA_V10,
                               SCHEMA_V11, SCHEMA_V12, SCHEMA_V13)
HANDOFF_BINDING = ('source_task_id', 'doc_id', 'revision', 'from_department', 'to_department')
CONSOLIDATED_KINDS = ('Readiness', 'HandoffState')
CONSOLIDATED_EVENTS = frozenset({'TASK_READINESS_CHANGED', 'HANDOFF_READY', 'HANDOFF_ACCEPTED', 'HANDOFF_REJECTED',
                                 'HANDOFF_REACCEPTANCE_REQUIRED', 'HANDOFF_WITHDRAWN'})


def key(*parts: Any) -> str:
    """Unambiguous structured dedup key (JSON array); never string concatenation."""
    return json.dumps(list(parts), separators=(',', ':'), ensure_ascii=False)


class StoreError(RuntimeError):
    """Structured, non-sensitive store failure code."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def utc_stamp(now: datetime) -> str:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('now must be timezone-aware')
    return now.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def connect(path: Path = DEFAULT_DB, timeout: float = 5.0) -> sqlite3.Connection:
    if sqlite3.sqlite_version_info < (3, 38):  # STRICT tables + built-in JSON
        raise StoreError('SQLITE_TOO_OLD')
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, isolation_level=None, timeout=timeout)
        conn.execute('PRAGMA foreign_keys = ON')
        if conn.execute('PRAGMA foreign_keys').fetchone()[0] != 1:
            raise StoreError('STORE_UNAVAILABLE')
    except (OSError, sqlite3.Error) as exc:
        raise StoreError('STORE_UNAVAILABLE') from exc
    try:
        migrate(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    version = conn.execute('PRAGMA user_version').fetchone()[0]
    if version > len(MIGRATIONS):
        raise StoreError('DB_SCHEMA_TOO_NEW')
    for number, script in enumerate(MIGRATIONS[version:], version + 1):
        try:
            conn.executescript(f'BEGIN IMMEDIATE;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;')
        except sqlite3.Error as exc:
            if conn.in_transaction:
                conn.execute('ROLLBACK')
            raise StoreError('MIGRATION_FAILED') from exc


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    try:
        conn.execute('BEGIN IMMEDIATE')
    except sqlite3.OperationalError as exc:
        raise StoreError('DB_BUSY') from exc
    try:
        yield conn
        conn.execute('COMMIT')  # may fail (busy, deferred constraint): handled like any other error
    except BaseException as exc:
        if conn.in_transaction:
            try:
                conn.execute('ROLLBACK')
            except sqlite3.Error:
                pass
        if isinstance(exc, sqlite3.OperationalError) and ('locked' in str(exc) or 'busy' in str(exc)):
            raise StoreError('DB_BUSY') from exc
        if isinstance(exc, sqlite3.Error):
            raise StoreError('STORE_WRITE_FAILED') from exc
        raise


def current_public_facts(conn: sqlite3.Connection, project_id: str, source_id: str,
                         as_of: date) -> tuple[int, str, list[PublicFact]]:
    """Guarded read for reply generation: only the current, available snapshot of an active project,
    validated for exactly this business date. Historical, stale or invalidated snapshots are refused."""
    project = conn.execute('SELECT active FROM projects WHERE project_id = ?', (project_id,)).fetchone()
    if project is None or project[0] != 1:
        raise StoreError('PROJECT_INACTIVE')
    check = conn.execute('SELECT c.outcome, c.snapshot_id, c.as_of, s.sha256 FROM source_checks c '
                         'LEFT JOIN snapshots s ON s.id = c.snapshot_id WHERE c.project_id = ? AND c.source_id = ? '
                         'ORDER BY c.id DESC LIMIT 1', (project_id, source_id)).fetchone()
    if check is None:
        raise StoreError('SOURCE_NOT_INGESTED')
    if check[0] == 'FAILED':
        raise StoreError('SOURCE_UNAVAILABLE')
    if check[2] != as_of.isoformat():
        raise StoreError('SNAPSHOT_NOT_VALIDATED_FOR_AS_OF')
    return check[1], check[3], public_facts(conn, project_id, check[1])


def current_snapshot(conn: sqlite3.Connection, project_id: str, source_id: str) -> int | None:
    """Snapshot of the latest successful check; None when the latest check failed (no fallback)."""
    row = conn.execute('SELECT outcome, snapshot_id FROM source_checks WHERE project_id = ? AND source_id = ? '
                       'ORDER BY id DESC LIMIT 1', (project_id, source_id)).fetchone()
    return None if row is None or row[0] == 'FAILED' else row[1]


def public_facts(conn: sqlite3.Connection, project_id: str, snapshot_id: int) -> list[PublicFact]:
    """The only read path for external drafts: approved public fields plus provenance."""
    grouped: dict[tuple[int, str], dict[str, Any]] = {}
    for task_id, row_index, field, value, updated_at in conn.execute(
            'SELECT task_id, row_index, field, value, business_updated_at FROM public_facts '
            'WHERE project_id = ? AND snapshot_id = ? ORDER BY row_index', (project_id, snapshot_id)):
        grouped.setdefault((row_index, task_id), {'updated_at': updated_at})[field] = value
    return [PublicFact(task_id, row, f['public_summary'], f['public_status'], f.get('public_due_date'), f['updated_at'])
            for (row, task_id), f in sorted(grouped.items())]


def ingest_project(conn: sqlite3.Connection, root: Path, project_id: str, as_of: date, now: datetime, raw: bytes | None = None,
                   observation: int | None = None) -> dict:
    """Read, validate and record one registered project's workbook (scheduled/explicit ingestion). `raw`: content
    fetched by a source adapter from another location; the source identity remains the registry workbook path.
    `observation`: reserved (begin_observation) before `raw` was fetched; otherwise reserved here before reading."""
    stamp = utc_stamp(now)
    try:
        matches = registered(root, project_id)
    except Exception:
        return _config_failure(conn, project_id, 'CONFIG_UNAVAILABLE', as_of, stamp, deactivate=False)
    if len(matches) != 1:
        return _config_failure(conn, project_id, 'UNKNOWN_PROJECT', as_of, stamp, deactivate=True)
    project = matches[0]
    if observation is None:  # PF-004: reserved before the read; only the counter is written, no business data
        observation = begin_observation(conn, project_id, project['workbook'])
    snapshot, error = _read(root, project, as_of, raw)
    try:
        with transaction(conn):
            _ensure_project(conn, project_id)
            if snapshot:
                info = _record_snapshot(conn, snapshot, as_of, stamp, project.get('workflow'),
                                        consolidated=is_consolidated(conn, project_id, project), observation=observation)
            elif _record_failure(conn, project_id, project['workbook'], error, as_of, stamp, project.get('workflow'), observation):
                info = {'outcome': 'FAILED', 'snapshot_id': None, 'activated': False, 'recovered': False}
            else:
                info, error = dict(SUPERSEDED), None
    except StoreError:
        raise
    except Exception as exc:
        raise StoreError('STORE_WRITE_FAILED') from exc
    return _ingest_result(project_id, project['workbook'], info, error, observation)


def handle_message(conn: sqlite3.Connection, root: Path, mail: Any, as_of: date, now: datetime,
                   mailbox_id: str = DEFAULT_MAILBOX) -> dict:
    """P00 decision + persistence. A processed message is never re-evaluated; a failed one may be retried."""
    stamp = utc_stamp(now)
    provider_id = mail.get('message_id') if isinstance(mail, dict) else None
    if not isinstance(provider_id, str) or not provider_id.strip():
        return {**manual('INVALID_MAIL'), 'store': {'persisted': False}}
    stored = _message(conn, mailbox_id, provider_id)
    if stored and stored['status'] == 'PROCESSED':
        return _replay(stored)
    project = snapshot = None
    try:
        project = resolve(root, mail)
        snapshot, error = _read(root, project, as_of)
    except InputError as exc:
        error = str(exc)
    except Exception:
        error = 'INPUT_OR_SOURCE_ERROR'
    try:
        with transaction(conn):
            stored = _message(conn, mailbox_id, provider_id)
            if stored and stored['status'] == 'PROCESSED':
                return _replay(stored)
            project_id = project['project_id'] if project else None
            snapshot_id = None
            if project:
                _ensure_project(conn, project_id)
                if snapshot:
                    _record_snapshot(conn, snapshot, as_of, stamp, project.get('workflow'))
                    snapshot_id, sha, facts = current_public_facts(conn, project_id, project['workbook'], as_of)
                else:
                    _record_failure(conn, project_id, project['workbook'], error, as_of, stamp, project.get('workflow'))
            result = compose(project, sha, facts, mail, as_of) if snapshot_id else manual(error)
            status = 'FAILED' if result.get('reason') in RETRYABLE else 'PROCESSED'
            attempts = _save_message(conn, mailbox_id, provider_id, project_id, snapshot_id, status, result, stamp)
            if status == 'PROCESSED':
                _event(conn, project_id, 'MESSAGE_PROCESSED', key('message', mailbox_id, provider_id), stamp,
                       {'mailbox_id': mailbox_id, 'provider_id': provider_id, 'decision': result['decision'],
                        'reason': result.get('reason'), 'snapshot_id': snapshot_id})
    except Exception as exc:
        code = exc.code if isinstance(exc, StoreError) else 'STORE_WRITE_FAILED'
        recorded = _mark_failed(conn, mailbox_id, provider_id, code, stamp)
        return {**manual(code), 'store': {'persisted': recorded, 'status': 'FAILED' if recorded else 'NOT_RECORDED',
                                          'already_processed': False}}
    return {**result, 'store': {'persisted': True, 'status': status, 'already_processed': False,
                                'attempts': attempts, 'snapshot_id': snapshot_id}}


# --- internal helpers ---

def _read(root: Path, project: dict, as_of: date, raw: bytes | None = None) -> tuple[Snapshot | None, str | None]:
    try:
        return read_snapshot(root, project, as_of, raw), None
    except InputError as exc:
        return None, str(exc)
    except Exception:
        return None, 'INPUT_OR_SOURCE_ERROR'


def _ingest_result(project_id: str, source_id: str | None, info: dict, error: str | None, observation: int | None = None) -> dict:
    return {'project_id': project_id, 'source_id': source_id, 'outcome': info['outcome'],
            'snapshot_id': info['snapshot_id'], 'activated': info['activated'], 'recovered': info['recovered'],
            'error_code': error, 'observation': observation}


def _config_failure(conn, project_id: str, code: str, as_of: date, stamp: str, deactivate: bool) -> dict:
    """Broken registry or deregistered project: mark every known source of a known project unavailable
    so that older data is never presented as current."""
    if conn.execute('SELECT 1 FROM projects WHERE project_id = ?', (project_id,)).fetchone():
        try:
            with transaction(conn):
                for (source_id,) in conn.execute('SELECT DISTINCT source_id FROM source_checks WHERE project_id = ? '
                                                 'ORDER BY source_id', (project_id,)).fetchall():
                    _record_failure(conn, project_id, source_id, code, as_of, stamp)
                if deactivate:
                    conn.execute('UPDATE projects SET active = 0 WHERE project_id = ?', (project_id,))
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError('STORE_WRITE_FAILED') from exc
    failed = {'outcome': 'FAILED', 'snapshot_id': None, 'activated': False, 'recovered': False}
    return _ingest_result(project_id, None, failed, code)


def _ensure_project(conn: sqlite3.Connection, project_id: str) -> None:
    conn.execute('INSERT INTO projects (project_id) VALUES (?) ON CONFLICT (project_id) DO UPDATE SET active = 1',
                 (project_id,))


def _latest_outcome(conn: sqlite3.Connection, project_id: str, source_id: str) -> str | None:
    row = conn.execute('SELECT outcome FROM source_checks WHERE project_id = ? AND source_id = ? ORDER BY id DESC LIMIT 1',
                       (project_id, source_id)).fetchone()
    return row[0] if row else None


def begin_observation(conn: sqlite3.Connection, project_id: str, source_id: str) -> int:
    """PF-004: reserve the next observation number of a source. Call it BEFORE reading the file: the number orders
    reads by when they started, whatever order their results are persisted in."""
    try:
        with transaction(conn):
            return _next_observation(conn, project_id, source_id)
    except StoreError:
        raise
    except Exception as exc:
        raise StoreError('STORE_WRITE_FAILED') from exc


def _next_observation(conn: sqlite3.Connection, project_id: str, source_id: str) -> int:
    return conn.execute('INSERT INTO source_observations VALUES (?, ?, 1) ON CONFLICT (project_id, source_id) '
                        'DO UPDATE SET seq = seq + 1 RETURNING seq', (project_id, source_id)).fetchone()[0]


def _superseded(conn: sqlite3.Connection, project_id: str, source_id: str, observation: int | None, stamp: str,
                outcome: str) -> bool:
    """True (and a SOURCE_READ_SUPERSEDED event) when a newer observation of the source is already persisted."""
    latest = conn.execute('SELECT max(observation) FROM source_checks WHERE project_id = ? AND source_id = ?',
                          (project_id, source_id)).fetchone()[0]
    if observation is None or latest is None or observation > latest:
        return False
    _event(conn, project_id, 'SOURCE_READ_SUPERSEDED', key('superseded', project_id, source_id, observation), stamp,
           {'source_id': source_id, 'observation': observation, 'newer_observation': latest, 'outcome': outcome})
    return True


SUPERSEDED = {'outcome': 'SUPERSEDED', 'snapshot_id': None, 'activated': False, 'recovered': False}


def _record_snapshot(conn: sqlite3.Connection, snapshot: Snapshot, as_of: date, stamp: str,
                     workflow: dict | None = None, context: State | None = None, consolidated: bool = False,
                     observation: int | None = None, expected_activation: int | None = None) -> dict:
    ident = (snapshot.project_id, snapshot.source_id)
    if expected_activation is not None:  # A03: the preview's source state, checked in THIS write transaction
        current = conn.execute('SELECT coalesce(max(id), 0) FROM snapshot_activations WHERE project_id = ? AND source_id = ?', ident).fetchone()[0]
        if current != expected_activation:
            raise StoreError('STALE_PREVIEW')
    if observation is None:  # a caller without a reservation: the read is observed now (newest)
        observation = _next_observation(conn, *ident)
    elif _superseded(conn, *ident, observation, stamp, 'SUCCESS'):
        return dict(SUPERSEDED)
    last = conn.execute('SELECT snapshot_id FROM snapshot_activations WHERE project_id = ? AND source_id = ? '
                        'ORDER BY id DESC LIMIT 1', ident).fetchone()
    recovered = _latest_outcome(conn, *ident) == 'FAILED'
    cur = conn.execute(
        'INSERT INTO snapshots (project_id, source_id, sha256, schema_version, business_updated_at, fetched_at, file_sha256, '
        'mapping_version, mapping_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (project_id, source_id, sha256) DO NOTHING',
        (*ident, snapshot.sha256, SNAPSHOT_SCHEMA, snapshot.business_updated_at, stamp, snapshot.file_sha256 or snapshot.sha256,
         snapshot.mapping_version, snapshot.mapping_hash or None))
    if cur.rowcount == 1:
        snapshot_id, outcome = cur.lastrowid, 'NEW'
        _insert_facts(conn, snapshot_id, snapshot)
        _insert_entities(conn, snapshot_id, snapshot)
    else:
        snapshot_id = conn.execute('SELECT id FROM snapshots WHERE project_id = ? AND source_id = ? AND sha256 = ?',
                                   (*ident, snapshot.sha256)).fetchone()[0]
        outcome = 'UNCHANGED' if last and last[0] == snapshot_id else 'REACTIVATED'
    check_id = conn.execute('INSERT INTO source_checks (project_id, source_id, checked_at, as_of, outcome, snapshot_id, '
                            'recovered, observation) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                            (*ident, stamp, as_of.isoformat(), outcome, snapshot_id, int(recovered), observation)).lastrowid
    if recovered:
        _event(conn, snapshot.project_id, 'SOURCE_RECOVERED', key('source-recovered', check_id), stamp,
               {'source_id': snapshot.source_id, 'check_id': check_id, 'snapshot_id': snapshot_id})
        _emit(conn, snapshot.project_id, [Event('SOURCE_RECOVERED', 'Source', snapshot.source_id)], {}, {}, workflow,
              stamp, ('check', check_id), {'snapshot_id': snapshot_id})
    activated = last is None or last[0] != snapshot_id
    if activated:
        activation_id = conn.execute('INSERT INTO snapshot_activations (project_id, source_id, snapshot_id, check_id, '
                                     'activated_at) VALUES (?, ?, ?, ?, ?)', (*ident, snapshot_id, check_id, stamp)).lastrowid
        _event(conn, snapshot.project_id, 'SNAPSHOT_ACTIVATED', key('activation', activation_id), stamp,
               {'source_id': snapshot.source_id, 'snapshot_id': snapshot_id, 'check_id': check_id})
        _after_activation(conn, snapshot.project_id, last[0] if last else None, snapshot_id, activation_id, workflow, stamp,
                          context or {}, consolidated)
    return {'outcome': outcome, 'snapshot_id': snapshot_id, 'activated': activated, 'recovered': recovered}


def _insert_facts(conn: sqlite3.Connection, snapshot_id: int, snapshot: Snapshot) -> None:
    rows = []
    for r in snapshot.rows:
        public = r['public_approved'] == 'YES'
        for column, field in enumerate(HEADERS, 1):
            value = r[field]
            if field == 'project_id' or value is None or value == '':
                continue
            rows.append((snapshot_id, snapshot.project_id, r['task_id'], r['row'], field, str(value),
                         'public' if public and field in PUBLIC_FIELDS else 'internal',
                         f"Tasks!{get_column_letter(column)}{r['row']}"))
    conn.executemany('INSERT INTO facts VALUES (?, ?, ?, ?, ?, ?, ?, ?)', rows)


def _record_failure(conn: sqlite3.Connection, project_id: str, source_id: str, error: str | None,
                    as_of: date, stamp: str, workflow: dict | None = None, observation: int | None = None) -> bool:
    """Failed read: never deletes data; one SOURCE_UNAVAILABLE event per availability transition. False when the
    failure was superseded by a newer persisted observation (PF-004: a late failure changes no availability)."""
    code = error or 'INPUT_OR_SOURCE_ERROR'
    if observation is None:
        observation = _next_observation(conn, project_id, source_id)
    elif _superseded(conn, project_id, source_id, observation, stamp, 'FAILED'):
        return False
    was_failed = _latest_outcome(conn, project_id, source_id) == 'FAILED'
    check_id = conn.execute('INSERT INTO source_checks (project_id, source_id, checked_at, as_of, outcome, error_code, observation) '
                            "VALUES (?, ?, ?, ?, 'FAILED', ?, ?)", (project_id, source_id, stamp, as_of.isoformat(), code, observation)).lastrowid
    if not was_failed:
        _event(conn, project_id, 'SOURCE_UNAVAILABLE', key('source-unavailable', check_id), stamp,
               {'source_id': source_id, 'check_id': check_id, 'error_code': code})
        _emit(conn, project_id, [Event('SOURCE_UNAVAILABLE', 'Source', source_id, 'error_code', '', code)], {}, {},
              workflow, stamp, ('check', check_id), {})
    return True


def _insert_entities(conn: sqlite3.Connection, snapshot_id: int, snapshot: Snapshot) -> None:
    conn.executemany('INSERT INTO entities VALUES (?, ?, ?, ?, ?, ?, ?)',
                     [(snapshot_id, snapshot.project_id, kind, ekey, row, field, value)
                      for kind, ekey, row, fields in snapshot.entities for field, value in sorted(fields.items())])


def _state(conn: sqlite3.Connection, snapshot_id: int) -> State:
    state: State = {}
    for ekey, field, value in conn.execute('SELECT row_key, field, value FROM facts WHERE snapshot_id = ?', (snapshot_id,)):
        state.setdefault(('Task', ekey), {})[field] = value
    for kind, ekey, field, value in conn.execute('SELECT kind, entity_key, field, value FROM entities WHERE snapshot_id = ?',
                                                 (snapshot_id,)):
        state.setdefault((kind, ekey), {})[field] = value
    return state


def _after_activation(conn, project_id: str, prev_id: int | None, snapshot_id: int, activation_id: int,
                      workflow: dict | None, stamp: str, context: State | None = None, consolidated: bool = False) -> None:
    """P02 change detection for an activation. First import (or a contract version change) is a baseline:
    one BASELINE_CREATED event instead of a flood of 'added' notifications."""
    schema = dict(conn.execute('SELECT id, schema_version FROM snapshots WHERE id IN (?, ?)', (prev_id or -1, snapshot_id)))
    raw = _state(conn, snapshot_id)
    stale = _record_bindings(conn, project_id, activation_id, raw)
    new = derive(raw, stale)
    if prev_id is None or schema.get(prev_id) != schema[snapshot_id]:
        findings = sum(1 for kind, _ in new if kind == 'Finding')
        events, prev = [Event('BASELINE_CREATED', 'Snapshot', str(snapshot_id), 'findings', '', str(findings))], new
    else:
        prev_activation = conn.execute('SELECT max(id) FROM snapshot_activations WHERE id < ? AND project_id = ? AND '
                                       'source_id = (SELECT source_id FROM snapshot_activations WHERE id = ?)',
                                       (activation_id, project_id, activation_id)).fetchone()[0]
        prev = derive(_state(conn, prev_id), _stale_at(conn, prev_activation))
        events = detect(prev, new)
        if consolidated:  # readiness and handoff states of a consolidated project come from record_consolidated()
            events = [e for e in events if e.event_type not in CONSOLIDATED_EVENTS]
    sha = conn.execute('SELECT sha256 FROM snapshots WHERE id = ?', (snapshot_id,)).fetchone()[0]
    # Routing only: entities of the project's other sources resolve selectors such as 'impacted' or 'receivers'
    # (e.g. a material ETA change reaches the department of the task in the schedule). Detection uses this source only.
    ctx = context or {}
    _emit(conn, project_id, events, {**ctx, **prev}, {**ctx, **new}, workflow, stamp, ('activation', activation_id),
          {'snapshot_id': snapshot_id, 'sha256': sha})


def _bindings(project_id: str, raw: State) -> dict[str, tuple[str, str | None]]:
    """Per handoff: (binding key, decision key). Binding = what an acceptance refers to."""
    out = {}
    for (kind, hid), h in raw.items():
        if kind != 'Handoff':
            continue
        doc = raw.get(('Document', h.get('doc_id', '')), {})
        revision = doc.get('revision', '') if doc.get('status') == 'APPROVED' else ''
        binding = key(project_id, h['source_task_id'], h.get('doc_id', ''), revision, h['from_department'], h['to_department'])
        decision = key(h['decision'], h.get('decision_revision', ''), h.get('decided_at', ''),
                       *([h['decision_ref']] if h.get('decision_ref') else [])) if h.get('decision') else None
        out[hid] = (binding, decision)
    return out


def _record_bindings(conn, project_id: str, activation_id: int, raw: State) -> set[str]:
    """Store this activation's bindings; return handoffs whose decision was carried over from a different
    binding earlier in this source's history (e.g. revision B -> C -> B, or a changed receiver)."""
    source = conn.execute('SELECT source_id FROM snapshot_activations WHERE id = ?', (activation_id,)).fetchone()[0]
    earlier = [r[0] for r in conn.execute('SELECT id FROM snapshot_activations WHERE project_id = ? AND source_id = ? '
                                          'AND id < ? ORDER BY id', (project_id, source, activation_id))]
    stale: set[str] = set()
    rows = []
    for hid, (binding, decision) in sorted(_bindings(project_id, raw).items()):
        if decision is not None:
            seen = dict(((a, (b, d)) for a, b, d in conn.execute(
                'SELECT activation_id, binding_key, decision_key FROM handoff_bindings WHERE project_id = ? AND handoff_id = ?',
                (project_id, hid))))
            history = [seen.get(a, (None, None)) for a in earlier]
            i, introduced_in_run = len(history) - 1, False
            while i >= 0 and history[i][0] == binding:
                introduced_in_run = introduced_in_run or history[i][1] != decision
                i -= 1
            if not introduced_in_run and i >= 0 and history[i][1] == decision:
                stale.add(hid)
        rows.append((activation_id, project_id, hid, binding, decision,
                     None if decision is None else int(hid not in stale)))
    conn.executemany('INSERT INTO handoff_bindings VALUES (?, ?, ?, ?, ?, ?)', rows)
    return stale


def _stale_at(conn, activation_id: int | None) -> set[str]:
    return {r[0] for r in conn.execute('SELECT handoff_id FROM handoff_bindings WHERE activation_id = ? '
                                       'AND decision_valid = 0', (activation_id or -1,))}


def current_state(conn: sqlite3.Connection, project_id: str, source_id: str) -> State | None:
    """Derived state of the current snapshot (latest check successful) or None — never a historical one."""
    if current_snapshot(conn, project_id, source_id) is None:
        return None
    activation = conn.execute('SELECT id FROM snapshot_activations WHERE project_id = ? AND source_id = ? '
                              'ORDER BY id DESC LIMIT 1', (project_id, source_id)).fetchone()
    return state_of_activation(conn, activation[0])


def raw_state_at(conn: sqlite3.Connection, project_id: str, source_id: str, moment: str) -> tuple[State, set[str]] | None:
    """Underived state (facts + entities) and stale-decision set of a source as known at `moment`; None when
    the source had not been read yet or its latest read before `moment` failed (never an older snapshot)."""
    check = conn.execute('SELECT outcome FROM source_checks WHERE project_id = ? AND source_id = ? AND checked_at <= ? '
                         'ORDER BY id DESC LIMIT 1', (project_id, source_id, moment)).fetchone()
    if check is None or check[0] == 'FAILED':
        return None
    activation = conn.execute('SELECT id, snapshot_id FROM snapshot_activations WHERE project_id = ? AND source_id = ? '
                              'AND activated_at <= ? ORDER BY id DESC LIMIT 1', (project_id, source_id, moment)).fetchone()
    return (_state(conn, activation[1]), _stale_at(conn, activation[0])) if activation else None


def record_source(conn: sqlite3.Connection, snapshot: Snapshot, as_of: date, now: datetime, workflow: dict | None = None,
                  context: State | None = None, observation: int | None = None, expected_activation: int | None = None) -> dict:
    """Record a successful read of any source (primary or mapped import) in one transaction. `context`: current
    entities of the project's other sources, used only to resolve notification recipients. `observation`: the number
    reserved before the read (PF-004); a read older than an already persisted one returns outcome SUPERSEDED."""
    stamp = utc_stamp(now)
    try:
        with transaction(conn):
            _ensure_project(conn, snapshot.project_id)
            return _record_snapshot(conn, snapshot, as_of, stamp, workflow, context, observation=observation,
                                    expected_activation=expected_activation)
    except StoreError:
        raise
    except Exception as exc:
        raise StoreError('STORE_WRITE_FAILED') from exc


def record_source_failure(conn: sqlite3.Connection, project_id: str, source_id: str, code: str, as_of: date,
                          now: datetime, workflow: dict | None = None, observation: int | None = None) -> bool:
    """Record a failed read: never deletes data, one SOURCE_UNAVAILABLE event per transition. False when a newer
    observation of the source was already persisted (the late failure changes nothing)."""
    stamp = utc_stamp(now)
    try:
        with transaction(conn):
            _ensure_project(conn, project_id)
            return _record_failure(conn, project_id, source_id, code, as_of, stamp, workflow, observation)
    except StoreError:
        raise
    except Exception as exc:
        raise StoreError('STORE_WRITE_FAILED') from exc


def state_at(conn: sqlite3.Connection, project_id: str, source_id: str, moment: str) -> State | None:
    """Derived state as known at `moment` (UTC text): ignores later reads, activations and decisions.
    None when the source had not been read yet or its latest read before `moment` failed."""
    check = conn.execute('SELECT outcome FROM source_checks WHERE project_id = ? AND source_id = ? AND checked_at <= ? '
                         'ORDER BY id DESC LIMIT 1', (project_id, source_id, moment)).fetchone()
    if check is None or check[0] == 'FAILED':
        return None
    activation = conn.execute('SELECT id FROM snapshot_activations WHERE project_id = ? AND source_id = ? '
                              'AND activated_at <= ? ORDER BY id DESC LIMIT 1', (project_id, source_id, moment)).fetchone()
    return state_of_activation(conn, activation[0]) if activation else None


def state_of_activation(conn: sqlite3.Connection, activation_id: int) -> State:
    """Derived state exactly as it was at a given activation (for historical report items)."""
    snapshot_id = conn.execute('SELECT snapshot_id FROM snapshot_activations WHERE id = ?', (activation_id,)).fetchone()[0]
    return derive(_state(conn, snapshot_id), _stale_at(conn, activation_id))


def _document_ref(ev: Event, look: State) -> dict:
    """Document id, revision and locator as plain text (never fetched or opened)."""
    doc_id = ev.entity_key if ev.entity_kind == 'Document' else \
        look.get((ev.entity_kind, ev.entity_key), {}).get('doc_id', '') if ev.entity_kind in ('Handoff', 'HandoffState') else ''
    doc = look.get(('Document', doc_id), {}) if doc_id else {}
    return {k: v for k, v in (('document_id', doc_id), ('document_revision', doc.get('revision', '')),
                              ('document_locator', doc.get('locator', ''))) if v}


def _emit(conn, project_id: str, events: list[Event], prev: State, new: State, workflow: dict | None, stamp: str,
          anchor: tuple[str, int], provenance: dict, dedup_extra: tuple = ()) -> None:
    """Persist business change events, then plan notifications (status PLANNED; transport is P09)."""
    ids: dict[Event, int] = {}
    for ev in events:
        dedup = key('change', *anchor, ev.event_type, ev.entity_kind, ev.entity_key, *((*dedup_extra, ev.old, ev.new) if dedup_extra else ()))
        conn.execute('INSERT INTO change_events (project_id, activation_id, check_id, event_type, entity_kind, entity_key, '
                     'field, old_value, new_value, created_at, dedup_key) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) '
                     'ON CONFLICT (dedup_key) DO NOTHING',
                     (project_id, anchor[1] if anchor[0] == 'activation' else None, anchor[1] if anchor[0] == 'check' else None,
                      ev.event_type, ev.entity_kind, ev.entity_key, ev.field, ev.old, ev.new, stamp, dedup))
        ids[ev] = conn.execute('SELECT id FROM change_events WHERE dedup_key = ?', (dedup,)).fetchone()[0]
    if workflow is None or not events:
        return
    try:
        validate_config(workflow)
    except ValueError:
        _event(conn, project_id, 'ROUTING_CONFIG_INVALID', key('routing-config-invalid', *anchor), stamp, {})
        return
    for n in route(events, prev, new, workflow):
        change_id = ids[n.event]
        source = {**provenance, **_document_ref(n.event, {**prev, **new}), f'{anchor[0]}_id': anchor[1],
                  'change_event_id': change_id,
                  'entity_kind': n.event.entity_kind, 'entity_key': n.event.entity_key, 'field': n.event.field,
                  'old': n.event.old, 'new': n.event.new, 'detail': n.detail}
        conn.execute('INSERT INTO notifications (notification_key, project_id, change_event_id, recipient_role, event_type, '
                     'priority, source_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (notification_key) DO NOTHING',
                     (key('notification', change_id, n.recipient_role, n.event_type, n.detail), project_id, change_id,
                      n.recipient_role, n.event_type, n.priority, json.dumps(source, sort_keys=True, ensure_ascii=False), stamp))


def _event(conn: sqlite3.Connection, project_id: str | None, kind: str, dedup_key: str, stamp: str, payload: dict) -> None:
    conn.execute('INSERT INTO events (project_id, kind, dedup_key, created_at, payload_json) VALUES (?, ?, ?, ?, ?) '
                 'ON CONFLICT (dedup_key) DO NOTHING', (project_id, kind, dedup_key, stamp, json.dumps(payload, sort_keys=True)))


def _message(conn: sqlite3.Connection, mailbox_id: str, provider_id: str) -> dict | None:
    row = conn.execute('SELECT status, decision, reason, project_id, snapshot_id, attempts FROM messages '
                       'WHERE mailbox_id = ? AND provider_id = ?', (mailbox_id, provider_id)).fetchone()
    keys = ('status', 'decision', 'reason', 'project_id', 'snapshot_id', 'attempts')
    return dict(zip(keys, row)) if row else None


def _save_message(conn, mailbox_id, provider_id, project_id, snapshot_id, status, result, stamp) -> int:
    conn.execute(
        'INSERT INTO messages (mailbox_id, provider_id, project_id, snapshot_id, status, decision, reason, attempts, '
        'first_seen_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?) '
        'ON CONFLICT (mailbox_id, provider_id) DO UPDATE SET project_id = excluded.project_id, '
        'snapshot_id = excluded.snapshot_id, status = excluded.status, decision = excluded.decision, '
        'reason = excluded.reason, attempts = messages.attempts + 1, updated_at = excluded.updated_at',
        (mailbox_id, provider_id, project_id, snapshot_id, status, result['decision'], result.get('reason'), stamp, stamp))
    return _message(conn, mailbox_id, provider_id)['attempts']


def _mark_failed(conn: sqlite3.Connection, mailbox_id: str, provider_id: str, code: str, stamp: str) -> bool:
    try:
        with transaction(conn):
            _save_message(conn, mailbox_id, provider_id, None, None, 'FAILED', manual(code), stamp)
        return True
    except Exception:
        return False


def _replay(stored: dict) -> dict:
    """Already processed: report the recorded decision; no re-evaluation, no new draft, no new event."""
    return {'decision': stored['decision'], 'reason': stored['reason'], 'draft': None, 'evidence': [],
            'coordinator_issue': 'ALREADY_PROCESSED', 'send_enabled': False,
            'store': {'persisted': True, 'status': stored['status'], 'already_processed': True,
                      'attempts': stored['attempts'], 'snapshot_id': stored['snapshot_id']}}


def current_activations(conn: sqlite3.Connection, project_id: str, moment: str) -> dict[str, tuple[int, int]]:
    """Latest activation (id, snapshot id) per source as known at `moment` (provenance of a consolidated view)."""
    return {sid: (aid, snap) for sid, aid, snap in conn.execute(
        'SELECT source_id, max(id), snapshot_id FROM snapshot_activations WHERE project_id = ? AND activated_at <= ? '
        'GROUP BY source_id', (project_id, moment))}


def has_app_decisions(conn: sqlite3.Connection, project_id: str) -> bool:
    return conn.execute('SELECT 1 FROM app_decisions WHERE project_id = ? LIMIT 1', (project_id,)).fetchone() is not None


def app_decisions(conn: sqlite3.Connection, project_id: str, moment: str | None = None) -> list[dict]:
    keys = ('handoff_id', 'cycle', 'source_task_id', 'doc_id', 'revision', 'from_department', 'to_department', 'decision', 'reason',
            'decided_at', 'decided_by', 'case_key')
    return [dict(zip(keys, r)) for r in conn.execute(
        f'SELECT {", ".join(keys)} FROM app_decisions WHERE project_id = ? AND recorded_at <= ? ORDER BY id',
        (project_id, moment or '9999'))]


def record_app_decision(conn: sqlite3.Connection, project_id: str, decision: dict, now: datetime) -> bool:
    """Idempotent (case key + decision): a handoff decision taken in the application. Workbooks stay untouched."""
    try:
        with transaction(conn):
            _ensure_project(conn, project_id)
            return conn.execute('INSERT INTO app_decisions (project_id, handoff_id, cycle, source_task_id, doc_id, revision, from_department, '
                                'to_department, decision, reason, decided_at, decided_by, case_key, recorded_at) '
                                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (case_key, decision) DO NOTHING',
                                (project_id, decision['handoff_id'], int(decision['cycle']), decision.get('source_task_id', ''),
                                 decision['doc_id'], decision['revision'], decision['from_department'], decision['to_department'],
                                 decision['decision'], decision.get('reason', ''), decision['decided_at'], decision['decided_by'],
                                 decision['case_key'], utc_stamp(now))).rowcount == 1
    except Exception as exc:
        raise StoreError('STORE_WRITE_FAILED') from exc


def handoff_cycles(conn: sqlite3.Connection, project_id: str) -> dict[str, int]:
    """Current activation cycle per handoff (maintained by record_consolidated)."""
    return {k: int(json.loads(f).get('cycle', 0)) for k, f in conn.execute(
        "SELECT entity_key, fields_json FROM consolidated_state_marks WHERE project_id = ? AND entity_kind = 'HandoffState'", (project_id,))}


def is_consolidated(conn: sqlite3.Connection, project_id: str, entry: dict | None = None) -> bool:
    """Readiness and handoff states of this project come from the consolidated model (several sources, application
    decisions or handoffs managed in the application)."""
    return bool((entry or {}).get('extra_sources')) or has_app_decisions(conn, project_id) or has_consolidated_marks(conn, project_id)


def has_consolidated_marks(conn: sqlite3.Connection, project_id: str) -> bool:
    return conn.execute('SELECT 1 FROM consolidated_state_marks WHERE project_id = ? LIMIT 1', (project_id,)).fetchone() is not None


def record_consolidated(conn: sqlite3.Connection, project_id: str, current: State, look: State,
                        provenance: dict, workflow: dict | None, now: datetime) -> list[str]:
    """Sprint 06 / C09 + P05: readiness and handoff states of the consolidated model (several sources and application
    decisions). Events come from the regular detection rules applied to the last marks and the current values, one per
    real change; the first call only stores the baseline. The caller passes a complete model only."""
    stamp = utc_stamp(now)
    try:
        with transaction(conn):
            prev = {(k, e): json.loads(f) for k, e, f in conn.execute(
                'SELECT entity_kind, entity_key, fields_json FROM consolidated_state_marks WHERE project_id = ?', (project_id,))}
            new = {}
            for k, v in current.items():
                if k[0] == 'Readiness':
                    new[k] = v
                elif k[0] == 'HandoffState':  # activation cycle: +1 on every entry into READY or change of the binding
                    p = prev.get(k)
                    cycle = int(p.get('cycle', 0)) if p else 0
                    if v.get('status') == 'READY' and (p is None or p.get('status') != 'READY'
                                                       or any(p.get(f, '') != v.get(f, '') for f in HANDOFF_BINDING)):
                        cycle += 1
                    new[k] = {**v, 'cycle': str(cycle)}
            anchor = conn.execute('SELECT max(id) FROM snapshot_activations WHERE project_id = ?', (project_id,)).fetchone()[0]
            events = [e for e in detect(prev, new) if e.event_type in CONSOLIDATED_EVENTS] if prev else []
            conn.execute('DELETE FROM consolidated_state_marks WHERE project_id = ?', (project_id,))
            conn.executemany('INSERT INTO consolidated_state_marks VALUES (?, ?, ?, ?, ?)',
                             [(project_id, k, e, json.dumps(f, sort_keys=True, ensure_ascii=False), stamp)
                              for (k, e), f in sorted(new.items())])
            if events and anchor is not None:
                for ev in events:
                    prov = {**provenance, 'consolidated': True,
                            'waiting_on': look.get(('Readiness', ev.entity_key), {}).get('waiting_on', '') if ev.entity_kind == 'Readiness' else '',
                            'decision_source': look.get(('Handoff', ev.entity_key), {}).get('decision_source', '')}
                    _emit(conn, project_id, [ev], {**look, **prev}, look, workflow, stamp, ('activation', anchor), prov, ('consolidated', stamp))
    except StoreError:
        raise
    except Exception as exc:
        raise StoreError('STORE_WRITE_FAILED') from exc
    return [f'{e.event_type} {e.entity_key}' for e in events]

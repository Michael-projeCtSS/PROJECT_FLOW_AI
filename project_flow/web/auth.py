"""Local identities for the web application: scrypt password hashes, server-side sessions, CSRF tokens.

Separate SQLite file from business data. No default passwords: every account is created explicitly.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..workflow import ROLES

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE CHECK (length(username) BETWEEN 2 AND 40),
  display_name TEXT NOT NULL,
  password_hash TEXT NOT NULL CHECK (password_hash LIKE 'scrypt$%'),
  system_role TEXT NOT NULL CHECK (system_role IN ('USER', 'ADMIN')),
  active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
) STRICT;
CREATE TABLE IF NOT EXISTS user_projects (
  user_id INTEGER NOT NULL REFERENCES users(id),
  project_id TEXT NOT NULL,
  role TEXT NOT NULL,
  PRIMARY KEY (user_id, project_id)
) STRICT;
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  csrf TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
) STRICT;
"""
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 14, 8, 1
MIN_PASSWORD = 10
_DUMMY = None


# v2 (Sprint 05 Control): organisation, departments, operational project registry, data sources, audit.
SCHEMA_V2 = """
CREATE TABLE organization (id INTEGER PRIMARY KEY CHECK (id = 1), name TEXT NOT NULL) STRICT;
CREATE TABLE departments (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE CHECK (length(name) BETWEEN 1 AND 80),
  role TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
) STRICT;
ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0 CHECK (must_change_password IN (0, 1));
ALTER TABLE users ADD COLUMN department_id INTEGER REFERENCES departments(id);
CREATE TABLE projects (
  project_id TEXT PRIMARY KEY CHECK (length(project_id) BETWEEN 2 AND 32),
  name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', customer TEXT NOT NULL DEFAULT '',
  manager_user_id INTEGER REFERENCES users(id), planned_start TEXT, planned_end TEXT,
  status TEXT NOT NULL CHECK (status IN ('PLANNED', 'ACTIVE', 'ON_HOLD', 'COMPLETED', 'ARCHIVED')),
  workflow_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(workflow_json)),
  senders_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(senders_json)),
  version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
) STRICT;
CREATE TABLE project_departments (
  project_id TEXT NOT NULL REFERENCES projects(project_id), department_id INTEGER NOT NULL REFERENCES departments(id),
  PRIMARY KEY (project_id, department_id)
) STRICT;
CREATE TABLE data_sources (
  source_id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(project_id),
  name TEXT NOT NULL, type TEXT NOT NULL, owner_department_id INTEGER REFERENCES departments(id),
  path TEXT NOT NULL, config_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(config_json)),
  mapping_version INTEGER NOT NULL DEFAULT 1, is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0, 1)),
  active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)), created_at TEXT NOT NULL
) STRICT;
CREATE UNIQUE INDEX data_sources_primary ON data_sources(project_id) WHERE is_primary = 1 AND active = 1;
CREATE TABLE audit_log (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor_user_id INTEGER, actor TEXT NOT NULL, action TEXT NOT NULL,
  project_id TEXT, target TEXT, old_json TEXT, new_json TEXT,
  result TEXT NOT NULL CHECK (result IN ('OK', 'DENIED', 'ERROR'))
) STRICT;
CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
"""
# v3 (Sprint 05 Connect): source priority, versioned mapping templates, explicit relations, import previews.
SCHEMA_V3 = """
ALTER TABLE data_sources ADD COLUMN priority INTEGER NOT NULL DEFAULT 100;
CREATE TABLE mapping_templates (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, source_type TEXT NOT NULL, version INTEGER NOT NULL,
  config_json TEXT NOT NULL CHECK (json_valid(config_json)), created_at TEXT NOT NULL, created_by TEXT NOT NULL,
  UNIQUE (name, version)
) STRICT;
CREATE TABLE source_relations (
  id INTEGER PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(project_id), name TEXT NOT NULL,
  from_source_id TEXT NOT NULL REFERENCES data_sources(source_id), from_field TEXT NOT NULL,
  to_source_id TEXT NOT NULL REFERENCES data_sources(source_id), to_field TEXT NOT NULL,
  cardinality TEXT NOT NULL CHECK (cardinality IN ('1:1', '1:N')), active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
) STRICT;
CREATE TABLE import_previews (
  token TEXT PRIMARY KEY, project_id TEXT NOT NULL, source_id TEXT NOT NULL REFERENCES data_sources(source_id),
  sha256 TEXT NOT NULL, mapping_hash TEXT NOT NULL, config_json TEXT NOT NULL CHECK (json_valid(config_json)),
  summary_json TEXT NOT NULL CHECK (json_valid(summary_json)), created_at TEXT NOT NULL,
  used INTEGER NOT NULL DEFAULT 0 CHECK (used IN (0, 1))
) STRICT;
"""
# v4 (Sprint 05 Automate): versioned automation rules (data only); a version's definition is immutable.
SCHEMA_V4 = """
CREATE TABLE automation_rules (
  id INTEGER PRIMARY KEY, rule_key TEXT NOT NULL, version INTEGER NOT NULL, name TEXT NOT NULL,
  project_id TEXT REFERENCES projects(project_id), event_type TEXT NOT NULL,
  definition_json TEXT NOT NULL CHECK (json_valid(definition_json)),
  status TEXT NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'APPROVED', 'RETIRED')),
  created_at TEXT NOT NULL, created_by TEXT NOT NULL, UNIQUE (rule_key, version)
) STRICT;
CREATE UNIQUE INDEX automation_rules_approved ON automation_rules(rule_key) WHERE status = 'APPROVED';
CREATE TRIGGER automation_rules_immutable BEFORE UPDATE OF rule_key, version, name, project_id, event_type, definition_json,
  created_at, created_by ON automation_rules BEGIN SELECT RAISE(ABORT, 'IMMUTABLE_VERSION'); END;
CREATE TRIGGER automation_rules_no_delete BEFORE DELETE ON automation_rules BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
"""
# v5 (Sprint 06 / C02, C03): source settings version; previews bound to user, settings, mapping, state and TTL;
# import state machine PENDING -> COMMITTING -> USED (recoverable between the control and data databases).
SCHEMA_V5 = """
ALTER TABLE data_sources ADD COLUMN config_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE import_previews ADD COLUMN state TEXT NOT NULL DEFAULT 'PENDING' CHECK (state IN ('PENDING', 'COMMITTING', 'USED'));
ALTER TABLE import_previews ADD COLUMN actor TEXT NOT NULL DEFAULT '';
ALTER TABLE import_previews ADD COLUMN source_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE import_previews ADD COLUMN mapping_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE import_previews ADD COLUMN state_ref INTEGER NOT NULL DEFAULT 0;
ALTER TABLE import_previews ADD COLUMN identity TEXT NOT NULL DEFAULT '';
ALTER TABLE import_previews ADD COLUMN expires_at TEXT NOT NULL DEFAULT '';
UPDATE import_previews SET state = 'USED' WHERE used = 1;
"""
# v6 (Sprint 06 / P05): approval engine — cases, immutable versions and an append-only decision history.
SCHEMA_V6 = """
CREATE TABLE approval_cases (
  id INTEGER PRIMARY KEY, case_key TEXT NOT NULL UNIQUE, project_id TEXT NOT NULL REFERENCES projects(project_id),
  case_type TEXT NOT NULL CHECK (case_type IN ('CLIENT_REPLY', 'INTERNAL_NOTIFICATION', 'DOCUMENT_HANDOFF', 'CHANGE_REQUEST',
                                               'PROJECT_DECISION', 'AUTOMATION_ACTIVATION', 'DATA_CONFLICT', 'REMINDER_PROPOSAL')),
  origin TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('DRAFT', 'PENDING_REVIEW', 'CHANGES_REQUESTED', 'APPROVED', 'REJECTED', 'EXPIRED',
                                       'INVALIDATED', 'CANCELLED')),
  version INTEGER NOT NULL CHECK (version >= 1), priority TEXT NOT NULL CHECK (priority IN ('LOW', 'NORMAL', 'HIGH')),
  approver_roles_json TEXT NOT NULL CHECK (json_valid(approver_roles_json)), expires_at TEXT, dedup_key TEXT UNIQUE,
  created_at TEXT NOT NULL, created_by TEXT NOT NULL, updated_at TEXT NOT NULL, row_version INTEGER NOT NULL DEFAULT 1
) STRICT;
CREATE TABLE approval_versions (
  case_id INTEGER NOT NULL REFERENCES approval_cases(id), version INTEGER NOT NULL,
  proposal_json TEXT NOT NULL CHECK (json_valid(proposal_json)), rationale TEXT NOT NULL,
  evidence_json TEXT NOT NULL CHECK (json_valid(evidence_json)), items_json TEXT NOT NULL CHECK (json_valid(items_json)),
  config_json TEXT NOT NULL CHECK (json_valid(config_json)), binding_json TEXT NOT NULL CHECK (json_valid(binding_json)),
  binding_hash TEXT NOT NULL, created_at TEXT NOT NULL, created_by TEXT NOT NULL, PRIMARY KEY (case_id, version)
) STRICT;
CREATE TABLE approval_decisions (
  id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES approval_cases(id), version INTEGER NOT NULL,
  action TEXT NOT NULL, from_state TEXT, to_state TEXT NOT NULL, actor TEXT NOT NULL, actor_user_id INTEGER, role TEXT,
  reason TEXT NOT NULL DEFAULT '', binding_hash TEXT NOT NULL, at TEXT NOT NULL
) STRICT;
CREATE TRIGGER approval_versions_no_update BEFORE UPDATE ON approval_versions BEGIN SELECT RAISE(ABORT, 'IMMUTABLE_VERSION'); END;
CREATE TRIGGER approval_versions_no_delete BEFORE DELETE ON approval_versions BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
CREATE TRIGGER approval_decisions_no_update BEFORE UPDATE ON approval_decisions BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
CREATE TRIGGER approval_decisions_no_delete BEFORE DELETE ON approval_decisions BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
CREATE TRIGGER approval_cases_no_delete BEFORE DELETE ON approval_cases BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
"""
# v7 (Sprint 07 / P05-06): effect of a decision (handoff confirmation/rejection) applied in the data store via a
# recoverable two-step protocol: NONE -> PENDING (decision committed) -> APPLIED (business effect written).
SCHEMA_V7 = """
ALTER TABLE approval_cases ADD COLUMN effect_state TEXT NOT NULL DEFAULT 'NONE' CHECK (effect_state IN ('NONE', 'PENDING', 'APPLIED'));
"""
# v8 (Sprint 07 / Automate Activation): global kill switch (ON by default) and limits; per-rule blocks.
SCHEMA_V8 = """
CREATE TABLE automation_settings (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  kill_switch INTEGER NOT NULL DEFAULT 1 CHECK (kill_switch IN (0, 1)),
  max_actions_per_run INTEGER NOT NULL DEFAULT 50 CHECK (max_actions_per_run BETWEEN 1 AND 1000),
  max_actions_per_rule_day INTEGER NOT NULL DEFAULT 100 CHECK (max_actions_per_rule_day BETWEEN 1 AND 10000),
  updated_at TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT ''
) STRICT;
INSERT INTO automation_settings (id) VALUES (1);
CREATE TABLE automation_blocks (
  rule_key TEXT PRIMARY KEY, blocked INTEGER NOT NULL CHECK (blocked IN (0, 1)), updated_at TEXT NOT NULL, updated_by TEXT NOT NULL
) STRICT;
"""
# v9 (Sprint 07 / P06 Copilot): per-user conversation history and the AI provider configuration (no secrets).
SCHEMA_V9 = """
CREATE TABLE copilot_messages (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), project_id TEXT NOT NULL REFERENCES projects(project_id),
  question TEXT NOT NULL, intent TEXT NOT NULL, provider TEXT NOT NULL, answer_json TEXT NOT NULL CHECK (json_valid(answer_json)),
  at TEXT NOT NULL
) STRICT;
CREATE TABLE ai_settings (
  id INTEGER PRIMARY KEY CHECK (id = 1), provider TEXT NOT NULL DEFAULT 'deterministic', model TEXT NOT NULL DEFAULT '',
  mode TEXT NOT NULL DEFAULT 'LOCAL', timeout_s INTEGER NOT NULL DEFAULT 20, context_limit INTEGER NOT NULL DEFAULT 60,
  monthly_budget INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT ''
) STRICT;
INSERT INTO ai_settings (id) VALUES (1);
"""
# v10 (Sprint 07 / Mail Center Preview): synthetic messages only (schema-enforced) and an append-only history.
SCHEMA_V10 = """
CREATE TABLE mail_messages (
  id INTEGER PRIMARY KEY, message_key TEXT NOT NULL UNIQUE CHECK (message_key LIKE 'SYN-%'), sender TEXT NOT NULL, subject TEXT NOT NULL,
  body TEXT NOT NULL, language TEXT NOT NULL CHECK (language IN ('pl', 'en')), received_at TEXT NOT NULL,
  synthetic INTEGER NOT NULL CHECK (synthetic = 1), project_id TEXT REFERENCES projects(project_id),
  assignment TEXT NOT NULL CHECK (assignment IN ('AUTO', 'MANUAL', 'AMBIGUOUS', 'UNKNOWN_SENDER', 'UNAUTHORIZED_SENDER')),
  candidates_json TEXT NOT NULL CHECK (json_valid(candidates_json)),
  classification TEXT NOT NULL CHECK (classification IN ('STATUS_REQUEST', 'DOCUMENT_REQUEST', 'DELIVERY_QUESTION', 'OTHER')),
  case_key TEXT
) STRICT;
CREATE TABLE mail_events (
  id INTEGER PRIMARY KEY, message_key TEXT NOT NULL REFERENCES mail_messages(message_key), action TEXT NOT NULL,
  actor TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', at TEXT NOT NULL
) STRICT;
CREATE TRIGGER mail_events_no_update BEFORE UPDATE ON mail_events BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
CREATE TRIGGER mail_events_no_delete BEFORE DELETE ON mail_events BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
"""
# v11 (Sprint 07 / ETAP C): local scheduler — settings (kill switch ON by default), durable jobs (disabled by default),
# runs with a unique idempotency key, and reports generated by jobs.
SCHEMA_V11 = """
CREATE TABLE scheduler_settings (
  id INTEGER PRIMARY KEY CHECK (id = 1), kill_switch INTEGER NOT NULL DEFAULT 1 CHECK (kill_switch IN (0, 1)),
  max_jobs_per_tick INTEGER NOT NULL DEFAULT 20 CHECK (max_jobs_per_tick BETWEEN 1 AND 200),
  lease_seconds INTEGER NOT NULL DEFAULT 300 CHECK (lease_seconds BETWEEN 30 AND 3600),
  updated_at TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT ''
) STRICT;
INSERT INTO scheduler_settings (id) VALUES (1);
CREATE TABLE jobs (
  id INTEGER PRIMARY KEY, job_key TEXT NOT NULL UNIQUE,
  job_type TEXT NOT NULL CHECK (job_type IN ('SOURCE_REFRESH', 'APPROVAL_MAINTENANCE', 'AUTOMATION_PROCESSING', 'DAILY_BRIEFING',
                                             'WEEKLY_REPORT', 'REMINDER_CHECK', 'IMPORT_RECOVERY')),
  project_id TEXT REFERENCES projects(project_id),
  schedule_kind TEXT NOT NULL CHECK (schedule_kind IN ('MANUAL', 'ONCE', 'INTERVAL', 'DAILY', 'WEEKLY')),
  schedule_json TEXT NOT NULL CHECK (json_valid(schedule_json)), params_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(params_json)),
  enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
  status TEXT NOT NULL DEFAULT 'IDLE' CHECK (status IN ('IDLE', 'RUNNING', 'FAILED')),
  next_run_at TEXT, attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 10),
  timeout_s INTEGER NOT NULL DEFAULT 120 CHECK (timeout_s BETWEEN 1 AND 3600),
  last_result TEXT NOT NULL DEFAULT '', last_error TEXT NOT NULL DEFAULT '', last_run_at TEXT, lease_until TEXT, lease_owner TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
) STRICT;
CREATE TABLE job_runs (
  id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id), run_key TEXT NOT NULL UNIQUE,
  trigger TEXT NOT NULL CHECK (trigger IN ('SCHEDULE', 'MANUAL')), started_at TEXT NOT NULL, finished_at TEXT,
  outcome TEXT NOT NULL CHECK (outcome IN ('RUNNING', 'OK', 'FAILED', 'TIMEOUT', 'ABANDONED')),
  result_json TEXT NOT NULL DEFAULT '{}', error TEXT NOT NULL DEFAULT ''
) STRICT;
CREATE TRIGGER job_runs_no_delete BEFORE DELETE ON job_runs BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
CREATE TABLE generated_reports (
  id INTEGER PRIMARY KEY, job_run_id INTEGER NOT NULL REFERENCES job_runs(id), project_id TEXT NOT NULL REFERENCES projects(project_id),
  report_type TEXT NOT NULL, role TEXT, generated_at TEXT NOT NULL, content_json TEXT NOT NULL CHECK (json_valid(content_json))
) STRICT;
"""
# v12 (Sprint 08 / ETAP A): scheduler fencing + logical execution vs attempt + PARTIAL/STALE outcomes; idempotent job
# reports; Copilot history bound to the role that saw it + retention; MAIL_TRIAGE permission; mail assignment version;
# internal reminder thresholds and mutes.
SCHEMA_V12 = """
ALTER TABLE jobs ADD COLUMN fence INTEGER NOT NULL DEFAULT 0;
DROP TRIGGER job_runs_no_delete;
CREATE TABLE job_runs_v12 (
  id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id), execution_key TEXT NOT NULL, attempt INTEGER NOT NULL DEFAULT 1,
  run_key TEXT NOT NULL UNIQUE, fence INTEGER NOT NULL DEFAULT 0, worker TEXT NOT NULL DEFAULT '',
  trigger TEXT NOT NULL CHECK (trigger IN ('SCHEDULE', 'MANUAL')), started_at TEXT NOT NULL, finished_at TEXT,
  outcome TEXT NOT NULL CHECK (outcome IN ('RUNNING', 'OK', 'PARTIAL', 'FAILED', 'TIMEOUT', 'CANCELLED', 'ABANDONED', 'STALE')),
  result_json TEXT NOT NULL DEFAULT '{}', error TEXT NOT NULL DEFAULT ''
) STRICT;
INSERT INTO job_runs_v12 (id, job_id, execution_key, attempt, run_key, trigger, started_at, finished_at, outcome, result_json, error)
  SELECT id, job_id, run_key, 1, run_key, trigger, started_at, finished_at, outcome, result_json, error FROM job_runs;
DROP TABLE job_runs;
ALTER TABLE job_runs_v12 RENAME TO job_runs;
CREATE INDEX job_runs_execution ON job_runs(execution_key);
CREATE TRIGGER job_runs_no_delete BEFORE DELETE ON job_runs BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
ALTER TABLE generated_reports ADD COLUMN execution_key TEXT;
CREATE UNIQUE INDEX generated_reports_once ON generated_reports(execution_key, project_id, report_type, ifnull(role, ''))
  WHERE execution_key IS NOT NULL;
ALTER TABLE copilot_messages ADD COLUMN role TEXT;
ALTER TABLE ai_settings ADD COLUMN history_retention_days INTEGER NOT NULL DEFAULT 30;
CREATE TABLE user_permissions (
  user_id INTEGER NOT NULL REFERENCES users(id), permission TEXT NOT NULL CHECK (permission IN ('MAIL_TRIAGE')),
  granted_at TEXT NOT NULL, granted_by TEXT NOT NULL, PRIMARY KEY (user_id, permission)
) STRICT;
ALTER TABLE mail_messages ADD COLUMN assignment_version INTEGER NOT NULL DEFAULT 1;
CREATE TABLE reminder_settings (
  id INTEGER PRIMARY KEY CHECK (id = 1), before_due_days INTEGER NOT NULL DEFAULT 1 CHECK (before_due_days BETWEEN 0 AND 30),
  escalate_after_days INTEGER NOT NULL DEFAULT 2 CHECK (escalate_after_days BETWEEN 1 AND 60),
  approval_wait_hours INTEGER NOT NULL DEFAULT 24 CHECK (approval_wait_hours BETWEEN 1 AND 720),
  updated_at TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT ''
) STRICT;
INSERT INTO reminder_settings (id) VALUES (1);
CREATE TABLE reminder_mutes (
  project_id TEXT NOT NULL REFERENCES projects(project_id), entity_kind TEXT NOT NULL, entity_key TEXT NOT NULL, muted_until TEXT NOT NULL,
  muted_by TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (project_id, entity_kind, entity_key)
) STRICT;
"""
# v13 (Sprint 08 / ETAP C): AI providers — external providers off by default, explicit limits, connection test bound
# to the configuration it verified, and a call log (usage, request ids, error codes; never prompts, answers or keys).
SCHEMA_V13 = """
ALTER TABLE ai_settings ADD COLUMN external_enabled INTEGER NOT NULL DEFAULT 0 CHECK (external_enabled IN (0, 1));
ALTER TABLE ai_settings ADD COLUMN endpoint TEXT NOT NULL DEFAULT '';
ALTER TABLE ai_settings ADD COLUMN max_context_tokens INTEGER NOT NULL DEFAULT 8000;
ALTER TABLE ai_settings ADD COLUMN max_output_tokens INTEGER NOT NULL DEFAULT 1200;
ALTER TABLE ai_settings ADD COLUMN max_retries INTEGER NOT NULL DEFAULT 1;
ALTER TABLE ai_settings ADD COLUMN connection_state TEXT NOT NULL DEFAULT '';
ALTER TABLE ai_settings ADD COLUMN connection_hash TEXT NOT NULL DEFAULT '';
ALTER TABLE ai_settings ADD COLUMN connection_checked_at TEXT NOT NULL DEFAULT '';
ALTER TABLE ai_settings ADD COLUMN connection_detail TEXT NOT NULL DEFAULT '';
UPDATE ai_settings SET monthly_budget = 0, provider = CASE WHEN provider = 'external-llm' THEN 'deterministic' ELSE provider END;
CREATE TABLE ai_calls (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL, purpose TEXT NOT NULL
    CHECK (purpose IN ('COPILOT', 'CONNECTION_TEST', 'MAIL')),
  user_id INTEGER, project_id TEXT, outcome TEXT NOT NULL CHECK (outcome IN ('OK', 'ERROR', 'BLOCKED', 'REJECTED')),
  error_code TEXT NOT NULL DEFAULT '', input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0,
  request_id TEXT NOT NULL DEFAULT '', latency_ms INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 1
) STRICT;
CREATE INDEX ai_calls_at ON ai_calls(at);
CREATE TRIGGER ai_calls_no_update BEFORE UPDATE ON ai_calls BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;
"""
# v14 (Sprint 08 / ETAP D): live Excel sources — approved folders (allow-list), source location (local file, approved
# network folder, SharePoint via Microsoft Graph), refresh interval, fetch status, Graph app registration (no secrets).
SCHEMA_V14 = """
CREATE TABLE source_roots (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, path TEXT NOT NULL UNIQUE, active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
  created_by TEXT NOT NULL, created_at TEXT NOT NULL
) STRICT;
ALTER TABLE data_sources ADD COLUMN location_kind TEXT NOT NULL DEFAULT 'LOCAL' CHECK (location_kind IN ('LOCAL', 'NETWORK', 'SHAREPOINT'));
ALTER TABLE data_sources ADD COLUMN location_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(location_json));
ALTER TABLE data_sources ADD COLUMN refresh_minutes INTEGER NOT NULL DEFAULT 0 CHECK (refresh_minutes BETWEEN 0 AND 1440);
CREATE TABLE source_status (
  source_id TEXT PRIMARY KEY REFERENCES data_sources(source_id), attempted_at TEXT NOT NULL, succeeded_at TEXT NOT NULL DEFAULT '',
  outcome TEXT NOT NULL CHECK (outcome IN ('OK', 'UNCHANGED', 'DEFERRED', 'FAILED')), code TEXT NOT NULL DEFAULT '',
  detail TEXT NOT NULL DEFAULT '', sha TEXT NOT NULL DEFAULT '', version TEXT NOT NULL DEFAULT '', size INTEGER NOT NULL DEFAULT 0,
  deferred_since TEXT NOT NULL DEFAULT '', deferrals INTEGER NOT NULL DEFAULT 0
) STRICT;
CREATE TABLE graph_settings (
  id INTEGER PRIMARY KEY CHECK (id = 1), tenant_id TEXT NOT NULL DEFAULT '', client_id TEXT NOT NULL DEFAULT '',
  enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)), connection_state TEXT NOT NULL DEFAULT '',
  connection_hash TEXT NOT NULL DEFAULT '', connection_checked_at TEXT NOT NULL DEFAULT '', connection_detail TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT ''
) STRICT;
INSERT INTO graph_settings (id) VALUES (1);
"""
# v15 (Sprint 08 continuation / L01–L03, L08): atomic AI budget reservations, hourly limits, optional tariff and cost
# limit, secret fingerprints for rotation detection (HMAC with a random salt — never the secret), project AI data policy,
# a separate permission to forward data to an external AI provider, data classes in the call log.
SCHEMA_V15 = """
CREATE TABLE user_permissions_v15 (
  user_id INTEGER NOT NULL REFERENCES users(id), permission TEXT NOT NULL CHECK (permission IN ('MAIL_TRIAGE', 'AI_EXTERNAL')),
  granted_at TEXT NOT NULL, granted_by TEXT NOT NULL, PRIMARY KEY (user_id, permission)
) STRICT;
INSERT INTO user_permissions_v15 SELECT user_id, permission, granted_at, granted_by FROM user_permissions;
DROP TABLE user_permissions;
ALTER TABLE user_permissions_v15 RENAME TO user_permissions;
CREATE TABLE project_ai_policy (
  project_id TEXT PRIMARY KEY REFERENCES projects(project_id),
  external_max_class TEXT NOT NULL DEFAULT 'NONE' CHECK (external_max_class IN ('NONE', 'PUBLIC', 'INTERNAL', 'CONFIDENTIAL')),
  local_max_class TEXT NOT NULL DEFAULT 'INTERNAL' CHECK (local_max_class IN ('NONE', 'PUBLIC', 'INTERNAL', 'CONFIDENTIAL')),
  updated_at TEXT NOT NULL, updated_by TEXT NOT NULL
) STRICT;
CREATE TABLE ai_reservations (
  id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, expires_at TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL,
  user_id INTEGER, project_id TEXT, purpose TEXT NOT NULL, external INTEGER NOT NULL CHECK (external IN (0, 1)),
  reserved_tokens INTEGER NOT NULL, reserved_cost INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL CHECK (state IN ('RESERVED', 'SETTLED', 'RELEASED', 'UNKNOWN')),
  used_tokens INTEGER NOT NULL DEFAULT 0, used_cost INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
  settled_at TEXT NOT NULL DEFAULT ''
) STRICT;
CREATE INDEX ai_reservations_created ON ai_reservations(created_at);
ALTER TABLE ai_settings ADD COLUMN user_calls_per_hour INTEGER NOT NULL DEFAULT 30;
ALTER TABLE ai_settings ADD COLUMN global_calls_per_hour INTEGER NOT NULL DEFAULT 120;
ALTER TABLE ai_settings ADD COLUMN price_in_nano INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ai_settings ADD COLUMN price_out_nano INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ai_settings ADD COLUMN cost_currency TEXT NOT NULL DEFAULT '';
ALTER TABLE ai_settings ADD COLUMN cost_limit_nano INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ai_settings ADD COLUMN secret_fingerprint TEXT NOT NULL DEFAULT '';
ALTER TABLE ai_calls ADD COLUMN data_classes TEXT NOT NULL DEFAULT '';
ALTER TABLE graph_settings ADD COLUMN secret_fingerprint TEXT NOT NULL DEFAULT '';
"""
# v16 (Sprint 08 continuation / L06–L07): verified access level per source (credentials are not proof of access to a
# file) bound to the location it verified, and a persistent next retry time on the real clock (Retry-After).
SCHEMA_V16 = """
CREATE TABLE source_access (
  source_id TEXT PRIMARY KEY REFERENCES data_sources(source_id),
  level TEXT NOT NULL CHECK (level IN ('SITE', 'LIBRARY', 'SOURCE', 'DENIED', 'ERROR')), failed_at TEXT NOT NULL DEFAULT '',
  code TEXT NOT NULL DEFAULT '', checked_at TEXT NOT NULL, location_hash TEXT NOT NULL
) STRICT;
ALTER TABLE source_status ADD COLUMN next_retry_at TEXT NOT NULL DEFAULT '';
"""
# v17 (Sprint 08 / ETAP E): live Mail Center — mail_messages accepts read-only Microsoft Graph messages next to the
# synthetic ones (one model; rebuilt with deferred FK checks, rows copied), provider ids for dedup, threads, sender trust,
# attachment flag (never downloaded), summaries, content retention; mail settings and persistent delta cursors.
SCHEMA_V17 = """
PRAGMA defer_foreign_keys = ON;
CREATE TABLE mail_messages_v17 (
  id INTEGER PRIMARY KEY, message_key TEXT NOT NULL UNIQUE CHECK (message_key LIKE 'SYN-%' OR message_key LIKE 'GRA-%'),
  sender TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL, language TEXT NOT NULL CHECK (language IN ('pl', 'en')),
  received_at TEXT NOT NULL, synthetic INTEGER NOT NULL CHECK (synthetic IN (0, 1)), project_id TEXT REFERENCES projects(project_id),
  assignment TEXT NOT NULL CHECK (assignment IN ('AUTO', 'MANUAL', 'AMBIGUOUS', 'UNKNOWN_SENDER', 'UNAUTHORIZED_SENDER')),
  candidates_json TEXT NOT NULL CHECK (json_valid(candidates_json)),
  classification TEXT NOT NULL CHECK (classification IN ('STATUS_REQUEST', 'DOCUMENT_REQUEST', 'DELIVERY_QUESTION', 'OTHER')),
  case_key TEXT, assignment_version INTEGER NOT NULL DEFAULT 1,
  provider TEXT NOT NULL DEFAULT 'synthetic' CHECK (provider IN ('synthetic', 'graph')), mailbox TEXT NOT NULL DEFAULT '',
  provider_id TEXT, internet_message_id TEXT, conversation_id TEXT NOT NULL DEFAULT '',
  recipients_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(recipients_json)),
  trust TEXT NOT NULL DEFAULT 'UNVERIFIED' CHECK (trust IN ('VERIFIED', 'UNVERIFIED', 'FAILED', 'CONFIRMED')),
  trust_detail TEXT NOT NULL DEFAULT '', has_attachments INTEGER NOT NULL DEFAULT 0 CHECK (has_attachments IN (0, 1)),
  summary TEXT NOT NULL DEFAULT '', summary_source TEXT NOT NULL DEFAULT '', body_purged_at TEXT NOT NULL DEFAULT '',
  CHECK (synthetic = (provider = 'synthetic')), CHECK ((provider = 'synthetic') = (message_key LIKE 'SYN-%'))
) STRICT;
INSERT INTO mail_messages_v17 (id, message_key, sender, subject, body, language, received_at, synthetic, project_id, assignment,
  candidates_json, classification, case_key, assignment_version)
  SELECT id, message_key, sender, subject, body, language, received_at, synthetic, project_id, assignment, candidates_json,
  classification, case_key, assignment_version FROM mail_messages;
DROP TABLE mail_messages;
ALTER TABLE mail_messages_v17 RENAME TO mail_messages;
CREATE UNIQUE INDEX mail_messages_provider_id ON mail_messages(provider, mailbox, provider_id) WHERE provider_id IS NOT NULL;
CREATE UNIQUE INDEX mail_messages_internet_id ON mail_messages(mailbox, internet_message_id) WHERE internet_message_id IS NOT NULL;
CREATE INDEX mail_messages_conversation ON mail_messages(conversation_id);
CREATE TABLE mail_settings (
  id INTEGER PRIMARY KEY CHECK (id = 1), provider TEXT NOT NULL DEFAULT 'synthetic' CHECK (provider IN ('synthetic', 'graph')),
  mailbox TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
  retention_days INTEGER NOT NULL DEFAULT 90 CHECK (retention_days BETWEEN 1 AND 3650), last_sync_at TEXT NOT NULL DEFAULT '',
  last_outcome TEXT NOT NULL DEFAULT '', last_error TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT ''
) STRICT;
INSERT INTO mail_settings (id) VALUES (1);
CREATE TABLE mail_cursors (
  provider TEXT NOT NULL, mailbox TEXT NOT NULL, folder TEXT NOT NULL, cursor TEXT NOT NULL, updated_at TEXT NOT NULL,
  PRIMARY KEY (provider, mailbox, folder)
) STRICT;
CREATE TABLE jobs_v17 (
  id INTEGER PRIMARY KEY, job_key TEXT NOT NULL UNIQUE,
  job_type TEXT NOT NULL CHECK (job_type IN ('SOURCE_REFRESH', 'APPROVAL_MAINTENANCE', 'AUTOMATION_PROCESSING', 'DAILY_BRIEFING',
                                             'WEEKLY_REPORT', 'REMINDER_CHECK', 'IMPORT_RECOVERY', 'MAIL_SYNC')),
  project_id TEXT REFERENCES projects(project_id),
  schedule_kind TEXT NOT NULL CHECK (schedule_kind IN ('MANUAL', 'ONCE', 'INTERVAL', 'DAILY', 'WEEKLY')),
  schedule_json TEXT NOT NULL CHECK (json_valid(schedule_json)), params_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(params_json)),
  enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
  status TEXT NOT NULL DEFAULT 'IDLE' CHECK (status IN ('IDLE', 'RUNNING', 'FAILED')),
  next_run_at TEXT, attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 10),
  timeout_s INTEGER NOT NULL DEFAULT 120 CHECK (timeout_s BETWEEN 1 AND 3600),
  last_result TEXT NOT NULL DEFAULT '', last_error TEXT NOT NULL DEFAULT '', last_run_at TEXT, lease_until TEXT, lease_owner TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, fence INTEGER NOT NULL DEFAULT 0
) STRICT;
INSERT INTO jobs_v17 (id, job_key, job_type, project_id, schedule_kind, schedule_json, params_json, enabled, status, next_run_at, attempts,
  max_attempts, timeout_s, last_result, last_error, last_run_at, lease_until, lease_owner, created_at, updated_at, fence)
  SELECT id, job_key, job_type, project_id, schedule_kind, schedule_json, params_json, enabled, status, next_run_at, attempts, max_attempts,
  timeout_s, last_result, last_error, last_run_at, lease_until, lease_owner, created_at, updated_at, fence FROM jobs;
DROP TABLE jobs;
ALTER TABLE jobs_v17 RENAME TO jobs;
"""
# v18 (audit remediation PF-002): data operators — the administrators designated per project (by another
# administrator) to read source content in the import wizard and approve imports; technical administration needs none.
SCHEMA_V18 = """
CREATE TABLE source_operators (
  project_id TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id),
  granted_by TEXT NOT NULL, granted_at TEXT NOT NULL, PRIMARY KEY (project_id, user_id)
) STRICT;
"""
# v19 (audit remediation PF-003): the authserv-id of the receiving server whose Authentication-Results are trusted for
# Microsoft Graph mail (empty = none: every Graph message stays UNVERIFIED until IT attests the header source).
SCHEMA_V19 = """
ALTER TABLE mail_settings ADD COLUMN trusted_authserv_id TEXT NOT NULL DEFAULT '';
"""
# v20 (Alpha 2 final hardening A01): separation of duties. `credential_issuer` = who issued the account's current
# password (`setup` first-run wizard, `console` OS-level CLI, `system` synthetic setups/unknown, or the username of the
# administrator who created/reset it — reconstructed from the audit log for existing accounts). `duty_separation`:
# BOOTSTRAP until two mutually independent administrators exist, then ENFORCED for good. `access_requests`: privileged
# changes waiting for a second administrator.
SCHEMA_V20 = """
ALTER TABLE users ADD COLUMN credential_issuer TEXT NOT NULL DEFAULT 'system';
UPDATE users SET credential_issuer = 'setup' WHERE username IN (SELECT target FROM audit_log WHERE action = 'FIRST_ADMIN_CREATED');
UPDATE users SET credential_issuer = coalesce((SELECT a.actor FROM audit_log a WHERE a.target = users.username
  AND a.action IN ('USER_CREATED', 'PASSWORD_RESET') ORDER BY a.id DESC LIMIT 1), credential_issuer);
ALTER TABLE organization ADD COLUMN duty_separation TEXT NOT NULL DEFAULT 'BOOTSTRAP' CHECK (duty_separation IN ('BOOTSTRAP', 'ENFORCED'));
CREATE TABLE access_requests (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('PROJECT_ROLE', 'SOURCE_OPERATOR', 'PERMISSION', 'ADMIN_ROLE', 'CREATE_ADMIN', 'PASSWORD_RESET', 'REACTIVATE')),
  target_user_id INTEGER REFERENCES users(id), project_id TEXT, payload_json TEXT NOT NULL CHECK (json_valid(payload_json)),
  requested_by TEXT NOT NULL, requested_by_id INTEGER NOT NULL REFERENCES users(id), requested_at TEXT NOT NULL, expires_at TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'PENDING' CHECK (state IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED')),
  decided_by TEXT, decided_at TEXT, reason TEXT NOT NULL DEFAULT ''
) STRICT;
"""
# v21 (Alpha 2 final hardening A02): the observation number of the read a source status / access level comes from;
# a write from an older observation is ignored.
SCHEMA_V21 = """
ALTER TABLE source_status ADD COLUMN observation INTEGER NOT NULL DEFAULT 0;
ALTER TABLE source_access ADD COLUMN observation INTEGER NOT NULL DEFAULT 0;
"""
# v22 (Sprint 09): workspace state — what a user marked as reviewed (changes since the last review), resumable drafts of
# the new-project wizard, and break-glass grants with an expiry (ended automatically by maintenance, audited).
SCHEMA_V22 = """
CREATE TABLE view_marks (
  user_id INTEGER NOT NULL REFERENCES users(id), project_id TEXT NOT NULL, view TEXT NOT NULL,
  last_event_id INTEGER NOT NULL CHECK (last_event_id >= 0), marked_at TEXT NOT NULL, PRIMARY KEY (user_id, project_id, view)
) STRICT;
CREATE TABLE project_drafts (
  id INTEGER PRIMARY KEY, created_by INTEGER NOT NULL REFERENCES users(id), template TEXT NOT NULL,
  step INTEGER NOT NULL CHECK (step BETWEEN 1 AND 6), data_json TEXT NOT NULL CHECK (json_valid(data_json)),
  state TEXT NOT NULL DEFAULT 'OPEN' CHECK (state IN ('OPEN', 'CREATED', 'DISCARDED')), project_id TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
) STRICT;
CREATE TABLE emergency_grants (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), project_id TEXT NOT NULL REFERENCES projects(project_id),
  role TEXT NOT NULL, previous_role TEXT, reason TEXT NOT NULL, granted_at TEXT NOT NULL, expires_at TEXT NOT NULL,
  ended_at TEXT, end_reason TEXT
) STRICT;
"""
# v23 (Sprint 10): organisation settings (audited key/value), the organisation logo, versioned organisation dictionaries
# (Excel Connect headers and statuses, FAT/SAT results, department aliases) and the post-review of break-glass grants.
SCHEMA_V23 = """
CREATE TABLE org_settings (
  key TEXT PRIMARY KEY, value_json TEXT NOT NULL CHECK (json_valid(value_json)), updated_at TEXT NOT NULL, updated_by TEXT NOT NULL
) STRICT;
CREATE TABLE org_assets (
  name TEXT PRIMARY KEY, mime TEXT NOT NULL, data BLOB NOT NULL, sha256 TEXT NOT NULL, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL
) STRICT;
CREATE TABLE dictionary_versions (
  id INTEGER PRIMARY KEY, version INTEGER NOT NULL UNIQUE CHECK (version >= 1), content_json TEXT NOT NULL CHECK (json_valid(content_json)),
  state TEXT NOT NULL CHECK (state IN ('DRAFT', 'ACTIVE', 'ARCHIVED')), comment TEXT NOT NULL DEFAULT '', restored_from INTEGER,
  created_by TEXT NOT NULL, created_at TEXT NOT NULL, activated_by TEXT, activated_at TEXT
) STRICT;
CREATE UNIQUE INDEX dictionary_one_active ON dictionary_versions (state) WHERE state = 'ACTIVE';
ALTER TABLE emergency_grants ADD COLUMN reviewed_by TEXT;
ALTER TABLE emergency_grants ADD COLUMN reviewed_at TEXT;
ALTER TABLE emergency_grants ADD COLUMN review_note TEXT;
ALTER TABLE emergency_grants ADD COLUMN policy_max_hours INTEGER;
"""
MIGRATIONS = (SCHEMA_V2, SCHEMA_V3, SCHEMA_V4, SCHEMA_V5, SCHEMA_V6, SCHEMA_V7, SCHEMA_V8, SCHEMA_V9, SCHEMA_V10, SCHEMA_V11, SCHEMA_V12, SCHEMA_V13, SCHEMA_V14, SCHEMA_V15, SCHEMA_V16, SCHEMA_V17, SCHEMA_V18, SCHEMA_V19, SCHEMA_V20, SCHEMA_V21, SCHEMA_V22, SCHEMA_V23)  # v1 = SCHEMA (created with IF NOT EXISTS, also covers pre-versioned P04 databases)


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=5)
    conn.execute('PRAGMA foreign_keys = ON')
    conn.executescript(SCHEMA)
    version = max(conn.execute('PRAGMA user_version').fetchone()[0], 1)
    if version - 1 > len(MIGRATIONS):
        raise RuntimeError('AUTH_SCHEMA_TOO_NEW')
    for number, script in enumerate(MIGRATIONS[version - 1:], version + 1):
        try:
            conn.executescript(f'BEGIN IMMEDIATE;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;')
        except sqlite3.Error:
            if conn.in_transaction:
                conn.execute('ROLLBACK')
            raise
    return conn


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f'password must have at least {MIN_PASSWORD} characters')
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    return f'scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(digest)}'


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split('$')
        actual = hashlib.scrypt(password.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, _unb64(digest))


def create_user(conn: sqlite3.Connection, username: str, display_name: str, password: str,
                system_role: str = 'USER', projects: dict[str, str] | None = None, issuer: str = 'system') -> int:
    """Direct account creation outside the web UI: synthetic setups (`system`) and the OS-level CLI (`console`)."""
    if any(role not in ROLES for role in (projects or {}).values()):
        raise ValueError('unknown project role')
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        user_id = conn.execute('INSERT INTO users (username, display_name, password_hash, system_role, credential_issuer) VALUES (?, ?, ?, ?, ?)',
                               (username, display_name, hash_password(password), system_role, issuer)).lastrowid
        conn.executemany('INSERT INTO user_projects VALUES (?, ?, ?)',
                         [(user_id, pid, role) for pid, role in sorted((projects or {}).items())])
    return user_id


def authenticate(conn: sqlite3.Connection, username: str, password: str) -> int | None:
    global _DUMMY
    row = conn.execute('SELECT id, password_hash FROM users WHERE username = ? AND active = 1', (username,)).fetchone()
    if row is None:
        _DUMMY = _DUMMY or hash_password(secrets.token_urlsafe(16))
        verify_password(password, _DUMMY)  # similar timing for unknown users
        return None
    return row[0] if verify_password(password, row[1]) else None


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(conn: sqlite3.Connection, user_id: int, now: datetime, hours: int) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute('DELETE FROM sessions WHERE expires_at <= ?', (_stamp(now),))
    conn.execute('INSERT INTO sessions VALUES (?, ?, ?, ?, ?)', (_token_hash(token), user_id, secrets.token_urlsafe(32),
                                                                 _stamp(now), _stamp(now + timedelta(hours=hours))))
    return token


def session_user(conn: sqlite3.Connection, token: str | None, now: datetime) -> dict | None:
    if not token or len(token) > 100:
        return None
    row = conn.execute('SELECT u.id, u.username, u.display_name, u.system_role, s.csrf, u.must_change_password '
                       'FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ? AND s.expires_at > ? '
                       'AND u.active = 1', (_token_hash(token), _stamp(now))).fetchone()
    if row is None:
        return None
    # roles and project assignments are read on every request: permission changes apply to existing sessions
    projects = dict(conn.execute("SELECT up.project_id, up.role FROM user_projects up LEFT JOIN projects p "
                                 "ON p.project_id = up.project_id WHERE up.user_id = ? "
                                 "AND (p.status IS NULL OR p.status <> 'ARCHIVED') ORDER BY up.project_id", (row[0],)))
    try:  # Sprint 09: an expired break-glass grant stops counting at once (maintenance restores the previous role later)
        for pid, role, previous in conn.execute('SELECT project_id, role, previous_role FROM emergency_grants WHERE user_id = ? AND ended_at IS NULL '
                                                'AND expires_at <= ?', (row[0], now.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))):
            if projects.get(pid) == role:
                if previous:
                    projects[pid] = previous
                else:
                    projects.pop(pid)
    except sqlite3.OperationalError:
        pass
    try:  # navigation hint only; every Mail Center action re-checks the permission in the database
        triage = conn.execute("SELECT 1 FROM user_permissions WHERE user_id = ? AND permission = 'MAIL_TRIAGE'", (row[0],)).fetchone() is not None
    except sqlite3.OperationalError:
        triage = False
    pending = 0
    if row[3] == 'ADMIN':  # Sprint 09: administrators see waiting access requests in the menu (decisions stay on their page)
        try:
            pending = conn.execute("SELECT count(*) FROM access_requests WHERE state = 'PENDING' AND expires_at > ?",
                                   (now.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),)).fetchone()[0]
        except sqlite3.OperationalError:
            pending = 0
    return {'id': row[0], 'username': row[1], 'display_name': row[2], 'system_role': row[3], 'csrf': row[4],
            'must_change_password': bool(row[5]), 'projects': projects, 'mail_triage': triage, 'pending_access_requests': pending}


def end_session(conn: sqlite3.Connection, token: str | None) -> None:
    if token:
        conn.execute('DELETE FROM sessions WHERE token_hash = ?', (_token_hash(token),))


def same(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(a.encode(), b.encode())


class LoginThrottle:
    """Failed-login limiter with bounded memory: entries expire after `window` seconds and at most `max_keys`
    usernames are tracked (oldest evicted first)."""

    def __init__(self, max_keys: int = 1000, window: float = 300.0, limit: int = 5, clock=None):
        import time
        self.max_keys, self.window, self.limit = max_keys, window, limit
        self.clock = clock or time.monotonic
        self._failures: dict[str, list[float]] = {}

    def _prune(self) -> float:
        now = self.clock()
        for key in [k for k, stamps in self._failures.items() if now - stamps[-1] >= self.window]:
            del self._failures[key]
        return now

    def blocked(self, username: str) -> bool:
        now = self._prune()
        return sum(1 for s in self._failures.get(username, []) if now - s < self.window) >= self.limit

    def fail(self, username: str) -> None:
        now = self._prune()
        stamps = [s for s in self._failures.pop(username, []) if now - s < self.window][-self.limit:]
        self._failures[username] = stamps + [now]  # re-insert: dict order = recency
        while len(self._failures) > self.max_keys:
            del self._failures[next(iter(self._failures))]

    def clear(self, username: str) -> None:
        self._failures.pop(username, None)

    def __len__(self) -> int:
        self._prune()
        return len(self._failures)

# Architecture / ADR-001

Modularny monolit Python. Najpierw offline CLI, SQLite, następnie FastAPI + HTML, dopiero po pomiarach kolejka rozproszona/SPA/ERP. Jedno repo, jedna baza operacyjna. Nie duplikować orkiestracji w n8n i Pythonie; ewentualny n8n wyłącznie cienki adapter po P10.

```mermaid
flowchart LR
  X[Excel / SharePoint] --> I[Read-only ingestion]
  M[Mailbox adapter] --> R[Project resolver + ACL]
  I --> S[Validated versioned snapshot]
  S --> R
  R --> E[Evidence retrieval]
  E --> P[Policy + rules]
  P --> D[Draft composer / optional LLM]
  D --> Q[Review queue]
  S --> C[Diff + deadline engine]
  C --> Q
  Q --> A[Authorized approval]
  A --> O[Outbox / adapter]
  Q --> H[Audit store]
  O --> H
```

## Kontrakty
- FileSource: list configured IDs, read snapshot bytes + revision/etag + retrieved_at, never write. MailSource: read new messages + immutable provider ID, verified sender metadata. MailTransport: mock create_draft/send, separate live capabilities.
- Resolver: registered project code and authorization on verified sender/role; multiple or absent match -> manual review. Nie używaj samej domeny jako autoryzacji. Search only project-scoped allowlist. Dla użytkowników wewnętrznych osobne ACL.
- Snapshot: immutable; source_id, sha256, fetched_at, business_updated_at, schema_version, status. Evidence: snapshot_id, project_id, sheet, row_key, cell/field, normalized_value, visibility, source locator. Missing/untrusted/expired => unavailable; nie używać starego snapshotu przy awarii.
- Draft: source message ID, project ID, approved recipient IDs, exact body, evidence IDs, reason codes, version, policy version. Runtime model tylko proponuje tekst, nigdy nie wysyła.

## P01 schema (SQLite, FK ON, transaction, unique constraints)
`projects(id PK, active)`; `snapshots(id PK, project_id FK, source_id, sha256, fetched_at, business_updated_at, status, UNIQUE(project_id,source_id,sha256))`; separate `source_checks(id, project_id, source_id, checked_at, outcome, snapshot_id nullable)` to track unchanged reads and failures; `facts(snapshot_id FK, row_key, field, value, visibility, locator, PRIMARY KEY(snapshot_id,row_key,field))`; `messages(mailbox_id, provider_id, project_id nullable, received_at, status, PRIMARY KEY(mailbox_id,provider_id))`; `events(id PK, project_id, kind, dedup_key UNIQUE, created_at, payload_json)`.
Later: `drafts(id, message_id, version, body, recipients_hash, evidence_hash, state)`; `approvals(id, draft_id, version, actor_id, policy_version, content_hash, approved_at)`; `outbox(id, event_key UNIQUE, state, attempts, next_attempt_at, provider_ref, last_error)`; `audit(id, actor_id, event_type, object_id, ts, result)`; `handoffs(id, project_id, source_task_id, destination_owner_id, revision, state, timestamps)`; `mail_cursors(mailbox_id, folder_id, delta_link, updated_at)`.
Use parameterized SQL, migrations and explicit transaction. Store checks even if snapshot unchanged. Preserve failed/removed sources as unavailable, not silently delete or use fallback. Unique constraints plus transaction for idempotency, never assume exactly-once across external API. Lease/lock for scheduled jobs; reconcile uncertain send before retry. Backup + restore tested before live.

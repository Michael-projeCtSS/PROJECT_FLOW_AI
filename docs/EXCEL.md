# Excel contract v1

One Project_Master per project at start. Real engineering workbooks remain intact; map columns using configuration after inspecting anonymized samples. Source of truth per field documented, conflicts -> manual review. No arbitrary full-drive scanning. Read allowlisted file IDs or confined local paths, no macros, links or external formula evaluation. P00 rejects (fail-closed) any workbook with active content (VBA, XLM macro sheets, ActiveX, OLE embeddings) -> `ACTIVE_CONTENT`, or external data (external links, data connections, query tables, Power Query/DataMashup, data model) -> `EXTERNAL_DATA`; part names compared case-insensitively; package metadata is also checked: `[Content_Types].xml` (active/external types, main part must be a plain `.xlsx` workbook), all `.rels` (active/external relationship types, any `TargetMode=External` except hyperlinks), unusual or duplicate part names and DTDs -> `INVALID_PACKAGE`. This is a deny-list, not a full parser security guarantee. A controlled adapter for such sources is a separate future task. Do not overwrite XLSX. SharePoint adapter reads a stable version/etag, validates bytes, records hash. Excel formula cells must be converted to approved literal values or trusted refreshed exports; P00 rejects formulas anywhere in Tasks. Dates ISO YYYY-MM-DD (or Excel date normalized). Empty values are unknown, not zero or complete.

## P00 fixtures
`fixtures/registry.json`: registered exact project_id, workbook path relative to fixtures root, exact authorized synthetic customer addresses. Mail JSON: message_id, sender, subject, body, language (pl/en). Sender is simulated, NOT evidence of real authorization. Code in subject must be `[PROJECT-ID]`, exactly as registered (case-sensitive, no normalization), and only one code may appear; the `status` keyword is case-insensitive. P00 is status-only: exact subject suffix `status` / `status projektu`; body nonempty, used only as untrusted data and never rendered; no free-form intent support. Human checks the draft against original mail.

`Tasks` sheet headers, exact order:

| field | meaning |
|---|---|
| project_id | matches registry, all rows |
| task_id | unique stable identifier within project |
| title | internal task name (never external) |
| department | internal |
| owner | internal role, not email |
| status | TODO / IN_PROGRESS / BLOCKED / DONE |
| due_date | internal due date optional ISO |
| updated_at | business update date ISO |
| public_summary | approved external phrase, max 300 chars; required when public_approved=YES (blank + YES rejects the whole snapshot); ignored when NO |
| public_status | approved external status from same enum; required when public_approved=YES, must equal status in v1; when NO may be blank |
| public_due_date | optional approved date, must equal due_date in v1 |
| public_approved | YES/NO; only YES yields external fields; a task is private unless YES |

P00 entire snapshot rejected if a row is invalid, stale (>7 calendar days relative to --as-of), duplicate, other project, or unknown status. Public fields are explicitly approved by responsible humans and stored in workbook. Real deployment must protect those columns with permissions/workflow, not trust arbitrary editors. Public claims reference physical row index + task ID + hash. No spreadsheet data copied to external service in P00. Blank dates not invented. For production stale cutoff per project/data type, timestamps UTC and business approval timestamp, last retrieved time separate. Preserve original workbook and formulas.

## Contract v2 (P02) — optional sheets, implemented in `project_flow/contract.py`
v1 workbooks (Tasks only) stay valid; `Tasks` is unchanged. Each present sheet: exact headers in this order, literal values only, unique stable key, enums and ISO dates validated; any violation rejects the whole snapshot with `<SHEET>_<CODE>` (e.g. `HANDOFFS_INVALID_DECISION`) and never removes data.

| Sheet | Columns (key in bold) | Rules | Acceptance (tests in `tests/test_workflow.py`) |
|---|---|---|---|
| Documents | **doc_id**, title, department, revision, status DRAFT/APPROVED, approved_at, *locator* (opcjonalna, v2.1) | APPROVED ⇔ approved_at; locator = `https://` bez danych logowania albo ID/ścieżka względna bez `..` (inne → `DOCUMENTS_INVALID_LOCATOR`); tylko tekst, nigdy otwierany | new approved revision → `DOCUMENT_REVISION_APPROVED` to handoff receivers + PM; invalid approval rejected |
| Dependencies | **task_id, depends_on_task_id** | unknown IDs are findings (`MISSING_DEPENDENCY`), cycles `DEPENDENCY_CYCLE` | readiness BLOCKED/WAITING/AT_RISK/READY; duplicates rejected |
| Handoffs | **handoff_id**, source_task_id, from_department, to_department, doc_id, due_date, decision ACCEPTED/REJECTED, decision_revision, decided_at, reject_reason | source task and document exist; sender = task and document department; decision needs decided_at (+ revision when doc); REJECTED needs reason | effective status PENDING → READY (approved doc or DONE task, never auto-ACCEPTED) → ACCEPTED/REJECTED only for the current revision; new revision → `HANDOFF_REACCEPTANCE_REQUIRED` |
| Materials | **material_id**, task_id, description, department, status REQUESTED/ORDERED/DELIVERED/SHORTAGE, eta | task exists | `MATERIAL_SHORTAGE` → Purchasing, PM, impacted task owner (HIGH); eta later than task due → task AT_RISK |
| Changes | **change_id**, title, department, status PROPOSED/APPROVED/REJECTED/IMPLEMENTED, affected_task_ids | affected tasks exist | `CHANGE_PROPOSED` → PM; status change → owner, impacted, PM; downstream tasks are never created automatically |

Derived state is computed, never written back: the engine does not change dates or statuses.

Freshness (W05): `Tasks.updated_at` keeps the P00 7-day rule; other sheets have no per-row update date, so unchanged history never needs artificial edits. Instead: the snapshot is current only if its latest read succeeded for the business date; `approved_at` and `decided_at` cannot be after `--as-of` (`<SHEET>_FUTURE_DATE`); a decision dated before the approval it claims to accept does not apply; time-based staleness (handoff waiting, ETA passed) is evaluated by P03 reports with configurable thresholds.

Acceptance binding (W02/W03): a handoff decision is valid only for the binding it was recorded under — project, source task, document, approved revision, sender and receiver. If the binding changes (new revision, B → C → B, different receiver) the old decision is not restored; the receiver must record a new decision (new `decided_at`). History is kept per activation in `handoff_bindings`. Optional `Handoffs.decision_ref` (v2.2) identifies a new decision, e.g. a same-day re-acceptance after B → C → B (same `decided_at`, new reference).

## P02+ proposed tables
`Projects`: project_id, name, customer_id, manager_id, active, planned_milestone. `Tasks`: above + dependencies (separate junction table), confirmed_by, confirmed_at, priority, blocker_code, deliverable_id. `Documents`: doc_id, revision, status, approved_at, file_link, intended_receivers. `Changes`: change_id, impact, owner, decision_status, affected_tasks. `Materials`: material_id, order_status, eta, confirmed_at, missing_qty. `Handoffs`: handoff_id, artifact/revision, from/to, due, received_at, accepted_at. `Contacts`: separate ACL registry in backend, never infer from Excel text. Each uses stable IDs and explicit owner. Import legacy sheets via mapping preview, validate every row and require human confirmation before activating. Conflicting values mark source unavailable.

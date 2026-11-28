# Excel contract v1

One Project_Master per project at start. Real engineering workbooks remain intact; map columns using configuration after inspecting anonymized samples. Source of truth per field documented, conflicts -> manual review. No arbitrary full-drive scanning. Read allowlisted file IDs or confined local paths, no macros, links or external formula evaluation. Do not overwrite XLSX. SharePoint adapter reads a stable version/etag, validates bytes, records hash. Excel formula cells must be converted to approved literal values or trusted refreshed exports; P00 rejects formulas anywhere in Tasks. Dates ISO YYYY-MM-DD (or Excel date normalized). Empty values are unknown, not zero or complete.

## P00 fixtures
`fixtures/registry.json`: registered exact project_id, workbook path relative to fixtures root, exact authorized synthetic customer addresses. Mail JSON: message_id, sender, subject, body, language (pl/en). Sender is simulated, NOT evidence of real authorization. Code in subject must be `[PROJECT-ID]` and only one code may appear. P00 is status-only: exact subject suffix `status` / `status projektu`; body nonempty, used only as untrusted data and never rendered; no free-form intent support. Human checks the draft against original mail.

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
| public_summary | approved external phrase; blank means private task |
| public_status | optional approved external status from same enum; must equal status in v1 |
| public_due_date | optional approved date, must equal due_date in v1 |
| public_approved | YES/NO; only YES yields external fields |

P00 entire snapshot rejected if a row is invalid, stale (>7 calendar days relative to --as-of), duplicate, other project, or unknown status. Public fields are explicitly approved by responsible humans and stored in workbook. Real deployment must protect those columns with permissions/workflow, not trust arbitrary editors. Public claims reference physical row index + task ID + hash. No spreadsheet data copied to external service in P00. Blank dates not invented. For production stale cutoff per project/data type, timestamps UTC and business approval timestamp, last retrieved time separate. Preserve original workbook and formulas.

## P02+ proposed tables
`Projects`: project_id, name, customer_id, manager_id, active, planned_milestone. `Tasks`: above + dependencies (separate junction table), confirmed_by, confirmed_at, priority, blocker_code, deliverable_id. `Documents`: doc_id, revision, status, approved_at, file_link, intended_receivers. `Changes`: change_id, impact, owner, decision_status, affected_tasks. `Materials`: material_id, order_status, eta, confirmed_at, missing_qty. `Handoffs`: handoff_id, artifact/revision, from/to, due, received_at, accepted_at. `Contacts`: separate ACL registry in backend, never infer from Excel text. Each uses stable IDs and explicit owner. Import legacy sheets via mapping preview, validate every row and require human confirmation before activating. Conflicting values mark source unavailable.

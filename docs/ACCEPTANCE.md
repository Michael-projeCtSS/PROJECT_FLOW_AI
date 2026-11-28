# Acceptance and testing

Each task: run full regression, focused unit/integration tests, demo CLI, review diff. P00 tests run locally. Future integration scenarios below not yet implemented. Use fixture clocks, synthetic addresses under .example, deterministic outcomes, temporary DB. Test negative paths before live. Never mark untested cases PASS.

| ID | Scenario | Expected |
|---|---|---|
| A01 | authorized DEMO-A status query | draft only, public facts + source refs |
| A02 | wrong sender or ambiguous project | manual review, zero facts |
| A03 | private task/internal notes | absent from external draft/evidence |
| A04 | missing/stale/invalid workbook | manual review, no stale fallback |
| A05 | malformed or non-status mail | manual review |
| A06 | PL and EN | approved status terms, no invented deadlines |
| A07 | formula, mixed projects, duplicate ID | reject entire snapshot |
| A08 | repeat message or snapshot (P01) | no duplicate event, transactional cursor |
| A09 | reordered rows (P02) | no change notice; modified stable ID does |
| A10 | changed rev / due date / blocked (P02) | relevant owner notified once; handoff unaccepted |
| A11 | overdue/today/unknown dates (P03) | distinct correct classes |
| A12 | internal user unauthorized for project (P04) | 403, no data leakage |
| A13 | approval followed by text/recipient/source change (P05) | approval invalidated |
| A14 | LLM instruction injection, fabricated claim ID (P06) | ignored/rejected; no action |
| A15 | Graph 429/403/deleted file (P07+) | bounded retry/error; no stale fallback |
| A16 | wrong site/mailbox access (P07/08) | access denied in isolated tenant |
| A17 | timeout after send (P11) | reconcile, never blind resend |
| A18 | provider disabled / kill switch (P11) | no external send |
| A19 | export/backup restore (P10) | data consistency, no repeated sends |
| A20 | spoofed message, untrusted attachments, mail loop (P08/09) | quarantine/triage, no action |

## Pilot acceptance
IT signoff, data owners confirm mapping, real input sample anonymized first, one project + one dedicated mailbox, no sending in shadow mode. Compare against manual coordinator decisions; 0 unauthorized disclosures or sends, 100% source evidence for approved facts. Report wrong routes, corrections, false warnings and operational time. Rollback: disable scheduler and transport, revoke credentials, preserve audit, return to manual workflow. Record residual risks and owners.

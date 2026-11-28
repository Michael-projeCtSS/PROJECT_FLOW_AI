# Workflow rules

## Incoming email
1. Store immutable message key scoped to mailbox. Ignore own automated mail, bounces and automatic replies; avoid loops. Authorize sender from verified provider metadata + registry; project resolution by exact code, explicit assignment or existing approved thread mapping. Ambiguity => triage, no data shown externally.
2. Classify: status inquiry / technical query / change request / complaint / commercial / unknown. P00 only explicit status subjects. For all other types, create review case. Runtime LLM may suggest intent but rules decide actions. Attachments quarantined; no active content or prompt instructions executed.
3. Fetch validated fresh project facts. Retrieve only allowed facts; never send full workbook to LLM. If missing/conflicting, create coordinator issue; no fabricated answers. Build PL/EN reply with no internal data. Every claim evidence. Do not assume client's request is accurate.
4. Review queue: authorized reviewer checks original mail, evidence, actual recipients and text. External draft/send feature only after gates. Send replies in same thread to approved original sender, no reply-all by default.
5. Audit state and dedup by provider mailbox/message ID. If send uncertain, mark UNKNOWN and reconcile; no blind retry.

## Project data changes (P02)
- Stable snapshot diff by task_id, field + old/new normalized value. No notification on row reorder or identical data. Initial import creates baseline, not a flood of mail. Newly invalid sources raise one source error with recovery notice, not fake task removals.
- Document APPROVED/new revision -> responsible electrical/PLC/mount team receives link + exact revision; pending acknowledgement. Old revision acceptance not transferable. Dedupe by project/doc/rev/receiver.
- Material ETA change -> owner + impacted successor; shortage -> purchasing and project manager if deadline at risk.
- Task DONE -> handoff READY, not ACCEPTED. Receiver acknowledges revision and may reject with reason; successor readiness requires all mandatory handoffs accepted. Blocked tasks need owner, reason, next action, due date. Dependencies cycles/missing IDs flagged.
- Scope/technical change -> manager triage, engineer review, downstream tasks proposed not created autonomously until approved. No PLC control.

## Scheduled rules (P03, P09)
Europe/Warsaw display, UTC storage. Daily 07:00 manager digest; 07:30 individual list; weekly Fri 14:00 draft summary. Times proposed, not scheduled. Overdue = due date earlier than current local date and not DONE; due today separate. Unknown dates highlighted, not overdue. Critical blockage escalates based on configured SLA (pilot defaults 1 business day acknowledgement, 2 business days decision; calendar configured). Group notifications by project/recipient/day; suppress repeats until change or SLA, quiet hours except manually configured exceptions. Reports show source timestamps and unavailable sources, no fake progress. Public report only approved fields and separate reviewer.

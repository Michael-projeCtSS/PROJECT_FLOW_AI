# Verified primary sources (28 November 2026)

Only official documentation, scoped to implementation decisions. Recheck at time of integration for current APIs and plan limits.

- Claude Code best practices: https://code.claude.com/docs/en/best-practices — compact instructions, verification, context/cost management, deterministic guardrails.
- Project memory: https://code.claude.com/docs/en/memory — CLAUDE.md and scoped instructions.
- Settings: https://code.claude.com/docs/en/settings — permission rules, precedence; not isolation guarantee.
- Authentication/compliance: https://code.claude.com/docs/en/legal-and-compliance — distinguish subscription development from backend API credentials.
- Excel Online connector: https://learn.microsoft.com/en-us/connectors/excelonlinebusiness/ — simultaneous modifications unsupported; use read-only snapshots.
- Graph workbook sessions: https://learn.microsoft.com/en-us/graph/api/workbook-createsession?view=graph-rest-1.0 — application permissions unsupported for createSession.
- Download driveItem: https://learn.microsoft.com/en-us/graph/api/driveitem-get-content?view=graph-rest-1.0 — download original XLSX and local parse.
- Exchange app RBAC: https://learn.microsoft.com/en-us/exchange/permissions-exo/application-rbac — scope application roles, avoid broad overlapping grants.
- Graph createReply: https://learn.microsoft.com/en-us/graph/api/message-createreply?view=graph-rest-1.0 — Mail.ReadWrite, draft reply.
- Graph send: https://learn.microsoft.com/en-us/graph/api/message-send?view=graph-rest-1.0 — Mail.Send separate permission.

Open questions: actual corporate stack, licensing, admin policy, retention, role assignments, real workbook formats. No assumption here is authorization to deploy.

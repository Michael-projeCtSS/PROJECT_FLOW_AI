# Integrations / only after IT signoff

Assumption: Microsoft 365 is likely but unconfirmed. If SMB + other email, substitute adapters (read-only file share, approved IMAP/SMTP or provider API) without touching domain rules. First ask IT about mailbox type, tenant, permissions, shared folder IDs, Excel versions, data residency and deployment.

## Microsoft Graph (v1.0)
- File adapter: configured drive/site/item IDs; get metadata (eTag), download bytes `GET /drives/{drive-id}/items/{item-id}/content`; compare version before/after read; handle 302 secure pre-auth URL, never log/forward bearer to redirected storage host, enforce byte/zip limits. Prefer Sites.Selected with site read grant, confirm exact endpoint permission in test tenant. No tenant-wide grants as shortcut. Excel workbook createSession application permission not supported, so use file download and local parsing for unattended service. No concurrent workbook writes. If a stable formula result needed, obtain approved export; no silent cached values.
- Mail adapter: dedicated project mailbox, admin-scoped Exchange Online Application RBAC; remove overlapping broad Entra grants, test positive and negative access. Draft phase use scoped Mail.ReadWrite role only if creating real drafts; read-only shadow stage uses Mail.Read. Use immutable IDs consistently, track mailbox/folder, follow delta links/pagination and persist cursor transactionally. Retry 429/503 with Retry-After and bounded backoff. Handle delta expiration with full resync + dedup. Never delete or mark incoming mail read without explicit policy.
- Draft reply: POST /users/{mailbox}/messages/{id}/createReply, store returned draft ID; update exact approved content only when authorized. In P08 real draft test tenant only, no Mail.Send. Later P11 separately authorize scoped Mail.Send and POST /users/{mailbox}/messages/{draft-id}/send. A 202 response is accepted by service, not proof of delivery. Unknown outcome requires reconciliation. Do not use live endpoints during coding.
- Auth: managed identity/certificate preferred, approved app registration, separate environments. Never use a user's personal session token. Test revoked permission, wrong mailbox and wrong site. No credentials in model prompt.

### Stan realizacji (Sprint 08)
- ETAP D: adapter plików SharePoint (`project_flow/graph.py`, `docs/LIVE_SOURCES.md`) — client credentials z sekretem spoza repozytorium, Sites.Selected, metadane + pobranie + kontrola rozmiaru/QuickXorHash/eTag, przekierowanie bez tokenu, testy wyłącznie na makietach. Certyfikat/managed identity — do decyzji IT przed produkcją.
- ETAP C: dostawcy AI — `docs/AI_PROVIDERS.md`.

## Runtime LLM
Claude Pro/ChatGPT subscription is separate from production API. Use approved Anthropic/OpenAI/Azure provider after DPA and budget review. Mock implementation default. Validate schemas and provenance, token limits, timeout and rate caps. No tools or network for model itself. Manual fallback if provider unavailable. Never automate personal Claude login as backend. Evaluate model on anonymized golden fixtures; no direct send. Provider choice and model IDs determined at P06 using current official docs.

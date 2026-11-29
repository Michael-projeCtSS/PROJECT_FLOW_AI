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

## P01 schema (SQLite, FK ON, transaction, unique constraints) — zaimplementowane w `project_flow/store.py`
Migracje: `PRAGMA user_version` + skrypty w `MIGRATIONS`, każdy w jednej transakcji; baza nowsza niż kod → `DB_SCHEMA_TOO_NEW`. Tabele `STRICT` (SQLite ≥ 3.38), znaczniki czasu UTC `YYYY-MM-DDTHH:MM:SSZ`.
- `projects(project_id PK, active)`.
- `snapshots(id, project_id, source_id, sha256, schema_version, business_updated_at, fetched_at, status, UNIQUE(project_id,source_id,sha256))` — tożsamość treści, niezmienna.
- `source_checks(id, project_id, source_id, checked_at, as_of, outcome NEW|UNCHANGED|REACTIVATED|FAILED, error_code, snapshot_id)` — każdy odczyt; identyczny hash jest zawsze ponownie walidowany (aktualność względem `as_of`). Bieżący snapshot = snapshot ostatniego udanego odczytu; ostatni odczyt nieudany → źródło niedostępne, bez fallbacku.
- `snapshot_activations(id, project_id, source_id, snapshot_id, check_id UNIQUE, activated_at)` — zdarzenie aktywacji oddzielone od tożsamości: A→B→A = 2 snapshoty, 3 aktywacje.
- `facts(snapshot_id, project_id, row_key, row_index, field, value, visibility public|internal, locator)`; `public` dozwolone tylko dla `public_summary/public_status/public_due_date` wiersza z `public_approved=YES`. Widok `public_facts` + funkcja `public_facts()` to jedyna ścieżka danych do szkiców zewnętrznych (`compose()` przyjmuje wyłącznie `PublicFact`).
- `messages(mailbox_id, provider_id, project_id?, snapshot_id?, status PROCESSED|FAILED, decision, reason, attempts, first_seen_at, updated_at, PK(mailbox_id,provider_id))` — bez treści, tematu i nadawcy. PROCESSED nie jest ponownie oceniany; FAILED (błąd źródła/zapisu) można bezpiecznie ponowić.
- `events(id, project_id?, kind SNAPSHOT_ACTIVATED|MESSAGE_PROCESSED, dedup_key UNIQUE, created_at, payload_json)`.
- Izolacja projektów w SQL: złożone klucze obce `(snapshot_id, project_id[, source_id])` w facts/source_checks/activations/messages; `CHECK(snapshot_id IS NULL OR project_id IS NOT NULL)`.
- Historia append-only (triggery blokują UPDATE/DELETE snapshotów, faktów, odczytów, aktywacji, zdarzeń). Retencja: przyszła migracja zastąpi triggery DELETE kontrolowaną procedurą usuwającą całe snapshoty (facts `ON DELETE CASCADE`) starsze niż polityka, nieaktywne, z audytem; indeks `snapshots(project_id, fetched_at)` przygotowany.
- Migracja v2 (audyt Sprint 02): `source_checks.recovered` (FAILED → OK = `SOURCE_RECOVERED`; OK → FAILED = `SOURCE_UNAVAILABLE`, jedno zdarzenie na przejście); `snapshot_activations` wskazuje dokładnie swój odczyt (FK `(check_id, project_id, source_id, snapshot_id)` → aktywacja tylko z udanego odczytu tego samego snapshotu); `event_kinds` (słownik rodzajów zdarzeń zamiast CHECK); `dedup_key` jako tablica JSON (`["message", mailbox_id, provider_id]`), istniejące klucze konwertowane w migracji.
- Transakcja: błąd `COMMIT` → `ROLLBACK`, połączenie bez otwartej transakcji, kod `STORE_WRITE_FAILED`/`DB_BUSY`.
- Konfiguracja źródeł uszkodzona (`CONFIG_UNAVAILABLE`) lub projekt wyrejestrowany (`UNKNOWN_PROJECT`, projekt `active = 0`): wszystkie znane źródła projektu dostają odczyt FAILED — starsze dane nie są prezentowane jako bieżące.
- Generowanie odpowiedzi: wyłącznie `current_public_facts(project, source, as_of)` — aktywny projekt, ostatni odczyt udany, zwalidowany dla tej samej daty biznesowej; snapshoty historyczne, nieaktualne lub unieważnione są odrzucane (`PROJECT_INACTIVE`, `SOURCE_NOT_INGESTED`, `SOURCE_UNAVAILABLE`, `SNAPSHOT_NOT_VALIDATED_FOR_AS_OF`). `public_facts(snapshot_id)` pozostaje niskopoziomowym odczytem danych publicznych, nie dla generatora.

## P02 — workflow & infoflow (migracja v3)
- `entities` (arkusze kontraktu v2), `change_events` (zdarzenia biznesowe z wartością poprzednią/aktualną, kotwica: aktywacja albo odczyt źródła), `notifications` (kolejka planowanych powiadomień: odbiorca logiczny = rola, projekt, typ, priorytet, `source_json` z provenance, `notification_key`; status tylko `PLANNED` — transport, retry i outbox to P09).
- `workflow.py` (czyste funkcje): `derive` → `HandoffState`, `Readiness`, `Finding`; `detect` → zdarzenia po stabilnych ID (kolejność wierszy i formatowanie bez znaczenia); `route` → role z jawnej konfiguracji projektu `registry.projects[].workflow` (`coordinator`, `departments` nazwa działu → rola, `rules` typ zdarzenia → selektory `owner/receivers/sender/dependents/impacted/coordinator` lub role, `priorities`). Brak reguły / niezmapowany dział / brak odbiorcy → sprawa do koordynatora (HIGH). Niepoprawna konfiguracja → zmiany zapisane, zero powiadomień, zdarzenie `ROUTING_CONFIG_INVALID`.
- Migracja v4 (P02.1): `handoff_bindings` — dla każdej aktywacji klucz powiązania przekazania i klucz decyzji; decyzja przeniesiona z innego powiązania jest nieważna (`decision_valid = 0`). `current_state()` zwraca stan pochodny wyłącznie bieżącego snapshotu. Powiadomienia o dokumentach i przekazaniach zawierają `document_id`, `document_revision`, `document_locator` (tekst).
- Pierwszy import lub zmiana wersji kontraktu = baseline (jedno `BASELINE_CREATED`). Brak pliku/uszkodzony Excel = `SOURCE_UNAVAILABLE`, nie usunięcie zadań; powrót = `SOURCE_RECOVERED`. Idempotencja: zdarzenia i powiadomienia z kluczami strukturalnymi (aktywacja/odczyt + typ + encja [+ rola]).
Later: `drafts(id, message_id, version, body, recipients_hash, evidence_hash, state)`; `approvals(id, draft_id, version, actor_id, policy_version, content_hash, approved_at)`; `outbox(id, event_key UNIQUE, state, attempts, next_attempt_at, provider_ref, last_error)`; `audit(id, actor_id, event_type, object_id, ts, result)`; `handoffs(id, project_id, source_task_id, destination_owner_id, revision, state, timestamps)`; `mail_cursors(mailbox_id, folder_id, delta_link, updated_at)`.
Use parameterized SQL, migrations and explicit transaction. Store checks even if snapshot unchanged. Preserve failed/removed sources as unavailable, not silently delete or use fallback. Unique constraints plus transaction for idempotency, never assume exactly-once across external API. Lease/lock for scheduled jobs; reconcile uncertain send before retry. Backup + restore tested before live.

## P03 — raportowanie i kontrola projektu (`project_flow/reports.py`)
- Czyste budowanie raportów z bieżącego stanu (`current_state`) i historii `change_events` / `notifications`; bez LLM, poczty i usług zewnętrznych. Typy: `daily` (kierownik), `department` (rola → działy z konfiguracji), `weekly`, `analytics`, `external` (wyłącznie `current_public_facts`).
- Źródło: `AVAILABLE` tylko gdy ostatni odczyt udany i zwalidowany dla daty raportu (± `source_max_age_days`, domyślnie 0); inaczej `STALE` / `UNAVAILABLE` / `NOT_INGESTED`, a wszystkie sekcje = `UNKNOWN` (null w JSON) — starszy snapshot nie jest prezentowany jako aktualny.
- Czas: UTC w bazie, Europe/Warsaw w prezentacji (reguła czasu letniego UE w kodzie, bez zależności `tzdata`), zegar wstrzykiwany. Klasy dat: OVERDUE / TODAY / FUTURE / UNKNOWN. Progi (`workflow.reporting`): `handoff_ack_days`, `decision_days`, `risk_horizon_days`, `source_max_age_days` (dni kalendarzowe).
- Analityka tylko z wiarygodnych danych: czas akceptacji z `handed_over_at`/`decided_at`, czas blokady tylko gdy przejście do BLOCKED zaobserwowano; inaczej `UNKNOWN`. Brak procentów postępu i szacunków.
- Renderery: JSON (kontrakt dla UI), Markdown, HTML (szablon e-mail, pełne escapowanie, bez linków; lokalizatory jako tekst).
- P03.1: raport „na chwilę” `now` używa wyłącznie odczytów, aktywacji, decyzji i zdarzeń zarejestrowanych do tej chwili (`state_at`); pozycje historyczne (zakończone/nowe zadania) pochodzą ze snapshotu aktywacji zdarzenia (`state_of_activation`), nie z dzisiejszego stanu. Strefa przez `zoneinfo` (`tzdata` w locku). Statusy rozróżnione: `unknown_reason` = `SOURCE_UNAVAILABLE` / `SOURCE_STALE` / `SOURCE_NOT_INGESTED` / `FORBIDDEN`; `section_status` = `DATA` / `EMPTY` / `NO_DATA`. Raport zewnętrzny bez identyfikatorów zadań, ścieżek źródeł, hashy, lokalizatorów i progów.

## Control (Sprint 05) — `project_flow/control.py`, `project_flow/web/admin.py`
- **Jedno źródło prawdy konfiguracji:** baza kontrolna (baza kont WWW, migracja `auth` v2 przez `PRAGMA user_version`, bez utraty użytkowników): `organization`, `departments` (konfigurowalne, mapowane na role workflow), `projects` (metadane administracyjne, status `PLANNED/ACTIVE/ON_HOLD/COMPLETED/ARCHIVED`, `workflow_json`, wersja), `project_departments`, `data_sources` (stabilne `source_id`, typ, ścieżka względna w `projects/`, wersja mapowania, źródło główne), `audit_log` (tylko dopisywanie).
- **Rejestr dla silnika:** `registry.json` jest migrowany raz (gdy baza nie ma projektów) i potem nie jest czytany; `core.register_registry_provider(root, …)` podaje silnikowi (`core`, `store`, `reports`) wpisy z bazy kontrolnej w dotychczasowym formacie. Projekty zarchiwizowane nie trafiają do silnika. CLI P00 bez dostawcy nadal używa `registry.json`.
- **Uprawnienia:** zarządzanie tylko dla roli systemowej ADMIN (sprawdzane w backendzie, odmowy audytowane); administrator techniczny nie dostaje treści projektów; role i przypisania czytane przy każdym żądaniu (zmiany działają w otwartych sesjach); dezaktywacja i reset hasła kończą sesje; ostatni aktywny administrator chroniony; konta nie są usuwane; hasła tymczasowe jednorazowo w odpowiedzi, wymuszona zmiana przy logowaniu; audyt bez haseł, hashy i tokenów.
- **Pulpit organizacji:** agregacja tylko projektów, którymi użytkownik kieruje; projekty bez aktualnych danych oznaczone „brak danych” i wyłączone z sum.

## Connect (Sprint 05) — `project_flow/connect.py`, `project_flow/web/connect_views.py`
- Źródła dodatkowe projektu (migracja kontrolna v3: priorytet, `mapping_templates`, `source_relations`, `import_previews`) są zwykłymi źródłami silnika: zmapowane wiersze → encje (`Document`, `Material`, `Equipment`, `IOPoint`, `Commissioning`…, magazyn danych v5) w snapshocie źródła; zdarzenia `RECORD_ADDED/REMOVED/CHANGED` dla typów bez reguł dziedzinowych.
- Widoki projektu czytają stan skonsolidowany (`connect.consolidated_state`): źródło główne + dostępne i aktualne źródła dodatkowe według priorytetu; routing powiadomień korzysta z kontekstu innych źródeł (`store.record_source(..., context)`), wykrywanie zmian — tylko ze źródła importowanego. Szczegóły i kryteria: `docs/CONNECT.md`.

## Jeden model projektu (Sprint 06) — `project_flow/model.py`
- `model.project_state()` jest jedynym źródłem stanu projektu dla GUI, raportów, eksportów, API, kart urządzeń, routingu, symulatora i przyszłego asystenta (kompletność, pochodzenie, konflikty, użyte snapshoty). `model.source_status()` jest jedyną definicją aktualności źródła (`reports.source_status` to alias).
- Administracja (`control._tx(conn, actor)`): uprawnienie administratora i reguła ostatniego aktywnego administratora sprawdzane wewnątrz transakcji zapisu (`BEGIN IMMEDIATE`); zmiana roli systemowej kończy sesje użytkownika.
- Symulator reguł: edycja reguł — ADMIN; symulacja na danych projektu — rola kierownika w tym projekcie; zdarzenie syntetyczne — bez odczytu danych projektu.

## Zatwierdzenia (P05 / P05.1) — `project_flow/approvals.py`, `acl.py`, `maintenance.py`
- Sprawy w bazie kontrolnej (v6–v7): niezmienne wersje, historia decyzji tylko do dopisywania, przejścia stanów z jawnej tabeli, powiązanie zatwierdzenia z wersją, odbiorcami, wartościami i źródłami dowodów, konfiguracją, mapowaniem, konfliktami, cyklem przekazania i polityką.
- Skutek biznesowy (potwierdzenie/odrzucenie przekazania) jest zapisywany w bazie danych (`app_decisions`, v8) przez dwuetapowy protokół z odzyskiwaniem i nakładany w `model.project_state` tylko dla bieżącego cyklu aktywacji przekazania.
- `acl.py` — wspólne reguły widoczności (zatwierdzenia, przyszły asystent i centrum korespondencji). `maintenance.run_once()` — utrzymanie spraw i odzyskiwanie; uruchamiane przez akcje POST danego projektu i (w przyszłości) scheduler, nigdy przez GET.

## Sprint 07 — aktywacja, asystent, korespondencja, harmonogram
- `automation_runtime.py` — wykonywanie zatwierdzonych reguł wewnętrznych (kill switch, zgoda kierownika jako sprawa, rejestr `automation_runs`, deduplikacja, limity, konflikty). `docs/AUTOMATE.md`.
- `copilot.py` — kontekst z `model.project_state` + `acl.py`, dostawcy (deterministyczny, mock, modele językowe przez `ai/`), walidacja dowodów, tryb awaryjny. `docs/COPILOT.md`.
- `ops.py` — tryby DEMO/LOCAL/TEST, katalog danych, konfiguracja bez sekretów, kreator pierwszego administratora, spójne kopie obu baz, odtwarzanie z dziennikiem, retencja, rotacja dziennika, diagnostyka, CLI. `docs/OPERATIONS.md`.
- `source_io.py` — źródła Excel na żywo: lokalne, zatwierdzone foldery sieciowe i SharePoint (`graph.py`, Microsoft Graph), kontrole blokady/zapisu/integralności/struktury, polityka odroczeń, stan pobrania. `docs/LIVE_SOURCES.md`.
- `ai/` — wspólny kontrakt dostawców, adaptery Anthropic/OpenAI/Ollama (oficjalne biblioteki), polityka adresów (SSRF), stany integracji, budżet i rejestr wywołań; `secret_store.py` — klucze tylko ze zmiennej procesu lub Menedżera poświadczeń Windows. `docs/AI_PROVIDERS.md`.
- `mailcenter.py` — wiadomości syntetyczne, przypisanie z autoryzacją nadawcy, szkice z faktów publicznych do Approval Engine. `docs/MAIL_CENTER.md`.
- `scheduler.py` — trwałe zadania i przebiegi w bazie kontrolnej, harmonogramy Europe/Warsaw, dzierżawy, idempotencja, backoff, kill switch; pętla w tle tylko w trybie uruchomieniowym. `docs/SCHEDULER.md`.
- Wszystkie nowe moduły korzystają z jednego modelu projektu i jednego silnika zatwierdzeń; żaden nie wysyła wiadomości ani nie wykonuje poleceń systemowych (testy statyczne).

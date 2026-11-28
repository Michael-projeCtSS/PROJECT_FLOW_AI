# Stan projektu — punkt wznowienia

- P00: lokalny demonstrator zweryfikowany ponownie 2026-11-28 (ETAP 0).
- P00.1: poprawki F1–F4 i D1–D3, `.gitignore`, `.gitattributes`, `.claude/settings.json` — 50 passed (także z wymuszonym EncodingWarning); gałąź `fix/p00.1-hardening`, PR do audytu (nie scalać bez akceptacji).
- P01: SQLite, migracje, snapshoty z historią aktywacji, idempotencja wiadomości, izolacja w SQL — 76 passed; gałąź `feature/p01-storage`, PR z bazą `fix/p00.1-hardening` (audyt osobno; nie scalać bez akceptacji).
- Sprint 02 / ETAP A: audyt A1–A7 zamknięty (A5 → PR #1, A1–A4/A6/A7 → PR #2, migracja v2).
- P02: workflow & infoflow (kontrakt v2, diff, routing, przekazania, zależności, kolejka powiadomień, migracja v3, DEMO-C) — 128 passed; gałąź `feature/p02-workflow`, PR #3 z bazą `feature/p01-storage`.
- GitHub/CI (stan 2026-11-28, potwierdzony audytem ChatGPT): PR #1 (`43a6171`), PR #2 (`1ad384b`), PR #3 (`7641161`) otwarte, nie scalone; GitHub Actions zielone dla wszystkich trzech (P02: 128 passed). Push działa przez regułę `allow: git push origin *` (bez force push).
- P02.1 (Sprint 03 / W01–W05): BLOCKED nigdy READY; akceptacja przekazania ważna tylko dla bieżącego powiązania (projekt, rezultat, rewizja, nadawca, odbiorca) — B→C→B i zmiana odbiorcy wymagają nowej decyzji (migracja v4 `handoff_bindings`); bezpieczny lokalizator dokumentu (kolumna opcjonalna `locator`); daty biznesowe nie mogą być w przyszłości, decyzja sprzed zatwierdzenia nie obowiązuje — 142 passed; na `feature/p02-workflow` (PR #3).
- P02 flake: demo zapisywało skoroszyty z bieżącym czasem (ZIP, `docProps`) → identyczne dane dawały NEW zamiast REACTIVATED zależnie od sekundy; naprawione deterministycznym zapisem (`67fa0c3`, PR #3).
- P03: raportowanie i kontrola projektu (`project_flow/reports.py`) — dzienny kierownika, działu, tygodniowy, analityka przepływu informacji, raport zewnętrzny; JSON/Markdown/HTML; Europe/Warsaw; progi konfigurowalne; przykłady `docs/examples/` — 166 passed; gałąź `feature/p03-reporting`, PR #4 z bazą `feature/p02-workflow`.
- P03.1 (Sprint 04): raporty na chwilę bez późniejszych danych, historia ze snapshotów zdarzeń, brak ujemnych czasów, `zoneinfo`+`tzdata`, rozróżnione statusy, raport zewnętrzny bez metadanych wewnętrznych, `decision_ref` — 173 passed; PR #4.
- P04 (Sprint 04): lokalna aplikacja WWW `project_flow/web` (FastAPI + Jinja2 + własny CSS/JS, bez CDN): 10 widoków + Mail Center/Approvals jako nieaktywne P05–P08, pulpity zależne od roli, interaktywny diagram Information Flow z danych backendu, sesje serwerowe, scrypt, CSRF, ACL na backendzie, CSP bez inline, 127.0.0.1, tryb demo + `start_demo.ps1`, `DESIGN.md`, `DESIGN_ASSETS.md`; lock z hashami wieloplatformowymi (`tools/update_lock.py`) — 197 passed; kontrola wizualna w przeglądarce wbudowanej (desktop 1366×768 jasny/ciemny, mobile 375×812) z poprawkami; gałąź `feature/p04-web`, PR z bazą `feature/p03-reporting`.
- Sprint 05 / ETAP 0: Workspace 03 (ChatGPT, zastosowany przez PO) zabezpieczony bez zmian na `feature/ui-redesign-chatgpt` (`93acac7`), audyt: brak sekretów/URL/aktywnej zawartości SVG/stylów inline; 197 passed; PR z bazą `feature/p04-web`. Kolejne gałęzie bazują na tej wersji.
- Sprint 05 / P04.1: A01–A10 (widoczność dokumentów i diagramu, rejestr fail-closed, limit prób z wygaszaniem, zegar bezpieczeństwa sesji, limit rozmiaru żądań, testy Workspace 03, polskie nazwy) — 209 passed; `fix/p04.1-hardening`, PR z bazą `feature/ui-redesign-chatgpt`.
- Sprint 05 / Control: baza kontrolna (migracja auth v2), rejestr operacyjny jako jedno źródło prawdy (migracja registry.json, dostawca rejestru dla silnika), diagnostyka administratora, organizacja i działy, użytkownicy (hasła tymczasowe, wymuszona zmiana, dostęp, reset, sesje, ochrona ostatniego admina), kreator projektu z cyklem życia i archiwizacją, pulpit organizacji, centrum audytu — 225 passed; `feature/control`, PR z bazą `fix/p04.1-hardening`.
- **Punkt wznowienia (Sprint 05):** Connect (menedżer źródeł, kreator importu XLSX z mapowaniem i podglądem, szablony mapowania, relacje i konsolidacja wielu źródeł, DEMO-D) na `feature/connect` z bazą `feature/control`; potem Automate (edytor i symulator reguł). P05 nierozpoczęte.
- Repozytorium: prywatne GitHub `PROJECT_FLOW_AI`; `main` = stabilna wersja; etapy przez gałęzie `feature/*` / `fix/*` i PR; bez force push.
- Decyzje: Excel read-only; lokalny dry-run; brak modelu/realnej poczty w P00; Microsoft 365 tylko hipoteza do potwierdzenia; brak autonomicznych odpowiedzi klientom; **Python 3.12 oficjalną wersją projektu (kod zgodny z 3.11+)**; zależności instalowane z `requirements.lock.txt` (`--require-hashes`).
- Otwarte: rzeczywiste formaty plików, dostawca poczty, licencje, role i odpowiedzialność, polityka AI/RODO, sposób hostowania.
- Przed kolejną zmianą: sprawdź git status, uruchom testy bazowe, odczytaj spec wskazaną przez TASKS.md.

Po każdym etapie dopisz: datę, ID, zmienione pliki, decyzje, komendy i rzeczywiste wyniki testów, ograniczenia, kolejny krok. Nie wpisuj niezweryfikowanych sukcesów.

## Dziennik

### 2026-11-28 — Sprint 02 (audyt A1–A7 + P02)
- ETAP A: A5 (pakiet XLSX: typy zawartości, relacje, `TargetMode=External`, nazwy) na `fix/p00.1-hardening`; A1 (COMMIT), A2 (odzyskanie źródła), A3 (klucze JSON), A4 (uszkodzona konfiguracja), A6 (FK aktywacja↔odczyt), A7 (`current_public_facts`) na `feature/p01-storage` + migracja v2 (v1 zachowana, test migracji z wypełnionej bazy v1).
- P02: `project_flow/contract.py`, `workflow.py`, `demo.py`, store v3 (`entities`, `change_events`, `notifications`), `tests/test_workflow.py` (31 testów), dokumentacja (EXCEL Contract v2, ARCHITECTURE, README, TASKS, VERIFY), CI z demo P02.
- Decyzje: przekazanie READY = zatwierdzona rewizja dokumentu albo zadanie DONE (nigdy auto-ACCEPTED); akceptacja wiąże się z rewizją; gotowość następnika wymaga DONE poprzedników, zaakceptowanych przekazań do jego działu i dostarczonych materiałów; AT_RISK = poprzednik BLOCKED / termin poprzednika lub ETA materiału po terminie następnika (bez zegara — P03); routing wyłącznie z `registry.projects[].workflow` (role, bez osób i adresów); baseline = jedno powiadomienie; zdarzenia gotowości pomijają przejścia do/z DONE.
- Wyniki: `python -X warn_default_encoding -m pytest -q` → 128 passed (P00.1: 63, P01: 34, P02: 31); demo P00 bez zmian; `python -m project_flow.demo` → 10 kroków zgodnych ze scenariuszem.
- Ograniczenia: push i CI dla commitów Sprint 02 niezweryfikowane (blokada push); brak zegarowych terminów, digestów i transportu (P03/P09); snapshoty sprzed kontraktu v2 nie mają danych z dodatkowych arkuszy (pierwsza zmiana po aktualizacji = baseline).

### 2026-11-28 — P01 (SQLite: snapshoty i idempotencja)
- Zmienione pliki: `project_flow/store.py` (nowy), `project_flow/core.py` (wydzielone `resolve`/`compose`/`registered`, typy `Snapshot` i `PublicFact`, bez zmiany zachowania), `project_flow/__main__.py` (`--db [PATH]`, `--ingest`, `--mailbox`, `--now`), `tests/test_store.py` (26 testów), `docs/ARCHITECTURE.md`, `README.md`, `.github/workflows/tests.yml`, `STATUS.md`, `VERIFY.md`.
- Decyzje: migracje przez `PRAGMA user_version`; tożsamość snapshotu (`snapshots`) oddzielona od aktywacji (`snapshot_activations`); każdy odczyt w `source_checks` z ponowną walidacją aktualności; wiadomości PROCESSED (także decyzja MANUAL_REVIEW) vs FAILED (błąd źródła/zapisu, ponawialne); zdarzenia z `dedup_key`; izolacja projektów przez złożone FK; widok `public_facts` jako jedyne wejście szkiców; historia append-only, retencja jako przyszła migracja; brak treści/tematu/nadawcy wiadomości w bazie; SQLite ≥ 3.38 wymagany (`SQLITE_TOO_OLD`).
- Komendy i wyniki: `python -X warn_default_encoding -m pytest -q` → 76 passed; demo bez `--db` identyczne z P00 (en/pl/unknown); `--db` 2× → drugi wynik `already_processed: true`, `attempts: 1`; `--ingest DEMO-B --db` → `NEW`.
- Ograniczenia: jeden lokalny zapisujący (współbieżność/leasing — P04+); powtórka PROCESSED nie odtwarza treści szkicu (cykl szkiców — P05); MANUAL_REVIEW z powodu danych (np. nieaktualne) jest ostateczny dla danej wiadomości; brak backupu/restore (P10).
- Następny krok: audyt PR P00.1 i P01; P02 dopiero po akceptacji.

### 2026-11-28 — P00.1 (poprawki audytu)
- Zmienione pliki: `project_flow/core.py` (odrzucanie aktywnej zawartości i danych zewnętrznych bez rozróżniania wielkości liter, dokładny kod projektu), `tests/test_core.py` (UTF-8, +29 testów), `pytest.ini` (nowy), `docs/EXCEL.md` (D1–D3), `.claude/settings.json`, `.github/workflows/tests.yml` (tryb EncodingWarning), `STATUS.md`, `VERIFY.md`.
- Decyzje: nowe kody `EXTERNAL_DATA` (linki, połączenia, Power Query, model danych) obok `ACTIVE_CONTENT`; obsługa takich źródeł tylko przez przyszły kontrolowany adapter.
- Komendy i wyniki: przed poprawką 11 failed / 39 passed (F2, F3, D3); po: `python -m pytest -q` → 50 passed; `python -X warn_default_encoding -m pytest -q` → 50 passed; demo en/pl/unknown identyczne z oczekiwanymi.
- Ograniczenia: reguły Claude Code to zabezpieczenie pomocnicze (bez sandboxa na Windows); Power Query wykrywane po częściach pakietu, nie po pełnej analizie OPC.
- Następny krok: P01.

### 2026-11-28 — ETAP 0 (inicjalizacja środowiska + audyt P00)
- Środowisko: Python 3.12.10 (python.org, instalacja per-user, bez zmian PATH i launchera; podpis PSF Valid, SHA256 = digest z sigstore). Python 3.15.0 pozostawiony. `.venv` na 3.12.10 (zweryfikowane `sys.version`, `sys.base_prefix`).
- Zależności (.venv): openpyxl 3.1.5, et-xmlfile 2.0.0, pytest 9.2.0, pluggy 1.7.0, iniconfig 2.3.1, packaging 26.4, pygments 2.21.0, colorama 0.4.6; pip 25.0.1. `pip check`: No broken requirements found. Lock zweryfikowany instalacją w czystym venv z `--require-hashes` + `pip check`.
- Git: `git init` (bez commita, bez zmian konfiguracji globalnej, bez remote). `.gitignore` sprawdzony `git check-ignore` (.env*, private/, runtime/, logs/, *.sqlite*, *.db, .venv/, settings.local.json ignorowane; .env.example śledzony).
- Zmienione/dodane pliki: `requirements.lock.txt` (nowy), `README.md` (sekcja startu: 3.12 + lock), `STATUS.md`, `VERIFY.md`. Kod i testy bez zmian.
- Wyniki: `python -m pytest -q` → 21 passed. Demo: status_en, status_pl, unknown, injection → exit 0; wyniki JSON identyczne z `fixtures/demo_output_{en,pl,blocked}.json` (różnica bajtowa wyłącznie CRLF z stdout Windows). Injection → DRAFT_REVIEW identyczny z EN (treść maila zignorowana).
- Problemy: F1 kodowanie w testach (locale cp1250), F2 omijanie blokady `externalLinks` wielkością liter, F3 brak odrzucania połączeń danych, F4 brak testów części granic bezpieczeństwa; niespójności dokumentacji D1–D3 (szczegóły i poprawki: VERIFY.md).
- Ograniczenia: sandbox Claude Code niedostępny na natywnym Windows; brak narzędzia coverage (nie instalowano dodatkowych bibliotek); prompts/ oraz PRODUCT/WORKFLOWS/INTEGRATIONS/SOURCES nieczytane (nie dotyczą P00).
- Następny krok: akceptacja P00.1 i propozycji zabezpieczeń, tożsamość Git + pierwszy commit, akceptacja planu P01.

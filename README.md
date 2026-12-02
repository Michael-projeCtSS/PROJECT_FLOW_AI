# PROJECT FLOW AI | Starter Kit 0.1

**Cel:** poczta + współdzielone Excele + automatyczny obieg informacji projektowej. Pakiet dla Claude Code (również Codex). To przetestowany rdzeń offline i specyfikacja dalszego rozwoju, nie wdrożony system firmowy.

## Instalacja Windows — Beta 1 (bez Pythona i Gita)
`ProjectFlowAI-Setup-x64.exe` (budowa: `python tools/build_windows.py` → `dist\`, [docs/PACKAGING.md](docs/PACKAGING.md)) instaluje aplikację z własnym środowiskiem uruchomieniowym, bez uprawnień administratora. Po instalacji skrót **ProjectFlow AI** otwiera launcher: start, gotowość, przeglądarka, zatrzymanie, demonstracja dla kierownictwa. Pakiet nie jest podpisany — przed uruchomieniem sprawdź SHA-256 z `RELEASE_MANIFEST.md`. Instrukcje: [docs/INSTALL.md](docs/INSTALL.md), [docs/UPGRADE.md](docs/UPGRADE.md), [docs/ADMIN_GUIDE.md](docs/ADMIN_GUIDE.md), [docs/USER_GUIDE.md](docs/USER_GUIDE.md). Poniżej: uruchomienie z kodu źródłowego (programiści).

## Start w Windows (PowerShell)
Rozpakuj ZIP, otwórz terminal w katalogu `PROJECT_FLOW_AI` (tam gdzie CLAUDE.md). Oficjalna wersja projektu: **Python 3.12** (kod zgodny z 3.11+). Wymagane też Git; Claude Code zainstalowany i zalogowany osobno. Instalator Windows: python.org (ostatni binarny wydany dla 3.12 to 3.12.10; nowsze 3.12.x są tylko źródłowe).

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m project_flow --root fixtures --mail fixtures/mail/status_en.json --as-of 2026-11-28
```

`requirements.txt` = bezpośrednie zależności; `requirements.lock.txt` = pełne drzewo z wersjami i hashami SHA256 (odtwarzalne środowisko). Zmiana zależności: edytuj `requirements.txt`, wygeneruj lock wg instrukcji w nagłówku pliku, uruchom testy.

Linux/macOS: `python3 -m venv .venv`, następnie `.venv/bin/python` zamiast ścieżki Windows. Jeśli używasz aktywnego venv, `python -m pytest -q` oraz `python -m project_flow ...`.

Trwały zapis (P01, lokalny SQLite, domyślnie `runtime/project_flow.sqlite`, ignorowany przez git):

```powershell
.\.venv\Scripts\python.exe -m project_flow --root fixtures --mail fixtures/mail/status_en.json --as-of 2026-11-28 --db
.\.venv\Scripts\python.exe -m project_flow --root fixtures --ingest DEMO-A --as-of 2026-11-28 --db
```
Ponowne przetworzenie tego samego `message_id` zwraca `already_processed: true` bez nowych zdarzeń. `--now 2026-11-28T12:00:00Z` ustala zegar UTC (testy/demo). Bez `--db` wynik jest identyczny jak w P00.

Demonstracja P02 (syntetyczny projekt DEMO-C, 8 działów, 10 kroków, bez wysyłki):

```powershell
.\.venv\Scripts\python.exe -m project_flow.demo
```

Raporty P03 (deterministyczne, bez LLM i poczty; JSON / Markdown / HTML; czas Europe/Warsaw):

```powershell
.\.venv\Scripts\python.exe -m project_flow.demo --reports-dir docs/examples
.\.venv\Scripts\python.exe -m project_flow.reports --root fixtures --db runtime/project_flow.sqlite --project DEMO-A --type external --format md
```
Typy: `daily` (kierownik), `department --role <ROLA>`, `weekly`, `analytics`, `external` (tylko zatwierdzone i aktualne dane publiczne). Przykłady: `docs/examples/`.

Scenariusz wieloźródłowy Sprint 05 (DEMO-D: projekt, użytkownicy i role, harmonogram + 4 skoroszyty o różnych układach, relacje, wspólny widok, zmiany i ryzyka, awaria i przywrócenie źródła — 16 kroków, bez wysyłki):

```powershell
.\.venv\Scripts\python.exe -m project_flow.demo_d --report docs/examples/DEMO-D-scenariusz.md
```

Scenariusz end-to-end Sprintu 06/07 (DEMO-D: reguła → sprawa potwierdzenia → odbiór w aplikacji → gotowość → zagrożenie montażu → asystent z dowodami → zapytanie klienta → szkic → zatwierdzenie → unieważnienie → ponowna akceptacja; nic nie jest wysyłane):

```powershell
.\.venv\Scripts\python.exe -m project_flow.demo_e2e --report docs/examples/DEMO-D-end-to-end.md
```

Lokalny harmonogram (Sprint 07, demo C5: zmiana Excela → wykrycie → zdarzenie → sprawy → potwierdzenie → gotowość → asystent → raport 07:00 → restart bez duplikatów; szczegóły `docs/SCHEDULER.md`):

```powershell
.\.venv\Scripts\python.exe -m project_flow.demo_scheduler --report docs/examples/DEMO-D-harmonogram.md
```

## Aplikacja WWW (P04, lokalnie)
Tryb demonstracyjny (nowa, osobna baza syntetyczna DEMO-C + DEMO-A + DEMO-D w `runtime\demo\session-*`; istniejące bazy nie są nadpisywane):

```powershell
.\start_demo.ps1
```
Testy akceptacyjne użytkownika: `UAT.md` (projekt syntetyczny ZK-L3, `python -m project_flow.uat_project --home <katalog>`). Scenariusz pilotażowy DEMO-E (12 kroków + 8 scenariuszy negatywnych, symulatory w procesie): `python -m project_flow.demo_e --report docs/examples/DEMO-E-pilot.md`. Scenariusz inżynierski DEMO-F (Sprint 09: pompownia P1, siedem plików Excel, kreator projektu, tryb prosty Connect, FAT/SAT, zmiany, zadania dodatkowe, asystent, raport — przez formularze WWW): `python -m project_flow.demo_f --report docs/examples/DEMO-F.md`. Przestrzeń pracy Sprintu 09: `docs/SPRINT_09.md`, raport `SPRINT_09_REPORT.md`. Tryb trwały (Sprint 08): `start_local.ps1` — dane w `%LOCALAPPDATA%\ProjectFlowAI`, kreator pierwszego administratora (kod w konsoli), kopie zapasowe i odtwarzanie (`python -m project_flow.ops backup|verify|restore|diagnose`), opis w `docs/OPERATIONS.md`. Skrypt (także `start_demo.bat` do uruchomienia dwuklikiem) wypisuje adres — `http://127.0.0.1:8765/`, a gdy port jest zajęty, kolejny wolny — oraz konta demo (`kierownik`, `elektryk`, `automatyk`, `zakupy`, `monter`, `admin`) z **jednorazowymi hasłami** tej sesji; te same konta są na stronie logowania w sekcji „Konta demonstracyjne” ([docs/DEMO_ACCOUNTS.md](docs/DEMO_ACCOUNTS.md)). Własne hasło demo: zmienna `PROJECTFLOW_DEMO_PASSWORD`. Aplikacja nasłuchuje tylko na 127.0.0.1, nie wysyła wiadomości i nie modyfikuje arkuszy. Projekt wizualny: `DESIGN.md`, propozycje grafik: `DESIGN_ASSETS.md`. Aktualna identyfikacja: Workspace 03 (pulpit z wykresami, Kanban, oś terminów, diagram z zoomem). Administrator: Integration Center (stan wszystkich integracji — `docs/INTEGRATION_CENTER.md`), Źródła danych (kreator importu XLSX w 10 krokach, relacje), Szablony importu, Reguły automatyzacji (edytor, symulator, aktywacja z kill switchem, `docs/AUTOMATE.md`), Lokalizacje źródeł (zatwierdzone foldery sieciowe, SharePoint przez Microsoft Graph — `docs/LIVE_SOURCES.md`), Harmonogram automatyzacji (`docs/SCHEDULER.md`), Dostawcy AI — konfiguracja (Anthropic/OpenAI/Ollama, domyślnie wyłączeni, `docs/AI_PROVIDERS.md`); wszyscy: Zatwierdzenia; kierownik: Centrum korespondencji (`docs/MAIL_CENTER.md`); projekt: Asystent projektu (`docs/COPILOT.md`); projekt: Karty urządzeń (`docs/CONNECT.md`).

Praca na własnych danych: `python -m project_flow.web --root <katalog z registry.json> --data-db runtime/project_flow.sqlite --auth-db runtime/web_auth.sqlite`; użytkownika tworzy `python -m project_flow.web --add-user LOGIN --display-name "Nazwa" --project-role PROJEKT:ROLA` (hasło pobierane bez echa, min. 10 znaków). Brak domyślnych haseł.

Administracja (konto z rolą Administrator): Diagnostyka (`/admin`), Zarządzanie projektami (kreator, cykl życia, archiwizacja), Użytkownicy (hasła tymczasowe, dostęp do projektów, reset, sesje), Działy, Historia operacji. Kierownicy mają Pulpit organizacji (`/organization`). Konfiguracja projektów jest przechowywana w bazie kontrolnej; `registry.json` służy tylko do jednorazowej migracji.

Wynik: JSON z decyzją `DRAFT_REVIEW` albo `MANUAL_REVIEW`, tekstem szkicu, odwołaniami do źródeł i problemami do koordynatora. Nic nie jest wysyłane. W demonstracji nie używa się modelu AI ani sieci. Data --as-of jest jawnie zamrożona dla fixture.

## Uruchom Claude Code
```powershell
git init
git add .
git commit -m "chore: baseline project flow starter"
claude --permission-mode plan
```
Jeśli Git wymaga konfiguracji tożsamości, skonfiguruj ją lokalnie lub pomiń commit do czasu konfiguracji. Wklej `prompts/START.md`. Po sprawdzeniu planu pozwól wdrożyć **tylko P01**. Na końcu sprawdź diff i testy. Następne sesje: `/next-task` lub wklej `prompts/NEXT.md`. Audyt: `/review-task` lub `prompts/REVIEW.md`. Nie używaj trybu omijającego uprawnienia.

## Praca na podstawowym Claude Pro
Jedna sesja = jeden etap, nie wczytuj wszystkich dokumentów naraz. Po zaakceptowaniu zmian zrób commit. Po dużym etapie `/clear`, a stan zachowuj w STATUS.md; podczas pracy `/compact` z naciskiem na testy, decyzje i niezakończone zadanie. Użyj standardowego modelu/effort; droższe modele tylko do trudnych decyzji. Nie uruchamiaj wielu agentów równolegle na ograniczonym limicie. Nie kopiuj prawdziwych danych firmy do czatu bez zgody IT.

## Co jest gotowe (v0.2.0-beta.1)
- Silnik XLSX tylko do odczytu, snapshoty z chronologią odczytów, diff, routing, przekazania, gotowość, raporty (P00–P03).
- Aplikacja WWW z pulpitami 7 ról i ACL na rekordach i polach, Control (konta, projekty, operator danych, rozdział obowiązków), Connect (wiele źródeł, tryb prosty i kreator importu, karty urządzeń), FAT/SAT, rejestr zmian, zadania dodatkowe, kreator projektu, Centrum informacji, zatwierdzenia, Automate, harmonogram, asystent (lokalny lub z dostawcą AI po zgodzie), Centrum korespondencji tylko do odczytu, Operations, Integration Center.
- Sprint 10: instalator Windows i launcher, aktualizacja z kopią PRE_UPGRADE i wycofaniem, ustawienia organizacji, wersjonowane słowniki, polityki pilotażowe, Centrum diagnostyki z pakietem diagnostycznym, demonstracja dla kierownictwa ([SPRINT_10_REPORT.md](SPRINT_10_REPORT.md)).
- Scenariusze DEMO, DEMO-D, DEMO-E, DEMO-F i UAT; usunięte znaleziska audytu: [AUDIT_REMEDIATION.md](AUDIT_REMEDIATION.md), [FINAL_HARDENING.md](FINAL_HARDENING.md).

## Czego jeszcze nie ma
Wysyłki poczty (świadomie), zweryfikowanych integracji live (tenant Microsoft 365, SharePoint, skrzynka, SMB, płatne AI — po zgodzie IT, [docs/IT_INTEGRATIONS.md](docs/IT_INTEGRATIONS.md)), podpisu cyfrowego instalatora, trybu serwerowego COMPANY i pilotażu na danych firmowych ([PILOT_PLAN_V2.md](PILOT_PLAN_V2.md)). Otwarte decyzje PO/IT: [SPRINT_10_REPORT.md](SPRINT_10_REPORT.md), [HANDOVER.md](HANDOVER.md).

## Dokumentacja
- `docs/PRODUCT.md` — cel, role, wymagania i KPI.
- `docs/ARCHITECTURE.md` — warstwy, przepływ, model danych.
- `docs/EXCEL.md` — kontrakt i migracja realnych arkuszy.
- `docs/WORKFLOWS.md` — poczta, zmiany, blokady, raporty.
- `docs/SECURITY.md` — granice bezpieczeństwa, akceptacje.
- `docs/INTEGRATIONS.md` — Microsoft Graph, alternatywy i warunki IT.
- `docs/ACCEPTANCE.md` — testy i bramy wdrożenia.
- `docs/SOURCES.md` — oficjalne źródła i decyzje.
- `TASKS.md`, `STATUS.md` — kolejka i punkt wznowienia pracy.
- `HANDOVER.md`, `RELEASE_NOTES.md`, `RELEASE_MANIFEST.md`, `SPRINT_10_REPORT.md` — kandydat v0.2.0-beta.1.
- `docs/INSTALL.md`, `docs/UPGRADE.md`, `docs/MIGRATIONS.md`, `docs/PACKAGING.md`, `docs/DEPLOYMENT_ARCHITECTURE.md`, `docs/ADMIN_GUIDE.md`, `docs/USER_GUIDE.md`, `docs/MANAGEMENT_DEMO.md`, `docs/IT_INTEGRATIONS.md`, `docs/IT_REQUIREMENTS.md`, `docs/LICENSES.md`, `PILOT_PLAN_V2.md`, `docs/PRE_DEPLOYMENT_CHECKLIST.md`, `docs/BACKUP_RESTORE_ROLLBACK.md`, `docs/ACL.md`, `docs/PERFORMANCE.md`.

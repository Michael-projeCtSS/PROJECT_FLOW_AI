# ProjectFlow Operations (Sprint 08 / ETAP F)

Moduł `project_flow/ops.py`, widoki `web/ops_views.py`, launcher `start_local.ps1`.

## Tryby pracy
| Tryb | Uruchomienie | Dane | Uwagi |
|---|---|---|---|
| DEMO | `start_demo.ps1` (`--demo`) | nowa sesja syntetyczna przy każdym starcie | zegar zamrożony, jednorazowe hasła, kopie niedostępne |
| LOCAL | `start_local.ps1` (`--local`) | trwałe: `%LOCALAPPDATA%\ProjectFlowAI` (albo `PROJECTFLOW_HOME`, `--home`) | wyłącznie 127.0.0.1 |
| TEST | `python -m project_flow.web --test-mode` | trwałe, osobny katalog (`…\ProjectFlowAI\test`) | oznaczony w UI |
| PRODUCTION | — | — | **zablokowany** do czasu odrębnego audytu bezpieczeństwa i zgody IT |

## Katalog danych
`config.json` (ustawienia bez sekretów), `data/data.sqlite` (dane biznesowe), `data/control.sqlite` (użytkownicy, projekty, konfiguracja, audyt), `projects/` (pliki źródłowe aplikacji i kopie przesłanych plików — korzeń rejestru), `backups/`, `logs/projectflow.log` (rotacja), `app.lock` (działająca instancja).

## Konfiguracja (`config.json`)
`mode` (LOCAL/TEST), `host` (tylko 127.0.0.1/localhost/::1), `port` (1024–65535), `scheduler_thread` (pętla harmonogramu w tle — domyślnie **wyłączona**; zadania i tak są domyślnie wyłączone, a kill switch włączony), `auto_backup_hours` (24; 0 = brak), `backup_keep` (10), `retention_days_logs` (365), `log_max_bytes`, `log_backups`. Walidacja odrzuca klucze wyglądające na sekrety, adresy inne niż pętla zwrotna i tryb PRODUCTION. Zmiany wymagają ponownego uruchomienia.

## Sekwencja startu (LOCAL/TEST)
0. **Blokada katalogu (audyt PF-007):** systemowa blokada pliku `home.lock` (msvcrt w Windows, flock w innych systemach) zakładana przed krokami 1–3. Aplikacja LOCAL trzyma ją przez cały czas działania, a odtwarzanie (`restore`, `--recover`) i przygotowanie katalogu (`init`, start, migracje) na czas operacji. Drugi proces na tym samym katalogu kończy się błędem „katalog danych jest używany przez inny proces”. Blokadę zwalnia wyłącznie proces, który ją założył, albo system operacyjny po jego śmierci — wtedy następny proces przejmuje ją i dokańcza dziennik odtwarzania. Kopia zapasowa z innego procesu w trakcie odtwarzania jest wstrzymywana. Testy: `tests/test_home_lock.py` (prawdziwe procesy z barierami).
1. Dokończenie przerwanego odtwarzania (dziennik `restore.journal.json`) — zanim cokolwiek otworzy bazy.
2. Utworzenie katalogu i domyślnej konfiguracji; walidacja.
3. Kontrola zgodności schematów: baza nowsza niż kod → start wstrzymany; starsza → **kopia PRE_MIGRATION**, potem migracje.
4. Znacznik `app.lock` z PID (diagnostyka; martwy PID nie blokuje). O wyłączności decyduje blokada z kroku 0.
5. Kopia automatyczna, gdy najnowsza jest starsza niż `auto_backup_hours`; retencja dzienników operacyjnych.
6. Gdy nie ma aktywnego administratora — **kreator pierwszego uruchomienia**: jednorazowy kod w konsoli, organizacja, login, hasło (min. 12 znaków, dwukrotnie). Utworzenie konta jest atomowe (jedna transakcja — równoczesne próby nie utworzą dwóch administratorów); 5 błędnych kodów blokuje kreator do restartu; po utworzeniu kreator jest zamknięty na stałe. Każda strona do tego czasu prowadzi do `/setup`.

## Kopie zapasowe
- Ręcznie: „Operacje → Utwórz kopię zapasową teraz” (administrator, CSRF, audyt) albo `python -m project_flow.ops backup`.
- Zawartość: obie bazy, konfiguracja, `projects/`, `manifest.json` (SHA-256 każdego pliku, wersje schematów, wersja aplikacji, powód). Plik `pf-backup-<UTC>-<powód>.zip`; kopia z tej samej sekundy dostaje `-2-`, `-3-`… przed powodem (nazwa zajmowana przez wyłączne utworzenie `.part`, więc dwie próby nigdy nie dzielą pliku), zapis do `.part` i zmiana nazwy dopiero po ukończeniu **i pozytywnej weryfikacji**.
- **Spójność obu baz:** osobne połączenia trzymają blokadę zapisu na obu bazach jednocześnie (zapisy czekają, odczyty trwają), a kopia czyta przez inne połączenia API kopii SQLite — para baz pochodzi z jednego momentu. (API kopii nie może czytać przez połączenie, które samo trzyma transakcję zapisu — `SQLITE_LOCKED`.)
- **Bez sekretów:** klucze API i sekret klienta Graph nie są w bazach ani w konfiguracji (konfiguracja z kluczem wyglądającym na sekret blokuje kopię). Na komputerze docelowym muszą być w Menedżerze poświadczeń Windows / zmiennych procesu. Źródła sieciowe i SharePoint nie są kopiowane (tylko odczyt, poza aplikacją).
- **Integralność (audyt PF-005):** każdy plik `config.json` i `projects/**` jest czytany raz do katalogu roboczego, a jego SHA-256 liczony jest z tych samych bajtów, które trafiają do archiwum. Jeśli plik zmienia się podczas odczytu (inny rozmiar lub czas modyfikacji przed i po), kopia ponawia odczyt (z krótką, rosnącą przerwą; w Windows także gdy plik jest akurat podmieniany lub zablokowany przez inny program — `PermissionError`); po 3 próbach kończy się czytelnym błędem „plik zmieniał się podczas tworzenia kopii”. Kontrola braku sekretów w `config.json` czyta zapisaną kopię — dokładnie tę wersję, która trafia do archiwum. Gotowy `.part` przechodzi `verify_backup` przed publikacją — archiwum, które się nie weryfikuje, nie zostaje opublikowane. Błąd zapisu lub weryfikacji usuwa `.part`, a poprzednie kopie zostają bez zmian. Pozostałości przerwanych prób (`*.zip.part`, `.work-*`) starsze niż godzina są sprzątane przy kolejnej kopii.
- **Treść, nie tylko skróty (A05):** weryfikacja (przed publikacją, `ops verify`, przed odtworzeniem) rozpakowuje obie bazy w trakcie liczenia skrótu i wymaga `PRAGMA integrity_check = ok`, braku naruszeń kluczy obcych (`foreign_key_check`) oraz `user_version` równego wersji w manifeście. Uszkodzona baza ze zgodnym skrótem jest odrzucana. Para baz pochodzi z jednego momentu (blokada zapisu obu baz). Import przecięty kopią (saga między bazami) dokańcza `recover_imports` po odtworzeniu. `config.json` w kopii to zawsze jedna kompletna wersja. Testy: `tests/test_backup_consistency.py` (kopie podczas importów odtworzone do świeżego katalogu, zmiana konfiguracji, odtworzenie i ponowne uruchomienie przez HTTP).
- Retencja kopii: `backup_keep` najnowszych (co najmniej 1), uruchamiana dopiero po opublikowaniu zweryfikowanej kopii; kopie PRE_RESTORE nie są usuwane automatycznie. Testy: `tests/test_backup_integrity.py`.

## Odtwarzanie (aplikacja zatrzymana)
```powershell
.venv\Scripts\python.exe -m project_flow.ops verify C:\ścieżka\pf-backup-....zip
```
```powershell
.venv\Scripts\python.exe -m project_flow.ops restore C:\ścieżka\pf-backup-....zip
```
1. Odmowa, gdy aplikacja działa (`app.lock` z żywym PID) lub katalog trzyma inny proces (blokada `home.lock`, PF-007).
2. Weryfikacja archiwum (audyt PF-012): dozwolone ścieżki (bez `..`, ścieżek bezwzględnych i spoza `data/`, `projects/`, `config.json`), brak katalogów i **zduplikowanych nazw**, schemat manifestu (format, wersje jako liczby, SHA-256 jako 64 znaki hex), zgodność listy plików z manifestem i obecność obu baz, **budżet zasobów** (`MAX_MEMBERS` 20 000 elementów, manifest do 4 MiB, element do 4 GiB, razem do 16 GiB — sprawdzane z deklaracji archiwum przed rozpakowaniem i ponownie podczas odczytu), schemat nie nowszy niż kod, SHA-256 każdego elementu liczony **strumieniowo** (pamięć nie rośnie z rozmiarem kopii).
3. Kontrola wolnego miejsca (rozpakowanie + kopia PRE_RESTORE z zapasem), strumieniowe rozpakowanie do katalogu tymczasowego z liczeniem skrótów w tym samym przebiegu, `PRAGMA integrity_check` obu baz. Każde odrzucenie następuje przed jakąkolwiek zmianą danych.
4. Kopia PRE_RESTORE bieżącego stanu.
5. Zamiana `data/`, `projects/`, `config.json` pod dziennikiem (poprzednia zawartość trafia do `pre-restore-<UTC>/`).
6. Unieważnienie wszystkich sesji, wpis audytu `BACKUP_RESTORED`.

**Zaufanie do kopii:** skróty w manifeście wykrywają uszkodzenie, ale nie dowodzą pochodzenia (manifest można podmienić razem z plikami). Kopie trzymaj na nośniku z ograniczonym dostępem i szyfrowaniem; podpis kopii kluczem z Menedżera poświadczeń to decyzja IT/PO na etap pilotażu.

**Przerwanie** (awaria zasilania, zamknięcie okna) w trakcie zamiany: przy następnym starcie lub `python -m project_flow.ops restore --recover` dziennik jest dokańczany z zweryfikowanego katalogu tymczasowego (roll-forward) — wynik to w całości stan z kopii, nigdy mieszanka. Diagnostyka pokazuje przerwane odtwarzanie jako błąd.

## Retencja i dzienniki
- Dzienniki operacyjne starsze niż `retention_days_logs`: rejestr wywołań AI, rozliczone rezerwacje, przebiegi zadań i ich raporty. **Nigdy:** historia biznesowa (snapshoty, zdarzenia, decyzje) ani dziennik audytu. Historia asystenta i treść poczty mają własne retencje.
- Dziennik aplikacji z rotacją (`RotatingFileHandler`): start, kopie, odtwarzanie, retencja — bez treści wiadomości i sekretów.

## Diagnostyka
„Operacje” i `python -m project_flow.ops diagnose`: konfiguracja, wersje i integralność (`quick_check`) obu baz, wolne miejsce, wiek najnowszej kopii, przerwane odtwarzanie, rozmiar dziennika.

## Ograniczenia
Kopia automatyczna przy starcie (brak usługi Windows działającej w tle — kopia ręczna lub zaplanowany restart); odtwarzanie tylko z wiersza poleceń przy zatrzymanej aplikacji; brak szyfrowania archiwum (katalog danych i kopie należy trzymać na zaszyfrowanym dysku z kontrolą dostępu — wymaganie dla IT).

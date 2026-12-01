# Sprint 10 — Deployment, Configuration & Pilot Readiness — raport końcowy

**Product Owner:** Michał Gomółka · **Gałąź:** `feature/sprint-10` (z `feature/sprint-09` @ `b1f6f53`) · **Kandydat:** `release/v0.2.0-beta.1` · **Data:** 2026-12-01
**Plan:** [docs/SPRINT_10.md](docs/SPRINT_10.md) · **Wydanie:** [RELEASE_NOTES.md](RELEASE_NOTES.md), [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md) · **Zamknięcie PR:** [docs/MERGE_PLAN.md](docs/MERGE_PLAN.md)

## Punkt startowy

PR #33 (`b1f6f53`): CI Windows 730/6, Linux 729/7, test przeglądarkowy, DEMO-F — zielone (run 46524976553). Niestabilny test przeglądarkowy z przebiegu `push` naprawiony na początku sprintu (`68cea5e`). Schemat wejściowy: dane v12, kontrola v22; wyjściowy: dane v12, kontrola **v23**.

## Definition of Done

| Etap | Stan | Dowód |
|---|---|---|
| A — architektura wdrożenia (DEMO / LOCAL / COMPANY, granice SQLite, COMPANY zablokowany) | spełnione | [docs/DEPLOYMENT_ARCHITECTURE.md](docs/DEPLOYMENT_ARCHITECTURE.md) |
| B — instalator Windows x64 (bez Pythona i Gita, skróty, katalog ze spacjami i polskimi literami, osobne dane, deinstalacja bez utraty danych, bez administratora, powtarzalna budowa, bez sekretów, bez fikcyjnego podpisu) | spełnione | `tools/build_windows.py`, test pakietu 01–03, 12–13; [docs/PACKAGING.md](docs/PACKAGING.md) |
| C — launcher (proces, gotowość, przeglądarka, instancja, bezpieczne zatrzymanie, diagnostyka, wersja, nigdy obcy proces, bezpieczny port, zasobnik) | spełnione | test pakietu 04, 06, 06b; scenariusze launchera; `test_runtime_control` |
| D — pierwsze uruchomienie (DEMO albo LOCAL, organizacja, konto, działy, katalog danych, kopie, projekt albo DEMO; BOOTSTRAP/ENFORCED prosto; drugi administrator bez obejścia rozdziału obowiązków) | spełnione | strona `/setup`, „Pierwsze kroki”, launcher (katalog danych, drugi administrator), test 04 |
| E — aktualizacja (zgodność, pochodzenie, zatrzymanie, PRE_UPGRADE, instalacja, migracja, gotowość, sukces albo wycofanie; scenariusze negatywne) | spełnione (brak miejsca — w kodzie, bez zapełnionego dysku) | test pakietu 07–11, [docs/UPGRADE.md](docs/UPGRADE.md) |
| F — ustawienia organizacji (audyt, bez sekretów) | spełnione | `test_organisation` |
| G — słowniki (wersje, podgląd wpływu, konflikty, audyt, przywracanie, bez cichej zmiany historii) | spełnione | `test_organisation` |
| H — polityki (pola współdzielone, dostęp awaryjny 8/24 h z przeglądem, SLA) | spełnione | `test_organisation`, `test_information_center`, [docs/PERFORMANCE.md](docs/PERFORMANCE.md) |
| I — demonstracja dla kierownictwa (izolowany reset, scenariusze 5/15 min, zrzuty) | spełnione | `test_management_demo`, [docs/MANAGEMENT_DEMO.md](docs/MANAGEMENT_DEMO.md) |
| J — Centrum diagnostyki i zanonimizowany pakiet (podgląd zakresu, testy „brak sekretów”) | spełnione | `test_organisation` (diagnostyka) |
| K — gotowość integracji (dokumentacja IT, nic nie włączone domyślnie) | spełnione | [docs/IT_INTEGRATIONS.md](docs/IT_INTEGRATIONS.md) |
| L — plan pilotażu v2 i formularze (dane syntetyczne, bez wymyślonych wyników) | spełnione | [PILOT_PLAN_V2.md](PILOT_PLAN_V2.md), [docs/pilot/](docs/pilot/) |
| M — testy zbudowanego pakietu (czysta instalacja, DEMO, LOCAL, restart, aktualizacja, migracja, kopia, odtworzenie, deinstalacja, ponowna instalacja; spacje i polskie litery) | spełnione lokalnie (14 passed); CI — w toku (PR kandydata) | `tests/test_windows_installer.py`, krok CI Windows |
| N — kandydat `release/v0.2.0-beta.1` i dokumentacja wydania | spełnione | gałąź, [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md), [docs/MERGE_PLAN.md](docs/MERGE_PLAN.md) |
| O — końcowa regresja | spełnione lokalnie (763 passed; przeglądarka 3 passed; pakiet 14 passed); CI — w toku (PR kandydata) | „Wyniki testów” poniżej |
| P0 — logowanie DEMO | naprawione i sprawdzone (formularz, przeglądarka, pakiet EXE) | sekcja poniżej, [docs/DEMO_ACCOUNTS.md](docs/DEMO_ACCOUNTS.md) |
| P0 — przeciek uchwytów launchera | naprawione i sprawdzone (krok 04, scenariusze uruchomienia) | sekcja poniżej |

## P0 — logowanie do DEMO (zgłoszenie PO)

**Objaw:** podczas ręcznego uruchomienia DEMO nie dało się zalogować na konto kierownika, automatyka i inne konta demonstracyjne.

**Przyczyny (ustalone i odtworzone, nie zgadywane):**

1. **Drugie uruchomienie na zajętym porcie.**
   - `start_demo.ps1` zawsze żądał portu 8765. Jeżeli działała poprzednia demonstracja albo zainstalowany ProjectFlow AI (LOCAL z launchera, też 8765), nowa sesja wypisywała **nowe** hasła i adres `http://127.0.0.1:8765/`, a dopiero potem nie mogła zająć portu i kończyła się.
   - Przeglądarka rozmawiała z poprzednią sesją albo z instalacją LOCAL, czyli z innymi kontami. Każde logowanie kończyło się więc „Nieprawidłowy login lub hasło”.
   - Odtworzone: drugi serwer kończył się kodem 3 po wypisaniu adresu.
2. **Login skopiowany z konsoli.** Konsola wypisuje `  kierownik  <hasło>`. Login z wiodącymi spacjami albo wielką literą nie pasował do loginu (loginy są zawsze małymi literami).
3. **Pliki `demo-credentials.txt` z poprzednich sesji** zostają w `runtime\demo`, a każde uruchomienie tworzy nowe hasła.

**Sprawdzone bez zastrzeżeń:**
- generowanie kont i haseł (`demo_setup.py`, `demo_f.py`) — hasła wypisywane odpowiadają kontom danej sesji;
- mechanizm sesji i uwierzytelniania, limit prób;
- migracje: konta działają po aktualizacji programu;
- przypisanie ról projektowych;
- BOOTSTRAP/ENFORCED — rozdział obowiązków dotyczy nadawania uprawnień, nie logowania;
- reset demonstracji, launcher.

`start_demo.bat` nie istniał — dodany. Działa jak `start_demo.ps1`, uruchamiany dwuklikiem, bez zmiany polityki wykonywania skryptów.

**Naprawa:**
- **Port:** DEMO wybiera wolny port tak jak LOCAL i mówi to wprost („Port 8765 jest zajęty … ta sesja używa portu 8766”). Adres jest wypisywany po wyborze portu.
- **Login:** normalizacja loginu (spacje, wielkość liter).
- **Panel „Konta demonstracyjne” na stronie logowania** — tylko w odizolowanym DEMO:
  - rola, login, aktualne hasło i przycisk „Wypełnij”;
  - hasła sprawdzone w bazie kont przy starcie; konto ze zmienionym hasłem jest pokazane bez hasła;
  - logowanie przechodzi przez zwykły formularz;
  - w LOCAL, TEST i COMPANY panel nie istnieje: konfiguracja z kontami demo poza DEMO jest odrzucana przy starcie;
  - opis: [docs/DEMO_ACCOUNTS.md](docs/DEMO_ACCOUNTS.md).

**Konta DEMO i wyniki logowania** (hasła są wyłącznie w lokalnej aplikacji):

Sprawdzenia w kolumnach:
- **Formularz** — `pytest`, prawdziwy formularz: sesja, przekierowanie, pulpit z rolą, brak administracji i obcych projektów, wylogowanie, ponowne logowanie.
- **Przeglądarka** — Chrome przez DevTools: „Wypełnij” → „Zaloguj się” → pulpit → wyloguj → ponownie, bez błędów JS. Dla `start_demo` dwie równoległe sesje (8765 i 8766).
- **Pakiet EXE** — demonstracja uruchomiona przez zainstalowany launcher.

| Tryb | Login | Rola / projekty | Formularz | Przeglądarka | Pakiet EXE |
|---|---|---|---|---|---|
| `start_demo` | `admin` | Administrator (bez ról projektowych; operator danych DEMO-C/A/D) | PASS | PASS | n.d. |
| `start_demo` | `kierownik` | Kierownik projektu — DEMO-C, DEMO-A, DEMO-D | PASS | PASS | n.d. |
| `start_demo` | `elektryk` | Elektryka — DEMO-C, DEMO-D | PASS | PASS | n.d. |
| `start_demo` | `automatyk` | Automatyka — DEMO-C, DEMO-D | PASS | PASS | n.d. |
| `start_demo` | `zakupy` | Zakupy (zaopatrzenie) — DEMO-C, DEMO-D | PASS | PASS | n.d. |
| `start_demo` | `monter` | Montaż — DEMO-C, DEMO-D | PASS | PASS | n.d. |
| kierownictwo | `admin` | Administrator | PASS | PASS | PASS (przed i po aktualizacji) |
| kierownictwo | `f-kierownik` | Kierownik projektu — WTP-P1 | PASS | PASS | PASS (przed i po aktualizacji) |
| kierownictwo | `f-elektryk` | Elektryka — WTP-P1 | PASS | PASS | PASS (przed i po aktualizacji) |
| kierownictwo | `f-automatyk` | Automatyka — WTP-P1 | PASS | PASS | PASS (przed i po aktualizacji) |
| kierownictwo | `f-akpia` | AKPiA — WTP-P1 | PASS | PASS | PASS (przed i po aktualizacji) |
| kierownictwo | `f-zakupy` | Zakupy (zaopatrzenie) — WTP-P1 | PASS | PASS | PASS (przed i po aktualizacji) |
| kierownictwo | `f-montaz` | Montaż — WTP-P1 | PASS | PASS | PASS (przed i po aktualizacji) |
| kierownictwo | `f-rozruch` | Rozruch — WTP-P1 | PASS | PASS | PASS (przed i po aktualizacji) |
| kierownictwo | `f-operator` | Administrator — operator danych WTP-P1 | PASS | PASS | PASS (przed i po aktualizacji) |

**Pozostałe sprawdzenia:**
- **Restart:**
  - ta sama sesja `start_demo` — konta działają;
  - kolejne `start_demo` — nowa sesja z nowymi hasłami; hasła poprzedniej sesji są odrzucane, panel pokazuje bieżące.
- **Demonstracja dla kierownictwa:**
  - wszystkie konta działają po resecie;
  - wszystkie konta działają po aktualizacji programu: kopia PRE_UPGRADE, testy i krok 09 testu pakietu.
- **Błędne hasło:** odrzucone („Nieprawidłowy login lub hasło”), także w przeglądarce.
- **Zmiana konta:** w tej samej przeglądarce po wylogowaniu działa.
- **LOCAL:** strona logowania bez panelu i bez haseł; konfiguracja z kontami DEMO poza DEMO jest odrzucana.

## P0 — launcher: przeciek uchwytów stdout/stderr

**Objaw:** w teście zbudowanego instalatora krok 04 wisiał. `"ProjectFlow AI.exe" --start` uruchomiony z przechwyceniem wyjścia (pytest, CI, skrypty IT) kończył się, ale wywołujący nie dostawał końca strumienia, dopóki działała aplikacja. Zatrzymanie serwera odblokowywało test — to potwierdziło, że uchwyt trzyma serwer.

**Diagnoza** (sonda `probe.cs` i pomiar prawdziwego launchera, bez zgadywania):

| Wariant uruchomienia serwera | Wynik |
|---|---|
| Process + przekierowanie stdout/stderr + wyczyszczona flaga dziedziczenia standardowych uchwytów launchera (`SetHandleInformation`, `after=0`) | wywołujący czeka na koniec aplikacji (**przeciek**) |
| Process bez przekierowań / ShellExecute — sonda z `.venv\Scripts\python.exe` | przeciek (pośrednik venv) |
| Process z przekierowaniem — sonda z interpreterem bazowym | bez przecieku, ale prawdziwy launcher nadal przeciekał |
| **`CreateProcessW` + `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` (tylko NUL i plik dziennika) + `STARTF_USESTDHANDLES`** | **bez przecieku**: koniec strumienia w chwili wyjścia launchera (sonda i prawdziwy launcher) |

Wniosek: przy `System.Diagnostics.Process` (zawsze `bInheritHandles=TRUE`) serwer dostawał uchwyty wywołującego mimo wyczyszczonej flagi. Jedynym pewnym sposobem okazała się jawna lista dziedziczonych uchwytów. Zwiększenie limitu czasu nie było traktowane jako naprawa.

**Naprawa** (`packaging/windows/Launcher.cs`, klasa `ServerProcess`):
- serwer startuje przez `CreateProcessW` z listą dziedziczonych uchwytów zawierającą wyłącznie NUL (wejście) i `logs\server-console.log` (wyjście);
- wszystkie zasoby Windows są zwalniane w `finally`, a uchwyt procesu ma właściciela i `Dispose`;
- launcher nie trzyma żadnego potoku serwera;
- Python startuje z `-I -X utf8`;
- serwer sam przenosi wyjście do własnego dziennika (`--stdio-log`, rotacja przy 5 MB).

**Drugi problem tego samego środowiska — podwójne uruchomienie.**

Po naprawie przecieku kroki 06/06b/09 zgłaszały „Aplikacja nie działa”, choć serwer zatrzymał się na żądanie z tokenem. Pomiary:
- migawki procesów co 10 ms;
- `launcher.log`;
- przyczyna zatrzymania zapisywana przez serwer.

Wynik: na tym komputerze (Norton 360, Malwarebytes; Smart App Control wyłączony) niepodpisany program uruchomiony z `%TEMP%` albo `%LOCALAPPDATA%\Programs` startuje dwa razy z tym samym wierszem poleceń.
- Drugi proces nie zostawia zapisów plików, ale jego połączenia z 127.0.0.1 są prawdziwe — to on zatrzymywał serwer.
- Ten sam plik w `Documents` i podpisany `whoami.exe` w `%TEMP%` uruchamiają się raz.
- Nie ustalono, który produkt to robi.

Kod jest teraz odporny niezależnie od przyczyny (`a875b63`):
- jedna operacja naraz na katalog danych;
- `--stop` idempotentny (odmowa tylko dla obcego programu na porcie);
- drugi launcher z interfejsem przywraca okno pierwszego;
- instalator i `Maintenance.exe` przekazują duplikatowi wynik właśnie zakończonej operacji.

**Scenariusze na zainstalowanym pakiecie** (`%TEMP%\pf scen ąę …\Programy ść\ProjectFlow AI`):

| Uruchomienie | Start | Wywołujący wraca | Procesy serwera | Zatrzymanie | Osierocone procesy | Dziennik serwera (UTF-8, polskie litery, przyczyna zatrzymania) | Katalog danych zwolniony |
|---|---|---|---|---|---|---|---|
| jak skrót (ShellExecute, bez potoków) | OK | n.d. | 1 | OK | brak | tak | tak |
| PowerShell, wyjście w potoku (`\| Out-Null`) | OK | 27,3 s (gdy launcher kończy pracę) | 1 | OK | brak | tak | tak |
| skrypt z przechwyconym stdout/stderr | OK | 27,4 s (gdy launcher kończy pracę) | 1 | OK | brak | tak | tak |
| pytest (test pakietu, 14 scenariuszy) | OK | tak | — | OK | brak | tak | tak (deinstalacja) |

27 s to pierwszy start z przygotowaniem katalogu danych i kopią automatyczną. Kolejne starty trwają około 1 s.

## Instalator

| Pozycja | Wartość |
|---|---|
| Plik | `dist\ProjectFlowAI-Setup-x64.exe` — lokalnie, **nieopublikowany i niepodpisany** |
| Rozmiar / suma | 38 542 848 B (36 MB) / SHA-256 `dc963aebf88be0c1f9ba5e06564a9415f3770ea259f4af768df6e0b0cf1013aa` (commit `454fde6`), także w [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md) i `dist\SHA256SUMS.txt` |
| Zawartość | CPython 3.12.10 x64 + zależności z locka (bez pytest/pip), `project_flow`, launcher, `Maintenance.exe`, dokumentacja; 14 290 plików |
| Kompilator | Roslyn `/deterministic` (.NET SDK 9.0.318) |
| Budowa | `tools/build_windows.py`; strażnik sekretów, kontrola MAX_PATH, sumy każdego pliku |

**Test zbudowanego pakietu** — `tests/test_windows_installer.py`, środowisko bez Pythona w `PATH`, ścieżki `pf ąę …\Programy ść\ProjectFlow AI` i `Dane Użytkownika`. Wynik: **14 passed** (Windows 11, lokalnie, 18 min).

| # | Scenariusz | Wynik |
|---|---|---|
| 01 | zbyt długa ścieżka programu odrzucona przed zmianą (kod 8) | PASS |
| 02 | instalacja na użytkownika, spacje i polskie litery, wpis „Aplikacje”, dane poza programem | PASS |
| 03 | runtime ładuje moduły wyłącznie z instalacji | PASS |
| 04 | launcher: start, gotowość, tożsamość, pierwszy administrator kodem launchera, logowanie | PASS |
| 05 | kopia i weryfikacja zainstalowanym runtime | PASS |
| 06 | zatrzymanie i restart, dane zachowane | PASS |
| 06b | demonstracja dla kierownictwa z launchera: 9 kont przez formularz; LOCAL bez panelu kont | PASS |
| 07 | zablokowane pliki: aktualizacja odmówiona (kod 4), stara wersja nienaruszona | PASS |
| 08 | przerwana instalacja: stara wersja działa | PASS |
| 09 | aktualizacja przy działającej aplikacji: zatrzymanie tokenem, PRE_UPGRADE, poprzednia wersja zachowana; konta DEMO po aktualizacji | PASS |
| 10 | wycofanie: poprzedni program + dane PRE_UPGRADE | PASS |
| 11 | starszy program na nowszych danych odrzucony (kod 3) | PASS |
| 12 | deinstalacja zachowuje dane, ponowna instalacja je podejmuje | PASS |
| 13 | deinstalacja z jawnym usunięciem danych | PASS |

## Wydajność (SLA)

`tools/bench_http.py` na prawdziwym serwerze, pulpit kierownika, mediana / p95 / maks. w ms ([docs/PERFORMANCE.md](docs/PERFORMANCE.md)):

| Zadania | Użytkownicy | równolegle | w trakcie importów | w trakcie kopii |
|---:|---:|---:|---:|---:|
| 2008 | 4 | **183 / 218 / 220** | **159 / 235 / 243** | 62 / 66 / 66 |
| 2008 | 8 | 358 / 375 / 379 | 169 / 282 / 282 | 63 / 70 / 81 |
| 5008 | 4 | 394 / 418 / 425 | 420 / 517 / 679 | 133 / 144 / 146 |
| 5008 | 8 | 737 / 769 / 772 | 447 / 624 / 646 | 118 / 124 / 125 |

**SLA (p95 < 500 ms, 4 użytkowników, ~2000 zadań): spełnione**, także w trakcie importów i kopii. Większe obciążenia zmierzono bez gwarancji. Przy 5000 zadań w trakcie importów (p95 517 ms) oraz przy 8 użytkownikach i 5000 zadań (p95 769 ms) próg 500 ms jest przekroczony.

## Wyniki testów

| Zestaw | Środowisko | Wynik |
|---|---|---|
| Pełna regresja `python -X warn_default_encoding -m pytest -q` | Windows 11, lokalnie, kod kandydata | **763 passed, 22 skipped** — pominięte: 5 testów live (bramki), 3 przeglądarkowe (bez `PF_BROWSER_TESTS=1`), 14 testów pakietu (bez `PF_INSTALLER_TESTS=1`) |
| Przeglądarka rzeczywista (`PF_BROWSER_TESTS=1`) | Windows 11, Chrome | **3 passed** (pulpity UAT; logowanie każdego konta obu demonstracji) |
| Zbudowany pakiet (`PF_INSTALLER_TESTS=1`) | Windows 11, lokalnie | **14 passed** — szczegóły w sekcji „Instalator”; powtórzone na pakiecie finalnym `dc963aeb…`: w toku przy publikacji (01–07 PASS) |
| Scenariusze launchera | Windows 11, pakiet zainstalowany | 3 × PASS |
| Demonstracje: DEMO, DEMO-D ×3, DEMO-E, DEMO-F, CLI | Windows 11 | raporty odtwarzalne, bez różnic względem `docs/examples` |
| UAT | `tests/test_uat.py` w regresji | PASS |
| `pip check` | `.venv` z locka | bez błędów |
| Benchmarki | `tools/bench_http.py` | SLA spełnione (sekcja „Wydajność”) |
| GitHub Actions | Linux (z przeglądarką), Windows (z budową i testem pakietu) | w toku (PR kandydata) |

## Błędy wykryte i naprawione w trakcie sprintu

| Błąd | Jak wykryty | Naprawa |
|---|---|---|
| Logowanie DEMO niemożliwe po drugim uruchomieniu na zajętym porcie | zgłoszenie PO, odtworzenie | wolny port, adres po wyborze portu, panel kont DEMO (`9cef2d3`) |
| Login skopiowany z konsoli (spacje, wielka litera) odrzucany | analiza ścieżki logowania | normalizacja loginu (`9cef2d3`) |
| Launcher: wywołujący z przechwyconym wyjściem czekał na aplikację | test zbudowanego instalatora, krok 04 | `CreateProcessW` z listą uchwytów (`58c51dd`) |
| Deinstalacja z katalogu pod `%TEMP%`: kod 2, „odmowa dostępu do Maintenance.exe” | test pakietu, sprzątanie | rozpoznanie kopii tymczasowej po argumencie, odsunięcie działającego obrazu, wpis w rejestrze usuwany po plikach (`58c51dd`) |
| Wycofanie aktualizacji blokowane przez działający `Maintenance.exe` w katalogu programu | przegląd kodu po powyższym | to samo odsunięcie obrazu przed zamianą katalogów, przywrócenie przy błędzie (`58c51dd`) |
| `PYTHONUTF8`/`PYTHONIOENCODING` ignorowane pod `-I` (dziennik w CP1250) | dziennik serwera z testu | `-X utf8` (`58c51dd`) |
| Pierwszy start z instalatora nigdy „gotowy” (`/healthz` przekierowane na `/setup`) | pierwszy test pakietu | wyjątek dla `/healthz` i `/__ops/` (`7ccee42`) |
| Ścieżka programu przekraczająca MAX_PATH | test w głębokim katalogu | budżet długości ścieżki, kod 8 (`7ccee42`) |
| Niestabilny test przeglądarkowy w CI Linux | przebieg `push` PR #33 | 45 s, ponowienie, stderr (`68cea5e`) |
| Test pakietu: pusty `CookieJar` zastępowany nowym (`jar or ...`), ciasteczko CSRF logowania gubione → 403 | krok 04 po naprawie przecieku | `jar if jar is not None` w pomocniku testu (`a875b63`); aplikacja działała poprawnie |
| Demonstracja z launchera odrzucała własny katalog (launcher zakłada dziennik konsoli przed serwerem) | krok 06b | katalog z samymi dziennikami launchera traktowany jako pusty; każdy inny plik nadal blokuje (`a875b63`) |
| `--stop` zgłaszał „nie działa” po zatrzymaniu serwera przez podwójnie uruchomiony launcher | kroki 06/06b/09, migawki procesów | jedna operacja naraz, idempotentny `--stop`, wynik współdzielony w instalatorze i `Maintenance.exe` (`a875b63`) |

## Czego nie potwierdzono (ograniczenia)

- **Czysta maszyna Windows:**
  - pakiet testowano na komputerze programisty (środowisko bez Pythona w `PATH`, runtime izolowany `-I` i `._pth`, test 03) oraz w kroku CI Windows;
  - nie testowano na fabrycznie czystym Windows 10/11 ani na komputerze z politykami firmy (AppLocker, EDR firmowy).
- **Podpis cyfrowy:** brak. Skutków (SmartScreen, podwójne uruchamianie przez oprogramowanie ochronne) nie sprawdzono z podpisanym pakietem.
- **Produkt ochronny:** nie ustalono, który produkt uruchamia program drugi raz. Kod jest odporny, ale zachowanie pozostaje cechą tego środowiska.
- **Brak miejsca na dysku:** kontrola w kodzie (przed jakąkolwiek zmianą), bez testu na rzeczywiście zapełnionym dysku.
- **Launcher z interfejsem:** przyciski okna (Uruchom, Zatrzymaj, Demonstracja, Drugi administrator) nie są klikane automatycznie. Korzystają z tych samych metod (`Instance.Start/Stop`, `RunPython`) co sprawdzony tryb bez interfejsu. Przywrócenie okna przy drugim uruchomieniu sprawdzono tylko w kompilacji.
- **Przeglądarki:** Chrome (lokalnie i CI Linux). Edge, Firefox i Safari nie były testowane osobno.
- **Integracje live:** M365, SharePoint, skrzynka, SMB, płatne AI nie były uruchamiane; brak wysyłki poczty.
- **Tryb COMPANY:** zablokowany.
- **CI:** wynik kroku instalatora w GitHub Actions — w toku (PR kandydata).

## Decyzje wymagane przed pilotażem

| # | Decyzja | Kto | Rekomendacja |
|---|---|---|---|
| 1 | Podpis instalatora certyfikatem firmy (Authenticode + znacznik czasu) albo dystrybucja z weryfikacją SHA-256 innym kanałem | IT | podpisać przed pilotażem; bez podpisu SmartScreen ostrzega |
| 2 | Stanowisko pilotażowe (Windows 10/11 x64, dysk lokalny), wyjątki antywirusa/EDR, katalog danych | IT | jedno stanowisko kierownika, LOCAL na 127.0.0.1 |
| 3 | Nośnik, szyfrowanie i retencja kopii (PF-012) | IT | kopia automatyczna co 24 h + kopia na zaszyfrowany nośnik raz w tygodniu |
| 4 | Projekt i uczestnicy pilotażu, start shadow | PO | według [PILOT_PLAN_V2.md](PILOT_PLAN_V2.md) |
| 5 | Drugi niezależny administrator (tryb ENFORCED) przed nadaniem ról | PO + IT | wymagane |
| 6 | Polityka dostępu awaryjnego 8 h / maks. 24 h z przeglądem po fakcie — akceptacja i właściciel | PO + IT | przyjąć |
| 7 | Pola współdzielone kart urządzeń (PF-006) | PO | zatwierdzić listę z Polityk dostępu |
| 8 | SLA czasu odpowiedzi (PF-008) | PO | p95 < 500 ms dla 4 użytkowników przy ~2000 zadań (spełnione w pomiarze) |
| 9 | Progi aktualności biznesowej i dni robocze (PF-013) | PO + właściciele danych | ustawić w Ustawieniach organizacji |
| 10 | Integracje: SharePoint `Sites.Selected`, Graph `Mail.Read` z RBAC (bez `Mail.Send`), AI — zakres danych, koszty, zgody; `authserv-id` (PF-003) | PO + IT | start pilotażu bez integracji live; włączać pojedynczo po atestacji ([docs/IT_INTEGRATIONS.md](docs/IT_INTEGRATIONS.md)) |
| 11 | Scalenie do `main`, tag i wydanie | PO | według [docs/MERGE_PLAN.md](docs/MERGE_PLAN.md) — jeden merge commit kandydata, bez squash |

## Jak uruchomić

**Instalator (bez Pythona i Gita):**
1. Zbuduj pakiet: `.\.venv\Scripts\python.exe tools\build_windows.py` → `dist\ProjectFlowAI-Setup-x64.exe`. Pakiet nie jest publikowany ani podpisany.
2. Porównaj SHA-256 (`Get-FileHash`) z [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md).
3. Uruchom instalator, potem skrót **ProjectFlow AI** → **Uruchom**.
4. Demonstracja: launcher → Więcej → **Demonstracja dla kierownictwa**. Konta są na stronie logowania.

**Z kodu źródłowego:**
- DEMO: `start_demo.bat` albo `.\start_demo.ps1`; konta są na stronie logowania pod wypisanym adresem;
- LOCAL: `.\start_local.ps1`;
- testy: `.\.venv\Scripts\python.exe -m pytest -q`;
- przeglądarka: `$env:PF_BROWSER_TESTS='1'`;
- pakiet: [docs/PACKAGING.md](docs/PACKAGING.md).

Instrukcje: [docs/INSTALL.md](docs/INSTALL.md), [docs/UPGRADE.md](docs/UPGRADE.md), [docs/ADMIN_GUIDE.md](docs/ADMIN_GUIDE.md), [docs/USER_GUIDE.md](docs/USER_GUIDE.md), [docs/MANAGEMENT_DEMO.md](docs/MANAGEMENT_DEMO.md), [docs/DEMO_ACCOUNTS.md](docs/DEMO_ACCOUNTS.md).

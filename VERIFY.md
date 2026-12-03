# Raport weryfikacyjny

## 2026-12-03 — Product Experience Rebuild, bramka 1: logowanie, instalator, launcher (`feature/product-experience-rebuild`)

| Obszar | Test | Wynik |
|---|---|---|
| Logowanie — odtworzenie zgłoszenia PO | rzeczywista przeglądarka (jeden profil), DEMO-F, scenariusze R1–R7 na kodzie przed i po `9db5a7b` ([docs/PRODUCT_EXPERIENCE_GATE1.md](docs/PRODUCT_EXPERIENCE_GATE1.md) §2) | przed: R1 (dwie karty) i R4 → „Sesja formularza wygasła”, R3 (druga instancja) wylogowuje pierwszą; po: wszystkie zalogowane; 9/9 kont po kolei przed i po |
| Logowanie — testy | `tests/test_login_isolation.py` (11) w regresji; `PF_BROWSER_TESTS=1 tests/test_browser_smoke.py` | regresja PASS; przeglądarka **5 passed** (w tym `test_gate1_login_with_several_tabs_and_instances_in_one_browser`) |
| Regresja | Windows `python -X warn_default_encoding -m pytest -q` na drzewie = kod `012fc2d` i ponownie na drzewie końcowym (z poprawką testu okien i sterownika) | **957 passed, 28 skipped** oba razy (5 live, przeglądarkowe i pakietowe bramkowane) |
| DEMO z README | `python -m project_flow.demo` | kod 0, bez zmian w plikach śledzonych |
| Pakiet testowy | `dist\gate1\ProjectFlowAI-Setup-x64.exe` 0.4.0-dev.gate1 z `012fc2d` (`dirty_sources: false`, Roslyn, niepodpisany), SHA-256 `2116b0a608b5f28a57e8d8ce7f9a85a4cfc8b896abb6754e5f5f7fc8aacf85f3`; `dist-next\` 9.9.9-upgrade-test z tego samego commita | zbudowane (31 s każdy) |
| Testy pakietu | `PF_INSTALLER_TESTS=1 PF_INSTALLER_GUI=1`: `test_windows_installer` (14, → 9.9.9), `test_windows_upgrade_previous` (2: 0.2.0-beta.1 → pakiet z migracją i wycofaniem; okno launchera), `test_windows_upgrade_candidate` (0.3.0-beta.2 → pakiet, wycofanie do kopii tej aktualizacji) | **17 passed** (przebieg 45 min 39 s) |
| Rzeczywiste okna | `tests/test_windows_wizard_gui.py` na tym samym pakiecie | przebieg 1: failed (asercja testu: `/` → 303 `/admin` dla administratora bez projektów to poprawne zachowanie); przebieg 2: failed (sterownik: `powershell.exe -File … -Exe -` kończy się kodem 5 bez komunikatu); po poprawce testu i `tools/windows_ui.ps1`: **1 passed** (3 min 4 s) |
| Przebiegi dowodowe (zrzuty raportu) | instalacja 100% i 125% (z odrzuceniem zbyt długiej ścieżki), aktualizacja 0.3.0-beta.2 → 0.4.0-dev.gate1 przy 150%, launcher 200%, okno odinstalowania (Anuluj), wycofanie; katalogi testowe w `C:\Users\Public` | wszystkie kroki OK: start po instalacji 65/66 s, odinstalowanie 58 s, program i rejestr usunięte, dane zachowane; aktualizacja z kopią PRE_UPGRADE i zachowaną poprzednią wersją; wycofanie → 0.3.0-beta.2 |
| Poprawka znaleziona na zrzucie | strona „Aktualizacja zakończona” przy 150% miała pasek przewijania → okno rośnie do wysokości strony (w granicach ekranu) | potwierdzone zrzutem po poprawce |
| Sprzątanie | rejestr (`HKCU\…\Uninstall\ProjectFlowAI`), `launcher.ini`, procesy, katalogi testowe | brak pozostałości po każdym przebiegu |
| Prywatność zrzutów (repozytorium publiczne) | zrzuty „po” w katalogach poza profilem; nazwa użytkownika na 4 zrzutach „przed” zasłonięta; OCR Windows (×3) wszystkich 33 zrzutów | brak nazwy użytkownika |
| Nie zweryfikowano | rzeczywiste skalowanie Windows 125/150/200% (komputer 96 DPI — emulacja `PROJECTFLOW_UI_SCALE`); pakiet podpisany; odinstalowanie w pierwszych sekundach startu launchera; CI dla tej gałęzi | — |

## 2026-12-03 — Sprint 12: Final Product Polish & Engineering Validation, propozycja 0.3.0-beta.2 (`feature/sprint-12-polish` @ `b23dcbf`)

| Obszar | Test | Wynik |
|---|---|---|
| Audyt i poprawki (61 znalezisk: P0 1, P1 16, P2 34, P3 11) | `test_upgrade_restore_point.py`, `test_sprint12_audit.py`, `test_excel_practice.py`, `test_engineering_scenarios.py`, `test_edge_cases.py` — każdy test najpierw nieudany na stanie wyjściowym ([docs/PRODUCT_POLISH_AUDIT.md](docs/PRODUCT_POLISH_AUDIT.md)) | PASS |
| Regresja | Windows `python -X warn_default_encoding -m pytest -q` @ `5cd30a5` (kod = `b23dcbf`) | **946 passed, 26 skipped** (5 live, 4 przeglądarkowe, 17 pakietowych — bramkowane) |
| Przeglądarka | `PF_BROWSER_TESTS=1 tests/test_browser_smoke.py` @ `b23dcbf` | **4 passed** |
| Macierz przeglądarkowa | 910 widoków: 1920×1080, 1366×768, 1280×720, 1366×768 przy 125% i 150%, tablet, 390 px; oba motywy | 0 błędów JS/CSP, 0 przewijania w poziomie, 0 nakładania |
| Wydajność | `tools/bench_http.py`, 2000 zadań, 4 użytkowników | wszystkie podstawowe strony p95 < 500 ms ([docs/PERFORMANCE.md](docs/PERFORMANCE.md)) |
| `pip check`, DEMO z README | DEMO, DEMO-D (×3), DEMO-E, DEMO-F | bez błędów, kod 0 |
| Pakiet — pierwszy build | `dist\0.3.0-beta.2\` z `820c331`, SHA-256 `9d7864ea…cb6c9e` | **15 passed, 2 failed** — wykryta regresja M-09: przerwanego wycofania 0.2.0-beta.1 ← 0.3.0-beta.2 nie dało się dokończyć (`rollback-prepare`: „Brak kopii PRE_UPGRADE wskazanej w zleceniu”, nic nie zmieniono); drugi błąd (okno launchera, kod 4) był skutkiem pierwszego. Build wycofany |
| Poprawka M-09 | `test_upgrade_restore_point.py::test_a_request_without_a_named_copy_uses_the_restore_point_of_this_upgrade` — nieudany przed, przechodzi po (`5cd30a5`) | PASS |
| Pakiet końcowy | `dist\0.3.0-beta.2\ProjectFlowAI-Setup-x64.exe` z `b23dcbf` (`dirty_sources: false`), SHA-256 `9acdf953066d99498dbf6ff3762d670c9a9c5d673ef7127e37262ea1dc333a98`: `test_windows_installer` (→ 9.9.9 z tego samego commita), `test_windows_upgrade_previous` (0.2.0-beta.1 → 0.3.0-beta.2 z migracją, wycofaniem, dokończeniem przerwanego zlecenia, zatwierdzeniem i odmową starszego programu), okno launchera (`PF_INSTALLER_GUI=1`), nowy `test_windows_upgrade_candidate` (0.3.0-beta.1 → 0.3.0-beta.2: wycofanie przywraca kopię tej aktualizacji mimo późniejszej kopii PRE_UPGRADE) | **17 passed** (41 min 33 s); bez pozostałości po teście |
| Pakiet 0.3.0-beta.1 | `dist\ProjectFlowAI-Setup-x64.exe` | nienadpisany, SHA-256 `eca8178b…a775` |
| CI | GitHub Actions po wypchnięciu `feature/sprint-12-polish` | wynik w szkicu PR Sprintu 12 |

## 2026-12-02 — Ręczne potwierdzenie aktualizacji, 0.3.0-beta.1 (`2fad326`, draft PR #37)

| Obszar | Test | Wynik |
|---|---|---|
| Potwierdzenie, wycofanie, odłożenie; zgodność wersji i schematów; uprawnienia i audyt | `tests/test_upgrade_confirmation.py` | PASS (15) |
| Wycofanie zlecone w Centrum diagnostyki na zbudowanym pakiecie | pierwszy przebieg: odpowiedź po ok. 26 s (Windows wstrzymywał pierwsze uruchomienie świeżo zainstalowanego `Maintenance.exe`; przyczyny po stronie Windows nie ustalono) — naprawione `a22ae7a`: narzędzie startuje w osobnym wątku, nieudany start anuluje zlecenie i jest opisany w panelu | PASS po poprawce |
| Regresja | Windows `python -X warn_default_encoding -m pytest -q` @ `2fad326` | **827 passed, 24 skipped** |
| Przeglądarka | `PF_BROWSER_TESTS=1 tests/test_browser_smoke.py` @ `a22ae7a` | **3 passed** |
| Pakiet końcowy | `dist\ProjectFlowAI-Setup-x64.exe` z `a22ae7a`, SHA-256 `eca8178ba8a6ff061d3edf9bc662e15a96a2c6120123116ec62d047b666aa775`: `test_windows_installer` (→ 9.9.9-upgrade-test) i pełny scenariusz `test_windows_upgrade_previous` (0.2.0-beta.1 → 0.3.0-beta.1) | **15 passed** (35 min); w tym samym przebiegu test okna launchera: 1 failed (wada testu) |
| Okno launchera | `PF_INSTALLER_GUI=1`, ten sam pakiet, test poprawiony w `2fad326` (plik ustawień, który launcher rzeczywiście czyta) | **1 passed** (6 min, uruchomiony osobno) |
| CI | uruchamiane przy wypchnięciu tego commita (kod identyczny z `2fad326`); w chwili zapisu bez wyniku — stan na PR #36 i #37. Poprzednie drzewo kandydata `d0c0b5b` (bez ręcznego potwierdzenia aktualizacji): zielone, runy 46737654208, 46737694248, 46737649924, 46737658039 | w toku |

## 2026-12-01 — Kandydat 0.3.0-beta.1 (`release/v0.3.0-beta.1` @ `d0c0b5b`, draft PR #37)

| Obszar | Test | Wynik |
|---|---|---|
| Poprawki po przeglądzie A–C | `tests/test_manager_stats.py` (terminowość, historia, realizowane/planowane), `tests/test_planning.py` (wariant CPM: ścieżki równoległe, przerwa, wymuszony start i konflikt, kamień milowy, zadanie niezależne, niekompletne dane) | PASS (6 + 18) |
| Regresja | Windows `python -X warn_default_encoding -m pytest -q` @ `d0c0b5b` | **812 passed, 23 skipped** |
| Przeglądarka | `PF_BROWSER_TESTS=1 tests/test_browser_smoke.py` | **3 passed** |
| Pakiet końcowy | `dist\ProjectFlowAI-Setup-x64.exe` z `d0c0b5b`, SHA-256 `16ef7c8d0d8d2c0d8648a20b95a53edefa300eeee2cee60ca91b2ba38383a0a6`: `test_windows_installer` (→ 9.9.9-upgrade-test) + `test_windows_upgrade_previous` (0.2.0-beta.1 z `f571494` → 0.3.0-beta.1: wycofanie przed startem, migracja v12 → v13, odmowa późnego wycofania, kopia PRE_UPGRADE v12 zweryfikowana, odmowa Beta 1 na v13) | **15 passed** (29 min) |
| CI | GitHub Actions dla `d0c0b5b` — runy 46737654208 (`push`, release), 46737694248 (`pull_request`, PR #37), 46737649924 i 46737658039 (`feature/sprint-11`): **wszystkie zielone**. Linux: 811 passed / 24 skipped + przeglądarka 3 passed; Windows: 812 passed / 23 skipped + test pakietu zbudowanego w CI 14 passed (pakiet CI ma własną sumę; test aktualizacji z 0.2.0-beta.1 wymaga pakietu poprzedniego wydania — wykonany lokalnie) | **zielone** |

## 2026-12-01 — Sprint 11: Professional Simplicity & Project Planning (`feature/sprint-11`)

| Obszar | Test | Wynik |
|---|---|---|
| Punkt startowy | CI PR #34/#35 (runy 46677108463, 46677119390): Linux zielony, Windows — 6/14 kroków testu pakietu | naprawione `f0fbcc6` (konsola cp1252 w `ops`, `-X utf8` w instalatorze, porównanie ścieżki) + test regresji z wymuszonym cp1252 |
| Silnik planowania | `tests/test_planning.py` | PASS (12) |
| Widoki Sprintu 11 (ACL, szybkie zadania, statystyki = rekordy, Gantt, mapa, wpływ, pomoc, wyszukiwarka, źródło Harmonogram, migracja v13) | `tests/test_sprint11_web.py` | PASS (21) |
| Ścieżki użytkownika (symulowane) | `tests/test_usability_paths.py` — wszystkie ≤ 3 kliknięć | PASS (3) |
| Przeglądarka rzeczywista | `PF_BROWSER_TESTS=1` — nowe strony, 2 role, laptop/telefon, jasny/ciemny; logowanie kont obu demonstracji | PASS (3) |
| Wydajność | `tools/bench_http.py --page` (2000 zadań × 4 użytkowników) | wszystkie nowe strony p95 < 500 ms (max 350 ms); 5000 zadań: harmonogram podczas importów p95 530 ms — `docs/PERFORMANCE.md` |
| DEMO-F | `test_demo_f`, `test_management_demo`; `docs/examples/DEMO-F.md` (15 kroków) | PASS, odtwarzalne |
| Regresja (pośrednia) | Windows `python -X warn_default_encoding -m pytest -q` | 796 passed, 1 failed (etykieta `IOPoint` — poprawiona), 22 skipped |
| Regresja końcowa | Windows `python -X warn_default_encoding -m pytest -q` @ `1c60419` | **800 passed, 22 skipped**, 0 failed |
| Zbudowany pakiet | `test_windows_installer` (`PF_INSTALLER_TESTS=1`, pakiet bieżący + 9.9.9-upgrade-test) | **14 passed** (19 min) |
| Zbudowany pakiet (końcowy, `28ecdce`) | ten sam test; SHA-256 `e6515baefeba4525f51c525d199bdb14b62232f89d6507054718e986c26e99bb` | **14 passed** (19 min) |
| CI | GitHub Actions run 46711933967 (`push`, `e83e121`): Linux (testy + przeglądarka), Windows (testy + budowa instalatora + test pakietu) | **zielone** — Linux 799/23 + 3, Windows 800/22 + 14 |

## 2026-12-01 — Sprint 10: Deployment, Configuration & Pilot Readiness (`feature/sprint-10`, kandydat `release/v0.2.0-beta.1`)

| Obszar | Test | Wynik |
|---|---|---|
| Punkt startowy | CI PR #33 @ `b1f6f53` (Linux, Windows, przeglądarka) | zielone; niestabilny test przeglądarkowy z przebiegu `push` naprawiony (`68cea5e`) |
| Kanał launchera | `test_runtime_control` (healthz, token zatrzymania, zajęty port, własność runtime.json, kod pierwszego uruchomienia, PRE_UPGRADE, wycofanie, endpointy przed pierwszym administratorem, dziennik konsoli serwera, „Pierwsze kroki”) | PASS (11) |
| Organizacja, słowniki, polityki, diagnostyka | `test_organisation` | PASS (8) |
| Logowanie DEMO (P0) | `test_demo_login` (wszystkie konta przez formularz, role, brak obcych danych, wylogowanie, błędne hasło, zmiana konta, login skopiowany, panel tylko ze zweryfikowanymi kontami, zmienione hasło, restart, nowa sesja, LOCAL bez panelu, zajęty port) + `test_management_demo` (9 kont, po resecie, po aktualizacji) | PASS (6 + 7) |
| Przeglądarka rzeczywista | `test_browser_smoke` z `PF_BROWSER_TESTS=1`: pulpity UAT + logowanie każdego konta obu demonstracji („Wypełnij” → „Zaloguj się” → wyloguj → ponownie, błędne hasło) | PASS (3) |
| DEMO na żywo | dwa `start_demo.ps1` po kolei: druga sesja zajmuje 8766 i mówi o tym; Chrome loguje każde konto obu sesji | PASS |
| Zbudowany pakiet | `test_windows_installer` (`PF_INSTALLER_TESTS=1`, pakiet bieżący + 9.9.9-upgrade-test) | **14 passed** (18 min) |
| Launcher — sposoby uruchomienia | skrót (ShellExecute), PowerShell z potokiem, przechwycone wyjście: start, zatrzymanie, brak osieroconych procesów, dziennik UTF-8 z przyczyną zatrzymania, katalog zwolniony | PASS ×3 |
| Wydajność | `tools/bench_http.py` 2000/5000 zadań × 4/8 użytkowników — `docs/PERFORMANCE.md` | SLA (4 użytkowników, ~2000 zadań) p95 218 ms |
| Demonstracje | DEMO, DEMO-D ×3, DEMO-E (schemat 12/23), DEMO-F | odtwarzalne (bez różnic) |
| Regresja | Windows `python -X warn_default_encoding -m pytest -q` | **763 passed, 22 skipped** (5 live, 3 przeglądarkowe bez `PF_BROWSER_TESTS`, 14 pakietowe bez `PF_INSTALLER_TESTS`); `pip check` bez błędów |
| CI | GitHub Actions Windows (z krokiem instalatora) i Linux (z przeglądarką) | w toku (PR kandydata) |

## 2026-11-30 — Sprint 09: Engineering Workspace & UX (`feature/sprint-09`)

| Obszar | Test | Wynik |
|---|---|---|
| Punkt startowy | CI PR #32 @ `804fc08` (Linux, Windows) | zielone |
| Audyt ergonomii | przeglądarka rzeczywista: 7 ról + administrator, 202 widoki (laptop, 390 px) — `docs/UX_AUDIT.md` | 16 znalezisk |
| Pulpity ról, menu, widoki | `test_workspace` (panele i odnośniki każdej roli, brak martwych odnośników menu, ACL każdej roli na 5 widokach, FAT/SAT, zmiany + znacznik przeglądu, źródła danych, materiały) | PASS (27) |
| Zadania dodatkowe | `test_extra_tasks` (klucz aplikacji, model i pliki bez zmian, ACL, `related`, wersje, historia tylko do dopisywania, HTTP, pulpit, raport, asystent) | PASS (5) |
| Centrum informacji, dostęp awaryjny | `test_information_center` (grupowanie, kategorie, wygasanie przy odczycie i w utrzymaniu, SUPERSEDED, wnioski o dostęp dla administratorów) | PASS (5) |
| Kreator projektu | `test_project_wizard` (szablony, szkic i wznowienie, walidacja, utworzenie istniejącym API, odmowa samonadania, CSRF, tylko administrator) | PASS (4) |
| Excel Connect — tryb prosty | `test_connect_simple` (6 skoroszytów UAT dokładnie, nagłówki EN, niejednoznaczność, HTTP: potwierdzenie, lista pól, operator danych, plik bez zmian) | PASS (9) |
| Asystent | `test_copilot_practical` (urządzenia bez sygnałów w zakresie roli, FAT/SAT, PLC, materiały, tydzień, dokumentacja od wczoraj, akcje kontekstowe) + `test_copilot_consistency` (A06) | PASS |
| DEMO-F | `test_demo_f` (11 kroków, odtwarzalność, brak haseł w raporcie); `python -m project_flow.demo_f` ×2 → identyczny raport | PASS |
| Przeglądarka rzeczywista | `tools/browser_smoke.py`: 728 widoków (4 rozdzielczości × 2 motywy), 0 błędów JS/CSP, 0 przepełnień, fokus widoczny; `test_browser_smoke` (`PF_BROWSER_TESTS=1`) | PASS |
| Wydajność | `tools/bench_http.py --tasks 2000` Alpha 2 vs Sprint 09 (ten sam komputer) — `docs/PERFORMANCE.md` | poniżej 500 ms p95 |
| Demonstracje | DEMO, DEMO-D ×3, DEMO-E (schemat 12/22), DEMO-F | odtwarzalne |
| Regresja | Windows `python -X warn_default_encoding -m pytest -q` | **730 passed, 6 skipped (5 testów live + test przeglądarkowy pominięty bez PF_BROWSER_TESTS=1; z nim: 1 passed); pip check bez błędów** |

## 2026-11-30 — Alpha 2 final hardening (`fix/alpha2-final-hardening`)

| Obszar | Test | Wynik |
|---|---|---|
| A01 rozdział obowiązków | `test_duty_separation` (HTTP: figurant, przejęcie przez reset, samozatwierdzenie, administrator-figurant, samonadania, dostęp awaryjny z konsoli, dezaktywacja nie przywraca BOOTSTRAP) | PASS |
| A02 statusy | `test_status_chronology` (dwa połączenia, bariera w pobieraniu) | PASS |
| A03 zatwierdzanie importu | `test_import_commit_race` (drugie połączenie w trakcie parsowania, B→C→B, drugi podgląd, ustawienia, restart) | PASS |
| A04 parser | `test_sender_trust_parser` (11 przypadków odrzucenia + kontrakt) | PASS |
| A05 kopie | `test_backup_consistency` (treść baz, kopie podczas importów odtworzone, konfiguracja, odtworzenie + restart HTTP) | PASS |
| A06 karty | `test_card_relation_fields`, `test_copilot_consistency` | PASS |
| Demonstracje | core CLI, DEMO, DEMO-D ×3, DEMO-E (schemat kontroli 21) | odtwarzalne |
| Świeża instalacja LOCAL | czysty checkout: init → kreator → BOOTSTRAP → konsola → ENFORCED → backup/verify/diagnose | OK |
| Regresja | Windows `python -X warn_default_encoding -m pytest -q` | **670 passed, 5 skipped** |

## 2026-11-30 — Audit hardening: 13 znalezisk audytu Codex (`fix/audit-hardening`)

| Obszar | Test | Wynik |
|---|---|---|
| Odtworzenie | każdy błąd na audytowanym `5a241cb` (worktree): PF-001 5/7, PF-002 komórki dla ADMIN, PF-003 3× VERIFIED, PF-004 NEW zamiast SUPERSEDED, PF-005 nieweryfikowalny ZIP, PF-006 4/4, PF-007 brak wyłączności, PF-008 4/4, PF-009 1/1, PF-010 0 wiadomości, PF-012 12/14, PF-013 6/6 | błędy potwierdzone |
| ACL działów i pól | `test_purchasing_acl` (HTTP na dwóch działach, nieingerencja, Copilot, odebranie roli), `test_device_cards_acl` (UAT ZK-L3, proweniencja, konflikt źródeł) | PASS |
| Administrator a treść | `test_admin_content_isolation` (kroki kreatora, wznowienie z hashem, samonadanie, odwołanie po podglądzie, transakcja) | PASS |
| Chronologia | `test_import_chronology` (dwa połączenia SQLite, bariera po parsowaniu, spóźniony błąd/sukces, B→C→B, źródło monitorowane) | PASS |
| Kopie | `test_backup_integrity`, `test_backup_verification` (limity, duplikaty, schemat manifestu, miejsce, pamięć < 16 MiB dla 48 MiB) | PASS |
| Wyłączność LOCAL | `test_home_lock` (prawdziwe procesy, zabity proces, przejęcie dziennika) | PASS |
| Poczta | `test_sender_trust` (15 przypadków kontraktu, brak szkicu, podstawa w sprawie), `test_mail_sync_batches` (25 stron, awaria, powtórzenie, wygasły checkpoint) | PASS |
| Wydajność | `test_performance_paths` + `tools/bench_http.py` (`docs/PERFORMANCE.md`) | 4 użytk. 1523 → 149 ms |
| Aktualność | `test_business_freshness` | PASS |
| Przeglądarka | Chromium, DEMO-D, kreator 3–10 @ 320/390/535 px | scrollWidth = clientWidth |
| Demonstracje | core CLI, DEMO, DEMO-D (scenariusz, e2e, harmonogram), DEMO-E — dwa przebiegi identyczne | PASS |
| Regresja | Windows `python -X warn_default_encoding -m pytest -q` | **624 passed, 5 skipped** |

## 2026-11-30 — Sprint 08 kontynuacja / ETAP C: UAT (`feature/uat`)

| Obszar | Test | Wynik |
|---|---|---|
| Przygotowanie (administrator) | kreator pierwszego uruchomienia, 7 kont, projekt, role, 6 źródeł przez kreator importu (10 kroków), 3 relacje, odświeżenie — wyłącznie formularze | PASS |
| Role | kierownik (widoki, asystent), elektryk (rewizja B), automatyk (potwierdzenie przekazania w Centrum zatwierdzania), AKPiA (aparatura i sygnały), zakupy (przesunięcie dostawy), montaż (zagrożenie), rozruch (testy FAT/SAT na kartach), kierownik (wiadomość, szkic, zatwierdzenie bez wysyłki) | PASS (22 kroki, `UAT.md`) |
| Izolacja | administracja, Integration Center, poczta, cudzy projekt → 403 | PASS |
| Przeglądarka | prawdziwy serwer LOCAL: 4 role + kreator; znalezisko UAT-2 (przewijanie poziome na stronie Operacje) poprawione i sprawdzone | PASS |
| Regresja | `python -X warn_default_encoding -m pytest -q` | **536 passed, 5 skipped** |

## 2026-11-29 — Sprint 08 kontynuacja / ETAP B-H: DEMO-E (`feature/demo-e`)

| Krok | Wynik w raporcie `docs/examples/DEMO-E-pilot.md` | Status |
|---|---|---|
| Pilotaż 1–3 | LOCAL, kreator zamknięty; DEMO-D z czterema skoroszytami; lista I/O z zatwierdzonego folderu, dokumentacja z SharePoint (poświadczenia poprawne, dostęp do źródła zweryfikowany), odczyty UNCHANGED | PASS |
| Pilotaż 4–6 | harmonogram OK; zmiana dostawy → montaż AT_RISK; asystent: model (symulator Anthropic), fakt zweryfikowany + wniosek oznaczony, niepewność i brakujące dane | PASS |
| Pilotaż 7–10 | wiadomość Graph → DEMO-D AUTO, nadawca VERIFIED; szkic CLIENT_REPLY → APPROVED; 0 wysłanych, `send_enabled: false`, Graph tylko GET, 0 zapytań wysyłki | PASS |
| Pilotaż 11–12 | kopia 12 plików; po restarcie odświeżenie OK i 0 nowych wiadomości; po odtworzeniu stan równy kopii, konto utworzone po kopii nie istnieje, 1 sesja unieważniona | PASS |
| Negatywne 1–4 | odmowa dostępu SharePoint → FAILED (ACCESS_DENIED), Integration Center „brak uprawnień”, model PARTIAL; AI wyłączone i budżet → oznaczony tryb awaryjny; nieautoryzowany nadawca → UNAUTHORIZED_SENDER, brak szkicu | PASS |
| Negatywne 5–8 | rewizja C → DOCUMENT_REVISION_APPROVED; porzucony przebieg → ABANDONED, kolejny OK; nieaktualna blokada zignorowana, druga instancja odrzucona; przerwane odtwarzanie dokończone przy starcie, stan zgodny z kopią | PASS |
| Odtwarzalność | dwa przebiegi → identyczny raport; krok CI `git diff --exit-code` | PASS |
| Regresja | `python -X warn_default_encoding -m pytest -q` | **528 passed, 5 skipped** |

## 2026-11-29 — Sprint 08 kontynuacja / ETAP B-G: Integration Center (`feature/integration-center`)

| Obszar | Test | Wynik |
|---|---|---|
| Dostęp | 403 dla kierownika projektu; administrator — 10 sekcji w stałej kolejności | PASS |
| Stany świeżej instalacji | AI tryb lokalny, SharePoint i foldery nieskonfigurowane, poczta wyłączona, harmonogram i automatyzacje wstrzymane, kopie niedostępne w DEMO; żadnej „połączonej” | PASS |
| Stany po konfiguracji | AI po teście → połączona; zmiana modelu → gotowa do testu; token Graph → poświadczenia poprawne; poczta syntetyczna → syntetyczna | PASS |
| Błąd źródła | usunięty plik źródła → Excel „błąd”, wiersz źródła w tabeli | PASS |
| Akcje | każdy oferowany odnośnik → 200 dla administratora; Centrum korespondencji bez uprawnień → oznaczone jako niedostępne z powodem | PASS |
| Wizualnie | 1366×900 i 375×812 bez przewijania poziomego | PASS |
| Regresja | `python -X warn_default_encoding -m pytest -q` | **526 passed, 5 skipped** |

## 2026-11-29 — Sprint 08 kontynuacja / ETAP B-F: ProjectFlow Operations (`feature/operations`)

| Obszar | Test | Wynik |
|---|---|---|
| Konfiguracja | domyślna LOCAL/127.0.0.1; odrzucone: PRODUCTION, adres sieciowy, DEMO w konfiguracji, klucz-sekret (zagnieżdżony), port, typy | PASS |
| Start | nowy katalog → bazy w oczekiwanych wersjach, bez kopii; stara baza kontrolna (v1) → kopia PRE_MIGRATION i migracja; baza nowsza niż kod → start wstrzymany | PASS |
| Pierwszy administrator | słabe hasło odrzucone; dwa równoczesne wątki → dokładnie jeden administrator; organizacja i audyt | PASS |
| Kopia i odtwarzanie | zawartość archiwum (obie bazy, konfiguracja, plik źródłowy, manifest); weryfikacja; zmiany po kopii cofnięte; plik źródłowy przywrócony; kopia PRE_RESTORE; sesje (także te z kopii) unieważnione; audyt | PASS |
| Przerwane odtwarzanie | przerwanie po przeniesieniu `data`, `projects`, `config.json` (3 przypadki) → następny start dokańcza; stan w całości z kopii; diagnostyka sygnalizuje przerwanie | PASS |
| Archiwa niebezpieczne | zmieniony plik (SHA-256), zip slip (`../`), schemat nowszy, nie-ZIP → odrzucone | PASS |
| Blokada i sekrety | odtwarzanie przy działającej aplikacji odrzucone; druga instancja odrzucona; konfiguracja z kluczem API blokuje kopię | PASS |
| Retencja | kopie: `keep` najnowszych; dzienniki operacyjne starsze niż limit usunięte, audyt nienaruszony | PASS |
| Dziennik | rotacja przy limicie rozmiaru, liczba plików ograniczona | PASS |
| UI i CLI | kreator: przekierowanie, zły kod 403, 5 prób → 429, poprawny kod → administrator, kreator zamknięty; „Operacje”: tryb, diagnostyka, kopia z CSRF; CLI `diagnose`, `backup`, `restore` z błędem → kod 2 | PASS |
| Start rzeczywisty | `python -m project_flow.web --local --home <tmp>`: `/` → 303 `/setup`; druga instancja odrzucona | PASS |
| Regresja | `python -X warn_default_encoding -m pytest -q` | **522 passed, 5 skipped** |

## 2026-11-29 — Sprint 08 kontynuacja / ETAP B-E: Live Mail Center (`feature/live-mail`)

| Obszar | Test | Wynik |
|---|---|---|
| Synchronizacja delta | 2 strony (nextLink → deltaLink), kursor zapisany; kolejna synchronizacja: nowa + ponownie dostarczona (ten sam Internet-Message-ID) → 1 nowa, 1 duplikat; wątek po conversationId; tylko GET; nagłówki ImmutableId i treść tekstowa; brak zapytań o załączniki i wysyłkę | PASS |
| Awarie | wygasły kursor (410) → pełna resynchronizacja bez duplikatów; 403 → FAILED, kursor bez zmian; nextLink spoza Graph → odrzucony, nic nie zapisano | PASS |
| Zaufanie nadawcy | DMARC pass → szkic dozwolony; DMARC fail (podszycie pod autoryzowany adres) → szkic i potwierdzenie zablokowane; brak wyników → szkic zablokowany do ręcznego potwierdzenia (audyt) | PASS |
| Izolacja | wiadomość DEMO-A niewidoczna dla kierownika DEMO-C | PASS |
| AI | domyślnie regułowe (dane kontaktowe ukryte); polityka INTERNAL → treść CONFIDENTIAL nie trafia do modelu; CONFIDENTIAL + AI_EXTERNAL → streszczenie modelu oznaczone, maskowanie w żądaniu, klasy w rejestrze; niepoprawna intencja → regułowe | PASS |
| Retencja | treść i streszczenie usunięte po okresie, metadane zostają, zdarzenia BODY_PURGED, streszczenie po retencji odmówione | PASS |
| Polityka edycji | nowe dane kontaktowe, tytuł wewnętrznego zadania, zmiana odbiorców → odrzucone; uprzejma zmiana brzmienia → nowa wersja | PASS |
| Harmonogram i UI | zadanie MAIL_SYNC → OK; konfiguracja poczty: 403 dla kierownika, CSRF, walidacja skrzynki, „Synchronizuj teraz”; strona wiadomości z odznaką zaufania, bez przycisku wysyłki | PASS |
| Brak wysyłki | brak importów SMTP/IMAP/socket, brak sendMail/createReply/attachments/Mail.ReadWrite w kodzie; test-strażnik tras bez „send” | PASS |
| Regresja | `python -X warn_default_encoding -m pytest -q` | **507 passed, 5 skipped** |

## 2026-11-29 — Sprint 08 kontynuacja / ETAP A2: utwardzenie źródeł i bramki testów (`fix/sources-hardening`)

| ID | Odtworzenie na kodzie bazowym | Test po poprawce | Wynik |
|---|---|---|---|
| L05 | metadane 5 MB, treść 12 MB → całe 12 MB pobrane, potem odrzucenie | strumień bez końca przerwany tuż po limicie; `Content-Length` 50 MB odrzucony przed odczytem; drugie przekierowanie odrzucone; limit czasu | PASS |
| L06 | sam token → `CONNECTED` | token → „poświadczenia poprawne”; weryfikacja witryna → biblioteka → plik; odmowa na każdym poziomie; zmiana pliku unieważnia weryfikację; UI z CSRF | PASS |
| L07 | `Retry-After` jako data HTTP → `None` | sekundy i data HTTP; `next_retry_at` trwałe; brak odpytywania przed terminem (zegar rzeczywisty, nie biznesowy); `Retry-After` > okno odroczenia → błąd | PASS |
| L08 | — | rotacja sekretu Graph → „gotowa do testu”; brak sekretu w bazie | PASS |
| L09 | zmiana lokalizacji źródła głównego zablokowana | harmonogram z folderu sieciowego: tożsamość bez zmian, `UNCHANGED` bez nowych snapshotów i zdarzeń, zmiana statusu → nowe zdarzenia, brak pliku → błąd pod tą samą tożsamością, model niepełny; z SharePoint; kontrakt arkusza Tasks (`MISSING_SHEET`); ścieżka-tożsamość nie do zmiany formularzem | PASS |
| L10 | — | 5 testów `live` pomijanych bez autoryzacji (`-rs` pokazuje brakującą konfigurację) | PASS |
| Regresja | — | Windows: **497 passed, 5 skipped** | PASS |

## 2026-11-29 — Sprint 08 kontynuacja / ETAP A1: utwardzenie AI (`fix/ai-hardening`)

| ID | Odtworzenie na kodzie bazowym | Test po poprawce | Wynik |
|---|---|---|---|
| L01 | 2 równoczesne zapytania, budżet na 1 → `['OK', 'OK']` | dwa połączenia + bariera → `['BUDGET_EXCEEDED', 'OK']`; rozliczenie do rzeczywistego zużycia; nieznany wynik liczony; porzucona rezerwacja odzyskana jako UNKNOWN | PASS |
| L02 | — (brak zegara rozliczeniowego) | limit użytkownika i globalny; nowy miesiąc zegara rozliczeniowego zeruje użycie mimo zamrożonego zegara demo; limit kosztów bez taryfy → `TARIFF_MISSING`; z taryfą → `COST_LIMIT_EXCEEDED` | PASS |
| L03 | `owner` w danych dla modelu → `True` | domyślnie brak wysyłki; polityka bez uprawnienia → brak; tylko pola z listy i klasy ≤ limit; PUBLIC blokuje pytanie; tekst z e-mailem/telefonem/IBAN wstrzymany; podgląd zakresu tylko dla pytającego, bez wartości | PASS |
| L04 | fałszywy status z poprawnym ID dowodu przyjęty | 6 błędnych odpowiedzi z poprawnymi ID → oznaczony tryb awaryjny; fakty i wnioski rozdzielone, niepewność i brakujące dane w notatkach | PASS |
| L08 | po rotacji klucza → `CONNECTED` | rotacja w tym samym magazynie → `READY_TO_TEST`; klucz ani odcisk z wartością nie trafia do bazy | PASS |
| Regresja | — | `python -X warn_default_encoding -m pytest -q` | **486 passed** |

## 2026-11-29 — Sprint 08 / ETAP D: źródła Excel na żywo (`feature/live-sources`)

| Obszar | Test | Wynik |
|---|---|---|
| Zatwierdzone foldery | odrzucone: względne, `..`, katalog główny, Windows/System32, folder profili i cały profil, dane aplikacji, nieistniejący, UNC bez udziału; tylko administrator; duplikat; audyt | PASS |
| Ścieżki | ucieczka `..`, dowiązanie (gdy możliwe), wyłączony folder → `PATH_REJECTED` | PASS |
| Identyczny odczyt | ta sama treść z innej lokalizacji → `UNCHANGED`, bez snapshotu; zmiana komórki → nowy snapshot | PASS |
| Blokada Excela | plik `~$` + odczyt możliwy → odczyt z adnotacją; zablokowany → 2× odroczenie, 3. próba → błąd źródła; bez pliku blokady → `ACCESS_DENIED` | PASS |
| Zapis w toku / plik przerwany | plik zmieniający się podczas odczytu → odroczenie, po 31 min błąd; połowa pliku → `SOURCE_INCOMPLETE`; ręczne odświeżenie tuż po zapisie pliku działa (test Connect) | PASS |
| Struktura | zmieniona nazwa kolumny → `STRUCTURE_CHANGED` z podpowiedzią, mapowanie bez zmian; zmieniony arkusz | PASS |
| Rozmiar / brak pliku / brak sieci | > 5 MB → `SOURCE_TOO_LARGE`; brak pliku; brak udziału → `NETWORK_UNAVAILABLE`, model niepełny | PASS |
| SharePoint (makieta Graph) | token client credentials, tylko GET, brak tokenu na hoście pobierania, brak sekretu/tokenu w bazach; niepełne pobranie, zły hash, zmiana eTag, 429, 403, 404, obce przekierowanie, http, brak sieci, za duży plik bez pobierania | PASS |
| QuickXorHash | zgodność z definicją bitową (8 rozmiarów), pusty plik | PASS |
| Stany Graph | nieskonfigurowana → wyłączona → gotowa do testu → brak uprawnień / połączona; zmiana aplikacji wymaga testu; tylko administrator | PASS |
| UI | Lokalizacje źródeł i formularz źródła: administrator, CSRF, walidacja, odświeżenie; desktop + 375×812 | PASS |
| Tylko odczyt | brak operacji zapisu plików i metod PUT/PATCH/DELETE w adapterach | PASS |
| Regresja | `python -X warn_default_encoding -m pytest -q` | **468 passed** |

## 2026-11-29 — Sprint 08 / ETAP C: dostawcy AI (`feature/ai-providers`)

| Obszar | Test | Wynik |
|---|---|---|
| Kontrakt | trzy adaptery przez mock transport: kształt żądania (schemat JSON, limity, `store=false`, `fallbacks`, `num_ctx`), tokeny, ID żądania, test połączenia bez generowania | PASS |
| Błędy | 401/403/404/429/500/400 → stałe kody, `retry-after`; timeout, brak połączenia, odmowa, obcięcie, niepoprawny JSON | PASS |
| SSRF | stałe adresy chmury; Ollama tylko pętla zwrotna z portem; odrzucone metadane chmury, sieć prywatna, nazwy, https, dane logowania, ścieżki, zapytania, zapis szesnastkowy | PASS |
| Sekrety | tylko `PROJECT_FLOW_AI_*_API_KEY` lub Menedżer poświadczeń; zmienne SDK ignorowane; brak klucza w obu bazach, logach i HTML | PASS |
| Stany | domyślnie wyłączone; nieskonfigurowana → wyłączona → gotowa do testu → połączona; zmiana modelu wymaga testu; 401 → brak uprawnień; 503 → błąd | PASS |
| Asystent | odpowiedź z dowodami dla trzech dostawców; ≤ limit rekordów; brak rekordów innego projektu i pól kosztów/kontaktów; rejestr bez treści | PASS |
| Bezpieczeństwo AI | prompt injection: brak wysyłki, spraw, obcych linków i zmiany roli; niepoprawne odpowiedzi modelu → oznaczony tryb awaryjny; szkic do klienta nigdy z modelu | PASS |
| Limity | budżet 0 i przekroczony, kontekst, limit użytkownika, ponowienie po 429, długi `retry-after`, odwołany klucz, zmienne nadpisujące SDK | PASS |
| UI | `/admin/ai` tylko administrator, CSRF, walidacja adresów, stan „połączona” po teście; desktop + 375×812 bez przewijania poziomego | PASS |
| Regresja | `python -X warn_default_encoding -m pytest -q` | **444 passed** |

## 2026-11-29 — Release baseline v0.1.0-alpha (`release/v0.1.0-alpha`)

| Kontrola | Wynik |
|---|---|
| Kompletność stosu | wszystkie gałęzie otwartych PR (#1–#19) są przodkami kandydata (`git merge-base --is-ancestor`) |
| Sekrety | brak wzorców kluczy (OpenAI/AWS/GitHub/Slack/Google, klucze prywatne) w śledzonych plikach (`git grep`) |
| `.gitignore` | ignorowane: `runtime/`, `*.sqlite`, `.env`, `private/`, `logs/`, `.venv/`, `.claude/settings.local.json`; brak śledzonych baz i plików poświadczeń |
| Czysta instalacja | nowy klon + nowy venv Python 3.12.10 + `pip install --require-hashes -r requirements.lock.txt` + `pip check` → OK; zainstalowane 28/28 pakietów, wersje identyczne z lockiem, brak braków i nadmiarowych pakietów |
| Uruchomienie | `python -m project_flow.web --demo` z czystego klonu w głębokim katalogu: **wykryty błąd** — nazwy kopii przesłanych plików (pełny SHA-256) przekraczały limit 260 znaków ścieżki Windows; poprawka (prefiks 32 znaków + weryfikacja pełnego SHA-256 przy odczycie, test manipulacji) w PR #19; po poprawce `/login` 200, `/` 303, zasoby 200 |
| Regresja | czysty klon `99ce9c5` (tip kandydata, z poprawką): `python -X warn_default_encoding -m pytest -q` → **403 passed** (2 min 25 s) |
| Migracje | `tests/test_migrations.py` — każda historyczna wersja obu baz → bieżąca (dane v10, kontrola v12) |

## 2026-11-29 — Sprint 08 / ETAP A

| ID | Test | Wynik |
|---|---|---|
| S01–S02 | `test_lease_is_renewed_and_a_taken_over_worker_cannot_write`, `test_concurrent_manual_and_scheduled_runs_execute_once`, `test_kill_switch_and_disabled_state_are_checked_before_and_during_execution`, `test_timeout_and_cap_per_tick` | dzierżawa odnawiana; przejęty worker → STALE bez nadpisania; równoległe ręczne + automatyczne → jedno wykonanie (BUSY); wyłączone → NOT_DUE; kill switch w trakcie → CANCELLED, przed → KILLED; długie zadanie anulowane kooperacyjnie (TIMEOUT) |
| S03 | `test_crash_after_effects_retries_the_same_execution_without_duplicates`, `test_partial_and_failed_source_refresh_are_distinguished` | awaria między skutkiem a zapisem → restart → ta sama `execution_key`, próba 2, jeden raport; PARTIAL vs FAILED |
| S04 | `test_history_is_reauthorised_retained_and_deletable` | zmiana roli ukrywa odpowiedzi; cofnięcie dostępu → brak historii; retencja; usunięcie własnej historii |
| S05–S07 | `test_unassigned_mail_needs_mail_triage`, `test_reassignment_invalidates_the_draft_and_concurrent_actions_are_safe`, `test_revoked_user_loses_mail_access` | MAIL_TRIAGE; ponowne przypisanie unieważnia zatwierdzony szkic; nieaktualna wersja przypisania odrzucona; równoległe szkice → jedna sprawa |
| S08 | `test_output_contract_rejects_unsupported_claims_records_and_actions` | twierdzenie bez dowodu, rekord spoza kontekstu, nieznany dowód, zły format, zewnętrzny URL i akcje spoza listy odrzucone |
| S09 | `test_reminders_stages_dedup_mute_and_no_sending`, `test_reminder_check_job_runs_through_the_scheduler` | etapy (termin, po terminie, eskalacja, sprawa czekająca), deduplikacja, wyciszenie z audytem, brak wysyłki |

Wynik: **402 passed**. Uzasadnione zmiany asercji opisane w `STATUS.md` (dziennik).

## 2026-11-29 — Sprint 07 / lokalny scheduler, migracje, launcher

Testy (`tests/test_scheduler.py`, 8): harmonogramy dzienny/tygodniowy/interwałowy/jednorazowy i zmiana czasu (07:00 Warszawa = 06:00 UTC przed 29.03 i 05:00 UTC po; 25.10 z powrotem 06:00 UTC); zadania domyślne wyłączone, kill switch blokuje cykl; dzierżawa (BUSY), odzyskanie porzuconego przebiegu po restarcie (ABANDONED), backoff 2 min, wyczerpanie prób (stan FAILED) i wznowienie, idempotencja terminu (SKIPPED); limit czasu (TIMEOUT) i limit zadań na cykl; panel administratora (403 dla kierownika, CSRF, audyt „Uruchom teraz” i wznowienia); brak modułów poleceń i sieci; demo C5 (10 kroków, restart bez duplikatów); start aplikacji z pętlą w tle. `tests/test_migrations.py` (18): każda wersja historyczna obu baz → bieżąca. Launcher Windows zweryfikowany ręcznie (wykryty i poprawiony błąd startu pętli).

Wynik: **388 passed**, 1 ostrzeżenie (Starlette/httpx).

## 2026-11-29 — Sprint 07 / Mail Center Preview

Testy (`tests/test_mailcenter.py`, 6): reguły przypisania (AUTO po kodzie i po nadawcy, UNAUTHORIZED_SENDER, AMBIGUOUS), klasyfikacja, idempotentne wczytanie, odmowa wiadomości niesyntetycznej (także na poziomie schematu); ręczne przypisanie tylko przez kierownika i dla autoryzowanego nadawcy (odmowa w historii); szkic wyłącznie z faktów publicznych mimo próby wstrzyknięcia w treści, odbiorca = nadawca, brak wysyłki; cofnięcie autoryzacji nadawcy unieważnia zatwierdzenie; izolacja projektów; widoki i brak modułów pocztowych/sieciowych. Uzasadniona zmiana: `test_all_views_render_for_assigned_users` — Centrum korespondencji 403 dla ról innych niż kierownik.

Wynik: **358 passed**.

## 2026-11-29 — Sprint 07 / P06 Copilot Foundation

Testy (`tests/test_copilot.py`, 14): blokady montażu z dowodami i pochodzeniem (materiał z `DEMO-D:materials`, snapshot); 7 intencji deterministycznych; nieznane pytanie — komunikat o ograniczeniach; ACL (zakupy bez I/O i urządzeń, brak kontekstu bez roli w projekcie, administrator techniczny bez kontekstu); tekst „poleceń” w komórce Excela nie zmienia akcji ani uprawnień (brak nowych wpisów dostępu w audycie); walidacja odrzuca dowód spoza kontekstu i akcję wysyłki; szkic odpowiedzi tylko z faktów publicznych jako sprawa `CLIENT_REPLY` (DEMO-C bez faktów publicznych → odmowa), pracownik nie przygotowuje szkicu; strona asystenta, panel pulpitu, konfiguracja AI odrzuca sekret w polu modelu.

Wynik: **352 passed**.

## 2026-11-29 — Sprint 07 / Automate Activation

Testy (`tests/test_automate_activation.py`, 7): kill switch domyślnie włączony i blokuje przebieg; aktywacja tylko przez sprawę zatwierdzoną przez kierownika (administrator — odmowa), podgląd wpływu w treści sprawy; reguła bez statusu „zatwierdzona do aktywacji” — odmowa; deduplikacja przy ponownym przebiegu; blokada reguły i wygasła zgoda zatrzymują wykonanie; konflikt dwóch reguł (HIGH wygrywa, NORMAL — SUPERSEDED) i limit przebiegu (LIMITED); sprawa utworzona przez regułę (origin `rule:`), oznaczenie zdarzenia w raporcie; błędy zapisywane i ponawiane maks. 3 razy; brak wysyłki (powiadomienia tylko PLANNED) i test statyczny modułu (brak subprocess/os/smtplib/urllib/http/socket/requests/httpx/importlib, eval/exec/compile).

Wynik: **338 passed**. Uzasadnione zmiany asercji: wersja schematu kontrolnego 8; baner Automate pokazuje stan kill switcha zamiast „bez aktywacji”.

## 2026-11-29 — Sprint 07 / P05.1 Approval hardening

| ID | Test | Poprawka |
|---|---|---|
| P05-01 | `test_revoked_author_loses_every_access_to_the_case` | dostęp i zapis wyłącznie z bieżącą rolą projektową, sprawdzaną w transakcji |
| P05-02 | `test_evidence_outside_the_users_scope_looks_like_missing_data`, `test_decision_makers_must_be_able_to_read_the_evidence` | `acl.py`; ten sam komunikat dla danych niewidocznych i nieistniejących; filtr dowodów w widoku |
| P05-03 | `test_b_c_b_starts_new_cycles_and_never_restores_an_earlier_receipt`, `test_expired_case_does_not_block_a_new_case_for_the_same_cycle` | cykl aktywacji w znacznikach stanu skonsolidowanego, decyzje z cyklem (dane v8) |
| P05-04 | `test_irrelevant_change_keeps_and_relevant_change_breaks_the_approval`, `test_change_between_reading_evidence_and_approving_invalidates`, `test_unavailable_source_cannot_support_a_new_approval` | powiązanie: źródła dowodów, wersje konfiguracji/mapowania, konflikty, cykl, polityka v2; kontrola po zatwierdzeniu |
| P05-05 | `test_rejection_is_a_business_decision_with_reason_and_rehandover`, `test_expiry_never_revokes_a_recorded_receipt` | decyzja REJECTED z przyczyną (powiadomienie nadawcy), REOPENED = ponowne przekazanie, odbiór nie wygasa |
| P05-06 | `test_failed_effect_is_visible_and_recovered_after_restart` | `effect_state` NONE→PENDING→APPLIED, `recover_effects` |
| P05-07 | `test_maintenance_touches_only_requested_projects` + test web (GET nie tworzy spraw) | `maintenance.run_once(project_ids)` |
| P05-08 | `test_detail_shows_version_comparison_and_invalidation_reason` + kontrola wizualna | porównanie wersji, przyczyna unieważnienia, oznaczenie „skutek oczekuje” |

Wynik: **331 passed**, 1 ostrzeżenie (Starlette/httpx).

## 2026-11-28 — Sprint 06 / ETAP A: Sprint 05 Hardening

| ID | Wynik przed poprawką | Test | Poprawka |
|---|---|---|---|
| C01 | potwierdzony: ten sam plik z innym mapowaniem → `UNCHANGED` ze starymi encjami | `test_same_file_with_changed_mapping_is_a_new_snapshot`, `test_owner_change_reinterprets_the_same_monitored_file`, `test_data_migration_v6_keeps_history_and_fills_file_hash` | tożsamość snapshotu = plik + mapowanie + właściciel + typ; `file_sha256`, `mapping_version`, `mapping_hash` |
| C02 | potwierdzony: token i mapowanie zapisywane przed danymi | 5 testów awarii (plik, snapshot, konfiguracja, token, audyt) + zwolnienie przerwanego importu | saga + `recover_imports` |
| C03 | potwierdzony: brak wiązania z użytkownikiem, ustawieniami, stanem i czasem | `test_preview_is_bound_to_user_source_version_state_and_expiry`, `test_expired_previews_and_orphan_uploads_are_cleaned` | kolumny powiązania (migracja kontrolna v5), TTL 30 min, retencja |
| C04 | potwierdzony: raporty tylko ze źródła głównego | `test_reports_and_views_use_the_consolidated_model` | `model.project_state` wszędzie, `completeness` |
| C05/C06 | potwierdzony: źródło nieaktualne/wyłączone w kartach, routingu i konsolidacji bez progu | `test_stale_or_disabled_sources_are_never_used_as_current` | aktualność i aktywność z modelu |
| C07 | potwierdzony: wyścig → 0 administratorów; nieaktualne uprawnienia działają | `test_concurrent_deactivation_never_removes_the_last_admin`, `test_admin_operation_uses_current_authorisation` | kontrola w `BEGIN IMMEDIATE`, sesje kończone po zmianie roli |
| C08 | potwierdzony: administrator bez roli projektowej symulował na danych | `test_simulation_on_real_data_requires_project_access` | rozdzielone uprawnienia, tryb syntetyczny bez danych projektu, audyt odmowy |
| C09 | potwierdzony: brak zdarzenia ryzyka z połączenia źródeł | `test_cross_source_risk_becomes_one_event_with_provenance`, `test_source_failure_and_recovery_create_no_false_readiness_events` | detekcja na pełnym modelu, deduplikacja, pochodzenie |
| C10 | potwierdzony: przepełnienie formularza symulatora na telefonie | `test_forms_cannot_widen_the_page_on_phones` + kontrola wizualna | `min-width: 0` w siatkach, pola do 100% |

Wynik: 18 testów reprodukujących czerwonych przed poprawkami; po: `python -X warn_default_encoding -m pytest -q` → **308 passed**. Uzasadnione zmiany asercji: wersja schematu kontrolnego 5; symulacja historii przez kierownika (C08); dodatkowe zdarzenie skonsolidowane w DEMO-D krok 12 (C09); `device_cards` i `preview` wymagają pełnego kontekstu (wpis projektu, użytkownik).

## 2026-11-28 — Sprint 05 / Automate Foundation

Testy (`tests/test_automate.py`, 26): 13 przypadków odrzucenia reguły spoza zamkniętego słownika (zdarzenie, akcje `SMTP_SEND`/`CALL_URL`, adres e-mail jako odbiorca, pole `__import__(...)`, operator `regex`, zbyt długa lub pusta wartość, eskalacja, nieznany dział lub projekt, powiadomienie bez odbiorców); tylko ADMIN, wersje niezmienne (`IMMUTABLE_VERSION`), brak usuwania (`APPEND_ONLY`), jedna wersja zatwierdzona do aktywacji, audyt; 8 przypadków ewaluacji warunków; symulacja: odbiorcy z `workflow.route` (selektor `impacted` → Montaż), porównanie z obecnym routingiem, eskalacja, zakres działów i projektu; test statyczny: brak importów `subprocess/os/smtplib/urllib/http/socket/requests/httpx/importlib` i wywołań `eval/exec/compile/__import__`; web: 403 dla kierownika, CSRF, zapis wersji, błąd walidacji 400, symulacja historii i zdarzenia testowego bez zmiany liczby zdarzeń i powiadomień.

Wynik: `python -X warn_default_encoding -m pytest -q` → **289 passed**, 1 ostrzeżenie (Starlette/httpx). Uzasadniona zmiana asercji: wersja schematu kontrolnego 4 w teście migracji.

## 2026-11-28 — Sprint 05 / Connect + DEMO-D

Kryteria z `docs/CONNECT.md`:

| # | Kryterium | Dowód (testy) |
|---|---|---|
| 1 | wiele źródeł z niezależną historią i aktualnością | `test_monitored_source_failure_is_isolated_and_recovery_creates_no_duplicates`, `test_consolidation_uses_priority_and_skips_unusable_sources` |
| 2 | ponowny import bez zdarzeń, zmiana = jedno zdarzenie | `test_commit_records_snapshot_once_and_token_is_single_use`, `test_revision_change_is_detected_and_mapping_change_bumps_version`, DEMO-D krok 16 |
| 3 | awaria jednego pliku izolowana, bez starszych danych, jedno zdarzenie odzyskania | `test_extra_source_failure_keeps_project_views_and_is_reported`, DEMO-D kroki 14–15 |
| 4 | podgląd bez skutków, import związany z hashem pliku i mapowania | `test_preview_has_no_side_effects_and_commit_is_bound_to_file_and_mapping`, `test_wizard_rejects_tampered_state_and_reports_invalid_mapping` |
| 5 | zera wiodące, typy, puste wartości, PL/EN, duplikaty | `test_mapping_keeps_leading_zeros_converts_types_and_normalises_status`, `test_mapping_reports_duplicates_required_fields_bad_types_and_unknown_status`, `test_polish_headers_with_title_row_are_suggested` |
| 6 | relacje jawne, diagnostyka | `test_device_cards_and_diagnostics`, `test_duplicate_and_missing_anchor_keys_are_diagnosed`, `test_relation_requires_mapped_fields_of_two_project_sources` |
| 7 | szablony wersjonowane | `test_mapping_templates_are_versioned_and_audited`, `test_mapping_template_saved_in_wizard_is_listed` |
| 8 | zgodność z istniejącymi widokami | `test_full_wizard_imports_and_cards_respect_acl`, `test_web_demo_shows_demo_d_next_to_existing_projects` |

Bezpieczeństwo importu: formuły i błędy komórek, powtórzone nagłówki, plik nie-XLSX, rozmiar > 5 MB, `.xlsm`, ścieżki `../`/bezwzględne/poza `projects/`, zmanipulowany identyfikator pliku, brak CSRF przy wysyłce (403), przekroczenie `max_upload` (413), dostęp nie-administratora (403), tekst „poleceń” w komórce traktowany jako dane. DEMO-D: `tests/test_demo_d.py` (16 kroków, ≥ 6 działów, 4 skoroszyty o różnych strukturach, powiadomienia PLANNED, brak wysyłki).

Wynik: `python -X warn_default_encoding -m pytest -q` → **263 passed**, 1 ostrzeżenie (Starlette/httpx). Uzasadniona zmiana asercji: `test_pre_control_auth_database_migrates_without_losing_users` oczekuje wersji schematu 3 (nowa migracja Connect) zamiast 2.

## 2026-11-28 — Sprint 05 / Control (PR #8)

Testy (`tests/test_control.py`, 11 + dostosowany A04): migracja bazy kont z P04 bez utraty użytkowników (v2); jednorazowa migracja registry.json i obsługa silnika z bazy kontrolnej (plik bez zmian, migracja nie powtarza się); widoki administracyjne tylko dla ADMIN (403, odmowy audytowane, brak `scrypt$` w HTML, brak samodzielnej eskalacji, CSRF); nowe konto z hasłem tymczasowym (pokazanym jednorazowo, nieobecnym w audycie) i wymuszoną zmianą; dezaktywacja kończy sesje, ostatni administrator chroniony (dezaktywacja i odebranie roli); nadanie i odebranie dostępu działa w otwartej sesji; reset hasła unieważnia stare hasło i sesje; kreator projektu (5 przypadków walidacji, w tym ścieżka `../`), przypisanie kierownika, cykl życia (niedozwolone przejście 400), archiwizacja bez usuwania i wyłączenie z silnika; konfigurowalne działy z domyślnymi 8 działami; pulpit organizacji tylko dla kierowników, bez fałszywych zer przy niedostępnym źródle, administrator techniczny bez treści; filtry audytu i niemożność usunięcia wpisów.

A04 po zmianie źródła prawdy: uszkodzony `registry.json` bez bazy kontrolnej → `RegistryError` (5 wariantów); uszkodzony przed migracją → 503; po migracji edycja pliku nie ma wpływu.

Wynik: `python -X warn_default_encoding -m pytest -q` → **225 passed**, 1 ostrzeżenie (Starlette/httpx). Ograniczenia: widoki administracyjne nie przeszły jeszcze kontroli wizualnej w przeglądarce; edycja metadanych projektu po utworzeniu ograniczona do statusu (pozostałe pola — kolejny etap); jedno źródło Tasks na projekt do czasu etapu Connect.

## 2026-11-28 — Sprint 05 / P04.1: audyt bezpieczeństwa i jakości (PR #7)

| ID | Wynik | Test (przed poprawką) | Poprawka |
|---|---|---|---|
| A01 | potwierdzony: dokumenty i przekazania całego projektu dla każdej roli | `test_documents_visible_only_to_owner_receivers_and_manager` | polityka: koordynator — wszystko; dział właściciela — swoje dokumenty z odbiorcami; odbiorca — dokument i własne przekazanie; inni — nic (także wyszukiwarka) |
| A02 | potwierdzony: JSON/HTML diagramu ujawniały ID, rewizje, statusy i obciążenie innych działów | `test_flow_hides_links_and_counts_of_other_departments` | dział widzi tylko połączenia ze swoim udziałem; liczniki innych działów = brak (null) |
| A03 | sprawdzony: brak wycieku w pulpicie, historii, powiadomieniach, raportach i eksportach; znaleziony odwrotny błąd — historia ukrywała przychodzące przekazania | `test_department_scope_across_views_and_exports` | widoczność zdarzeń przekazania także dla działu odbiorcy |
| A04 | potwierdzony: uszkodzony rejestr = pusta lista | `test_corrupted_registry_is_not_treated_as_empty` (5 wariantów) | walidacja typów, struktury, wpisów i duplikatów; `RegistryError` → 503 z komunikatem |
| A05 | potwierdzony: nieograniczony słownik prób | `test_login_throttle_memory_is_bounded_and_entries_expire` | `LoginThrottle`: wygaszanie po 300 s, maks. 1000 kont |
| A06 | potwierdzony: sesje mierzone zamrożonym zegarem demo nigdy nie wygasały | `test_sessions_expire_on_the_security_clock_even_with_frozen_demo_clock` | osobny `security_clock` (czas rzeczywisty) dla sesji |
| A07 | potwierdzony: brak limitu rozmiaru żądania | `test_request_body_size_is_limited` | 64 KB na formularz (413), brak długości = 411; importy będą miały własny limit |
| A08 | zweryfikowany: Starlette 1.10 oznacza klienta testowego na `httpx` jako przestarzały, testy działają | — | nie zmieniono zależności „na ślepo”; zamiana pakietu wymaga weryfikacji pochodzenia — ograniczenie udokumentowane |
| A09 | dowód poprawności Workspace 03 | `test_workspace_kpis_match_tasks_and_links_resolve`, `test_workspace_kanban_dates_document_filter_and_zoom`, `test_long_names_cycles_empty_data_and_xss_in_workspace_elements`, `test_workspace_styles_are_responsive` | bez zmian (testy zielone przed poprawkami) |
| A10 | potwierdzony | `test_user_facing_names_are_polish_and_dependencies_readable` | Przepływ informacji, Zatwierdzenia, Centrum korespondencji; zależności z nazwami zadań |

Wynik: 8 testów reprodukujących czerwonych przed poprawką; po: `python -X warn_default_encoding -m pytest -q` → **209 passed**, 1 ostrzeżenie (A08). Wygląd mobilny: test strukturalny (media queries); wizualnie sprawdzony w P04, Workspace 03 bez nowej kontroli wizualnej w tym etapie.

## 2026-11-28 — Sprint 05 / ETAP 0: zabezpieczenie Workspace 03

Stan zastany: gałąź lokalna `feature/ui-redesign-chatgpt` (= `7934256`), 11 zmodyfikowanych i 7 nowych plików w `project_flow/web` (niezacommitowane). Bez reset/checkout/stash na tych plikach. Audyt przed commitem: brak sekretów, adresów e-mail i zewnętrznych URL; SVG bez skryptów, zdarzeń i zewnętrznych odwołań; szablony bez `style=`/skryptów inline (CSP); JS bez `innerHTML`/`eval`; brak kopii zapasowych i danych rzeczywistych. Kompletność: wszystkie nowe zasoby podpięte w szablonach; obecne: Kanban, oś terminów, wykresy, zoom diagramu, filtr dokumentów, podpis autora. Regresja: `python -X warn_default_encoding -m pytest -q` → **197 passed**, 1 ostrzeżenie (Starlette/httpx). Commit `93acac7`.

## 2026-11-28 — Sprint 04 / P04: aplikacja WWW (PR #5)

**Testy (`tests/test_web.py`, 24):** logowanie wymagane (303 → /login; API 401), CSRF logowania i wylogowania (403), błędne hasło (401, komunikat po polsku), ciasteczko HttpOnly + SameSite=Strict, hasła wyłącznie jako `scrypt$…` (brak hasła w pliku bazy), podmieniona sesja odrzucona, wszystkie 8 widoków projektu + projekty/ustawienia/Mail Center/Approvals/wyszukiwanie dla 4 ról, pulpity zależne od roli (kierownik/automatyk/zakupy/montaż), dział widzi tylko swoje i powiązane zadania, cudzy i nieistniejący projekt = 403 (bez enumeracji), rola nie do zmiany przez URL (`role`, `user_id`, raporty kierownika = 403), administrator: konfiguracja bez danych projektu, wyszukiwanie z ACL, API diagramu z backendu, niedostępne źródło bez starych danych, XSS z Excela escapowany, brak tras wysyłki/akceptacji (404/405), nagłówki (CSP bez `unsafe-inline`, X-Frame-Options, nosniff, no-store), brak dostępu do bazy/runtime/private/fixtures/docs/openapi przez HTTP, zły nagłówek Host = 400, domyślny bind 127.0.0.1, eksport MD/JSON, brak atrybutów `style`, skryptów inline i `innerHTML`.

**Wynik:** `python -X warn_default_encoding -m pytest -q` → **197 passed**, 1 ostrzeżenie (Starlette: klient testowy na `httpx` oznaczony jako przestarzały; zmiana pakietu odłożona — wymaga weryfikacji nowego pakietu).

**Kontrola wizualna (przeglądarka wbudowana, uruchomiona aplikacja `python -m project_flow.web --demo`):** logowanie; pulpit kierownika 1366×768 (jasny i ciemny); Information Flow (interakcja: wybór działu, panel szczegółów); dokumentacja; raporty (tygodniowy, działowy); mobile 375×812 (pulpit, menu). Znalezione i poprawione: nieczytelny poziomy układ diagramu, style inline blokowane przez CSP (kolory awatarów, strzałek, odstępy), surowe kody zamiast etykiet, ikona motywu, zawijanie pigułki statusu, menu mobilne, przepełnione zakładki raportów, etykieta statusu przekazania, domyślny projekt. Nie wykonano: zrzutów wszystkich widoków w obu motywach i na tablecie, testu czytnika ekranu, pomiaru kontrastu.

**Zależności:** `fastapi 0.165.0`, `starlette 1.10.0`, `jinja2 3.1.6`, `uvicorn 0.55.0`, `httpx 0.29.0` (testy), `tzdata 2026.6`; lock z hashami wszystkich kół cp312 dla pakietów binarnych (`pydantic-core`, `markupsafe`) — sprawdzone pobraniem kół manylinux z weryfikacją hashy i czystą instalacją Windows. Font Inter 4.1 (OFL) z oficjalnego wydania.

## 2026-11-28 — Sprint 04 / P03.1 (PR #4)

| # | Problem | Test reprodukujący (przed poprawką) | Poprawka |
|---|---|---|---|
| 1 | pozycje historyczne pokazywały dzisiejsze wartości | `test_historical_items_use_the_snapshot_of_the_event` | atrybuty ze snapshotu aktywacji zdarzenia |
| 2 | raport dla wcześniejszej chwili widział późniejsze odczyty/aktywacje | `test_report_for_an_earlier_time_ignores_later_activations_events_and_decisions` | `state_at(moment)`, odczyty i zdarzenia ≤ `now` |
| 3 | ujemny czas blokady | `test_block_duration_is_never_negative` | zdarzenia ≤ `now`, wartość < 0 → UNKNOWN |
| 4 | ręczna reguła DST | `test_presentation_uses_standard_zoneinfo` | `zoneinfo` + `tzdata==2026.6` w locku (`tools/update_lock.py`) |
| 5 | brak danych / niedostępność / brak uprawnień / pusty wynik nierozróżnione | `test_no_data_unavailable_forbidden_and_empty_are_distinguished` | `unknown_reason`, `section_status`, osobne komunikaty |
| 6 | raport zewnętrzny ujawniał ścieżkę źródła, hash, ID zadań | `test_external_report_exposes_no_internal_identifiers_or_locators` | tylko podsumowanie, status, zatwierdzony termin, data danych |
| 7 | ograniczenie P02.1: ponowna akceptacja tego samego dnia | `test_same_day_reacceptance_with_new_decision_reference` | opcjonalna kolumna `Handoffs.decision_ref` |

Wynik: `python -X warn_default_encoding -m pytest -q` → **173 passed**; przykłady w `docs/examples/` zregenerowane (nowe komunikaty).

## 2026-11-28 — Sprint 03 / P03: raportowanie i kontrola projektu (PR #4)

Testy przed implementacją (23 w `tests/test_reports.py`): strefa Europe/Warsaw (zima, lato, oba przełączenia czasu, przejście doby), zegar bez strefy odrzucony, klasy dat; raport dzienny (opóźnione C-WH-01, dzisiaj C-PU-01, bez terminu C-PM-01, zagrożone zależności, niepotwierdzone przekazania H-01/H-02, nowe rewizje B i C, brak materiału M-01, decyzja CH-01); źródło nieaktualne (walidacja z wczoraj → STALE) i niedostępne (→ UNAVAILABLE) — wszystkie sekcje UNKNOWN; progi eskalacji konfigurowalne i walidowane; raporty działów (Automatyka, Elektryka, Zaopatrzenie, nieznana rola odrzucona), zmiany terminu i właściciela; raport tygodniowy; analityka z danymi i bez (UNKNOWN, brak procentów); raport zewnętrzny tylko z zatwierdzonych i aktualnych danych publicznych; renderery Markdown/HTML (escapowanie `<script>`, brak linków, UNKNOWN); CLI.

**Wyniki:** `python -X warn_default_encoding -m pytest -q` → **166 passed** (dwukrotnie). Przykłady w `docs/examples/` (raport dzienny kierownika MD/HTML, raport automatyka, raport zakupów, raport tygodniowy, analityka) — regeneracja bez różnic (sprawdzane też w CI).

**Ograniczenia:** dni kalendarzowe (bez kalendarza dni roboczych); reguła czasu letniego UE zakodowana (zmiana prawa wymaga aktualizacji); brak harmonogramu i wysyłki (P09); raport zewnętrzny to dane do przeglądu, nie wiadomość; czas blokady znany tylko dla blokad zaobserwowanych po baseline.

## 2026-11-28 — Sprint 03 / P02 flake (PR #3)

`test_revert_to_previous_version_reports_the_reverse_change` padał sporadycznie (NEW zamiast REACTIVATED): openpyxl zapisuje bieżący czas w ZIP i `docProps/core.xml`. Test reprodukujący `test_demo_workbook_bytes_are_deterministic` (czerwony przed poprawką); demo zapisuje stałe znaczniki czasu. P02: 3× 143 passed.

## 2026-11-28 — Sprint 03 / P02.1: workflow hardening (PR #3)

| ID | Znalezisko | Test reprodukujący (przed poprawką) | Poprawka |
|---|---|---|---|
| W01 | zadanie BLOCKED bez zależności miało gotowość READY | `test_blocked_task_is_never_ready` (READY ≠ BLOCKED) | status BLOCKED → gotowość BLOCKED |
| W02 | B → C → B przywracało starą akceptację | `test_reactivated_revision_requires_fresh_acceptance` | historia powiązań (migracja v4); nowa decyzja wymagana |
| W03 | akceptacja niezwiązana z nadawcą/odbiorcą/rezultatem | `test_acceptance_bound_to_sender_receiver_deliverable_and_revision` | klucz powiązania: projekt, zadanie, dokument, rewizja, nadawca, odbiorca |
| W04 | brak lokalizatora dokumentu | `test_document_locator_is_validated_and_carried_to_notifications`, `test_unsafe_document_locator_rejected` (6), `test_documents_sheet_without_locator_column_still_valid` | opcjonalna kolumna `locator`, walidacja, `document_locator` w powiadomieniach (tekst) |
| W05 | brak kontroli aktualności dla nowych arkuszy | `test_future_business_dates_rejected` (2), `test_old_unchanged_history_needs_no_artificial_update_and_early_decision_does_not_apply` | daty w przyszłości odrzucane, decyzja sprzed zatwierdzenia nie obowiązuje, stare dane bez sztucznych aktualizacji |
| W06 | STATUS niezgodny ze stanem GitHub | — | STATUS zaktualizowany |

Wynik: `python -X warn_default_encoding -m pytest -q` → **142 passed** (14 nowych). Migracje v1–v3 bez zmian, v4 dodana.

## 2026-11-28 — Sprint 02 / P02: workflow & infoflow (PR #3)

Testy pisane przed logiką (31 w `tests/test_workflow.py`): diff czysty (brak zdarzeń dla identycznego stanu/zmiany kolejności; status/termin/właściciel/dział z wartością poprzednią i aktualną; dodanie/usunięcie), stany przekazań (5 przypadków, akceptacja starej rewizji nieprzenoszalna), DONE ≠ akceptacja i ponowne potwierdzenie po nowej rewizji, cykle/brakujące zależności/AT_RISK, silnik nie zmienia pól zadań, routing z konfiguracji + sprawy koordynatora (niezmapowany dział, brak reguły, brak odbiorcy), 5 przypadków niepoprawnej konfiguracji; integracyjnie przez SQLite: baseline = 1 powiadomienie, zmiana kolejności i formatowania bez zdarzeń biznesowych, powrót do wersji (BLOCKED→IN_PROGRESS), kompletność powiadomienia (rola, projekt, typ, priorytet, źródło z snapshot/aktywacją/hash, unikalny klucz), 7 przypadków błędnych arkuszy (snapshot odrzucony, brak fałszywych usunięć), błędne nagłówki, niepoprawna konfiguracja routingu (zmiany zapisane, 0 powiadomień), scenariusz end-to-end.

**Wyniki:** `python -X warn_default_encoding -m pytest -q` → **128 passed**. Demo P00 (en/pl/unknown) identyczne z oczekiwanymi. `python -m project_flow.demo`:

| Krok | Wynik |
|---|---|
| 1 import | NEW; tylko `PROJECT_MANAGER: BASELINE_CREATED` |
| 2–4 rewizja B zatwierdzona | `DOCUMENT_REVISION_APPROVED` i `HANDOFF_READY` → Automatyka i Montaż; `TASK_STATUS_CHANGED` → Elektryka + działy zależne; ustalenia DONE bez akceptacji → PM |
| 5–6 Automatyka akceptuje B | `HANDOFF_ACCEPTED` → Elektryka + PM; C-AU-01 `TASK_READINESS_CHANGED` (WAITING→READY) → Automatyka |
| 7 ponowny import | UNCHANGED; 0 zdarzeń, 0 powiadomień |
| 8 rewizja C | `HANDOFF_REACCEPTANCE_REQUIRED` → Automatyka + Elektryka; `HANDOFF_READY` → Montaż; C-AU-01 READY→WAITING |
| 9 brak pliku | FAILED `SOURCE_UNAVAILABLE` → PM; liczba snapshotów i faktów bez zmian, brak `*_REMOVED` |
| 10 odzyskanie | UNCHANGED + `recovered`; `SOURCE_RECOVERED` → PM; bez nowego snapshotu |

**Ograniczenia:** brak transportu (status `PLANNED`; outbox, retry i cisza nocna — P09); brak oceny terminów względem zegara i digestów (P03); niezweryfikowany CI dla commitów Sprint 02 (push zablokowany w sesji).

## 2026-11-28 — Sprint 02 / ETAP A: audyt P01 (PR #2)

| ID | Znalezisko | Reprodukcja (przed poprawką) | Poprawka |
|---|---|---|---|
| A1 | błąd `COMMIT` zostawiał otwartą transakcję | `test_commit_failure_rolls_back_and_connection_stays_usable` — surowy `IntegrityError`, połączenie w transakcji | COMMIT w bloku try; ROLLBACK; `StoreError` |
| A2 | A → FAILED → A = zwykłe UNCHANGED | `test_recovery_after_failure_emits_event_without_new_snapshot` | `recovered=1`, zdarzenia `SOURCE_UNAVAILABLE`/`SOURCE_RECOVERED` (po jednym na przejście), bez nowego snapshotu |
| A3 | kolizja `message:{mailbox}:{id}` (`a:b`+`c` = `a`+`b:c`) — drugie zdarzenie gubione | `test_dedup_keys_do_not_collide` | klucze jako tablica JSON; migracja v2 konwertuje istniejące (`test_v1_database_migrates_preserving_history`) |
| A4 | uszkodzony rejestr / wyrejestrowany projekt → stary snapshot nadal „bieżący” | `test_broken_or_changed_configuration_does_not_present_old_data_as_current` (×2) | FAILED dla wszystkich znanych źródeł projektu; `active = 0` przy wyrejestrowaniu |
| A5 | walidacja XLSX tylko po nazwach | PR #1 (13 testów) | metadane pakietu: typy zawartości, relacje, `TargetMode=External`, nazwy |
| A6 | aktywacja mogła wskazywać odczyt innego snapshotu lub odczyt FAILED | `test_activation_must_reference_matching_successful_check` (DID NOT RAISE) | złożony FK aktywacja → `(check, project, source, snapshot)` |
| A7 | generator mógł użyć dowolnego `snapshot_id` | `test_reply_generation_refuses_historical_stale_or_invalidated_snapshot` | `current_public_facts()` z kontrolą aktywności, dostępności i daty walidacji; używane przez `handle_message` |

Wynik: 8 testów reprodukujących czerwonych przed poprawką; po poprawce `python -X warn_default_encoding -m pytest -q` → **97 passed**. Istniejące migracje zachowane (v1 bez zmian, v2 dodana); żaden test nie usunięty.

## 2026-11-28 — Sprint 02 / A5: granice walidacji pakietu XLSX (PR #1)

Audyt: walidacja oparta wyłącznie na nazwach części była niewystarczająca. Testy reprodukujące (przed poprawką 12 failed): zawartość aktywna zadeklarowana tylko typem zawartości pod niewinną nazwą (`xl/custom.bin` + `application/vnd.ms-office.vbaProject`), główny skoroszyt `macroEnabled`/`template`, typ `connections+xml` pod inną nazwą, relacja `TargetMode="External"` dowolnego typu oraz `oleObject`, DOCTYPE i niepoprawny XML w `.rels`, nazwy `../`, `//`, `:` oraz duplikaty różniące się wielkością liter.

Poprawka (`core.reject_active_or_external`): kontrola nazw (ścieżki, separatory, szyfrowanie, duplikaty bez rozróżniania wielkości liter) → `INVALID_PACKAGE`; `[Content_Types].xml` wymagany, typy aktywne → `ACTIVE_CONTENT`, zewnętrzne → `EXTERNAL_DATA`, główny typ musi być `spreadsheetml.sheet.main+xml`; wszystkie `.rels`: typy aktywne/zewnętrzne (porównanie ostatniego segmentu URI) oraz każda relacja `External` poza hyperlinkiem → odrzucenie; DTD/encje w metadanych → `INVALID_PACKAGE`. Wynik: `python -X warn_default_encoding -m pytest -q` → **63 passed**; demo bez zmian.

Ograniczenie: deny-lista nad metadanymi pakietu, nie dowód bezpieczeństwa parsera openpyxl ani pełna walidacja OPC/schematów XML. Hyperlinki zewnętrzne są dozwolone (nie pobierają danych).
## 2026-11-28 — P01: SQLite, snapshoty, idempotencja

Środowisko: Python 3.12.10, SQLite 3.49.1 (lokalnie); CI: ubuntu-latest, Python 3.12 (setup-python).

| Wymaganie | Test(y) |
|---|---|
| migracje: świeża baza, ponowne uruchomienie, baza nowsza niż kod, atomowość nieudanej migracji | `test_migrate_fresh_and_idempotent`, `test_schema_newer_than_code_rejected`, `test_failed_migration_is_atomic` |
| identyczny hash: brak duplikatu, ale ponowna walidacja aktualności | `test_identical_hash_creates_no_duplicate`, `test_identical_hash_is_revalidated_for_freshness` |
| A → B → A: 2 snapshoty, 3 aktywacje, pełna historia | `test_a_b_a_keeps_two_snapshots_and_full_history` |
| błąd źródła: brak fallbacku, historia zachowana; nieznany projekt nic nie zapisuje | `test_source_failure_keeps_history_without_fallback`, `test_unknown_project_ingest_writes_nothing` |
| transakcje: błąd w trakcie zapisu → pełny rollback; zajęta baza → `DB_BUSY` | `test_write_failure_rolls_back_everything`, `test_busy_database_fails_closed` |
| historia append-only (UPDATE/DELETE zablokowane) | `test_append_only_tables` |
| izolacja projektów w SQL (6 prób naruszenia → IntegrityError) | `test_sql_enforces_project_isolation` |
| szkic zewnętrzny wyłącznie z interfejsu danych publicznych | `test_public_interface_returns_only_approved_public_data`, `test_external_draft_uses_public_interface`, `test_persistent_result_matches_p00` |
| wiadomości: jednokrotne przetworzenie, osobne skrzynki, MANUAL_REVIEW = przetworzona, FAILED → bezpieczne ponowienie, błąd zapisu → FAILED i ponowienie, brak zapisu wiadomości bez ID, zegar musi mieć strefę | `test_message_processed_once`, `test_same_provider_id_in_other_mailbox_is_separate`, `test_business_manual_review_is_processed_not_failed`, `test_failed_processing_is_retryable_without_duplicates`, `test_store_failure_marks_message_failed_and_allows_retry`, `test_invalid_mail_is_not_persisted`, `test_naive_clock_rejected` |
| brak treści, tematu i nadawcy wiadomości w bazie | `test_no_message_content_or_sender_stored` |
| CLI: bez `--db` bajtowo jak P00; `--db` domyślnie `runtime/project_flow.sqlite`; `--ingest` | `test_cli_without_db_is_byte_compatible`, `test_cli_db_default_location_and_idempotency`, `test_cli_ingest` |

**Wyniki:** `python -X warn_default_encoding -m pytest -q` → **76 passed** (50 P00/P00.1 + 26 P01). Demo bez `--db` identyczne z `fixtures/demo_output_{en,pl,blocked}.json`. Demo `--db` uruchomione 2× → `PROCESSED`, potem `already_processed: true`, `attempts: 1`. `--ingest DEMO-B --db` → `NEW`, aktywowany.

**CI (P00.1, run 46142240425):** instalacja z `requirements.lock.txt --require-hashes` na Linuksie: 7 pakietów (colorama pominięta znacznikiem `sys_platform == "win32"`), `pip check` OK, 50 passed, demo OK — lock zgodny ze środowiskiem CI.

**Ograniczenia:** jeden lokalny zapisujący (brak leasingu); powtórka przetworzonej wiadomości nie zwraca treści szkicu; retencja i backup/restore niezaimplementowane (zaprojektowane: P10/migracja); interfejs publiczny zwraca też metadane pochodzenia (task_id, komórka, hash, data biznesowa) — wymagane do provenance, nie trafiają do treści szkicu.

## 2026-11-28 — P00.1: poprawki audytu P00

Środowisko jak w ETAP 0 (Python 3.12.10, zależności z `requirements.lock.txt`).

| ID | Zmiana | Dowód (test) |
|---|---|---|
| F1 | `encoding='utf-8'` w testach; `pytest.ini`: `error::EncodingWarning` (wyjątek tylko dla wewnętrznego zapisu openpyxl); CI ustawia `PYTHONWARNDEFAULTENCODING=1` | cały zestaw pod `-X warn_default_encoding` |
| F2 | nazwy części OPC porównywane bez rozróżniania wielkości liter | `test_active_or_external_content_rejected[xl/ExternalLinks…]`, `[XL/Connections.xml]` |
| F3 | odrzucanie (fail-closed): VBA, XLM macrosheets, ActiveX, OLE → `ACTIVE_CONTENT`; externalLinks, connections, queryTables, data model, Power Query (DataMashup w customXml) → `EXTERNAL_DATA` | `test_active_or_external_content_rejected` (11 przypadków), `test_harmless_custom_xml_allowed` |
| F4 | testy dla: SOURCE_TOO_LARGE (plik i rozpakowanie), MISSING_SHEET, EMPTY_SNAPSHOT, SCHEMA_MISMATCH (×2), INVALID_ROW, INVALID_DATE, INVALID_PUBLIC_SUMMARY (×2), MISSING_PUBLIC_STATUS, UNSUPPORTED_LANGUAGE, nieznany projekt, nadawca z nazwą, uszkodzony rejestr | `test_invalid_snapshot`, `test_invalid_workbook_structure`, `test_size_limits`, `test_mail_rejections`, `test_malformed_registry` |
| D1, D2 | EXCEL.md zgodny z kodem: `public_status` i `public_summary` wymagane przy YES; puste przy YES odrzuca snapshot | istniejące testy + F4 |
| D3 | kod projektu w temacie dokładnie jak w rejestrze (bez normalizacji); słowo `status` bez rozróżniania wielkości liter | `test_mail_rejections[[demo-a]…]`, `test_status_keyword_case_insensitive` |

**Wyniki:** testy pisane najpierw — przed poprawką 11 failed / 39 passed (dokładnie przypadki F2, F3, D3); po poprawce `python -m pytest -q` → **50 passed**, `python -X warn_default_encoding -m pytest -q` → **50 passed**. Demo status_en/status_pl/unknown identyczne z `fixtures/demo_output_*.json`.

**Zabezpieczenia Claude Code:** `.claude/settings.json` wdrożony (składnia wg code.claude.com/docs/en/permissions): `disableBypassPermissionsMode: disable`; deny odczytu sekretów (.env* poza .env.example, private/, runtime/, logs/, klucze, ~/.ssh, ~/.aws, ~/.azure, dane gh), deny edycji własnych ustawień, deny `gh auth token`, force push, `gh repo delete`, publicznego repo i zmiany widoczności; ask: `gh pr merge`, `git reset --hard`, `git clean -f`. Sprawdzone: próba `Read(.env)` → odmowa przez ustawienia. Ograniczenia: reguły dopasowują typowe wywołania, nie skrypty Python/Node ani wywołania przez pełną ścieżkę programu; brak sandboxa na natywnym Windows.

**`.gitignore`/`.gitattributes`:** ignorowane realne dane (xls/xlsx/xlsm/xlsb/csv poza `fixtures/**/*.xlsx`), poczta (eml/msg/mbox/pst/ost), sekrety, środowiska wirtualne, cache, logi, bazy; LF wymuszone dla tekstu, xlsx binarne. Sprawdzone `git check-ignore` na 20 ścieżkach.

## 2026-11-28 — ETAP 0: środowisko + audyt P00

**Środowisko:** Windows 11 Pro, Python 3.12.10 (`.venv`, base `%LOCALAPPDATA%\Programs\Python\Python312`), SQLite 3.49.1 (bundled), Git 2.56.0. Python 3.15.0 zainstalowany obok, nieużywany przez projekt. Zależności: openpyxl 3.1.5, et-xmlfile 2.0.0, pytest 9.2.0, pluggy 1.7.0, iniconfig 2.3.1, packaging 26.4, pygments 2.21.0, colorama 0.4.6, pip 25.0.1.

**Polecenia i wyniki**
| Polecenie | Wynik |
|---|---|
| instalator `python-3.12.10-amd64.exe` z python.org | Authenticode: Valid (Python Software Foundation); SHA256 `67b5635e…95fb` = digest z oficjalnego `.sigstore`; exit 0 |
| `py -3.12 -m venv .venv`; `python -c "import sys; print(sys.version)"` | 3.12.10 |
| `pip install -r requirements.txt`; `pip check` | exit 0; No broken requirements found |
| `pip install --require-hashes -r requirements.lock.txt` (czysty venv) + `pip check` | exit 0; No broken requirements found |
| `git init`; `git check-ignore` (11 ścieżek) | sekrety, runtime, DB, .venv ignorowane; `.env.example` śledzony |
| `python -m pytest -q` | **21 passed** (0.74 s) |
| `python -m project_flow --root fixtures --mail fixtures/mail/<m>.json --as-of 2026-11-28` dla status_en, status_pl, unknown, injection | exit 0; en/pl/unknown == `demo_output_{en,pl,blocked}.json` (równość JSON; bajtowo po CRLF→LF); injection = DRAFT_REVIEW, draft identyczny z EN |
| `python -X warn_default_encoding -W error::EncodingWarning -m pytest -q` | 20 failed, 1 passed → znalezisko F1 |
| sonda granic na kopiach tymczasowych (skrypt poza repo) | 12/14 zgodne, 2 luki → F2, F3 |

**Audyt — wynik pozytywny:** identyfikacja projektu (dokładnie jeden kod, pełny temat, allowlista nadawców, duplikat projektu w rejestrze → MANUAL_REVIEW); izolacja (wiersz innego projektu → CROSS_PROJECT_ROW, także gdy rejestr wskaże cudzy skoroszyt; evidence wyłącznie z bieżącego projektu; ścieżki absolutne i `../` → INVALID_SOURCE_PATH); dane prywatne poza szkicem; formuły/błędy komórek odrzucone; limity 5 MB / 30 MB działają; treść maila nie wpływa na wynik; wszystkie wyjątki mapowane na kody bez danych wrażliwych; plik źródłowy niezmieniony.

**Znaleziska (poprawki zaproponowane, niewdrożone)**
| ID | Waga | Przyczyna | Minimalna poprawka |
|---|---|---|---|
| F1 | średnia | `tests/test_core.py:14,80,81` — `read_text()/write_text()` bez `encoding`; na tej maszynie locale = cp1250. Fixture UTF-8 z „Ł” lub „Ę” → `UnicodeDecodeError`; obecny `status_pl.json` dekoduje się jako mojibake (test przechodzi, bo body jest ignorowane). | `encoding='utf-8'` w 3 miejscach (poprawność testu, nie osłabienie). |
| F2 | niska–średnia | `core.py:61` — `startswith('xl/externalLinks/')` rozróżnia wielkość liter, a nazwy części OPC nie. `xl/ExternalLinks/…` → DRAFT_REVIEW. Brak wykonania kodu (`keep_links=False`), ale łamie kontrakt „no links”. | Porównywać `x.filename.lower()` z prefiksami w małych literach. |
| F3 | niska (decyzja) | Połączenia danych (`xl/connections.xml`, `xl/queryTables/`) nie są odrzucane — wartości odświeżane z zewnętrznych źródeł wyglądają jak literały. | Dodać do warunku ACTIVE_CONTENT (wymaga decyzji: EXCEL.md dopuszcza „trusted refreshed exports”). |
| F4 | niska | Brak testów regresji dla: ACTIVE_CONTENT, SOURCE_TOO_LARGE, MISSING_SHEET, SCHEMA_MISMATCH, INVALID_ROW, INVALID_DATE, INVALID_PUBLIC_SUMMARY, MISSING_PUBLIC_STATUS, EMPTY_SNAPSHOT, UNSUPPORTED_LANGUAGE, nieznany projekt, uszkodzony rejestr. Pierwsze dwa to granice bezpieczeństwa (CLAUDE.md: testy najpierw). | Dodać testy parametryzowane (najpierw F2/F3 jako czerwone). |

**Niespójności dokumentacji:** D1 EXCEL.md: `public_status` „optional”, kod wymaga go przy `public_approved=YES`. D2 EXCEL.md: „blank public_summary means private”, kod przy YES odrzuca cały snapshot. D3 EXCEL.md/README: „exact project_id”, kod akceptuje `[demo-a]` (normalizacja do wielkich liter). D4 README tworzył venv przez `py -3` (tu 3.15) — poprawione. D5 poprzedni raport bez wersji Pythona — uzupełnione. D6 provenance: tylko data `as_of`, brak znacznika UTC odczytu — do P01 (`fetched_at`).

**Obserwacje bez zmiany kodu:** `except Exception` → `INPUT_OR_SOURCE_ERROR` bez diagnostyki (do P01: zapis klasy błędu w `source_checks`); CLI zawsze exit 0; adnotacja `mail: dict` przy akceptowanym `None`; `public_summary` może zawierać znaki nowej linii (pole zatwierdzane, przegląd człowieka).

**Propozycje oczekujące na akceptację**
- `.gitignore`: dopisać `*.xls`, `*.xlsx`, `*.xlsm`, `!fixtures/**/*.xlsx`, `~$*`, `*.eml`, `*.msg` (ochrona przed przypadkowym commitem realnych danych).
- `.claude/settings.json` — reguły to zabezpieczenie pomocnicze, nie izolacja. Według dokumentacji Claude Code: reguły `Read` obejmują narzędzia wbudowane oraz rozpoznawane `cat/head/tail/sed/tee` w Bash, ale **nie** skrypty Python/Node otwierające pliki ani polecenia bez nazwy pliku (`grep -r`); sandbox OS działa tylko na macOS/Linux/WSL2 (na natywnym Windows polecenia są niesandboxowane). Prawdziwe sekrety i dane firmowe muszą pozostać poza tą maszyną/katalogiem.
```json
{
  "permissions": {
    "disableBypassPermissionsMode": "disable",
    "deny": [
      "Read(.env)", "Read(.env.*)", "Read(!.env.example)",
      "Read(./private/**)", "Read(./runtime/**)", "Read(./logs/**)",
      "Read(**/secrets/**)", "Read(*.pem)", "Read(*.key)", "Read(*.pfx)", "Read(*.p12)",
      "Read(~/.ssh/**)", "Read(~/.aws/**)", "Read(~/.azure/**)", "Read(~/.git-credentials)",
      "Edit(./.claude/settings.json)", "Edit(./.claude/settings.local.json)",
      "PowerShell(Get-Content *.env*)", "PowerShell(Get-Content *private*)", "PowerShell(Get-Content *runtime*)",
      "PowerShell(Select-String *.env*)", "PowerShell(Copy-Item *.env*)"
    ],
    "ask": [
      "Bash(git commit *)", "Bash(git push *)", "Bash(git remote *)",
      "PowerShell(git commit *)", "PowerShell(git push *)", "PowerShell(git remote *)"
    ]
  }
}
```
  Mocniejsza izolacja (opcja): Claude Code w WSL2 z `sandbox.enabled: true`, `sandbox.filesystem.denyRead` dla powyższych ścieżek, `sandbox.network.allowedDomains` tylko na czas instalacji (pypi.org, files.pythonhosted.org), `sandbox.allowUnsandboxedCommands: false`.

**Ograniczenia:** brak pomiaru coverage (bez dodatkowych bibliotek); logika MISSING_SHEET…EMPTY_SNAPSHOT zweryfikowana tylko czytaniem kodu; nie przetestowano świeżej instalacji na innej maszynie ani wywołania skilli `.claude`; brak sieci/Graph/SMTP/AI/DB w P00 (zgodnie z zakresem).

---

## 2026-11-28 — weryfikacja dostawcy starter kitu (historyczna, wersja Pythona niepodana)

Executed in local Python environment with openpyxl 3.1.5 and pytest 9.0.2.

- `python -m pytest -q`: 21 passed. Initial run exposed missing worksheet dimensions in fixture exports; reader fixed to support absent dimension metadata while checking row/header width. Tests rerun successfully.
- English CLI demo: DRAFT_REVIEW, 4 evidence references, no private fields, no unapproved internal date, send_enabled=false.
- Unauthorized project CLI demo: MANUAL_REVIEW, no evidence or draft.
- Polish, invalid snapshots, stale/future dates, formula rejection, duplicate IDs, path traversal, unauthorized sender, mail injection ignored, read-only source: covered by regression tests.
- No network calls or runtime model in demonstrator. No live Graph, SMTP, database, dashboard, concurrency, identity verification or actual AI integration tested. P00 is a reference core, not security certification or production-ready.
- Public summary text is supplied by trusted fixture authors; actual access controls and approval for that field are required before production. CLI sender is simulated. Exact status subject only; ignores body and requires review against original message. Snapshot staleness rule is deliberately conservative.
- Python dependencies were available locally; fresh Windows install and Claude Code skills invocation not executed in this environment. Commands provided for reproduction.

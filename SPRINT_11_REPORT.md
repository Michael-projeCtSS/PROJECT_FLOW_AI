# Sprint 11 — Professional Simplicity & Project Planning — raport końcowy

**Product Owner:** Michał Gomółka · **Gałąź:** `feature/sprint-11` (z `release/v0.2.0-beta.1` = `feature/sprint-10` @ `f571494`) · **Data:** 2026-12-01
**Plan:** [docs/SPRINT_11.md](docs/SPRINT_11.md) · **Zrzuty:** [docs/screenshots/sprint11/](docs/screenshots/sprint11/) · **Wydajność:** [docs/PERFORMANCE.md](docs/PERFORMANCE.md)

Kryterium nadrzędne: *czy inżynier automatyki, który pierwszy raz otwiera aplikację, zacznie z niej korzystać bez szkolenia?* Odpowiedź tego sprintu: po zalogowaniu widzi jeden ekran z trzema pytaniami (Co mam zrobić? Co mnie blokuje? Co się zmieniło?), każda pozycja prowadzi do rekordu jednym kliknięciem, a pomoc jest w menu. Sprawdzone **symulowanymi** scenariuszami (bez badań z prawdziwymi użytkownikami — patrz „Testy użyteczności”).

## Punkt startowy — regresja blokująca naprawiona przed sprintem

CI PR #34 i #35 (runy 46677108463, 46677119390 i dwa przebiegi `push`): Linux zielony, **Windows czerwony** — 6 z 14 kroków testu zbudowanego pakietu. Przyczyny ustalone z logu:

1. **Błąd produktu:** `ops backup` drukował „Utworzono kopię” na konsoli cp1252 (runner CI, angielski Windows) → `UnicodeEncodeError` → brak kopii PRE_UPGRADE → nieudane aktualizacje i wycofania (kroki 05, 07, 09, 10, 11). Lokalnie (cp1250) niewidoczny. Naprawa: `ops.main` zastępuje niekodowalne znaki zamiast przerywać; `Setup.cs` uruchamia Pythona z `-X utf8` (jak launcher — `PYTHONIOENCODING` jest ignorowane przy `-I`). Test regresji: `test_ops_cli_does_not_fail_on_a_legacy_console_code_page` (wymuszone cp1252).
2. **Test:** porównanie katalogu instalacji jako tekstu (`RUNNER~1` vs nazwa długa) → `os.path.samefile`.

Commit `f0fbcc6`. Wynik CI tej gałęzi: patrz „Wyniki testów”.

## Definition of Done

| Obszar (spec.) | Stan | Dowód |
|---|---|---|
| §3 Usunięcie wyglądu „generowanego przez AI” | spełnione | nazwa „ProjectFlow” (bez znacznika AI), brak gradientów/poświat/animacji dekoracyjnych/ilustracji logowania/ikon iskier; odświeżona strona Projekty bez nieaktualnych kafelków („Planowane”, „P07”); identyfikatory techniczne bez zmian (`/healthz`, `ProjectFlow AI.exe`, `%LOCALAPPDATA%\ProjectFlowAI`); informacja o użyciu zewnętrznych modeli pozostaje w Asystencie i w konfiguracji |
| §4 Nawigacja | spełnione | menu: Pulpit · Projekty · Moje zadania · Informacje · Statystyki (kierownik) · Pomoc; zakładki projektu tylko dostępne i mające dane; administracja osobno; wyszukiwarka: projekt, zadanie, urządzenie, dokument (`test_sprint11_web`, `test_workspace`) |
| §5 Pulpit inżyniera i szybkie zadanie | spełnione | `/home`: trzy pytania, liczniki, skróty projektów; szybkie zadanie (nazwa, projekt **albo bez projektu**, osoba, opcjonalny termin; reszta zwinięta) |
| §6 Statystyki kierownika | spełnione | `/stats`: 6 KPI, 8 wykresów, filtry projekt/dział/osoba/okres, lista rekordów za każdą liczbą i słupkiem, uczciwe nazwy i komunikat o braku historii |
| §7 Automatyczny Gantt | spełnione | `/p/{projekt}/schedule`; nowy typ źródła Excel „Harmonogram”; dni/tygodnie/miesiące/dopasuj, linia dzisiaj, grupy działów (zwijane), filtry osoby/statusu, opóźnienia, kamienie milowe, strzałki zależności, szczegóły i przejście do zadania, ścieżka krytyczna tylko z kompletnych danych, cykl = błąd danych, punkt dla samego terminu, daty rzeczywiste odróżnione |
| §8 Mapa powiązań | spełnione | `/p/{projekt}/flow`: działy (domyślnie) → zadania działu → dokumentacja i urządzenia → wpływ opóźnienia; układ automatyczny, zoom, przesuwanie, podświetlenie, filtr blokad, przejście do rekordu, limit 120 węzłów, ACL |
| §9 Analiza wpływu | spełnione | `/p/{projekt}/impact`: źródło problemu (fakty ze źródłem), bezpośrednie i dalsze zadania, osoby, terminy, przyczyna (wniosek systemu), porównania dat tylko gdy obie są w źródłach; bez prognozy dni, bez zmiany planu |
| §10 Pomoc | spełnione | `/help`: 22 krótkie tematy w 4 grupach, wyszukiwanie (bez polskich znaków i końcówek), rzeczywiste zrzuty DEMO-F, odnośniki do funkcji, offline |
| §11 Pomoc kontekstowa i wprowadzenie | spełnione | „?” na Pulpicie, Harmonogramie, Mapie, Wpływie, Statystykach, Moich zadaniach (bez JS); „Pierwsze kroki” — 4 punkty, „Pomiń”, ponowne uruchomienie z Pomocy, nigdy wymuszone |
| §12 Spójność wizualna | spełnione | jeden arkusz `sprint-11.css` na tokenach, paleta statusów sprawdzona walidatorem, jasny/ciemny, klawiatura, 1366×768 i telefon bez poziomego przewijania (test przeglądarkowy), bez CDN |
| §13 Testy użyteczności | spełnione (symulowane) | `tests/test_usability_paths.py` — tabela poniżej |
| §14 Bezpieczeństwo i architektura | spełnione | jeden model (projekcja `data.work`), ACL nowego rodzaju rekordu, CSP bez wyjątków (test braku stylów/skryptów inline), JSON osadzany przez `tojson`, migracja v13 z historią, bez nowych bibliotek |
| §15 Weryfikacja | patrz „Wyniki testów” | |
| DEMO-F | spełnione | 8. plik Excel (harmonogram), kroki 12–15 (Gantt, wpływ, statystyki, pulpit), `docs/examples/DEMO-F.md`, [docs/MANAGEMENT_DEMO.md](docs/MANAGEMENT_DEMO.md) |

## Decyzje i ich uzasadnienie

- **Jeden model.** `project_flow/planning.py` (harmonogram, ścieżka krytyczna, wpływ, mapa) i `project_flow/manager_stats.py` to czyste funkcje na tej samej projekcji ACL co pozostałe widoki. Brak równoległego źródła prawdy.
- **Daty planu z istniejącego Excela, nie z ręcznego wprowadzania.** Kontrakt arkusza zadań ma tylko termin; nowy typ źródła „Harmonogram” (`TaskPlan`) mapuje się w trybie prostym (rozpoznaje „Start”, „Koniec”, „Kamień milowy”…). Koniec przed startem = błąd importu. Rekord widoczny dokładnie z zadaniem. Wymagało to migracji danych **v12 → v13** (lista rodzajów rekordów w historii `entities`; historia skopiowana bez zmian, append-only odtworzone; test migracji z bazy Beta 1).
- **Brak dat = brak wymyślania.** Tylko termin → punkt. Bez dat → lista „Zadania bez dat”. Ścieżka krytyczna wyłącznie dla koordynatora i tylko gdy cała sieć zależności ma daty planu i nie ma cyklu; inaczej komunikat, czego brakuje. Wariant po przeglądzie: „CPM sieci zależności” (sekcja „Poprawki po przeglądzie”).
- **Statystyki uczciwe.** „Liczba przypisanych zadań” (nie godziny), „udział zakończonych zadań” (nie zaawansowanie fizyczne), terminowość tylko z daty **wykrycia** zakończenia w imporcie (źródło nie ma daty wykonania; data wykrycia nie jest pokazywana jako data wykonania), zaległe w czasie tylko z rzeczywistych aktywacji i tylko gdy wszystkie wybrane projekty mają historię. Projekty w realizacji i planowane — osobno (decyzja PO).
- **Zadania bez projektu bez migracji.** Ta sama tabela `local_tasks`, zarezerwowany kod `''`; widoczne tylko dla autora i osoby odpowiedzialnej. Lista osób w formularzu = osoby, którym użytkownik może przydzielać zadania według reguły projektu (wykryte w teście: pierwsza wersja pokazywała zakupowcowi nazwiska wszystkich osób projektu — poprawione przed commitem).
- **Wykresy bez bibliotek.** SVG z serwera, odnośnik na każdym słupku, tabela danych pod każdym wykresem. Gantt i mapa — lokalny skrypt z wirtualizacją, bez zależności.
- **Pozostawione bez zmian świadomie:** pasek aktualności danych (rozróżnienie aktualności technicznej i biznesowej z audytu PF-013), panel kont tylko w izolowanym DEMO, mechanizmy launchera i instalatora (poza poprawką kodowania).

## Poprawki po niezależnym przeglądzie i decyzje PO (2026-12-01, przed kandydatem 0.3.0-beta.1)

| Obszar | Ustalenie | Poprawka | Test |
|---|---|---|---|
| A. Terminowość | zadanie zakończone bez terminu trafiało do „w terminie”; „bez daty” liczone inaczej niż reszta | jedna reguła `manager_stats.timeliness_class` dla wykresu i listy rekordów: **Wykryte do terminu** (wykrycie ≤ termin dowodzi terminowości), **Wykryte po terminie** (nie dowodzi opóźnienia), **Bez terminu**, **Bez daty wykrycia** — dwie ostatnie = brak danych do oceny; data wykrycia nigdy nie jest pokazywana jako data wykonania | `tests/test_manager_stats.py` (klasy, zgodność wykresu z listą, etykiety) |
| B. Historia zaległości | suma pomijała projekty bez historii i wyglądała na kompletną | suma tylko gdy **każdy** wybrany projekt ma historię, tylko wspólne dni; w przeciwnym razie lista projektów bez historii; pokazany zakres dostępnych danych; bez uzupełniania | `test_history_is_not_summed_from_an_incomplete_set_of_projects`, `test_history_uses_only_days_every_project_has` |
| C. Ścieżka krytyczna | CPM liczył z samych czasów trwania i ignorował daty planu, przerwy i niezależne zadania | nazwany wariant **„CPM sieci zależności”**: koniec→start bez opóźnień; start nie wcześniej niż data planu (SNET); dni kalendarzowe (bez kalendarza dni roboczych — źródła go nie mają); kamień milowy = zdarzenie o zerowym czasie na koniec dnia; zapas każdego zadania; konflikty dat (plan startu przed końcem poprzednika) zgłaszane, plan bez zmian; zadania niezależne poza ścieżką, wymienione, jeśli kończą się po sieci; niekompletne dane → brak ścieżki z wyjaśnieniem; ograniczenia pokazane w aplikacji | `tests/test_planning.py` (ścieżki równoległe, przerwa = zapas, wymuszony start i konflikt, kamień milowy, zadanie niezależne, niekompletne dane, rola działowa) |
| PO 3 | harmonogram Excel opcjonalny | komunikat na stronie harmonogramu jako opcja, nie brak; Gantt z terminów | `test_schedule_is_escaped_and_limited_to_the_projection` |
| PO 4 | projekty realizowane vs planowane | KPI „Projekty w realizacji” (status ACTIVE) i „Projekty planowane” osobno; zagrożone — z oznaczeniem statusu; DEMO-F: projekt przestawiony na „w realizacji” | `test_projects_in_realisation_and_planned_are_counted_apart`, `test_demo_f` |
| PO 5 | badanie z 3–5 pracownikami | nie deklarujemy; w raporcie i notatkach wydania jako „jeszcze nieprzeprowadzone” | — |

DEMO-F po poprawce C: ścieżka krytyczna **P1-AK-01 → P1-AU-01 → P1-CO-01** (zerowy zapas z dat planu); daty planu montażu i programowania uzgodnione z zależnościami.

## Kandydat 0.3.0-beta.1

Wersja `0.3.0-beta.1`, gałąź `release/v0.3.0-beta.1`. Sumy, drzewo i wyniki: [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md); zmiany: [RELEASE_NOTES.md](RELEASE_NOTES.md). Aktualizacja z 0.2.0-beta.1 sprawdzona na zbudowanych pakietach (`tests/test_windows_upgrade_previous.py`): migracja danych v12 → v13 przy starcie z zachowaniem konta, wycofanie z Centrum diagnostyki po migracji, dokończenie przerwanego wycofania, odmowa późnego wycofania (po potwierdzeniu aktualizacji) z zachowaną zweryfikowaną kopią PRE_UPGRADE, odmowa Beta 1 na danych v13. Okno wycofania: od tej wersji do świadomego zatwierdzenia przez administratora (sekcja „Ręczne potwierdzenie aktualizacji”).

## Ręczne potwierdzenie aktualizacji (decyzja PO, ostatnia poprawka 0.3.0-beta.1)

| Wymaganie PO | Realizacja | Dowód |
|---|---|---|
| Poprzednia wersja i zweryfikowana kopia PRE_UPGRADE do świadomego zatwierdzenia | `Maintenance.exe /cleanup` usuwa `ProjectFlow AI.prev` dopiero po decyzji „zatwierdzona” dla tej wersji (`upgrade_decision.json`); kopie PRE_UPGRADE/PRE_ROLLBACK/PRE_RESTORE nie podlegają rotacji | `test_windows_installer` 09 (po starcie `.prev` zostaje), 10 (instalacja wstrzymana do decyzji) |
| Pierwsze uruchomienie nie usuwa możliwości wycofania | j.w.; wycofanie działa także po migracji danych | `test_windows_upgrade_previous` (wycofanie z Centrum diagnostyki po migracji v12 → v13) |
| Trzy opcje w Centrum diagnostyki | „Zatwierdź aktualizację” / „Wycofaj aktualizację” / „Zdecyduj później”; tylko administrator; audyt każdej decyzji i odmowy; krótka informacja na pulpicie administratora | `tests/test_upgrade_confirmation.py` (widok, CSRF, audyt, inżynier bez komunikatów i z odmową 403) |
| Ostrzeżenie o utracie zmian, zabezpieczenie bieżących danych | wymagane zaznaczenie „Rozumiem…”; bieżące dane w kopii **PRE_ROLLBACK** przed odtworzeniem | `test_rollback_needs_the_acknowledgement…`, `test_rollback_prepare_saves_current_data…`, test pakietu 10 |
| Zgodność wersji programu i schematu | kontrole: program = wersja danych, schemat bazy = programu, kopia PRE_UPGRADE = schemat poprzedniego programu (pełna weryfikacja przed zleceniem i ponownie w narzędziu) | `test_confirm_refused_when_program_and_data_disagree`, `test_rollback_refused_when_the_copy_does_not_match…`, `test_rollback_prepare_refuses_a_schema_mismatch…` |
| Odzyskanie po awarii lub restarcie | zlecenie w pliku `upgrade_rollback.request`; launcher (okno) dokańcza je przy starcie; tryb bez interfejsu odmawia startu do zakończenia; odtwarzanie z dziennikiem; wynik `upgrade_rollback.result.json` | `test_windows_upgrade_previous` (przerwane zlecenie), test launchera GUI (`PF_INSTALLER_GUI=1`) |

**Zmiana mechanizmu wycofania wykryta przy tej pracy:** dotąd po migracji dane odtwarzał **poprzedni** program, który nie obsługuje nowszego schematu (kopia PRE_RESTORE danych v13 byłaby odrzucona) — wycofanie po pierwszym starcie zostawiłoby starszy program na danych v13. Teraz odtworzenie (z kopią PRE_ROLLBACK) wykonuje **bieżący** program przed zamianą katalogów (`ops rollback-prepare`), a poprzedni tylko potwierdza zgodność.

**Błąd wykryty w teście pakietu:** odpowiedź na „Wycofaj aktualizację” czekała ok. 26 s, bo Windows wstrzymywał pierwsze uruchomienie świeżo zainstalowanego `Maintenance.exe`. Poprawka `a22ae7a`: narzędzie startuje w osobnym wątku, odpowiedź najwyżej po kilku sekundach; nieudane wycofanie anuluje zlecenie i jest opisane w panelu, dopóki aktualizacja czeka na decyzję.

## Testy użyteczności (symulowane, DEMO-F)

Każdy krok to odnośnik obecny na bieżącej stronie (test zawodzi, jeśli go nie ma). Kliknięcia liczone od Pulpitu po zalogowaniu; wpisywanie tekstu i potwierdzenia bezpieczeństwa nie są liczone. Czas = suma odpowiedzi serwera w teście (klient testowy), nie czas człowieka. Porównanie z Beta 1 — analiza nawigacji `f571494` (po zalogowaniu: pulpit pierwszego projektu; menu projektu + „Więcej”).

| Scenariusz | Sprint 11 | Beta 1 | Uwagi |
|---|---:|---:|---|
| Inżynier: znaleźć swoje zadania | 0 | 0–1 | Beta 1: tylko pierwszy projekt; inne przez przełącznik |
| Inżynier: wszystkie swoje zadania | 1 | 1 na projekt | teraz ze wszystkich projektów naraz |
| Inżynier: sprawdzić blokadę i jej wpływ | 1 | — | Beta 1: przyczyna na pulpicie, analizy wpływu nie było |
| Inżynier: znaleźć projekt | 1 | 2 | skrót „Twoje projekty” na Pulpicie |
| Inżynier: otworzyć dokumentację | 1 | 1 | |
| Inżynier: utworzyć zadanie dodatkowe | 1 | 2 | formularz na Pulpicie |
| Inżynier: sprawdzić harmonogram | 1 | — | Beta 1: lista terminów, nie Gantt |
| Inżynier: znaleźć pomoc | 2 | — | Beta 1: brak pomocy w aplikacji |
| Kierownik: przegląd projektów | 1 | 1 | |
| Kierownik: zagrożenie i osoba odpowiedzialna | 1 | 1 | teraz z osobami dalszych etapów |
| Kierownik: przejście do zależności (z analizy) | +1 | 2 (Więcej → Przepływ) | |
| Kierownik: Gantt | 1 (ze skrótu) | — | |
| Kierownik: statystyki do rekordów | 2 | — | Beta 1: brak strony statystyk i list rekordów |

Wszystkie scenariusze ≤ 3 kliknięć (budżet spec. §5). Cel „podstawowa obsługa w 5 minut bez dokumentacji” — **niezweryfikowany na ludziach**; uzasadnienie projektowe: pierwszy ekran odpowiada na trzy pytania, wprowadzenie 4 punkty, pomoc w menu.

## Wyniki testów

| Obszar | Test | Wynik |
|---|---|---|
| Silnik planowania | `tests/test_planning.py` — daty bez wymyślania, koniec przed startem, kolory, kamienie milowe, cykle, ścieżka krytyczna tylko z kompletnych danych i tylko dla koordynatora, projekcja roli, wpływ (fakty/wnioski, ACL), mapa, 5000 zadań < 3 s | PASS (12) |
| Widoki Sprintu 11 | `tests/test_sprint11_web.py` — menu, zakładki, ACL nowych stron, szybkie zadania (z projektem, bez projektu, cudze 404, reguła przypisania, CSRF), formularz bez obcych nazwisk, statystyki (tylko kierownik, liczba = rekordy), harmonogram w projekcji, API mapy (ACL), wpływ, pomoc, wyszukiwarka, źródło Harmonogram, ACL `TaskPlan`, migracja v13, konsola cp1252 | PASS (21) |
| Ścieżki użytkownika | `tests/test_usability_paths.py` | PASS (3) |
| DEMO-F | `test_demo_f`, `test_management_demo` (15 kroków, raport odtwarzalny) | PASS |
| Przeglądarka rzeczywista | `PF_BROWSER_TESTS=1 tests/test_browser_smoke.py` — 14 stron × kierownik i rola działowa (+ Statystyki) × laptop/telefon × jasny/ciemny: HTTP 200, bez błędów JS/CSP, bez poziomego przewijania, fokus widoczny; logowanie wszystkich kont obu demonstracji | PASS (3) |
| Wydajność | `tools/bench_http.py --page …` | p95 < 500 ms przy ~2000 zadań × 4 użytkowników dla wszystkich nowych stron (najgorzej Statystyki w trakcie importów: 350 ms); 5000 zadań: harmonogram w trakcie importów 530 ms (powyżej progu) |
| Gantt w przeglądarce | 5008 zadań, Chrome, 1366×768 | gotowe ~160 ms, 31 wierszy w DOM, ~16 ms/klatkę przy przewijaniu |
| Regresja (przed ostatnimi poprawkami) | `python -X warn_default_encoding -m pytest -q` | 796 passed, 1 failed, 22 skipped — błąd: etykieta rodzaju `IOPoint` w polityce pól współdzielonych (poprawiona, `test_organisation` 8 passed) |
| Regresja końcowa (`1c60419`) | Windows `python -X warn_default_encoding -m pytest -q` | **800 passed, 22 skipped** (5 live, 3 przeglądarkowe bez `PF_BROWSER_TESTS`, 14 pakietowe bez `PF_INSTALLER_TESTS`), 0 failed |
| Zbudowany pakiet (przebieg 1) | `PF_INSTALLER_TESTS=1 tests/test_windows_installer.py` (bieżący + 9.9.9-upgrade-test), pakiet z drzewa roboczego po `d8e4595` (bez dwóch późniejszych zmian szablonów) | **14 passed** (19 min) — w tym kroki 05/07/09/10/11, które padały w CI Beta 1 |
| Zbudowany pakiet (końcowy) | ten sam test na pakiecie zbudowanym z czystego drzewa `28ecdce`: `dist\ProjectFlowAI-Setup-x64.exe`, 39 704 576 B, SHA-256 `e6515baefeba4525f51c525d199bdb14b62232f89d6507054718e986c26e99bb` (lokalny, niepodpisany, nieopublikowany; wersja w pakiecie `0.2.0-beta.1`) | **14 passed** (19 min) |
| CI | GitHub Actions, run 46711933967 (`push`, `e83e121`) | **zielone**: Linux 799 passed / 23 skipped + przeglądarka 3 passed; Windows 800 passed / 22 skipped + zbudowany pakiet 14 passed (krok, który w Beta 1 był czerwony) |
| Kandydat 0.3.0-beta.1 (`d0c0b5b`), CI | runy 46737654208, 46737694248, 46737649924, 46737658039 | **zielone**: Linux 811/24 + 3; Windows 812/23 + pakiet 14 |
| Kandydat 0.3.0-beta.1 (`d0c0b5b`), lokalnie | regresja, przeglądarka, pakiety | **812 passed / 23 skipped**; przeglądarka **3 passed**; pakiet końcowy (SHA-256 `16ef7c8d…a0a6`) **15 passed** (14 kroków + aktualizacja z 0.2.0-beta.1) |
| Ręczne potwierdzenie aktualizacji (`2fad326`), lokalnie | regresja, przeglądarka, pakiet z `a22ae7a` (SHA-256 `eca8178b…a775`) | **827 passed / 24 skipped**; przeglądarka **3 passed**; pakiet **15 passed** (14 kroków + pełny scenariusz z 0.2.0-beta.1); okno launchera **1 passed** po poprawce testu. CI: uruchamiane przy wypchnięciu, wynik na PR |

## Ograniczenia (świadome, do decyzji)

- **Badania z użytkownikami nie były wykonane** — tylko scenariusze symulowane. Rekomendacja: 3–5 osób w pilotażu (formularze `docs/pilot/`).
- **Historia statystyk** wymaga kilku dni importów; w DEMO-F (jeden dzień biznesowy) wykres „zaległe w czasie” pokazuje komunikat o braku danych.
- **Data wykonania** zadania nie jest znana — tylko data wykrycia zakończenia w imporcie; wykrycie po terminie nie dowodzi opóźnienia.
- **Ścieżka krytyczna** w dniach kalendarzowych, bez kalendarza pracy i przerw; tylko koniec→start.
- **Harmonogram tylko do odczytu** — propozycje zmian planu w aplikacji nie zostały zrealizowane (spec. dopuszcza wyłącznie jako jawne propozycje; zmiany wprowadza się w Excelu).
- **Wersja aplikacji** pozostała `0.2.0-beta.1` (zmiana numeru = decyzja PO przy kolejnym kandydacie). Dane v13 — program Beta 1 odmówi startu na tych danych (mechanizm „starszy program na nowszych danych”).
- **Pakiet** lokalny, niepodpisany, nieopublikowany.

## Decyzje dla PO

1. ~~Numer wersji i pilotaż~~ — rozstrzygnięte: `0.3.0-beta.1`, podstawa pilotażu P10 (shadow).
2. ~~Harmonogram Excel~~ — rozstrzygnięte: opcjonalne źródło; czy podłączyć go w pilotażu — przy wyborze projektu pilotażowego.
3. Termin i uczestnicy badania z 3–5 pracownikami (decyzja podjęta, badanie przed pilotażem).
4. ~~Czy „Aktywne projekty” mają liczyć także projekty „planowane”~~ — rozstrzygnięte: osobno (realizowane / planowane).
5. ~~Okno wycofania aktualizacji~~ — rozstrzygnięte: ręczne potwierdzenie przez administratora (zrealizowane, sekcja wyżej).

## Punkt wznowienia

`git log --oneline release/v0.2.0-beta.1..feature/sprint-11`, [STATUS.md](STATUS.md), [docs/SPRINT_11.md](docs/SPRINT_11.md).

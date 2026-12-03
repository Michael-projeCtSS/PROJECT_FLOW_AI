# Audyt dopracowania produktu — Sprint 12

**Data:** 2026-12-02/03 · **Gałąź:** `feature/sprint-12-polish` (z `3b1d7fa`, kandydat 0.3.0-beta.1) · **Dane:** wyłącznie syntetyczne (DEMO-F, DEMO-C/A/D, zakład ZK-L3).

## Jak prowadzono audyt

1. **Przeglądarka rzeczywista, a nie tylko kod.** Skrypt na `tools/browser_smoke.py` (systemowy Chrome w trybie headless, CDP, bez nowych zależności) logował się **przez formularz logowania** na każde konto obu demonstracji: DEMO-F (administrator, 7 ról działowych, operator danych) i DEMO (kierownik, elektryk, automatyk, zakupy, montaż, administrator). Przechodził po wszystkich odnośnikach widocznych dla danej roli (BFS, maks. 2 adresy na wzorzec, do 220 widoków na konto). Dla każdego widoku zapisywał: status HTTP, błędy JS i CSP, przewijanie poziome, elementy poza ekranem, ucięte etykiety, brak nazw dostępnych, zdublowane `id` i zrzut ekranu.
2. **Stan wyjściowy zamrożony.** Audyt „przed” uruchomiono na osobnym drzewie roboczym `3b1d7fa`: 954 widoki, 147 wzorców adresów, 15 kont. Dzięki temu poprawki nie zmieniały materiału dowodowego.
3. **Każde potwierdzone znalezisko najpierw odtworzono testem.** Test przed poprawką kończył się błędem, po poprawce przechodzi. Testy: `tests/test_upgrade_restore_point.py`, `tests/test_sprint12_audit.py`, `tests/test_excel_practice.py`, `tests/test_engineering_scenarios.py`, `tests/test_edge_cases.py`.
4. **Po poprawkach** uruchomiono macierz przeglądarkową: 910 widoków w 7 rozdzielczościach i skalach (1920×1080, 1366×768, 1280×720, 1366×768 przy skali 125% i 150%, tablet, 390 px) i w obu motywach (sekcja N). Pozostałe pomiary: wydajność (sekcja O), zrzuty przed/po w tej samej rozdzielczości na tych samych danych (`docs/screenshots/sprint12/`).

Priorytety: **P0** bezpieczeństwo, utrata danych, awaria krytyczna · **P1** błędne działanie lub zablokowanie pracy · **P2** ergonomia i użyteczność · **P3** wygląd i drobne niespójności.

## Podsumowanie

| Priorytet | Znalezisk | Naprawione | Udokumentowane jako ograniczenie |
|---|---:|---:|---:|
| P0 | 1 | 1 | 0 |
| P1 | 16 | 16 | 0 |
| P2 | 34 | 34 | 0 |
| P3 | 11 | 11 | 0 |

Wynik audytu „przed” (954 widoki): **0 błędów JavaScript i CSP**, 0 przewijania w poziomie na 1366 px. Znaleziono jednak 1 błąd serwera (HTTP 500), 36 martwych odnośników (`/p//…`), 39 odnośników do widoków niedostępnych dla danej roli (403) i 7 do stron z błędem 400. Menu „Więcej” i dymki pomocy wychodziły poza prawą krawędź ekranu w 226 widokach. Historia operacji miała do 33 ekranów długości.

## Znaleziska

Kolumna „Test” wskazuje test, który przed poprawką nie przechodził, a po poprawce przechodzi (regresja). „Dowód przed” to wynik audytu lub test na `3b1d7fa`; „dowód po” to wynik po poprawce.

### M — aktualizacje, wycofanie, pakiet diagnostyczny (hipotezy PO zweryfikowane testami)

| ID | P | Problem | Odtworzenie | Wpływ | Poprawka | Dowód przed → po | Test |
|---|---|---|---|---|---|---|---|
| M-01 | P0 | Wycofanie przywracało **najnowszą** kopię PRE_UPGRADE, a nie kopię tej aktualizacji. Między wersjami o tym samym schemacie przywracało dane sprzed chwili, czyli **po** aktualizacji. | Kopia PRE_UPGRADE wykonana po aktualizacji (np. `ops backup --reason PRE_UPGRADE`) → „Wycofaj aktualizację” | Ciche przywrócenie niewłaściwego stanu; przy różnych schematach wycofanie odmawiało pomimo istnienia właściwej kopii | Kopia tej aktualizacji jest zapisywana przy pierwszym starcie (`app_version.json: pre_upgrade`) i wiązana ze zleceniem nazwą i SHA-256. `Maintenance.exe` weryfikuje i przekazuje tę samą kopię (`rollback-prepare <kopia>`). | 21 testów nieudanych → 0 | `test_upgrade_restore_point.py::test_a_pre_upgrade_copy_made_after_the_upgrade_is_not_its_restore_point` |
| M-02 | P1 | Kopia utworzona po zleceniu zastępowała punkt przywrócenia | Zlecenie wycofania → nowa kopia PRE_UPGRADE → narzędzie | Jw. | Narzędzie używa wyłącznie kopii ze zlecenia; inna treść pod tą nazwą lub jej brak → odmowa, nic nie zmienione | nieudany → przechodzi | `…::test_a_later_copy_never_replaces_the_requested_restore_point`, `…::test_a_replaced_or_missing_restore_point_stops_the_rollback`, `…::test_a_tampered_request_never_points_outside_the_backups` |
| M-03 | P1 | Zatwierdzenie i wycofanie mogły zostać przyjęte jednocześnie (dwie karty, dwóch administratorów) | Zatwierdzenie w trakcie sprawdzania zlecenia wycofania | Usunięty katalog poprzedniej wersji przy zleconym wycofaniu | Jedna decyzja naraz: blokada procesu i pliku (`upgrade_decision.lock`); `Maintenance.exe` odmawia wycofania zatwierdzonej aktualizacji | zatwierdzenie przyjęte → odmowa „trwa wycofywanie” | `…::test_confirmation_and_rollback_exclude_each_other` |
| M-04 | P1 | Zatwierdzenie wcześniejszej aktualizacji tej samej wersji zatwierdzało kolejną | Zatwierdzenie → powrót do poprzedniej → ponowna aktualizacja do tej samej wersji | Utrata możliwości wycofania bez decyzji administratora | Decyzja jest związana z kopią tej aktualizacji (`pre_upgrade` w decyzji i w `Cleanup`) | nieudany → przechodzi | `…::test_a_confirmation_of_an_earlier_upgrade_does_not_confirm_this_one` |
| M-05 | P2 | Drugie odtwarzanie w tej samej sekundzie nie mogło się zakończyć (katalog `pre-restore-<czas>` już istniał) | Przerwane wycofanie ponowione natychmiast | Dziennik odtwarzania „zawieszony” | Unikalna nazwa katalogu | `PermissionError` → przechodzi; kopie PRE_ROLLBACK zachowane | `…::test_an_interrupted_rollback_is_repeated_with_the_same_restore_point` |
| M-06 | P1 | Pakiet diagnostyczny: ścieżki ze spacjami ucinane po pierwszej spacji, np. pozostawało nazwisko z `C:\Users\Jan Kowalski\…`. Loginy z dziennika decyzji o aktualizacji trafiały do wyciągu dziennika. | `scrub(r'C:\Users\Jan Kowalski\…')` | Dane osobowe w pakiecie dla wsparcia IT | Cała ścieżka usuwana; dziennik bez loginów (kto zdecydował — audyt i `upgrade_decision.json`) | nieudany → przechodzi | `…::test_paths_with_spaces_are_removed_whole`, `…::test_decisions_leave_no_login_in_the_log` |
| M-07 | — | Hipotezy bez błędu: dane PRE_ROLLBACK zachowane (rotacja ich nie usuwa), historia decyzji poprawna, zwykły użytkownik bez dostępu do operacji | testy | — | bez zmian | potwierdzone | `test_upgrade_confirmation.py`, `…::test_after_the_rollback_the_data_belongs_to_the_previous_version` |
| M-08 | P2 | Po wycofaniu `app_version.json` wskazywał wersję wycofaną, więc ponowna aktualizacja nie wykonywała własnej kopii przy starcie | Wycofanie → ponowna aktualizacja bez uruchamiania poprzedniej wersji | Stary punkt przywrócenia | Po odtworzeniu dane należą do poprzedniej wersji | nieudany → przechodzi | `…::test_after_the_rollback_the_data_belongs_to_the_previous_version` |
| M-09 | P1 | **Regresja poprawki M-01/M-02, znaleziona testem zbudowanego pakietu (etap Q).** Zlecenie wycofania bez nazwy kopii (format 0.3.0-beta.1 albo zapisane ręcznie przed awarią) było odrzucane przez `ops rollback-prepare`, choć `Maintenance.exe` sprawdził już kopię tej aktualizacji | Pakiet 0.2.0-beta.1 → 0.3.0-beta.2, zlecenie zapisane przed „awarią”, `Maintenance.exe /rollback /S` | Przerwanego wycofania nie dało się dokończyć (bez zmian w danych i programie — odmowa „nic nie zmieniono”) | Zlecenie bez nazwy kopii → kopia zapisana dla tej aktualizacji, tak jak w `Maintenance.exe`; zlecenie z nieprawidłową lub podmienioną kopią nadal odrzucane | pakiet z `820c331`: kod 2 → pakiet z poprawką: patrz `VERIFY.md` | `…::test_a_request_without_a_named_copy_uses_the_restore_point_of_this_upgrade`, `test_windows_upgrade_previous.py` (pakiet) |

### A — błędy i ślepe zaułki znalezione przez przejście wszystkich widoków

| ID | P | Problem | Odtworzenie | Wpływ | Poprawka | Dowód przed → po | Test |
|---|---|---|---|---|---|---|---|
| A-01 | P1 | **HTTP 500** w raporcie działowym przy pustej lub nieznanej roli (`ValueError: UNKNOWN_ROLE`) | DEMO, kierownik: Raporty → „Działowy” w projekcie bez mapy działów | Awaria widoku | Nieznana rola → odmowa (403) | 500 → 200/403 | `test_sprint12_audit.py::test_a01_…` |
| A-02 | P1 | Strona źródła danych administratora pokazywała zakładki projektu z pustym kodem: 18 martwych odnośników `/p//…` (konflikt zmiennej `access`) | Administracja → Źródła → źródło | Martwe odnośniki, 404 | Zmienna przemianowana (`io_access`) | 36 wystąpień w audycie → 0 | `…::test_a02_…` |
| A-03 | P2 | Pomoc prowadziła do miejsc niedostępnych dla czytelnika (`/stats` dla inżyniera, `/admin` dla użytkownika) | Inżynier: Pomoc → „Monitorowanie postępu” → „Statystyki” | 403 zamiast pomocy | Przyciski tylko do miejsc dostępnych; treść tematu bez zmian | 39 odnośników 403 → 0 | `…::test_a03_…` |
| A-04 | P2 | Administrator techniczny: odnośnik „Karty urządzeń” (403) i „Importuj i mapuj plik” (błąd 400) w źródłach | Administracja → Źródła → projekt | Ślepy zaułek | Odnośniki tylko dla uprawnionych; zamiast importu informacja „wykonuje operator danych” | 7× 400 + 2× 403 → 0 | `…::test_a04_…` |
| A-05 | P2 | Historia operacji: jedna lista 500 wierszy (do 33 ekranów) | Administracja → Historia operacji | Nieczytelna | Strony po 50 wierszy z filtrami | 33 ekrany → 1 strona + nawigacja | `…::test_a05_…` |
| A-06 | P2 | Menu „Więcej” i dymki pomocy wychodziły poza prawą krawędź przy 1366 px | Dowolny projekt → „Więcej” | Ucięte pozycje menu | Menu wyrównane do prawej krawędzi przycisku | 226 widoków → 0 | macierz N (`off` = 0) |
| A-07 | P2 | Pulpit administratora zaczynał się przyciskiem operacji serwisowej, nad tytułem strony | /admin | Przypadkowe uruchomienie operacji | Tytuł strony na górze; operacja w zwiniętej sekcji „Operacje serwisowe”, z potwierdzeniem | zrzut przed/po | `test_sprint12_audit.py`, zrzut `admin` |
| A-08 | P3 | Kafle KPI administratora: ucięte etykiety („Aktywni administratorzy”), te same ikony „i” | /admin | Wygląd | Kafle w stylu statystyk, bez ikon dekoracyjnych | zrzut przed/po | macierz N (`clipped` = 0) |

### S — statystyki: każda liczba = lista rekordów

| ID | P | Problem | Odtworzenie | Wpływ | Poprawka | Dowód przed → po | Test |
|---|---|---|---|---|---|---|---|
| S-01 | P1 | Liczby wykresów niezgodne z listą po kliknięciu: „Wszystkie zadania 11” → 0 rekordów; terminowość razem 3 → 1; odcinek osoby „z harmonogramu” → wszystkie zadania osoby | Statystyki → kliknij etykietę wiersza / odcinek | Decyzje na niezgodnych danych | Jedna reguła dla wykresu i listy; odcinki przekazują `part`; suma bez wybranego statusu = wszystkie statusy wykresu | 2 niezgodności (DEMO-F) → 0 we wszystkich liczbach dwóch demonstracji i okresów | `…::test_s01_every_number_…`, `…::test_s06_…` |
| S-02 | P1 | Projekty zakończone, wstrzymane i zarchiwizowane liczone w bieżących zaległościach, blokadach, osobach i działach (a w „zagrożonych” już nie) | Projekt COMPLETED z zadaniem po terminie | Fałszywe zaległości | Bieżące wskaźniki obejmują projekty w realizacji i planowane; projekt zamknięty pokazuje się po wybraniu w filtrze; informacja o pominiętych | 2 → 1 | `…::test_s02_…` (3 statusy), `…::test_s07_…` |
| S-03 | P2 | Niezaliczony test bez planowanej daty nie był zagrożeniem projektu | Test NOK bez daty | Ryzyko niewidoczne | Każdy niezaliczony test + testy po terminie | brak → widoczne | `…::test_s03_…` |
| S-04 | P1 | Projekt bez aktualnych danych liczony jako zero („0 po terminie”) bez ostrzeżenia | Źródło nieaktualne / niedostępne | Fałszywy obraz „wszystko w porządku” | Ostrzeżenie z listą projektów i datą ostatniego odczytu: „zero nie oznacza braku zaległości” | brak → baner | `…::test_s04_…` |
| S-05 | P3 | „Oczekujące decyzje” nie podlegają filtrowi działu/osoby — bez informacji | Filtr działu | Niejasność | Definicja wskaźnika mówi o tym wprost | — | `…::test_s05_…` |
| S-06 | P2 | Odmiana liczebników: „1 otwartych”, „3 zad.”, „materiał(y)”, „1 zadań” | Mapa działów, statystyki, harmonogram | Wygląd i zrozumiałość | `plural()` w całym interfejsie | — | `test_sprint12_audit.py::test_k01_…` (11 przypadków) |

### D — ekrany

| ID | P | Problem | Wpływ | Poprawka | Dowód przed → po |
|---|---|---|---|---|---|
| D-01 | P2 | Pulpit 1366×768: pierwsze zadanie zaczynało się na wysokości ~555 px (wprowadzenie 150 px, skróty projektów, formularz) | Najważniejsze poza pierwszym ekranem | Wprowadzenie zwinięte do jednej linii; trzy pytania od razu pod licznikami; formularz i skróty pod nimi | zrzuty `pulpit-*`: ~555 px → ~270 px |
| D-02 | P2 | Skróty projektów: 5 odnośników na projekt (30 projektów = ekran odnośników) | Przy wielu projektach pulpit nieużyteczny | ≤ 2 projekty: wiersz skrótów; więcej: do 6 przycisków (ostatnio używane w tej przeglądarce) z menu skrótów + „Wszystkie (N)” | `test_edge_cases.py::test_l07_…` (0/1/5/15/30) |
| D-03 | P2 | „Moje zadania”: dwie osobne listy; zadanie dodatkowe po terminie nie trafiało na górę | Codzienna praca w dwóch miejscach | Jedna lista w grupach: po terminie, na dzisiaj, najbliższe 7 dni, zablokowane i oczekujące, pozostałe, zakończone; zadania dodatkowe oznaczone; przełączniki rodzaju | `test_l08_…`, `test_e08_…` |
| D-04 | P2 | Projekty: brak statusu, kierownika, terminu i zagrożeń; brak filtra statusu | Brak przeglądu portfela | Kolumny i filtry; wiersz bez kart | zrzut `projekty` |
| D-05 | P2 | Dokumentacja: jedna duża karta na dokument (≈4 dokumenty na ekranie) | Przeglądanie rejestru | Tabela: dokument, rewizja, status z datą, dział, **odbiór przez działy**, lokalizacja z kopiowaniem | zrzut `dokumentacja`; `test_e10_…` |
| D-06 | P2 | Urządzenia: karty z surowymi nazwami pól (`cabinet`, `name`, `tag`), opis relacji technicznych, brak wyszukiwania | Trudno znaleźć TAG | Lista z wyszukiwaniem (TAG, nazwa, sygnał, szafa), liczniki sygnałów/testów/zmian, szczegóły po rozwinięciu, polskie nazwy pól, relacje zwinięte | zrzut `urzadzenia`; `test_e01_…` |
| D-07 | P2 | Nagłówek projektu: osobny wiersz z kodem, zakładki, dwie linie „aktualność techniczna / biznesowa” — treść od ~330 px | Mniej treści na ekranie | Kod projektu w wierszu zakładek; stan danych w jednej zwiniętej linii (pełny opis po rozwinięciu) | zrzuty: ~90 px więcej treści |
| D-08 | P3 | Daty łamane w komórkach tabel („2026-12-\n14”) | Czytelność | Daty i kody bez łamania | zrzuty `materialy`, `zadania` |
| D-09 | P2 | Analiza wpływu: pusta strona z listą rozwijaną | Dodatkowy krok | Lista bieżących problemów z „Pokaż wpływ” | zrzut `wplyw` |
| D-10 | P2 | Asystent: „intencja”, „snapshot”, „kompletność: FULL”, kody (`HANDOFF_READY`, `PENDING → READY`), czas UTC; 13 propozycji pytań | Odpowiedź niezrozumiała dla inżyniera | Odpowiedź po polsku z etykietami i czasem lokalnym; nowsza na górze; źródła i szczegóły techniczne zwinięte; 5 pytań + „Więcej”. **Informacja o zewnętrznym modelu, przekazywanych danych i ograniczeniach pozostaje widoczna.** | zrzut `asystent`; `test_copilot*.py` |
| D-11 | P2 | FAT/SAT: brak informacji, że zaliczenie testów nie jest odbiorem | Ryzyko błędnej interpretacji | Tekst na stronie | `test_e05_…` |
| D-12 | P3 | Statystyki: odnośnik „Symulator reguł” (funkcja administracyjna) | Niespójność | Usunięty ze statystyk | — |
| D-13 | P3 | Podpowiedź wyszukiwarki ucięta przy 1366 px | Wygląd | „Szukaj: zadanie, TAG, dokument…” (pełny opis w podpowiedzi) | zrzuty |
| D-14 | P2 | Ustawienia konta: szczegóły techniczne sesji dla każdego, brak „Zmień hasło” | Zbędna treść, brak potrzebnej akcji | Szczegóły tylko dla administratora; przycisk zmiany hasła | — |
| D-15 | P3 | „Harmonogram projektu →” prowadził do listy zadań; „Przepływ informacji” — stara nazwa | Mylące | „Zadania projektu”, „Powiązania” | — |

### B, C, K, N — wygląd, oznaczenia AI, język, dostępność

| ID | P | Problem | Poprawka | Dowód przed → po |
|---|---|---|---|---|
| B-01 | P2 | Sześć nakładających się arkuszy (843 reguły, 59 selektorów definiowanych wielokrotnie, 88 nieużywanych, 31 rozmiarów czcionki, 18 promieni zaokrągleń) | Siedem modułów: `tokens`, `base`, `components`, `layout`, `views`, `visuals`, `utilities`. Kaskada rozwiązana programowo, reguły nieużywane usunięte, tokeny skali (czcionki 11–26 px, odstępy 4 px, wysokości kontrolek 34/28 px, promienie 4–10 px) — szczegóły w [DESIGN.md](../DESIGN.md) | Przed przełączeniem porównano style obliczone dla 116 812 elementów (43 strony × 4 rozdzielczości × 2 motywy). Różnice wynikały tylko z dwóch reguł (szerokość listy wyboru projektu i odstęp na telefonie). Wynik konsolidacji: 79 różnic na jednej stronie (formularz ustawień). |
| C-01 | P3 | Ikona „iskry” przy regułach automatyzacji; okno launchera „ProjectFlow AI”; baner asystenta „(bez modelu LLM)” na każdej wizycie | Ikona przepływu; okno, ikona w zasobniku i komunikaty launchera „ProjectFlow” (plik EXE, skrót, katalogi i mechanizmy bez zmian); opis działania asystenta zwinięty. Przy zewnętrznym modelu baner zostaje. | — |
| K-01 | P2 | Żargon i kody: „snapshot”, „walidacja”, „kontrakt P00/P02”, kody błędów źródeł (`SCHEMA_MISMATCH`) | „wersja danych”, „odczyt”; każdy kod błędu źródła z opisem i sposobem naprawy (kod zostaje obok dla administratora) | `test_excel_practice.py::test_every_source_error_code_has_words` |
| N-01 | P3 | Kontrast poniżej WCAG AA: odnośnik „Przejdź do treści” w trybie ciemnym (2,8:1), inicjały działów (3,0:1), liczniki „ciche” (półprzezroczyste) | Tło granatowe, ciemniejsze tony, kolor zamiast przezroczystości | 651 → 0 (w macierzy N poza elementami nieaktywnymi) |

### J — Excel w praktyce (szczegóły: `tests/test_excel_practice.py`, 25 przypadków)

| ID | P | Problem | Poprawka |
|---|---|---|---|
| J-01 | P1 | Indeks zapisany jako **liczba 4712 z formatem 000000** (typowe w kartotekach) czytany jako „4712” — identyfikator niezgodny z ekranem Excela i z innymi plikami | Liczba całkowita z formatem samych zer czytana tak, jak ją widać (004712); w kolumnie liczbowej pozostaje liczbą |
| J-02 | P1 | Scalone komórki w danych: wartość tylko w pierwszym wierszu, pozostałe **po cichu puste** | Uwaga w podglądzie importu z zakresem (np. `C2:C4`) i sposobem naprawy; scalony tytuł nad tabelą nie jest problemem |
| J-03 | P1 | „nan”, „inf” przyjmowane jako liczby | Odrzucane z komunikatem |
| J-04 | P2 | Nagłówki z łamaniem wiersza (Alt+Enter) i podwójnymi spacjami | Normalizowane; zatwierdzone wcześniej przypisania nadal działają |
| J-05 | P2 | Liczby z twardą spacją tysięcy („1 234”) odrzucane | Przyjmowane |
| J-06 | P2 | Komunikaty techniczne: „niepoprawna wartość (date)”, „formuły … niedozwolone”, kody bezpieczeństwa pliku | Każdy komunikat mówi, co poprawić (format daty, kolumna z formułą i „Wklej specjalnie → Wartości”, dozwolone statusy po polsku) |
| J-07 | P2 | Nagłówki wykrywane tylko w pierwszych 15 wierszach | 30 wierszy |
| J-08 | P2 | Nowe kolumny w pliku po aktualizacji nie były sygnalizowane | Uwaga „Kolumny spoza przypisania (nie są importowane)” |

### H, L, F, G — scenariusze, przypadki brzegowe, harmonogram, mapa

| ID | P | Problem | Poprawka | Test |
|---|---|---|---|---|
| H-01 | P2 | Odczyt odroczony (plik zablokowany przez Excel lub w trakcie zapisu) — do 30 min widok „Dane aktualne” bez słowa o nieudanej próbie | „Ostatnia próba odczytu odroczona: … Pokazano ostatni poprawny stan” w źródłach projektu i administracji; po 3 próbach „Źródło niedostępne” | `test_engineering_scenarios.py::test_e07_…` |
| L-01 | P2 | Podwójne kliknięcie lub ponowne wysłanie formularza tworzyło dwa zadania | Formularz wysyłany raz (przeglądarka) + serwer traktuje ten sam formularz w ciągu 30 s jako to samo zadanie | `test_edge_cases.py::test_l03_…` |
| L-02 | P1 | Okno potwierdzenia: Esc zachowuje poprzednią odpowiedź „ok”, więc kolejne pytanie na tej samej stronie mogło zostać potwierdzone bez zgody. Gubiona była też wartość naciśniętego przycisku. | Odpowiedź czyszczona przed pytaniem; `requestSubmit(przycisk)` | `test_edge_cases.py::test_l09_…` |
| F-01 | P2 | Gantt: przy nakładających się zadaniach strzałka wchodziła w pasek od prawej, wskazując w lewo | Trasa wokół, przez przerwę między wierszami, zawsze wchodzi w następnika od lewej; zależność z planem startu przed końcem poprzednika — przerywana bursztynowa z opisem | przeglądarka, zrzut `harmonogram` |
| F-02 | P2 | Zależności do wierszy ukrytych (filtr, zwinięta grupa) znikały bez informacji | „N zależności prowadzi do ukrytych wierszy — nie jest rysowana” | pomiar F (licznik) |
| F-03 | P3 | Pierwszy miesiąc osi bez nazwy | Nazwany, gdy jest miejsce | zrzut |
| F-04 | P3 | Zwinięta grupa bez zakresu dat | Cienki pasek od pierwszej do ostatniej daty widocznych zadań grupy (bez szacowania) | zrzut |
| F-05 | P1 | (wykryte w trakcie sprintu, w kodzie F-01) przerywane linie przez dziesiątki tysięcy pikseli — przewijanie 2000 zadań 386 ms/klatkę, 5000 zadań zawieszenie | Linie przycinane do okna; pomiar powtórzony dwukrotnie | 2000/5000 zadań: 16,6 ms/klatkę |
| O-01 | P1 | Projekty i Wyszukiwarka nie korzystały ze wspólnej kolejki widoków (PF-008): przy 2000 zadań i 4 równoległych użytkownikach p95 507 ms i 500 ms (cel < 500 ms), przy 29–30 ms dla jednego użytkownika | Obie strony w tej samej kolejce co widoki projektu | p95 507 → 138 ms, 500 → 116 ms | `test_edge_cases.py::test_o01_…` |
| F-06 | P2 | Ograniczenie CPM: daty rzeczywiste i postęp nie są uwzględniane — nie było tego na liście ograniczeń | Dopisane do ograniczeń na stronie | — |
| G-01 | P2 | Mapa: kilka relacji jednej pary nakładało się, krawędzie „wstecz” (cykl) przechodziły przez węzły | Relacje obok siebie; krawędzie wstecz pod węzłami, w tej samej kolumnie — łukiem z prawej | zrzut `powiazania` |
| G-02 | P2 | Szczegóły węzła: surowe statusy (`IN_PROGRESS`), „Czeka na / wejścia” | „Potrzebuje od”, „Czekają na to”, „Do wyjaśnienia”; etykiety polskie; „Wyczyść wybór” | — |
| G-03 | P3 | Mała mapa w dużej pustej karcie | Wysokość dopasowana do sieci | zrzut |

## Czego audyt nie zmienił świadomie

- Mechanizmy bezpieczeństwa (ACL, CSRF, CSP, rozdział obowiązków) — bez zmian; w miejscach zmienionych w tym sprincie dodano testy granic (np. E09, A-04).
- Formuły w plikach Excel nadal blokują import (aplikacja nie przelicza i nie ocenia formuł — zasada CLAUDE.md); komunikat mówi teraz, w której komórce i jak to naprawić.
- „Moje zadania” pokazują zadania **działów** użytkownika, nie tylko jego osobiste (pole „odpowiedzialny” w arkuszu jest tekstem, nie kontem) — propozycja w backlogu ([ENGINEERING_VALIDATION.md](ENGINEERING_VALIDATION.md)).

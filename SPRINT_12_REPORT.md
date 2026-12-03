# Sprint 12 — Final Product Polish & Engineering Validation — raport końcowy

**Product Owner:** Michał Gomółka · **Gałąź:** `feature/sprint-12-polish` (z kandydata `release/v0.3.0-beta.1` @ `3b1d7fa`) · **Data:** 2026-12-02/03
**Audyt:** [docs/PRODUCT_POLISH_AUDIT.md](docs/PRODUCT_POLISH_AUDIT.md) · **Walidacja inżynierska:** [docs/ENGINEERING_VALIDATION.md](docs/ENGINEERING_VALIDATION.md) · **Zrzuty przed/po:** [docs/screenshots/sprint12/](docs/screenshots/sprint12/) · **Wydajność:** [docs/PERFORMANCE.md](docs/PERFORMANCE.md) · **System projektowy:** [DESIGN.md](DESIGN.md)

Zasada sprintu: *skomplikowany ma być silnik, a nie obsługa aplikacji.* Pracę zaczęto od audytu całego produktu w prawdziwej przeglądarce: 15 kont, 954 widoki. Każde potwierdzone znalezisko najpierw odtworzono testem, potem poprawiono. Wynik: **61 znalezisk naprawionych** (P0: 1, P1: 16, P2: 34, P3: 11), 0 zostawionych jako blocker. Jedno z nich (M-09) wykrył dopiero test zbudowanego instalatora na końcu sprintu: była to regresja własnej poprawki P0.

## Punkt startowy

CI kandydata `3b1d7fa` (feature/sprint-11, push i `pull_request`): **zielone** (runy 46975064409, 46975072423). Wyniki lokalne kandydata: regresja 827 passed / 24 skipped, przeglądarka 3, pakiet 15 + okno launchera 1 ([VERIFY.md](VERIFY.md)). `docs/PROJECT_CONTEXT.md` nie istniał — utworzony w tym sprincie.

## Najważniejsze ustalenia

1. **P0 — wycofanie aktualizacji mogło przywrócić niewłaściwe dane.** Narzędzie brało najnowszą kopię PRE_UPGRADE, nie kopię tej aktualizacji. Między wersjami o tym samym schemacie po cichu przywracało dane już po aktualizacji. Hipotezy PO z etapu M potwierdziły się w czterech miejscach (M-01…M-04), a jedna dodatkowa usterka wyszła przy ponawianiu (M-05). Odtworzone 21 nieudanymi testami, naprawione: kopia jest związana z aktualizacją i ze zleceniem (SHA-256), decyzje się wykluczają. Test pierwszego zbudowanego instalatora wykazał, że po tej poprawce przerwanego wycofania nie dało się dokończyć (M-09; dane bez zmian). Poprawiono to, a instalator zbudowano i przetestowano ponownie.
2. **Statystyki nie zawsze były prawdziwe.** Część liczb nie odpowiadała liście rekordów po kliknięciu. Zakończone projekty zawyżały zaległości, a projekt bez danych wyglądał na „0 po terminie” (S-01…S-04). Teraz test sprawdza **każdą** liczbę strony statystyk obu demonstracji.
3. **Excel z prawdziwego biura:** indeks 004712 zapisany jako liczba z formatem był czytany jako 4712. Scalone komórki dawały po cichu puste pola, a „nan” przechodził jako liczba (J-01…J-03).
4. **Wydajność:** Projekty i Wyszukiwarka przekraczały 500 ms przy 4 użytkownikach (O-01). Własna regresja sprintu w Gantcie (F-05) została złapana pomiarem w przeglądarce i naprawiona przed końcem.
5. **Wygląd:** sześć nakładających się arkuszy CSS → siedem modułów z tokenami. Zwarty układ: zadania Pulpitu na pierwszym ekranie 1366×768, kod projektu w wierszu zakładek, stan danych w jednej linii.

## Definition of Done

| Kryterium | Stan | Dowód |
|---|---|---|
| Wszystkie główne ekrany przejrzane | spełnione | audyt: 15 kont, 954 widoki (stan wyjściowy); macierz po poprawkach: 910 widoków × 7 rozdzielczości i skal, oba motywy |
| Wygląd spójny i profesjonalny | spełnione (ocena techniczna) | DESIGN.md „Sprint 12”, 16 par zrzutów przed/po |
| Usunięte zbędne oznaczenia AI | spełnione | C-01, D-10; informacja o zewnętrznym modelu i zakresie danych zachowana |
| Obsługa prosta, podstawowe zadania łatwo dostępne | spełnione (symulacja) | ścieżki ≤ 3 kliknięć (`test_usability_paths.py`), D-01…D-09 |
| Statystyki poprawne i użyteczne | spełnione | S-01…S-06, `test_s01_every_number_…` |
| Gantt czytelny | spełnione | F-01…F-06, pomiar 20/200/2000/5000 zadań |
| Mapa powiązań przewidywalna | spełnione | G-01…G-03 |
| Instrukcje odpowiadają aplikacji | spełnione | pomoc: nowy temat „Urządzenia, sygnały i testy”, odświeżone zrzuty, odnośniki tylko do dostępnych miejsc (A-03) |
| Scenariusze inżynierskie sprawdzone | spełnione | E01–E10 (`test_engineering_scenarios.py`), ENGINEERING_VALIDATION.md |
| Krytyczne błędy naprawione | spełnione | P0 i wszystkie P1 naprawione |
| Dowody testów przeglądarkowych | spełnione | macierz N, `test_browser_smoke.py` (nowy test Sprintu 12), zrzuty |
| Finalny instalator przetestowany | spełnione | pakiet z `b23dcbf`, SHA-256 `9acdf953…3a98`: 17 passed (instalacja, aktualizacje z 0.2.0-beta.1 i 0.3.0-beta.1, wycofanie, okno launchera) |
| CI zielone | po wypchnięciu | wynik w szkicu PR Sprintu 12 (w chwili zapisu uruchamiane) |
| Ograniczenia udokumentowane | spełnione | sekcja „Ograniczenia” |

## Co zrobiono — według etapów

| Etap | Wynik |
|---|---|
| A. Audyt | [PRODUCT_POLISH_AUDIT.md](docs/PRODUCT_POLISH_AUDIT.md) — każde znalezisko z ID, kategorią, odtworzeniem, wpływem, priorytetem, poprawką, dowodem przed i po oraz testem |
| B. System projektowy | 7 modułów CSS, tokeny (czcionki 11–26 px, odstępy 4 px, kontrolki 34/28 px, promienie 4–10 px), wspólny nagłówek stron, wiersze grup w tabelach, stany zwinięte; równoważność stylów sprawdzona na 116 812 elementach przed zmianą wyglądu |
| C. Wstawki AI | ikona iskry usunięta, launcher „ProjectFlow”, asystent jako zwykła funkcja: odpowiedź, źródła, ostrzeżenie; szczegóły techniczne zwinięte |
| D. Ekrany | Pulpit, Projekty, Moje zadania, Informacje, Dokumentacja, Materiały, Urządzenia i I/O, FAT/SAT, Administracja, Ustawienia — D-01…D-15 |
| E. Statystyki | każda liczba = rekordy; definicje wskaźników przy kafelkach; projekty zamknięte i bez danych obsłużone |
| F. Gantt | strzałki, zależności ukryte, zakres zwiniętych grup, oś, ograniczenia CPM uzupełnione, 60 kl./s przy 5000 zadań |
| G. Mapa | relacje równoległe, krawędzie cykli, szczegóły „Potrzebuje od / Czekają na to / Do wyjaśnienia”, wyczyszczenie wyboru, ACL bez zmian (E09) |
| H. Inżynieria | 17 etapów cyklu projektu, E01–E10 przez prawdziwe formularze, odczyt odroczony widoczny (H-01) |
| I. Role | 8 ról: problemy, co rozwiązuje, braki, zbędne funkcje, kroki — ENGINEERING_VALIDATION.md §3; backlog B-01…B-08 |
| J. Excel | 25 przypadków (`test_excel_practice.py`), J-01…J-08 |
| K. Język | „wersja danych”, „odczyt”, opisy błędów źródeł słowami, odmiana liczebników, polskie etykiety pól |
| L. Przypadki brzegowe | pusta instalacja, użytkownik bez projektów, długie i nietypowe tytuły, błędne wartości, wygasła sesja, podwójne wysłanie, okno potwierdzenia, 0/1/5/15/30 projektów (`test_edge_cases.py`) |
| M. Aktualizacje i bezpieczeństwo | M-01…M-08 (`test_upgrade_restore_point.py`) |
| N. Przeglądarka | macierz: 1920×1080, 1366×768, 1280×720, 1366×768 przy 125% i 150%, tablet, 390 px; oba motywy |
| O. Wydajność | wszystkie podstawowe strony przy 2000 zadań i 4 użytkownikach p95 < 500 ms (po O-01); renderowanie Gantta zmierzone |
| P. Ocena | sekcja „Ocena produktu” |
| Q. Wydanie testowe | sekcja „Wyniki testów” |

## Ocena produktu (techniczna, 0–10)

Ocena opiera się na testach, pomiarach i przeglądzie ekranów. **Nie jest wynikiem badań z użytkownikami — tych jeszcze nie przeprowadzono.**

| Kategoria | Ocena | Uzasadnienie i dowody |
|---|---:|---|
| Wygląd | 8 | spójny system z tokenami, zwarty układ, oba motywy bez błędów (macierz N); bez dedykowanego projektanta i bez opinii użytkowników |
| Spójność interfejsu | 8 | jeden nagłówek, jedne tabele i liczniki, wspólny język; część stron administracji ma starsze układy formularzy |
| Ergonomia | 7 | Pulpit i zadania na pierwszym ekranie, ścieżki ≤ 3 kliknięć (symulacja); nie zmierzono na ludziach |
| Łatwość pierwszego uruchomienia | 7 | instalator bez Pythona, kreator administratora, „Pierwsze kroki”; pakiet niepodpisany (ostrzeżenie Windows) |
| Codzienna praca inżyniera | 7 | jedna lista zadań w grupach, urządzenia z wyszukiwaniem, asystent; „Moje zadania” = zadania działu, nie osoby (B-01) |
| Codzienna praca kierownika | 8 | zagrożenia, decyzje, statystyki = rekordy, Gantt, wpływ; brak portfela kamieni milowych |
| Przydatność dla automatyki przemysłowej | 7 | E01–E10 spełnione; brak rejestru usterek i kalendarza roboczego (B-02, B-03); zależy od jakości i powiązań plików Excel |
| Poprawność danych | 8 | każda liczba = rekordy, Excel: zera wiodące, scalone komórki, nan; brak wymyślania dat; formuły blokują import |
| Stabilność | 8 | 0 błędów JS/CSP w 910 widokach, regresja i pakiet; po 500 i ślepych zaułkach zostały testy |
| Bezpieczeństwo | 8 | ACL, CSRF, CSP bez zmian; P0 aktualizacji naprawione; pakiet diagnostyczny bez danych osobowych; podpis pakietu i atestacje IT otwarte |
| Wydajność | 7 | p95 < 500 ms przy 2000 zadań / 4 użytkownikach; powyżej (5000 zadań podczas importów) próg przekroczony |
| Instalacja i aktualizacja | 8 | instalator, potwierdzenie aktualizacji, wycofanie z właściwą kopią, testy pakietu; niepodpisany |
| Dokumentacja | 8 | pomoc w aplikacji z aktualnymi zrzutami, dokumenty IT i PO, audyt; część dokumentów historycznych długa |
| Gotowość do pilotażu (shadow) | 7 | technicznie gotowy dla jednego projektu i ≤ 8 osób; warunki: badanie z pracownikami, decyzje IT (podpis, stanowisko, kopie), drugi administrator |

## TOP 10 korzyści dla firmy

1. Jedno miejsce na „co mam zrobić, co mnie blokuje, co się zmieniło” ze wszystkich projektów — bez przeszukiwania folderów.
2. Istniejące pliki Excel zostają źródłem prawdy; nie trzeba zmieniać sposobu pracy działów ani przepisywać danych.
3. Wpływ opóźnienia (np. dostawy falownika) na montaż, FAT/SAT i rozruch widać od razu, z rozdzieleniem faktów ze źródeł od wniosków systemu.
4. Przekazania dokumentacji związane z rewizją — odrzucenie lub zatwierdzenie starej rewizji nie zaciera stanu nowej.
5. Kierownik widzi zagrożenia i decyzje, a każda liczba prowadzi do listy rekordów.
6. Harmonogram i mapa powiązań tworzą się automatycznie z danych, bez ręcznego rysowania i bez wymyślania dat.
7. Urządzenia, sygnały I/O, testy i zmiany jednego TAG-u w jednym miejscu.
8. Zadania dodatkowe z obiektu i rozruchu mają osobę, termin i historię, bez dopisywania do plików.
9. Bezpieczeństwo: dane nie opuszczają komputera, uprawnienia według ról, nic nie jest wysyłane automatycznie, aktualizacje z możliwością wycofania.
10. Uczciwe komunikaty: brak danych, dane nieaktualne i odczyt odroczony są nazwane wprost, a nie zastąpione liczbą.

## Realne ograniczenia

- **Brak badań z użytkownikami** (3–5 pracowników — decyzja PO przed pilotażem); oceny i liczby kroków są techniczne.
- Wartość zależy od jakości plików Excel i od relacji między nimi, które definiuje administrator. Formuły blokują import (aplikacja niczego nie przelicza).
- „Moje zadania” pokazują zadania działów użytkownika (pole „odpowiedzialny” w Excelu jest tekstem, nie kontem).
- CPM: dni kalendarzowe, tylko zależności koniec→start, wyłącznie daty planu (bez dat rzeczywistych i postępu).
- Brak rejestru usterek z cyklem życia, kalendarza roboczego, integracji z ERP, EPLAN, PLC i SCADA (świadomie).
- Wydajność potwierdzona do ~2000 zadań i 4 równoczesnych użytkowników.
- Pakiet niepodpisany; integracje live (SharePoint, Graph, płatne AI) niezweryfikowane; tryb serwerowy COMPANY zablokowany; przeglądarki inne niż Chrome/Edge nietestowane.

## Wyniki testów

Wszystkie poniższe przebiegi zakończyły się kodem 0, chyba że zaznaczono inaczej. Szczegóły: [VERIFY.md](VERIFY.md), [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md).

| Test | Commit | Wynik |
|---|---|---|
| Regresja `python -X warn_default_encoding -m pytest -q` (Windows 11) | `5cd30a5` (kod = `b23dcbf`) | **946 passed, 26 skipped** (bramkowane: 5 live, 4 przeglądarkowe, 17 pakietowych) |
| Przeglądarka `PF_BROWSER_TESTS=1` | `b23dcbf` | **4 passed** |
| `pip check`; DEMO, DEMO-D ×3, DEMO-E, DEMO-F z README | `820c331` (do `b23dcbf` w kodzie zmieniła się tylko funkcja wycofania `ops.rollback_prepare`, której demonstracje nie używają) | bez błędów |
| Pakiet — pierwszy build (`820c331`, `9d7864ea…`) | `820c331` | **15 passed, 2 failed** → M-09, build wycofany |
| Pakiet końcowy 0.3.0-beta.2 (`dist\0.3.0-beta.2\`, SHA-256 `9acdf953066d99498dbf6ff3762d670c9a9c5d673ef7127e37262ea1dc333a98`) | `b23dcbf`, `dirty_sources: false` | **17 passed** (41 min): instalator → 9.9.9, 0.2.0-beta.1 → 0.3.0-beta.2 (migracja, wycofanie, dokończenie przerwanego zlecenia, zatwierdzenie, odmowa starszego programu), okno launchera, 0.3.0-beta.1 → 0.3.0-beta.2 (wycofanie do kopii tej aktualizacji) |
| Macierz przeglądarkowa (etap N) | po poprawkach | 910 widoków, 0 błędów JS/CSP, 0 przewijania w poziomie |
| Wydajność (etap O) | `558bae7` | p95 < 500 ms przy 2000 zadań i 4 użytkownikach |
| GitHub Actions | `b23dcbf` + dokumentacja wyników | uruchamiane po wypchnięciu; wynik w szkicu PR |

Pakiet 0.3.0-beta.1 (`dist\ProjectFlowAI-Setup-x64.exe`, `eca8178b…a775`) nie został nadpisany. Propozycja numeru kolejnego kandydata: **0.3.0-beta.2** — decyzja PO.

## Co Product Owner powinien sprawdzić sam przed pilotażem (ok. 30 minut, konto testowe Windows, dane syntetyczne)

1. **Instalator 0.3.0-beta.2:** suma SHA-256 z [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md); jeśli masz 0.3.0-beta.1 — aktualizacja, Centrum diagnostyki: „czeka na decyzję”; wypróbuj **Wycofaj**, sprawdź, że wracają dane sprzed aktualizacji; zainstaluj ponownie i **Zatwierdź**.
2. **Demonstracja dla kierownictwa** (launcher → Więcej): zaloguj się jako `f-automatyk` — czy pierwsze zadanie jest widoczne bez przewijania na Twoim laptopie? „Moje zadania”: czy kolejność grup jest naturalna?
3. **`f-kierownik`:** Statystyki → kliknij kilka liczb i porównaj z listą; Harmonogram → „Zwiń grupy” (zakres dat grup, licznik ukrytych zależności); Powiązania → kliknij „Montaż”.
4. **`f-akpia`:** Urządzenia → wpisz „FT-201”, rozwiń urządzenie (sygnał, test, zmiana).
5. **Asystent** (`f-kierownik`): „Co zmieniło się w dokumentacji od wczoraj?” — czy odpowiedź jest zrozumiała bez szczegółów technicznych?
6. **Własny plik Excel (kopia, nie oryginał):** podłącz jako źródło w trybie prostym — czy uwagi o budowie arkusza (scalone komórki, nowe kolumny) i komunikaty błędów są zrozumiałe?
7. **Laptop 1366×768, skalowanie Windows 125% i 150%, tryb ciemny:** czy nic się nie nakłada i nie wymaga przewijania w poziomie?
8. **Uprawnienia:** jako `f-montaz` sprawdź, że nie widzisz zadań innych działów poza powiązanymi.
9. **Decyzje dla PO:** przyjęcie numeru 0.3.0-beta.2, termin i uczestnicy badania z 3–5 pracownikami, kolejność backlogu B-01…B-08.

## Punkt wznowienia

Patrz [STATUS.md](STATUS.md) (wpis Sprintu 12) i [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md). **Nie rozpoczynać Sprintu 13 bez decyzji PO.**

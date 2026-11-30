# Sprint 09 — Engineering Workspace & User Experience

**Product Owner:** Michał Gomółka · **Produkt:** ProjectFlow AI — *Engineering. Connected.*
**Baza:** `fix/alpha2-final-hardening` @ `804fc08` (schemat danych v11, kontroli v21) · **Gałąź:** `feature/sprint-09` · PR z bazą `fix/alpha2-final-hardening` (bez scalania do `main`).

Zasada UX: **wchodzę, widzę, wiem, co mam zrobić.** ProjectFlow AI jest warstwą nad istniejącymi plikami Excel, pocztą i folderami — niczego nie zastępuje i niczego w źródłach nie zapisuje.

## 1. Kolejność etapów i zależności

| # | Etap | Zależy od | Zakres zmian (moduły) | Migracje |
|---|---|---|---|---|
| 0 | Punkt startowy: CI PR #32, odczyt dokumentacji | — | — | — |
| A | Audyt ergonomii `docs/UX_AUDIT.md` | 0 | dokument; przejście ról na LOCAL (projekt UAT ZK-L3) | — |
| B | Workspace: nawigacja według kategorii pracy, sekcja administracji, kompaktowe style | A | `web/app.py` (NAV), `base.html`, `workspace-03.css` → `workspace-09.css` | — |
| C | Pulpity dopasowane do roli | B | `project_flow/workspace.py` (jeden silnik paneli na wspólnej projekcji ACL), `dashboard.html` | — |
| F | Widok FAT/SAT | C | `workspace.py` (wiersze testów z `Commissioning`), `tests.html` | — |
| G | Rejestr zmian + „od ostatniego przeglądu” | C | `workspace.py`, `changes.html`, znacznik przeglądu użytkownika | kontrola v22 |
| H | Zadania dodatkowe (najpierw kontrakt i testy) | C | `project_flow/local_tasks.py`, widok `/p/{pid}/extra-tasks`, panele, Copilot | dane v12 |
| I | Centrum informacji (powiadomienia) + wnioski o dostęp + wygasanie dostępu awaryjnego | C, H | `workspace.py` (projekcja istniejących kolejek), `control.py`, `maintenance.py` | kontrola v22 |
| D | Kreator nowego projektu z zapisem szkicu i szablonami | B | `project_flow/project_templates.py`, widoki administracji | kontrola v22 |
| E | Excel Connect — tryb prosty, pewność mapowania, zarządzanie źródłami | B | `connect.py` (`propose`), `connect_views.py`, `import.html`, `sources.html` | — |
| J | Copilot kontekstowy | F, G, H | `copilot.py` (nowe intencje na istniejącym kontekście), akcje na ekranach | — |
| K | DEMO-F | D–J | `project_flow/demo_f.py`, `docs/examples/DEMO-F.md`, test | — |
| L | Testy przeglądarkowe i zrzuty | B–J | `tools/browser_smoke.py` (CDP przeglądarki systemowej, bez nowych zależności), raport | — |
| M | Wydajność i stabilność | C–J | `tools/bench_http.py`, `docs/PERFORMANCE.md` | — |
| — | `SPRINT_09_REPORT.md`, STATUS/TASKS/VERIFY | wszystkie | dokumentacja | — |

Migracje są łączone w jedną wersję na bazę (kontrola v22, dane v12), każda addytywna (nowe tabele), z testem migracji z każdej wcześniejszej wersji i kopią PRE_MIGRATION jak dotąd.

## 2. Decyzje architektoniczne

- **Jeden silnik widoków pracy** (`project_flow/workspace.py`): czyste funkcje nad `acl.filter_state(state, scope)` i istniejącymi sekcjami raportów (`reports.build`). Pulpit roli = lista paneli (konfiguracja), nie osobny silnik. Każdy panel ma odnośnik do rzeczywistego źródła (widok, rekord, źródło danych).
- **FAT/SAT i zmiany** to widoki istniejących rekordów `Commissioning` i `Change` z modelu skonsolidowanego — bez kopii danych. Klasyfikacja wyniku testu deterministyczna (PL/EN); tekst nierozpoznany pokazywany dosłownie jako „wynik nierozpoznany”, nigdy zgadywany.
- **Fakty kontra wnioski:** pola źródła pokazywane z pochodzeniem; wnioski systemu (wpływ, zagrożenie) oznaczone „wniosek systemu” z regułą, z której wynikają.
- **Zadania dodatkowe** to osobny rodzaj `LocalTask` (identyfikator nadawany przez aplikację `LT-n`, plakietka „zadanie w aplikacji”) w bazie danych aplikacji; nigdy nie trafiają do stanu jako `Task`, nie nadpisują źródeł, mają historię i komentarze, ACL działu jak zadania.
- **Powiadomienia:** Centrum informacji jest projekcją istniejących kolejek (routing zdarzeń, przypomnienia, zatwierdzenia, przekazania, wnioski o dostęp) z kategorią, powodem, terminem, odpowiedzialnym i źródłem — bez drugiego systemu powiadomień.
- **Kreator projektu** zapisuje szkic w bazie kontrolnej; utworzenie projektu wywołuje istniejące `control.create_project` (rozdział obowiązków i wnioski o dostęp bez zmian). Szablon = edytowalny zestaw ustawień.
- **Excel Connect — tryb prosty** proponuje arkusz, wiersz nagłówków i mapowanie z poziomem pewności, ale dalej przechodzi przez ten sam podgląd (`connect.preview`) i zatwierdzenie związane z hashem pliku i mapowania (`connect.commit`). Tryb zaawansowany (10 kroków) bez zmian.
- **Bez nowych frameworków i baz.** Testy przeglądarkowe przez protokół CDP systemowej przeglądarki (Edge/Chrome) skryptem bez zależności; jeśli przeglądarki brak, test jest pomijany i raport mówi to wprost.

## 3. Kryteria akceptacji (Definition of Done Sprintu 09)

1. Każda z 7 ról (kierownik, automatyk, elektryk, AKPiA, zaopatrzenie, montaż, rozruch) ma pulpit z panelami właściwymi dla roli; każde ostrzeżenie prowadzi do źródła; dane w zakresie ACL (test na projekcie UAT ZK-L3 dla każdej roli).
2. Menu według kategorii pracy; administracja w osobnej sekcji tylko dla administratora; brak pustych ekranów, „Wkrótce”, nieaktualnych komunikatów i niedziałających przycisków (test przejścia po wszystkich odnośnikach menu).
3. Kreator projektu: 6 kroków, zapis i wznowienie szkicu, 5 szablonów, utworzenie przez istniejące API z rozdziałem obowiązków.
4. Excel Connect: tryb prosty z automatyczną propozycją wiersza nagłówków i mapowania z pewnością; niejednoznaczne = wybór ręczny; bez potwierdzenia brak importu; tryb zaawansowany bez zmian; zabezpieczenia importu nienaruszone (istniejące testy bez zmian).
5. Widok FAT/SAT: lista, filtry FAT/SAT i urządzenia, wyszukiwanie, 5 stanów + nierozpoznany, przejście do karty urządzenia, dokumentacja, podsumowanie gotowości.
6. Rejestr zmian: pola źródła, powiązane urządzenia/zadania/działy, wpływ jako wniosek systemu, „nowe od ostatniego przeglądu”.
7. Zadania dodatkowe: szybkie utworzenie (tytuł + osoba), status, priorytet, termin, komentarze, historia; nie podszywają się pod rekordy źródłowe; widoczne w pulpicie, raporcie i asystencie.
8. Centrum informacji: kategorie, grupowanie, „dlaczego mnie to dotyczy / co zrobić / do kiedy / kto / skąd”; wnioski o dostęp dla administratorów; dostęp awaryjny wygasa automatycznie.
9. Copilot: nowe pytania z dowodami, akcje kontekstowe na ekranach projektu, urządzeń, dokumentacji i zadań; tryb deterministyczny bez płatnych modeli; brak wysyłki.
10. DEMO-F odtwarzalny (raport w CI), pełna regresja zielona, CI Windows i Linux zielone, raport testów przeglądarkowych, pomiary wydajności porównane z Alpha 2.

## 4. Ryzyka

| Ryzyko | Ograniczenie |
|---|---|
| Nowe widoki ujawniają dane poza ACL | każdy widok liczony wyłącznie na `acl.filter_state`; testy dla każdej roli UAT, w tym brak cudzych identyfikatorów |
| Regresja wydajności pulpitu (więcej paneli) | jedna projekcja na stronę (PF-008), panele na tej samej projekcji; pomiar `tools/bench_http.py` przed i po |
| Zadanie lokalne mylone z rekordem źródłowym | osobny rodzaj, prefiks nadawany przez aplikację, plakietka, brak wpływu na stan `Task` i źródła; testy podszycia |
| Automatyczne mapowanie przyjęte bez kontroli | pewność + obowiązkowe potwierdzenie; niejednoznaczne bez wartości domyślnej; dalej podgląd i hash |
| Zakres sprintu przekracza sesję | etapy jako osobne commity; ten plik + STATUS.md jako punkt wznowienia |
| Brak Playwright w środowisku | CDP systemowej przeglądarki bez zależności; gdy brak przeglądarki — test pominięty i jawnie opisany |

## 5. Strategia testów

- **Jednostkowe:** czyste funkcje `workspace.py`, `local_tasks.py`, `connect.propose`, klasyfikacja testów i powiadomień.
- **Integracyjne:** projekt UAT ZK-L3 (7 skoroszytów, import przez kreator) — pulpity i widoki dla każdej roli, ACL, migracje z każdej wersji.
- **HTTP:** formularze z CSRF (kreator projektu, tryb prosty importu, zadania dodatkowe, znacznik przeglądu), brak dostępu dla nieuprawnionych, brak martwych odnośników w menu.
- **Przeglądarka rzeczywista:** `tools/browser_smoke.py` — 7 ról + administrator, 1920×1080, 1366×768, 768×1024, 390×844, jasny/ciemny, nawigacja klawiaturą, brak przewijania w poziomie, zrzuty do `docs/screenshots/`.
- **Regresja:** pełne `pytest`, DEMO/DEMO-D/DEMO-E/DEMO-F, istniejące testy bez osłabiania.

## 6. Punkt wznowienia

Stan etapów prowadzony w tabeli poniżej i w STATUS.md. Po przerwie: `git log --oneline fix/alpha2-final-hardening..feature/sprint-09`, ten plik, następny etap ze statusem „do zrobienia”.

| Etap | Stan | Commit |
|---|---|---|
| 0 | CI PR #32 @ `804fc08`: Linux i Windows zielone — brak regresji blokującej | — |
| A | zrobione — `docs/UX_AUDIT.md` (16 znalezisk, pomiar 202 widoków), naprawa `--port` w LOCAL | `de6442d` |
| B, C, F, G, H | zrobione — menu, pulpity ról, FAT/SAT, rejestr zmian, materiały, źródła danych, zadania dodatkowe | `f4bd347` |
| I | zrobione — Centrum informacji, wnioski o dostęp dla administratorów, wygasanie dostępu awaryjnego | `3fe4858` |
| D | zrobione — kreator projektu (6 kroków, szkice, 5 szablonów) | `dc47395` |
| E | zrobione — tryb prosty Excel Connect | `f568821` |
| J | zrobione — asystent kontekstowy (reguła rekordu, A06) | `f2ff254` |
| K | zrobione — DEMO-F (odtwarzalny raport, krok CI) | `bab2cdd` |
| L | zrobione — przeglądarka rzeczywista (728 widoków), krok CI, zrzuty | `cce0a4d` |
| M | zrobione — pomiar względem Alpha 2 | `d16f110` |
| Raport | `SPRINT_09_REPORT.md`, STATUS/TASKS/VERIFY | ostatni commit gałęzi |

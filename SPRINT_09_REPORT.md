# Sprint 09 — Engineering Workspace & User Experience — raport końcowy

**Product Owner:** Michał Gomółka · **Gałąź:** `feature/sprint-09` (z `fix/alpha2-final-hardening` @ `804fc08`) · **Data:** 2026-11-30
**Plan:** [docs/SPRINT_09.md](docs/SPRINT_09.md) · **Audyt ergonomii:** [docs/UX_AUDIT.md](docs/UX_AUDIT.md) · **Testy przeglądarkowe:** [docs/BROWSER_TESTS.md](docs/BROWSER_TESTS.md)

## Punkt startowy

CI PR #32 na `804fc08`: Linux i Windows zielone. Nie było regresji blokującej, więc sprint ruszył od tego commita. Schemat po sprincie: dane **v12**, kontrola **v22** (migracje tylko addytywne, testowane z każdej wcześniejszej wersji).

## Definition of Done

| Kryterium | Stan | Dowód |
|---|---|---|
| Wszystkie role mają funkcjonalne pulpity | **spełnione** — 7 zestawów paneli na jednej projekcji ACL; każda pozycja prowadzi do rekordu, sprawy lub źródła | `test_workspace.py` (panele i odnośniki każdej roli) |
| Interfejs prostszy i spójniejszy | **spełnione** — menu według kategorii pracy, administracja w grupach, bez „Wkrótce” i nieaktualnych komunikatów; pulpity krótsze dla każdej roli (laptop 1,7–3,0 zamiast 2,8–3,9 ekranu; telefon: pierwsza pozycja do zrobienia na pierwszym ekranie) | `docs/BROWSER_TESTS.md`, zrzuty |
| Tworzenie projektu łatwiejsze | **spełnione** — kreator 6 kroków, szkice, 5 szablonów; rozdział obowiązków bez zmian | `test_project_wizard.py` |
| Podłączenie Excela wymaga mniej pracy | **spełnione** — tryb prosty: plik → propozycja z pewnością → potwierdzenie → podgląd → zatwierdzenie (zamiast 10 kroków); sześć skoroszytów UAT rozpoznanych dokładnie | `test_connect_simple.py`, DEMO-F krok 2 |
| FAT/SAT ma dedykowany widok | **spełnione** | `test_workspace.py::test_fat_sat_view_*` |
| Rejestr zmian ma dedykowany widok | **spełnione** — fakty vs wnioski, „nowe od ostatniego przeglądu” | `test_workspace.py::test_change_register_*` |
| Działają zadania dodatkowe | **spełnione** — kontrakt, ACL, wersje, historia, pulpit, raport, asystent | `test_extra_tasks.py`, `docs/EXTRA_TASKS.md` |
| Powiadomienia są użyteczne | **spełnione** — Centrum informacji: kategorie, grupowanie, co/dlaczego/co zrobić/do kiedy/kto/skąd; wnioski o dostęp i wygasanie dostępu awaryjnego | `test_information_center.py` |
| Copilot dostępny kontekstowo | **spełnione** — nowe pytania, akcje na ekranach, tryb deterministyczny, bez wysyłki | `test_copilot_practical.py` |
| DEMO-F odtwarza proces inżynierski | **spełnione** — 11 kroków przez formularze WWW, raport odtwarzalny (krok CI) | `test_demo_f.py`, `docs/examples/DEMO-F.md` |
| Pełna regresja zielona | **spełnione lokalnie** — Windows: **730 passed, 6 skipped (5 testów live + test przeglądarkowy pominięty bez PF_BROWSER_TESTS=1; z nim: 1 passed); pip check bez błędów** | ten raport, VERIFY.md |
| Windows i Linux CI zielone | **do potwierdzenia** w zakładce Checks nowego PR (lokalnie zielone; krok przeglądarkowy CI na Linuksie uruchamia się po raz pierwszy) | PR |
| Raporty testów przeglądarkowych | **spełnione** — 728 widoków (7 ról + administrator, 4 rozdzielczości, 2 motywy), test w CI | `docs/BROWSER_TESTS.md`, `tests/test_browser_smoke.py` |
| Bezpieczeństwo i integralność danych zachowane | **spełnione** — zob. niżej | testy ACL dla każdej roli, istniejące testy bez osłabiania |
| Dokumentacja zgodna z implementacją | **spełnione** — CONNECT, COPILOT, ACL, DUTIES, PERFORMANCE, EXTRA_TASKS, UX_AUDIT, BROWSER_TESTS, README | ten PR |

## Co zrobiono — etapy

| Etap | Zakres | Commit |
|---|---|---|
| A | Audyt ergonomii na prawdziwej przeglądarce: 202 widoki, 16 znalezisk z miarami; naprawiony błąd `--local --port` (port ignorowany) | `de6442d` |
| B | Menu według kategorii pracy (widoki zależne od typu źródła tylko, gdy projekt je ma), grupy administracji, odnośnik „Przejdź do treści”, kompaktowy `workspace-09.css` na palecie Workspace 03 (jasny/ciemny, lokalne zasoby, logo, podpis autora) | `f4bd347` |
| C | `project_flow/workspace.py`: jeden silnik paneli dla 7 ról; fakt ze źródła vs „wniosek systemu” z regułą | `f4bd347` |
| F, G | Widoki FAT/SAT i Zmiany; Materiały; Źródła danych projektu; znacznik przeglądu (kontrola v22) | `f4bd347` |
| H | Zadania dodatkowe (dane v12): klucz `LT-n`, brak wpływu na model i pliki, ACL, historia tylko do dopisywania | `f4bd347` |
| I | Centrum informacji (projekcja istniejących kolejek); licznik wniosków o dostęp; dostęp awaryjny 1–72 h z automatycznym wygaśnięciem | `3fe4858` |
| D | Kreator projektu z szablonami i szkicami | `dc47395` |
| E | Tryb prosty Excel Connect | `f568821` |
| J | Asystent: 6 nowych pytań, akcje kontekstowe, `?q=` | `f2ff254` |
| K | DEMO-F (pompownia P1, 7 plików, cały proces przez formularze) | `bab2cdd` |
| L | Testy w przeglądarce rzeczywistej (CDP, bez nowych zależności), krok CI, 12 zrzutów | `cce0a4d` |
| M | Pomiar względem Alpha 2 na tym samym komputerze | `d16f110` |

## Błędy wykryte i naprawione w trakcie sprintu

| Błąd | Jak wykryty | Naprawa |
|---|---|---|
| `python -m project_flow.web --local --port N` ignorował port (używany port z `config.json`) | przygotowanie audytu | jawny `--port` wygrywa; test regresyjny |
| Zdarzenia rekordów list (I/O, urządzenia, testy) miały dział „UNKNOWN”, więc działy nie widziały zmian **własnych** list w historii i na pulpicie | DEMO-F krok 4 | dział z rekordu (reguła rekordu bez zmian) |
| Próba użycia wyjątku kart urządzeń w odpowiedziach asystenta | istniejący test A06 (`test_copilot_consistency`) | wycofane: asystent stosuje regułę rekordu i mówi „nie da się stwierdzić”, gdy brakuje listy w zakresie roli |

## Bezpieczeństwo i integralność

- Wszystkie nowe widoki liczone na `acl.filter_state`. Rekordy innych działów pojawiają się tylko przez rzutowanie kart (te same pola `RELATION_FIELDS`, oznaczenie „udostępniony przez relację”). Test dla każdej roli UAT sprawdza, że żaden identyfikator spoza projekcji nie trafia do HTML pulpitu, Materiałów, FAT/SAT, Zmian ani Źródeł danych.
- Asystent, wyszukiwarka i raporty działu — reguła rekordu (A06).
- Zadania dodatkowe nie mogą udawać rekordu źródłowego. Klucz nadaje aplikacja (`CHECK GLOB 'LT-[0-9]*'`), zadanie nie wchodzi do stanu modelu, pliki Excel bez zmian (sumy kontrolne), historii nie można zmienić ani usunąć (wyzwalacze).
- Tryb prosty Connect: brak importu bez potwierdzenia, tylko pola z listy, propozycja odtwarzana z zapisanego pliku po stronie serwera, ten sam podgląd i zatwierdzenie związane z hashem pliku i mapowania, uprawnienie operatora danych (PF-002).
- Kreator projektu korzysta z istniejącego `control.create_project` / `set_project_role`: odmowa samonadania, BOOTSTRAP/ENFORCED i wnioski o dostęp działają bez zmian.
- Dostęp awaryjny wygasa według zegara rzeczywistego. Wygaśnięcie działa od razu przy odczycie sesji, a utrzymanie przywraca poprzednią rolę i zapisuje audyt.
- Formularze nowych widoków mają CSRF, a przekierowanie po „Oznacz jako przejrzane” prowadzi tylko w obrębie projektu. Asystent nie wysyła wiadomości, nie ma płatnych wywołań ani integracji live.
- Istniejące testy nie zostały osłabione. Zmieniono dwie asercje dotyczące znaczników interfejsu, z zachowaną siłą sprawdzenia: kotwice liczników pulpitu (A09) i wersję schematu kontroli (21 → 22).

## Wydajność

Pulpit kierownika, 2000 zadań, ten sam komputer: 1 użytkownik 58 ms (Alpha 2: 50), 4 równolegle 232 ms (199), podczas importów p95 302 ms (252), podczas kopii 82 ms (73). Wszystkie wartości są poniżej proponowanego SLA 500 ms p95. Model liczony raz na żądanie. Bez nowej bazy, usług i frameworków ([docs/PERFORMANCE.md](docs/PERFORMANCE.md)).

## Ryzyka rezydualne

- **Z Alpha 2 (bez zmian, jawne):** administrator systemu operacyjnego z dostępem do plików SQLite; tryb BOOTSTRAP przy jednym administratorze; wiarygodność osoby, której nadaje się dostęp; wyrównanie domen bez listy sufiksów publicznych; integracje live niezweryfikowane ([HANDOVER.md](HANDOVER.md)).
- **Nowe:**
  - wyjątek kart urządzeń pokazany także w widokach FAT/SAT i Zmiany (z tymi samymi polami) — decyzja PO (PF-006);
  - klasyfikacja wyników testów jest słownikowa (tekst nierozpoznany pokazywany dosłownie, nie zgadywany) i może wymagać uzupełnienia słownika o słownictwo firmy;
  - propozycje mapowania są heurystyką słownikową, zawsze z potwierdzeniem;
  - testy przeglądarkowe tylko w Chromium, bez audytu axe-core i czytników ekranu.

## Decyzje PO do podjęcia

1. Zakres wyjątku pól współdzielonych (karty / FAT/SAT / Zmiany) — PF-006.
2. Domyślny i maksymalny czas dostępu awaryjnego (dziś 8 h / 72 h) oraz przegląd po fakcie.
3. Słownik statusów testów FAT/SAT i nagłówków typowych dla firmy (rozszerzenie list w `workspace.TEST_WORDS` i `connect.KIND_SYNONYMS`).
4. SLA (PF-008) — pomiar Sprintu 09 mieści się w propozycji 500 ms p95.
5. Scalenie gałęzi i kolejność PR (#30 → #31 → #32 → Sprint 09) — bez zgody PO nic nie jest scalane.

## Jak sprawdzić

1. `.\.venv\Scripts\python.exe -X warn_default_encoding -m pytest -q`
2. `.\.venv\Scripts\python.exe -m project_flow.demo_f --report docs\examples\DEMO-F.md` i `git diff -- docs/examples` (brak różnic).
3. Projekt UAT: `python -m project_flow.uat_project --home <katalog>`, potem `python -m project_flow.web --local --home <katalog> --port 8766` i według [UAT.md](UAT.md). Zrzuty: `docs/screenshots/`.
4. Przeglądarka: `$env:PF_BROWSER_TESTS='1'; .\.venv\Scripts\python.exe -m pytest -q tests\test_browser_smoke.py`.

## Rekomendacja na kolejny etap

Pilotaż shadow na jednym projekcie (warunki z HANDOVER.md, tryb ENFORCED). W trakcie zebrać słownictwo nagłówków i wyników testów z prawdziwych plików firmy (bez kopiowania danych — tylko nazwy kolumn i słowa statusów) i rozszerzyć słowniki. Domknąć decyzje PO 1–4. Atestacja integracji z IT (Graph, Sites.Selected, nagłówki poczty) według wcześniejszej rekomendacji.

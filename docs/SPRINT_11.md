# Sprint 11 — Professional Simplicity & Project Planning

**Product Owner:** Michał Gomółka · **Baza:** `release/v0.2.0-beta.1` = `feature/sprint-10` @ `f571494` (dane v12, kontrola v23) · **Gałąź:** `feature/sprint-11`.

Kryterium nadrzędne: inżynier automatyki, który pierwszy raz otwiera aplikację, zaczyna z niej korzystać bez szkolenia — „wchodzę, widzę, wiem, co mam zrobić”.

## Stan wejściowy

- Drzewo czyste, `feature/sprint-10` i `release/v0.2.0-beta.1` na `f571494` (różni się od `9f62ab0` tylko raportem testu instalatora).
- CI PR #34 (run 46677108463) i PR #35 (run 46677119390) w toku przy starcie sprintu — wynik sprawdzany przed publikacją gałęzi (STATUS.md).

## Decyzje projektowe

| Obszar | Decyzja | Dlaczego |
|---|---|---|
| Jeden model | Gantt, statystyki, mapa powiązań i analiza wpływu liczone czystymi funkcjami w `project_flow/planning.py` na **tej samej projekcji ACL** (`data.work` → `workspace.Workspace`) | brak równoległych źródeł prawdy; ACL i izolacja projektów bez zmian |
| Daty planu | nowy typ źródła Excel Connect **„Harmonogram”** (`Schedule` → rodzaj rekordu `TaskPlan`, klucz `task_id`: planowany start/koniec, rzeczywisty start/koniec, kamień milowy) — mapowany jak inne źródła (propozycja, podgląd, zatwierdzenie) | kontrakt arkusza zadań ma tylko `due_date`; istniejące harmonogramy Excel podłączamy, nie przepisujemy |
| Brak dat | zadanie tylko z terminem = **punkt** na osi; bez terminu = lista „bez dat”; koniec przed startem = błąd danych (bez paska) | nie wymyślamy dat ani czasów trwania |
| Ścieżka krytyczna | CPM (koniec→start) tylko dla koordynatora i tylko gdy każde zadanie sieci zależności ma start i koniec planu i nie ma cykli; inaczej jawny komunikat dlaczego jej nie ma | fikcyjna ścieżka krytyczna jest gorsza niż żadna |
| Cykle | cykl zależności = błąd danych na harmonogramie i mapie (lista zadań w cyklu) | `workflow._cycle_members` — ta sama reguła co gotowość |
| Wpływ opóźnień | przeszukiwanie zależnych zadań (bezpośrednie → dalsze) w projekcji użytkownika; fakty ze źródeł oddzielone od wniosków systemu; liczby dni tylko jako porównanie dwóch dat ze źródeł | bez prognoz, bez zmiany planu bazowego |
| Statystyki | tylko kierownik (rola PROJECT_MANAGER w projekcie), filtry projekt / dział / osoba / okres, każdy wskaźnik prowadzi do listy rekordów; historia z aktywacji snapshotów, przy braku historii — komunikat | bez fikcyjnych danych; „liczba przypisanych zadań”, nie „obciążenie godzinowe”; „udział zakończonych zadań”, nie „zaawansowanie fizyczne” |
| Wykresy | SVG generowane po stronie serwera (Jinja), kolory z tokenów CSS (jasny/ciemny), tabela danych pod każdym wykresem | bez bibliotek zewnętrznych i CDN, zgodne z CSP, działa offline |
| Gantt w przeglądarce | lokalny skrypt bez bibliotek: wirtualizacja wierszy (rysowane tylko widoczne), dane w bloku JSON strony | 2000–5000 zadań bez ładowania tysięcy elementów |
| Nawigacja | menu główne: Pulpit, Projekty, Moje zadania, Informacje, (Statystyki — kierownik), Pomoc; w projekcie zakładki: Przegląd, Harmonogram, Zadania, Dokumentacja, Materiały, Urządzenia, FAT/SAT, Zmiany, Powiązania (+ „Więcej”); administracja jako osobny obszar | spec. §4; istniejące adresy URL zachowane |
| Zadania bez projektu | ta sama tabela `local_tasks`, zarezerwowany pusty kod projektu (kody projektów mają ≥ 2 znaki), widoczne tylko dla autora i osoby odpowiedzialnej | bez migracji danych; ta sama historia i wersjonowanie |
| Nazwa | widoczna „ProjectFlow”; techniczne identyfikatory (katalog instalacji, `ProjectFlow AI.exe`, `/healthz`, `%LOCALAPPDATA%\ProjectFlowAI`) bez zmian | kompatybilność instalacji i aktualizacji |
| Pomoc | treść offline w `project_flow/web/help_content.py`, wyszukiwanie po stronie serwera, rzeczywiste zrzuty z DEMO-F (`tools/help_screenshots.py`); pomoc kontekstowa jako rozwijane „?” (bez JS) | krótkie zagadnienia zamiast jednej instrukcji |

## Etapy

| # | Etap | Wynik |
|---|---|---|
| A | audyt UX i uproszczenie (nazwa, ozdobniki AI, gradienty, teksty) | szablony + CSS |
| B | nawigacja (menu główne, zakładki projektu, administracja osobno, wyszukiwarka: projekt / zadanie / urządzenie / dokument) | `app.py`, `base.html` |
| C | pulpit inżyniera (Co mam zrobić? Co mnie blokuje? Co się zmieniło?), szybkie zadanie dodatkowe, Moje zadania i Informacje ze wszystkich projektów | `home_views.py` |
| D | statystyki kierownika | `planning.stats`, `/stats` |
| E | automatyczny Gantt | `planning.schedule`, typ źródła `Schedule`, `/p/{projekt}/schedule` |
| F | mapa powiązań i analiza wpływu | `planning.map_view`, `planning.impact`, `/p/{projekt}/flow`, `/p/{projekt}/impact` |
| G | pomoc, pomoc kontekstowa, opcjonalne wprowadzenie | `/help` |
| H | testy (ACL, obliczenia, daty, cykle, aktualizacje źródeł, przeglądarka, wydajność, ścieżki użytkowników), DEMO-F | `tests/` |
| I | pakiet instalacyjny, test aktualizacji, raport | `SPRINT_11_REPORT.md` |

## Kryteria akceptacji

1. Menu główne ≤ 6 pozycji; w projekcie tylko zakładki dostępne dla roli i mające dane w projekcie.
2. Pulpit odpowiada na trzy pytania na pierwszym ekranie (1366×768); szybkie zadanie: nazwa, projekt albo „bez projektu”, osoba, opcjonalny termin.
3. Każdy wskaźnik statystyk prowadzi do rekordów, z których go policzono; brak historii = komunikat, nie wykres.
4. Gantt: dni / tygodnie / miesiące, linia dzisiaj, grupy działów, filtry osoby i statusu, opóźnienia, kamienie milowe, zależności, przejście do zadania; punkt dla samego terminu; cykl = błąd danych; ścieżka krytyczna tylko z kompletnych danych.
5. Mapa: widok działów domyślnie, szczegóły po wyborze obszaru, limit węzłów, brak relacji spoza ACL.
6. Analiza wpływu: źródło problemu, bezpośrednie i dalsze zadania, osoby, terminy, przyczyna; fakty oddzielone od wniosków.
7. Pomoc offline z wyszukiwaniem, zrzutami i odnośnikami; „?” na zaawansowanych ekranach; wprowadzenie ≤ 5 kroków, do pominięcia i ponownego uruchomienia.
8. Pełna regresja, testy przeglądarkowe wszystkich ról, wydajność (≈ 2000 zadań, 4 użytkowników, p95 < 500 ms), test instalatora i aktualizacji, logowanie DEMO — wyniki w raporcie, bez deklarowania niewykonanych testów.

## Ryzyka

| Ryzyko | Ograniczenie |
|---|---|
| Zmiana nawigacji psuje przyzwyczajenia i testy | stare adresy URL działają; zmiana etykiet w testach tylko tam, gdzie zmienił się tekst interfejsu |
| Gantt przy 5000 zadań | wirtualizacja, limit strzałek do widocznych wierszy, pomiar w `tools/bench_http.py` |
| Statystyki z historii obciążają serwer | próbkowanie (≤ 13 punktów), tylko źródło główne, liczenie na żądanie strony statystyk |
| „Wyglądało dobrze” ≠ użyteczne | scenariusze ścieżek użytkownika z liczbą kliknięć w testach; badanie z prawdziwymi użytkownikami — poza zakresem (nie deklarujemy) |

## Punkt wznowienia

`git log --oneline release/v0.2.0-beta.1..feature/sprint-11`, tabela etapów i STATUS.md.

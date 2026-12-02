# Lokalny harmonogram operacji (Sprint 07 / ETAP C) — `project_flow/scheduler.py`

Podstawa przyszłego P09, bez Redis/Celery i dodatkowych usług.

## Model (migracja kontrolna v11)
- `jobs`: identyfikator i klucz zadania, zakres projektu (lub wszystkie), typ (`SOURCE_REFRESH`, `APPROVAL_MAINTENANCE`, `AUTOMATION_PROCESSING`, `DAILY_BRIEFING`, `WEEKLY_REPORT`, `REMINDER_CHECK`, `IMPORT_RECOVERY`), harmonogram (`MANUAL`, `ONCE`, `INTERVAL`, `DAILY`, `WEEKLY`), stan, następne wykonanie (UTC), liczba prób, ostatni wynik i błąd, dzierżawa.
- `job_runs`: historia wykonań z **kluczem idempotencji** (zadanie + termin + numer próby; unikalny), wyzwalacz, wynik (`OK`, `FAILED`, `TIMEOUT`, `ABANDONED`), wynik szczegółowy.
- `generated_reports`: raporty przygotowane przez zadania (dzienny kierownika, działów, tygodniowy).
- `scheduler_settings`: globalny **kill switch** (domyślnie włączony), limit zadań na cykl, czas dzierżawy.

## Harmonogramy i zegary
- Terminy w **Europe/Warsaw** (`zoneinfo`, także zmiana czasu), zapis w **UTC**. Domyślne zadania demonstracyjne (wszystkie **wyłączone**): odświeżanie źródeł co 5 min, raport kierownika 07:00, raport pracowników (działów) 07:30, raport tygodniowy w piątek 14:00, utrzymanie spraw co 15 min, reguły co 5 min, przypomnienia 08:00, odzyskiwanie co 10 min.
- Zaległe zadania (np. po wyłączeniu komputera) wykonują się **raz** i liczą następny termin od teraz — bez serii nadrabiania.
- Zegar harmonogramu = zegar rzeczywisty/bezpieczeństwa; operacje na danych używają zegara biznesowego (w demo zamrożonego).

## Bezpieczeństwo wykonania
Dzierżawa (brak równoczesnego wykonania), klucz idempotencji (ten sam termin nie wykona się dwa razy, także po awarii między wykonaniem a zapisem stanu), maks. 3 próby z wykładniczym backoffem (2, 4… do 60 min), potem stan „błąd — wymaga wznowienia”, limit czasu przebiegu (`TIMEOUT`), limit zadań na cykl, kill switch, odzyskiwanie porzuconych przebiegów po restarcie (`ABANDONED` + ponowienie). Zadania wywołują wyłącznie wewnętrzne funkcje (import źródeł, utrzymanie spraw, reguły, raporty, odzyskiwanie) — bez poleceń systemowych, adresów URL, integracji zewnętrznych i wysyłki (test statyczny modułu).

## Uruchamianie
- Pętla w tle (wątek daemon, co 30 s) w trybie `start_demo.ps1` / `python -m project_flow.web --demo`; nic nie robi, dopóki kill switch jest włączony lub żadne zadanie nie jest włączone. Testy wywołują `tick()` bezpośrednio.
- Panel administratora „Harmonogram automatyzacji”: zadania, stan kolejki, ostatnie i następne wykonania (czas Warszawy), błędy, historia, zatrzymanie/wznowienie, „Uruchom teraz”, „Wykonaj zaległe” — z autoryzacją, CSRF i audytem. „Uruchom teraz” jest świadomą akcją administratora (działa także przy włączonym kill switchu, który blokuje wykonanie automatyczne).
- Demo C5: `python -m project_flow.demo_scheduler --report docs/examples/DEMO-D-harmonogram.md` (10 kroków, restart bez duplikatów).

## Sprint 08 — bezpieczeństwo wykonania (S01–S03)
- **Worker**: unikalny identyfikator procesu (`WORKER_ID`); claim w transakcji ponownie sprawdza `enabled`, stan, termin i kill switch; ręczne i automatyczne uruchomienia współdzielą tę samą dzierżawę.
- **Fencing**: każdy claim zwiększa `jobs.fence`; zapis wyniku i odnowienie dzierżawy wymagają zgodnego tokenu — nieaktualny worker kończy się wynikiem `STALE` i nie zmienia stanu zadania.
- **Odnawianie dzierżawy i anulowanie**: `RunContext.check()` wywoływane przez handlery między jednostkami pracy odnawia dzierżawę, sprawdza token, kill switch i limit czasu. To **anulowanie kooperacyjne**, nie twardy timeout.
- **Idempotencja**: `execution_key` (zadanie + termin) oddzielony od numeru próby (`attempt`); raporty zapisywane raz na wykonanie (unikalny indeks), powiadomienia, sprawy i przypomnienia deduplikowane własnymi kluczami — ponowienie po awarii nie tworzy duplikatów.
- **Wyniki**: `OK`, `PARTIAL` (część źródeł nieudana), `FAILED` (wszystkie jednostki nieudane — ponowienie z backoffem), `TIMEOUT`, `CANCELLED` (kill switch), `ABANDONED`, `STALE`.
- **Przypomnienia (S09)**: `project_flow/reminders.py` — zbliżający się termin, po terminie, eskalacja, przekazania po terminie, sprawy czekające na decyzję; progi konfigurowalne, deduplikacja per etap, wyciszanie rekordu (audyt), widok „Przypomnienia” w projekcie; bez wysyłki.

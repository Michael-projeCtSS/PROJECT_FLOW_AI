# Zadania dodatkowe — kontrakt danych (Sprint 09 / ETAP H)

Prace spoza harmonogramu (kontakt z dostawcą, poprawka PLC, konsultacja z klientem, przygotowanie spotkania, sprawdzenie dokumentacji, praca z rozruchu) zapisywane **w aplikacji**, nigdy w pliku źródłowym.

## Model

| Pole | Typ | Reguła |
|---|---|---|
| `task_key` | `LT-<n>` | nadawany przez aplikację (identyfikator wiersza); nie da się go wpisać ani zmienić; ograniczenie `CHECK (task_key GLOB 'LT-[0-9]*')` |
| `title` | tekst 3–200 | wymagany |
| `description` | tekst ≤ 4000 | opcjonalny |
| `assignee` | login | wymagany; osoba z rolą w projekcie |
| `department` | dział | wyliczany z roli osoby odpowiedzialnej w projekcie (nie z formularza) |
| `due_date` | data ISO | opcjonalny |
| `priority` | `LOW`/`NORMAL`/`HIGH` | domyślnie `NORMAL` |
| `status` | `OPEN`/`IN_PROGRESS`/`DONE`/`CANCELLED` | nowe zadanie `OPEN` |
| `related` | tekst ≤ 60 | opcjonalne odwołanie do rekordu źródłowego **widocznego dla autora** (np. `ZK-AU-01`, `M-1101`) |
| `version` | liczba | kontrola współbieżności: zmiana wymaga wersji, którą użytkownik widział |

Historia: `local_task_events` — tylko dopisywanie (`CREATED`, `UPDATED` pole/było/jest, `COMMENT`), wyzwalacze blokują zmianę i usuwanie. Zadań nie usuwa się (status `CANCELLED`).

## Zasady

- **Nie podszywa się pod rekord źródłowy:** osobny rodzaj `LocalTask`, nigdy w stanie modelu jako `Task`, zawsze z kluczem `LT-…` i plakietką „zadanie w aplikacji”; harmonogram, gotowość i raporty źródłowe nie zmieniają się po dodaniu zadania.
- **Nie nadpisuje źródeł:** pliki Excel pozostają bez zmian (test porównuje sumy kontrolne).
- **Uprawnienia (deterministyczne):**
  - tworzy każda osoba z rolą w projekcie; kierownik przypisuje dowolnej osobie projektu, pozostali sobie lub osobie z tego samego działu;
  - widzi: kierownik — wszystkie; pozostali — przypisane do nich, utworzone przez nich i zadania ich działów;
  - zmienia (status, priorytet, termin, osoba, treść): osoba odpowiedzialna, autor, kierownik; komentuje każdy, kto widzi zadanie;
  - odwołanie `related` przyjmowane tylko, gdy autor widzi ten rekord (ACL).
- **Integracje:** pulpit (panel „Zadania dodatkowe”), „Moje zadania” (szybkie dodanie: tytuł + osoba), raporty (sekcja „Zadania dodatkowe (aplikacja)”), asystent (pytanie „Co muszę zrobić dzisiaj?” z dowodem `LocalTask` i pochodzeniem „aplikacja”).

## Testy (`tests/test_extra_tasks.py`)

Szybkie utworzenie, nadany klucz, brak wpływu na model i pliki, ACL widoczności i edycji, odwołanie tylko do widocznego rekordu, kontrola wersji, historia tylko do dopisywania, CSRF, integracja z pulpitem, raportem i asystentem.

## Sprint 11 — szybkie zadanie i zadania bez projektu

- Formularz na Pulpicie i w „Moich zadaniach”: nazwa, projekt albo **bez projektu**, osoba, opcjonalny termin; priorytet, opis i odwołanie do rekordu — pod „Więcej ustawień”.
- Zadanie bez projektu: ta sama tabela `local_tasks` z zarezerwowanym kodem projektu `''` (kody projektów mają ≥ 2 znaki), widoczne i edytowalne tylko przez autora i osobę odpowiedzialną, bez odwołań do rekordów projektu; przypisanie — sobie lub osobie, której autor może przydzielać zadania w swoim projekcie (`local_tasks.colleagues`).
- „Moje zadania” (`/tasks`): zadania przypisane do użytkownika lub przez niego utworzone, tylko w projektach, w których nadal ma rolę (`local_tasks.assigned_everywhere`).

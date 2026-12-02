# Migracje schematów — ProjectFlow AI

Dwie bazy SQLite w katalogu danych: **dane** (`data/data.sqlite`, `project_flow/store.py`, `MIGRATIONS`) i **kontrola** (`data/control.sqlite`, `project_flow/web/auth.py`, `MIGRATIONS`). Wersja to `PRAGMA user_version`. Beta 1: **dane v12, kontrola v23**.

## Zasady

- Migracje wykonują się **przy starcie** (`ops.prepare`), każda w transakcji. Przerwana migracja nie zostawia połowy zmian (test `test_store.py`).
- Przed migracją powstaje kopia: **PRE_UPGRADE** przy zmianie wersji programu, w pozostałych przypadkach **PRE_MIGRATION**. Retencja nie usuwa kopii PRE_UPGRADE i PRE_RESTORE.
- **Starszy program na nowszej bazie nie startuje** („Bazy danych pochodzą z nowszej wersji aplikacji”), a instalator odmawia takiej instalacji (`ops check-upgrade`, kod 3).
- Migracje są **addytywne** (nowe tabele i kolumny z wartościami domyślnymi). Istniejące dane i zatwierdzenia nie zmieniają znaczenia.
- Test migracji z **każdej** historycznej wersji do bieżącej: `tests/test_migrations.py`.

## Ostatnie wersje

| Baza | Wersja | Sprint | Zmiana |
|---|---|---|---|
| dane | v11 | audit hardening | kolejność obserwacji odczytów (PF-004) |
| dane | v12 | Sprint 09 | zadania dodatkowe (`local_tasks`, historia tylko do dopisywania) |
| dane | v13 | Sprint 11 | rodzaj rekordu `TaskPlan` (daty planu z źródła typu Harmonogram): przebudowa listy rodzajów w `entities`, historia skopiowana bez zmian, wyzwalacze append-only odtworzone (`tests/test_sprint11_web.py::test_migration_v13_…`) |
| kontrola | v18–v19 | audit hardening | operatorzy danych (PF-002), zaufany serwer pocztowy (PF-003) |
| kontrola | v20–v21 | Alpha 2 final | rozdział obowiązków (wydawca poświadczeń, tryb, wnioski o dostęp), kolejność statusów źródeł |
| kontrola | v22 | Sprint 09 | znaczniki przeglądu, szkice kreatora projektu, dostęp awaryjny z wygaśnięciem |
| kontrola | v23 | Sprint 10 | ustawienia organizacji, logo, wersjonowane słowniki, przegląd dostępu awaryjnego, polityka nadania |

Pełna lista: stałe `SCHEMA_V*` w obu modułach (komentarz nad każdą wersją opisuje zmianę).

## Zmiana polityki bez cichej zmiany danych (przykład Sprintu 10)

Maksymalny czas dostępu awaryjnego zmieniono z 72 h na 24 h. Migracja **nie skraca** wcześniej nadanych dostępów. Takie nadania są oznaczone jako „nadane według wcześniejszej polityki” i wygasają w swoim pierwotnym terminie.

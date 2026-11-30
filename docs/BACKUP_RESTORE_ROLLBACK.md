# Kopia zapasowa, odtwarzanie i rollback — v0.1.0-alpha.2

Zasady techniczne (format, weryfikacja, blokada katalogu) opisuje [OPERATIONS.md](OPERATIONS.md). Ten dokument zawiera procedury dla operatora.

## Kopia zapasowa

- **Automatycznie:** przy starcie, gdy najnowsza kopia jest starsza niż `auto_backup_hours` (domyślnie 24), oraz zawsze przed migracją schematu (PRE_MIGRATION).
- **Ręcznie:** w interfejsie `Administracja → Operacje → Utwórz kopię zapasową teraz` albo:
  ```powershell
  .\.venv\Scripts\python.exe -m project_flow.ops backup
  ```
- Kopia jest publikowana jako `backups/pf-backup-<UTC>-<powód>.zip` **dopiero po weryfikacji**. Błąd oznacza brak nowej kopii, a poprzednie zostają bez zmian.
- Sprawdzenie dowolnej kopii (np. przeniesionej na nośnik):
  ```powershell
  .\.venv\Scripts\python.exe -m project_flow.ops verify C:\ścieżka\pf-backup-....zip
  ```
- Nośnik zewnętrzny: zaszyfrowany, z ograniczonym dostępem. Kopia zawiera dane projektu i skróty haseł kont, ale nie zawiera sekretów (klucze zostają w Menedżerze poświadczeń).

## Odtwarzanie (aplikacja zatrzymana)

1. Zatrzymaj aplikację (Ctrl+C w oknie `start_local.ps1`). Odtwarzanie jest odrzucane, gdy aplikacja działa lub katalog trzyma inny proces.
2. Zweryfikuj wybraną kopię (`ops verify`).
3. Odtwórz:
   ```powershell
   .\.venv\Scripts\python.exe -m project_flow.ops restore C:\ścieżka\pf-backup-....zip
   ```
   Kolejność kroków: kontrola kopii i wolnego miejsca → rozpakowanie strumieniowe z weryfikacją skrótów → `integrity_check` baz → kopia PRE_RESTORE stanu bieżącego → zamiana pod dziennikiem → unieważnienie wszystkich sesji.
4. Uruchom aplikację i sprawdź `Operacje → Diagnostyka` oraz wpis audytu `BACKUP_RESTORED`.
5. **Przerwane odtwarzanie** (np. zanik zasilania) dokańcza się przy następnym starcie albo przez:
   ```powershell
   .\.venv\Scripts\python.exe -m project_flow.ops restore --recover
   ```

## Rollback wersji aplikacji

Stosuj, gdy nowa wersja działa niepoprawnie po aktualizacji.

1. Zatrzymaj aplikację.
2. Wróć do poprzedniego kodu (`git checkout <poprzedni tag lub gałąź>`) i zainstaluj jego zależności z locka.
3. **Bazy po migracji (dane v11, kontrola v19) są nowsze niż starszy kod.** Starszy kod odmówi startu („baza nowsza niż kod”), co jest zamierzone. Odtwórz więc kopię **PRE_MIGRATION** wykonaną automatycznie przed migracją: `ops restore backups\pf-backup-...-pre_migration.zip`.
4. Uruchom starszą wersję. Zmiany wprowadzone w aplikacji po migracji (decyzje, potwierdzenia, konfiguracja) nie istnieją w kopii PRE_MIGRATION — zapisz je przed rollbackiem z dziennika audytu.
5. Dane biznesowe w Excelu i poczcie nie są zmieniane przez aplikację, więc rollback ich nie dotyczy.

## Próba odtwarzania (obowiązkowa przed pilotażem)

Na kopii katalogu danych (`PROJECTFLOW_HOME` wskazujący na kopię) wykonaj pełne odtworzenie najnowszej kopii. Sprawdź diagnostykę, liczbę użytkowników i projektów oraz przykładowy pulpit, a wynik zapisz w protokole pilotażu.

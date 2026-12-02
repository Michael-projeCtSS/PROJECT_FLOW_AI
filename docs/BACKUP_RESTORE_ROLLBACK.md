# Kopia zapasowa, odtwarzanie i rollback — v0.2.0-beta.1

Zasady techniczne (format, weryfikacja, blokada katalogu) opisuje [OPERATIONS.md](OPERATIONS.md). Ten dokument zawiera procedury dla operatora.

**Polecenia w instalacji z instalatora Windows:** zamiast `.\.venv\Scripts\python.exe` użyj `.\runtime\python.exe -I` w katalogu programu i podaj katalog danych: `--home "%LOCALAPPDATA%\ProjectFlowAI"` (albo wskazany przy instalacji). Aplikację zatrzymuje launcher (ikona w zasobniku → Zatrzymaj).

## Kopia zapasowa

- **Automatycznie:** przy starcie, gdy najnowsza kopia jest starsza niż `auto_backup_hours` (domyślnie 24; zmiana: Ustawienia organizacji → Kopie zapasowe), przed migracją schematu (PRE_MIGRATION) i przed pierwszym startem nowej wersji programu (PRE_UPGRADE). Retencja nie usuwa kopii PRE_UPGRADE i PRE_RESTORE.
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

### Instalacja z instalatora Windows

Po aktualizacji poprzednia wersja programu zostaje w `ProjectFlow AI.prev` **do decyzji administratora** w Centrum diagnostyki (od 0.3.0-beta.1; wcześniej — do pierwszego udanego startu). Wycofanie z Centrum diagnostyki zapisuje bieżące dane w kopii PRE_ROLLBACK i odtwarza PRE_UPGRADE bieżącym programem przed zamianą katalogów ([UPGRADE.md](UPGRADE.md)). Wycofanie: `Maintenance.exe /rollback` w katalogu programu (szczegóły i kolejność kroków: [UPGRADE.md](UPGRADE.md)). Poprzedni program najpierw sprawdza kopię PRE_UPGRADE, potem zamienia katalogi i odtwarza dane sprzed aktualizacji. Bez kopii albo przy błędzie kopii nic nie jest zmieniane.

### Instalacja z kodu źródłowego

1. Zatrzymaj aplikację.
2. Wróć do poprzedniego kodu (`git checkout <poprzedni tag lub gałąź>`) i zainstaluj jego zależności z locka.
3. **Bazy po migracji są nowsze niż starszy kod.** Starszy kod odmówi startu („Bazy danych pochodzą z nowszej wersji aplikacji”) — to zamierzone. Odtwórz kopię wykonaną automatycznie przed migracją: `ops rollback-upgrade` (najnowsza PRE_UPGRADE, wymaga schematu równego starszemu kodowi) albo `ops restore backups\pf-backup-...-pre_migration.zip`.
4. Uruchom starszą wersję. Zmiany wprowadzone w aplikacji po migracji (decyzje, potwierdzenia, konfiguracja) nie istnieją w tej kopii — zapisz je przed rollbackiem z dziennika audytu (są też w kopii PRE_RESTORE).
5. Dane biznesowe w Excelu i poczcie nie są zmieniane przez aplikację, więc rollback ich nie dotyczy.

## Próba odtwarzania (obowiązkowa przed pilotażem)

Na kopii katalogu danych (`PROJECTFLOW_HOME` wskazujący na kopię) wykonaj pełne odtworzenie najnowszej kopii. Sprawdź diagnostykę, liczbę użytkowników i projektów oraz przykładowy pulpit, a wynik zapisz w protokole pilotażu.

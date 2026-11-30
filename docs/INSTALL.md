# Instalacja — ProjectFlow AI v0.1.0-alpha.2

Docelowo stanowisko z Windows 10/11, działające lokalnie (nasłuch tylko na 127.0.0.1). Wymagania sprzętowe i sieciowe opisuje [IT_REQUIREMENTS.md](IT_REQUIREMENTS.md).

## 1. Czysta instalacja

```powershell
git clone https://github.com/Michael-projeCtSS/PROJECT_FLOW_AI.git pf-alpha2
```
```powershell
cd pf-alpha2; git checkout release/v0.1.0-alpha.2
```
```powershell
py -3.12 -m venv .venv
```
```powershell
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock.txt
```
```powershell
.\.venv\Scripts\python.exe -m pip check
```
```powershell
.\.venv\Scripts\python.exe -X warn_default_encoding -m pytest -q
```

Oczekiwany wynik pytest: wszystkie testy przechodzą; 5 testów integracji live jest pominiętych (bramkowane, [INTEGRATION_TESTS.md](INTEGRATION_TESTS.md)).

## 2. Demonstracja (dane syntetyczne, katalog `runtime/demo`)

```powershell
.\start_demo.ps1
```

Konta demonstracyjne mają losowe hasła zapisane w `runtime/demo/session-*/demo-credentials.txt`. W DEMO konto `admin` jest operatorem danych projektów demonstracyjnych.

## 3. Tryb LOCAL (dane trwałe)

```powershell
.\start_local.ps1
```

- Katalog danych: `%LOCALAPPDATA%\ProjectFlowAI`, chyba że ustawiono `PROJECTFLOW_HOME`. Zawiera `data/`, `projects/`, `backups/`, `logs/`, `config.json`.
- Pierwszy start: konsola pokazuje jednorazowy kod; strona `/setup` tworzy pierwszego administratora.
- Start zakłada wyłączną blokadę katalogu (`home.lock`). Druga instancja na tym samym katalogu jest odrzucana.
- Konfiguracja projektu, kolejność ról:
  1. Administrator tworzy konta (w tym **drugie konto administratora** jako operatora danych), działy i projekt z kierownikiem.
  2. Wskazuje operatora danych projektu.
  3. Dodaje źródła i relacje.
  4. Operator przechodzi kreator importu.
  5. Administrator nadaje role w projekcie.
- Nikt nie może nadać roli ani wyznaczenia samemu sobie.
- **Rozdział obowiązków (A01):** przed pilotażem dodaj z konsoli serwera drugiego, niezależnego administratora:
  ```powershell
  .\.venv\Scripts\python.exe -m project_flow.web --add-user LOGIN --admin --home KATALOG
  ```
  Instalacja przechodzi wtedy w tryb ENFORCED. Kolejne nadania dostępu zatwierdza drugi administrator w „Wnioski o dostęp” ([DUTIES.md](DUTIES.md)).

## 4. Aktualizacja istniejącej instalacji LOCAL

1. Zatrzymaj aplikację (Ctrl+C).
2. Wykonaj kopię: `.\.venv\Scripts\python.exe -m project_flow.ops backup` (patrz [BACKUP_RESTORE_ROLLBACK.md](BACKUP_RESTORE_ROLLBACK.md)).
3. Pobierz kandydata i zainstaluj zależności z locka (kroki z punktu 1).
4. Uruchom `start_local.ps1`. Migracje danych do v11 i kontroli do v19 wykonują się automatycznie, poprzedzone kopią PRE_MIGRATION.
5. Sprawdź `Administracja → Operacje → Diagnostyka` (wersje schematów, stan kopii) i `Integration Center`.

## 5. Odinstalowanie

Usuń katalog instalacji (kod). Katalog danych (`PROJECTFLOW_HOME`) i kopie usuwa się osobno — po decyzji o retencji danych pilotażu.

# Instalacja — ProjectFlow v0.3.0-beta.1

Nazwa widoczna w aplikacji: **ProjectFlow**. Nazwy techniczne bez zmian (zgodność istniejących instalacji): pakiet `ProjectFlowAI-Setup-x64.exe`, skrót i katalog programu **ProjectFlow AI**, dane `%LOCALAPPDATA%\ProjectFlowAI`.

Stanowisko z Windows 10/11 x64, aplikacja działa lokalnie (nasłuch tylko na 127.0.0.1). Wymagania sprzętowe i sieciowe opisuje [IT_REQUIREMENTS.md](IT_REQUIREMENTS.md), tryby wdrożenia (DEMO / LOCAL / COMPANY) — [DEPLOYMENT_ARCHITECTURE.md](DEPLOYMENT_ARCHITECTURE.md).

## 1. Instalator Windows (zalecane)

`ProjectFlowAI-Setup-x64.exe` (~38 MB) zawiera własne środowisko uruchomieniowe. **Nie wymaga Pythona, Gita ani uprawnień administratora Windows.** Instaluje dla bieżącego użytkownika.

1. **Sprawdź sumę SHA-256** z [RELEASE_MANIFEST.md](../RELEASE_MANIFEST.md) (albo `SHA256SUMS.txt` obok pakietu):
   ```powershell
   Get-FileHash .\ProjectFlowAI-Setup-x64.exe -Algorithm SHA256
   ```
2. Uruchom pakiet. **Pakiet nie jest podpisany cyfrowo** (wersje beta nie mają certyfikatu firmy; nie używamy certyfikatu fikcyjnego). Windows SmartScreen może pokazać „System Windows ochronił ten komputer” → „Więcej informacji” → „Uruchom mimo to”. Zrób to **tylko** po zgodności sumy SHA-256. Przed pilotażem IT może podpisać pakiet certyfikatem firmy ([IT_INTEGRATIONS.md](IT_INTEGRATIONS.md), decyzja w raporcie Sprintu 10).
3. Wybierz katalog programu (domyślnie `%LOCALAPPDATA%\Programs\ProjectFlow AI`; ścieżki ze spacjami i polskimi znakami są obsługiwane, maks. ~94 znaki z powodu limitu ścieżek Windows) i skróty (pulpit, menu Start).
4. **Dane są oddzielone od programu**: domyślnie `%LOCALAPPDATA%\ProjectFlowAI` (`data/`, `projects/`, `backups/`, `logs/`, `config.json`). Katalog danych wewnątrz katalogu programu jest odrzucany.

Każdy plik pakietu jest sprawdzany sumą SHA-256 (`files.sha256`) przed zamianą katalogów. Błąd → instalacja przerwana, nic nie zmienione.

### Instalacja bez interfejsu (IT)

```powershell
.\ProjectFlowAI-Setup-x64.exe /S "/D=C:\Programy\ProjectFlow AI" "/DATA=D:\Dane\ProjectFlowAI" /NODESKTOP /LOG=C:\Temp\pf-install.log
```

Kody wyjścia: 0 OK, 2 błąd, 3 dane z nowszego programu, 4 aplikacja lub launcher działa albo pliki w użyciu (także niepotwierdzona poprzednia aktualizacja), 5 brak miejsca, 6 integralność pakietu, 7 nieprawidłowy katalog, 8 ścieżka za długa.

## 2. Pierwsze uruchomienie

Skrót **ProjectFlow AI** otwiera launcher:

- **Uruchom** — start aplikacji w trybie LOCAL, czekanie na gotowość (`/healthz` z tożsamością tej instalacji), otwarcie przeglądarki. Zajęty port 8765 → pierwszy wolny z zakresu 8766–8799. Launcher nigdy nie zatrzymuje cudzego procesu.
- Przy pierwszym starcie launcher pokazuje **kod pierwszego uruchomienia**. Strona `/setup` tworzy pierwszego administratora.
- **Więcej** → katalog danych, dzienniki, diagnostyka, **Dodaj drugiego administratora…**, **Demonstracja dla kierownictwa** (osobny katalog danych syntetycznych, przycisk resetu).
- Ikona w zasobniku: Otwórz, Zatrzymaj, Zakończ launcher.

Dalsza konfiguracja (działy, kopie, pierwszy projekt, tryb ENFORCED): [ADMIN_GUIDE.md](ADMIN_GUIDE.md). Praca użytkownika: [USER_GUIDE.md](USER_GUIDE.md).

**Tryb bez interfejsu (skrypty IT):** `"ProjectFlow AI.exe" --start|--stop|--status --data <katalog danych> --result <plik.json>`.

- **Plik wyniku:** zawiera pola `ok`, `url`, `launcher_version`, `server_version`, `note` i `error`. Kod wyjścia to 0 albo 1.
- **Przechwytywanie wyjścia:** launcher wraca od razu także wtedy, gdy wywołujący przechwytuje jego wyjście, bo serwer nie dziedziczy uchwytów wywołującego.
- **Jedna operacja naraz:** na danym katalogu danych działa jedna operacja; drugie wywołanie czeka na pierwsze.
- **`--stop`:** jest idempotentny. Gdy aplikacja już nie działa, zwraca `ok` z adnotacją. Odmawia tylko wtedy, gdy na porcie odpowiada inny program.
- **Dziennik wywołań:** `logs\launcher.log` w katalogu danych.
- Wyjście serwera trafia do `logs\server-console.log`; dziennik zapisuje też przyczynę każdego zatrzymania.

## 3. Aktualizacja i wycofanie

[UPGRADE.md](UPGRADE.md): nowy instalator na ten sam katalog. Kolejność: zgodność, integralność, zatrzymanie, kopia PRE_UPGRADE, zamiana, migracja, gotowość. **Potem decyzja administratora** w Centrum diagnostyki: zatwierdzenie albo wycofanie (do decyzji poprzednia wersja jest zachowana). Wycofanie także przez `Maintenance.exe /rollback`.

## 4. Odinstalowanie

Ustawienia Windows → Aplikacje → **ProjectFlow AI** → Odinstaluj (albo `Maintenance.exe /uninstall` w katalogu programu).

- Domyślnie **dane zostają** (bazy, kopie, dzienniki). Ponowna instalacja na ten sam katalog danych je podejmuje.
- Usunięcie danych wymaga osobnego, wyraźnego potwierdzenia (IT: `Maintenance.exe /uninstall /S /PURGE-DATA "/DATA=<katalog>"`). Usuwany jest wyłącznie katalog z `config.json` ProjectFlow AI.

## 5. Uruchomienie z kodu źródłowego (programiści)

```powershell
git clone https://github.com/Michael-projeCtSS/PROJECT_FLOW_AI.git pf-beta
```
```powershell
cd pf-beta; git checkout release/v0.3.0-beta.1
```
```powershell
py -3.12 -m venv .venv
```
```powershell
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock.txt
```
```powershell
.\.venv\Scripts\python.exe -X warn_default_encoding -m pytest -q
```

Demo: `.\start_demo.ps1` albo `start_demo.bat` (konta i hasła tej sesji na stronie logowania i w konsoli — [DEMO_ACCOUNTS.md](DEMO_ACCOUNTS.md)). LOCAL: `.\start_local.ps1`. Demonstracja dla kierownictwa: `.\.venv\Scripts\python.exe -m project_flow.web --demo-management` ([MANAGEMENT_DEMO.md](MANAGEMENT_DEMO.md)). Budowa instalatora: `.\.venv\Scripts\python.exe tools\build_windows.py` → `dist\` ([PACKAGING.md](PACKAGING.md)).

Drugi administrator z konsoli (z kodu źródłowego):

```powershell
.\.venv\Scripts\python.exe -m project_flow.web --add-user LOGIN --admin --home KATALOG
```

Instalacja przechodzi wtedy w tryb ENFORCED ([DUTIES.md](DUTIES.md)).

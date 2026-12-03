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
3. Instalator prowadzi przez cztery kroki: **Powitanie → Katalog → Instalacja → Zakończenie**.
   - **Katalog**: domyślnie `%LOCALAPPDATA%\Programs\ProjectFlow AI` (przy aktualizacji — katalog dotychczasowej instalacji). Ścieżki ze spacjami i polskimi znakami są obsługiwane; długość ogranicza limit ścieżek Windows (instalator podaje dokładny limit). Błędy katalogu (za długa ścieżka, niepusty katalog innego programu, brak miejsca) widać od razu, zanim cokolwiek się zmieni. Skróty: pulpit, menu Start.
   - **Instalacja**: rzeczywiste etapy — sprawdzenie pakietu, rozpakowanie i kontrola sum SHA-256 (licznik sprawdzonych plików), kontrola zgodności danych i kopia zapasowa przy aktualizacji, zamiana wersji, skróty i rejestracja. Dziennik techniczny jest pod **Pokaż szczegóły**.
   - **Zakończenie**: gdzie jest program i dane, co dalej; opcja „Uruchom ProjectFlow AI teraz”. Dziennik instalacji: `%TEMP%\ProjectFlowAI-instalacja-<data>.log`.
4. **Dane są oddzielone od programu**: domyślnie `%LOCALAPPDATA%\ProjectFlowAI` (`data/`, `projects/`, `backups/`, `logs/`, `config.json`). Katalog danych wewnątrz katalogu programu jest odrzucany.

Każdy plik pakietu jest sprawdzany sumą SHA-256 (`files.sha256`) przed zamianą katalogów. Błąd → instalacja przerwana, nic nie zmienione.

### Instalacja bez interfejsu (IT)

```powershell
.\ProjectFlowAI-Setup-x64.exe /S "/D=C:\Programy\ProjectFlow AI" "/DATA=D:\Dane\ProjectFlowAI" /NODESKTOP /LOG=C:\Temp\pf-install.log
```

Kody wyjścia: 0 OK, 2 błąd, 3 dane z nowszego programu, 4 aplikacja lub launcher działa albo pliki w użyciu (także niepotwierdzona poprzednia aktualizacja), 5 brak miejsca, 6 integralność pakietu, 7 nieprawidłowy katalog, 8 ścieżka za długa.

## 2. Pierwsze uruchomienie

Skrót **ProjectFlow AI** otwiera launcher. Przy pierwszym otwarciu launcher pyta, **gdzie przechowywać dane** (domyślnie `%LOCALAPPDATA%\ProjectFlowAI`; „Wybierz inny…” — dysk lokalny) i zapamiętuje odpowiedź.

- Okno pokazuje stan aplikacji i **jedno główne działanie**: **Uruchom ProjectFlow AI** (przy pierwszym uruchomieniu **Uruchom i skonfiguruj**), a gdy aplikacja działa — **Otwórz w przeglądarce** i **Zatrzymaj**. Uruchamianie trwa w tle (okno nie zamarza) i pokazuje upływający czas. Start w trybie LOCAL, czekanie na gotowość (`/healthz` z tożsamością tej instalacji), otwarcie przeglądarki. Zajęty port 8765 → pierwszy wolny z zakresu 8766–8799. Launcher nigdy nie zatrzymuje cudzego procesu.
- Przy pierwszym starcie launcher pokazuje **kod pierwszego uruchomienia** (także w oknie, z przyciskiem „Kopiuj kod”). Strona `/setup` tworzy pierwszego administratora.
- **Demonstracja** — osobna sekcja: osobna kopia aplikacji z danymi syntetycznymi (osobny katalog danych), przycisk **Otwórz demonstrację**.
- Stopka: **Pomoc** (dokumentacja), **Folder danych**, **Diagnostyka**, **Więcej** → dzienniki, **Dodaj drugiego administratora…**, **Przygotuj demonstrację od nowa…**, informacje o wersji.
- Ikona w zasobniku: Otwórz, Pokaż okno, Zatrzymaj, Zakończ launcher.

**Pierwsze uruchomienie a program antywirusowy.** Nowy, niepodpisany program przy pierwszym starcie bywa zatrzymywany do sprawdzenia przez program antywirusowy — instalator pokazuje wtedy „Uruchamianie…” nawet przez 1–2 minuty. Na komputerze testowym z Norton 360 program antywirusowy uruchamiał najpierw kopię launchera we własnej piaskownicy: okno launchera pojawiało się i po kilkudziesięciu sekundach znikało (koniec sprawdzania). Jeśli okno zniknie, otwórz ProjectFlow AI ponownie skrótem — gdy właściwy launcher już działa, skrót tylko pokaże jego okno. Kolejne uruchomienia tej samej wersji przebiegają normalnie. Ten efekt usuwa podpis cyfrowy pakietu certyfikatem firmy albo wyjątek dla katalogu programu ustawiony przez IT.

**Skalowanie ekranu.** Instalator i launcher skalują się z ustawieniem Windows (100–200 %) ostrym tekstem, bez obcinania. Zmienna środowiskowa `PROJECTFLOW_UI_SCALE` (125, 150, 200) dodatkowo powiększa okna — dla osób, które potrzebują większego interfejsu; służy też do sprawdzania układu przy większym skalowaniu na ekranie 100 %.

Dalsza konfiguracja (działy, kopie, pierwszy projekt, tryb ENFORCED): [ADMIN_GUIDE.md](ADMIN_GUIDE.md). Praca użytkownika: [USER_GUIDE.md](USER_GUIDE.md).

**Tryb bez interfejsu (skrypty IT):** `"ProjectFlow AI.exe" --start|--stop|--status --data <katalog danych> --result <plik.json>`.

- **Plik wyniku:** zawiera pola `ok`, `url`, `launcher_version`, `server_version`, `note` i `error`. Kod wyjścia to 0 albo 1.
- **Przechwytywanie wyjścia:** launcher wraca od razu także wtedy, gdy wywołujący przechwytuje jego wyjście, bo serwer nie dziedziczy uchwytów wywołującego.
- **Jedna operacja naraz:** na danym katalogu danych działa jedna operacja; drugie wywołanie czeka na pierwsze.
- **`--stop`:** jest idempotentny. Gdy aplikacja już nie działa, zwraca `ok` z adnotacją. Odmawia tylko wtedy, gdy na porcie odpowiada inny program.
- **Dziennik wywołań:** `logs\launcher.log` w katalogu danych.
- Wyjście serwera trafia do `logs\server-console.log`; dziennik zapisuje też przyczynę każdego zatrzymania.

## 3. Aktualizacja i wycofanie

[UPGRADE.md](UPGRADE.md): nowy instalator na ten sam katalog. Kolejność: zgodność, integralność, zatrzymanie, kopia PRE_UPGRADE, zamiana, migracja, gotowość. **Potem decyzja administratora** w Centrum diagnostyki: zatwierdzenie albo wycofanie (do decyzji poprzednia wersja jest zachowana). Wycofanie także przez `Maintenance.exe /rollback`: okno pokazuje obecną wersję i wersję po przywróceniu, po kliknięciu **Przywróć** — etapy (zatrzymanie aplikacji, weryfikacja kopii sprzed aktualizacji, kopia obecnych danych i przywrócenie danych, przywrócenie programu, kontrola zgodności), a na końcu wynik w tym samym oknie.

## 4. Odinstalowanie

Ustawienia Windows → Aplikacje → **ProjectFlow AI** → Odinstaluj (albo `Maintenance.exe /uninstall` w katalogu programu). Okno pokazuje katalog programu i katalog danych; po kliknięciu **Odinstaluj** w tym samym oknie widać etapy (zatrzymanie aplikacji, usunięcie skrótów i plików, wyrejestrowanie), a na końcu wynik i katalog, w którym zostały dane.

- Domyślnie **dane zostają** (bazy, kopie, dzienniki). Ponowna instalacja na ten sam katalog danych je podejmuje.
- Usunięcie danych wymaga zaznaczenia **„Usuń także dane aplikacji”** i drugiego, osobnego potwierdzenia (IT: `Maintenance.exe /uninstall /S /PURGE-DATA "/DATA=<katalog>"`). Usuwany jest wyłącznie katalog z `config.json` ProjectFlow AI; jeśli katalog nie wygląda na katalog danych ProjectFlow AI, okno wyniku mówi, że danych nie usunięto.
- **Program antywirusowy:** na komputerze testowym z Norton 360 każde uruchomienie narzędzia odinstalowania było zdublowane — najpierw pojawiało się okno kopii uruchomionej w piaskownicy programu antywirusowego (jej zmiany nie zostają zapisane, po ok. 25 s jest zamykana), dopiero potem okno właściwego programu. Jeśli po zamknięciu wyniku okno „Odinstalować ProjectFlow AI?” pojawi się ponownie, kliknij **Odinstaluj** jeszcze raz — dopiero to okno usuwa program. Sprawdzisz to w Ustawieniach Windows → Aplikacje. Efekt usuwa podpis cyfrowy pakietu certyfikatem firmy (decyzja IT).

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

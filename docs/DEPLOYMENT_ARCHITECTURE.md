# Architektura wdrożenia — ProjectFlow AI (Sprint 10 / ETAP A)

Jeden modularny monolit (Python 3.12, FastAPI + Jinja2, SQLite) w trzech scenariuszach. Scenariusz różni się **miejscem danych, siecią i integracjami**, nie kodem.

## Scenariusze

| | DEMO | LOCAL | COMPANY |
|---|---|---|---|
| Cel | prezentacja możliwości | praca jednej osoby / stanowiska pilotażowego | jedna instancja współdzielona przez firmę |
| Dane | wyłącznie syntetyczne (DEMO-C/D, DEMO-F) w izolowanym katalogu z markerem `.pf-demo` | trwałe, w katalogu danych użytkownika (domyślnie `%LOCALAPPDATA%\ProjectFlowAI`) | centralna baza na serwerze, centralne kopie |
| Sieć | 127.0.0.1 | 127.0.0.1 (odmowa nasłuchu na innym adresie bez świadomej flagi) | HTTPS przez firmowy reverse proxy, tylko sieć firmowa / VPN |
| Integracje | brak (symulatory w procesie) | opcjonalne, domyślnie wyłączone (foldery zatwierdzone, SharePoint/Graph, poczta tylko do odczytu, AI) | firmowe, po atestacji IT |
| Użytkownicy | konta demo (hasła tej sesji / jawnie oznaczone dane syntetyczne) | konta lokalne; rozdział obowiązków BOOTSTRAP → ENFORCED | konta + docelowo SSO (Entra ID) — **do zaprojektowania** |
| Reset | reset demonstracji usuwa tylko katalog z markerem `.pf-demo` | brak resetu; kopie i odtwarzanie (`ops`) | procedury IT |
| Uruchomienie | launcher → „Demonstracja” | launcher → „Uruchom” (instalator na użytkownika, bez administratora) | usługa systemowa za proxy — **niedostępne** w tej wersji |

**COMPANY pozostaje zablokowany** (tryb `PRODUCTION` w `ops.validate_config` odrzucany) do czasu: audytu bezpieczeństwa, decyzji o uwierzytelnianiu (SSO), konfiguracji HTTPS i sieci przez IT, polityki kopii centralnych oraz akceptacji IT. Aplikacja nie uruchamia niezabezpieczonego serwera w sieci firmowej: domyślny i wymuszany adres to 127.0.0.1, inny adres wymaga `--allow-remote` (świadomie, poza instalatorem i launcherem).

## Rozdzielenie danych (dotyczy LOCAL i aktualizacji)

| Kategoria | Miejsce | Aktualizacja | Deinstalacja |
|---|---|---|---|
| Pliki programu (runtime Python, biblioteki, aplikacja, launcher) | katalog instalacji (domyślnie `%LOCALAPPDATA%\Programs\ProjectFlow AI`) | zastępowane w całości (stary katalog zachowany do potwierdzenia) | usuwane |
| Bazy SQLite (`data/data.sqlite`, `data/control.sqlite`) | katalog danych | migracja po kopii PRE_UPGRADE | **zachowane** (usunięcie tylko po wyraźnej zgodzie) |
| Konfiguracja (`config.json`, bez sekretów) | katalog danych | zachowana | zachowana |
| Dane projektowe (`projects/`) | katalog danych | zachowane | zachowane |
| Ustawienia launchera (katalog danych, port) | `%APPDATA%\ProjectFlowAI\launcher.ini` | zachowane | zachowane |
| Dzienniki (`logs/`) | katalog danych | zachowane, rotacja | zachowane |
| Kopie zapasowe (`backups/`, w tym PRE_UPGRADE) | katalog danych | nowa kopia przed aktualizacją | zachowane |
| Dane uwierzytelniające integracji (klucze AI, sekret Graph) | Menedżer poświadczeń Windows / zmienne procesu | nie dotykane | nie dotykane |

## Ograniczenia SQLite i współbieżność (analiza)

- **Jeden zapisujący naraz**: zapisy serializuje `BEGIN IMMEDIATE`; odczyty działają równolegle. Widoki projektu są liczone po jednym (`view_gate`, PF-008), bo projekcja to kod Pythona obciążający CPU (konwój GIL).
- **Pomiar (2000 zadań, Sprint 09/10)**: pulpit p95 ok. 240 ms dla 4 równoczesnych użytkowników, ok. 300 ms w trakcie importów — w roboczym SLA (p95 < 500 ms dla 4 użytkowników). Większe obciążenia mierzone w `docs/PERFORMANCE.md` nie są deklarowaną pojemnością produkcyjną.
- **Wymagania środowiska**: baza na **dysku lokalnym** serwera/stanowiska — SQLite na udziale sieciowym (SMB) nie jest obsługiwany (blokady plików). Kopie spójne obu baz (blokada zapisu obu naraz) — już zaimplementowane.
- **Kiedy rozważyć PostgreSQL** (decyzja z pomiarów, nie automatyczna): (1) COMPANY z wieloma projektami i > ok. 10 równoczesnymi użytkownikami, gdy p95 przekracza SLA mimo serializacji widoków; (2) wymóg wysokiej dostępności / replikacji; (3) centralne kopie i odtwarzanie punktowe wymagane przez IT. Do tego czasu SQLite zostaje — migracja oznaczałaby zmianę warstwy transakcji, migracji i kopii i musi mieć własny etap z testami.

## Kanał sterowania launchera (LOCAL)

Serwer po starcie zapisuje w katalogu danych `runtime.json` (PID, port, wersja, skrót tożsamości instancji, losowy token sterujący). Launcher:
- uznaje instancję za „swoją” dopiero, gdy `GET /healthz` na porcie z `runtime.json` zwraca skrót tożsamości zgodny z `config.json` — nigdy nie otwiera usługi tylko dlatego, że odpowiada na porcie;
- zatrzymuje aplikację żądaniem `POST /__ops/shutdown` z nagłówkiem tokenu (strona WWW nie może go odczytać ani wysłać — nagłówek niestandardowy wymaga zgody CORS, której aplikacja nie udziela);
- nie zabija obcych procesów; jeśli skonfigurowany port jest zajęty, serwer wybiera wolny port z zakresu 8765–8799 i zapisuje go w `runtime.json`.

## Bezpieczeństwo wdrożenia

- Brak sekretów w instalatorze i w `config.json` (kontrola przy starcie i przy kopii).
- Pakiet: suma SHA-256 każdego pliku (`files.sha256`) sprawdzana przy instalacji; SHA-256 instalatora w `RELEASE_MANIFEST.md`. **Bez podpisu cyfrowego** — SmartScreen: „nieznany wydawca” (patrz `docs/INSTALL.md`).
- Aktualizacja tylko ręczna, z pakietu wskazanego przez użytkownika lub IT; brak automatycznego pobierania.

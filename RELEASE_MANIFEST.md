# Manifest wydania — ProjectFlow 0.3.0-beta.2 (propozycja kandydata, Sprint 12)

**Status:** propozycja do decyzji PO — bez tagu, bez publikacji, bez scalania. Kandydat 0.3.0-beta.1 pozostaje bez zmian (gałąź `release/v0.3.0-beta.1`, pakiet `dist\ProjectFlowAI-Setup-x64.exe` nienadpisany, opis niżej).

| Pole | Wartość |
|---|---|
| Wersja aplikacji | `0.3.0-beta.2` (propozycja; dopracowanie i poprawki bez nowych modułów) |
| Gałąź | `feature/sprint-12-polish` (z `release/v0.3.0-beta.1` @ `3b1d7fa`) |
| Zweryfikowane drzewo kodu (SHA) | `b23dcbffbdd0fdb7e43552664eed2e59d910b1c4` |
| Schemat danych / kontroli | v13 / v23 — **bez migracji** względem 0.3.0-beta.1 |
| Lock zależności (SHA-256) | `7e4a1ff6ebbab37d0ed0766c53cfa281521157c4dbc37a092bc30a654c4415b7` (bez zmian) |
| Python / SQLite | 3.12.10 / 3.49.1 |
| Identyfikatory techniczne | bez zmian: `ProjectFlowAI-Setup-x64.exe`, katalog i skrót „ProjectFlow AI”, dane `%LOCALAPPDATA%\ProjectFlowAI`, `/healthz` (`app: ProjectFlow AI`); widoczne podpisy launchera: „ProjectFlow” |

## Pakiet Windows 0.3.0-beta.2 (nieopublikowany, niepodpisany)

| Pole | Wartość |
|---|---|
| Plik | `ProjectFlowAI-Setup-x64.exe` (lokalnie `dist\0.3.0-beta.2\`, nie jest częścią repozytorium ani wydania) |
| SHA-256 | `9acdf953066d99498dbf6ff3762d670c9a9c5d673ef7127e37262ea1dc333a98` |
| Rozmiar | 39 901 696 B |
| Zbudowany z | `b23dcbf` (`dirty_sources: false`), `tools/build_windows.py --out dist/0.3.0-beta.2` |
| Ładunek | 14 327 plików (104 177 047 B przed kompresją), `payload.zip` SHA-256 `3665522da348b2b4c6540f6cdc6f2c584e6893415ecb04f5889a7ce4577fa3e4` |
| Pakiet testowy aktualizacji | `dist-next\0.3.0-beta.2\` — 9.9.9-upgrade-test z tego samego commita, SHA-256 `decb5a978d8baed8fba5003e3b71d6e03d49a3b75b7abf44fc940452cf026638` (tylko do testów) |
| Kompilator C# | Roslyn `/deterministic` |
| Podpis | **brak** (`signed: false`) — decyzja IT przed pilotażem |
| Zastąpiony build | `9d7864eaefb0355a72e85657d6b9cdc32364a33fdb22ddb04d6a7ff792cb6c9e` z `820c331` — nieprzekazany; test pakietu wykrył M-09 (przerwanego wycofania nie dało się dokończyć), poprawione w `5cd30a5` |

## Wyniki testów 0.3.0-beta.2

| Środowisko | Wynik |
|---|---|
| Windows 11, regresja (`python -X warn_default_encoding -m pytest -q`) @ `5cd30a5` (kod identyczny z `b23dcbf`; `b23dcbf` zmienia tylko dokumentację) | **946 passed, 26 skipped** (5 live, 4 przeglądarkowe, 17 pakietowych — bramkowane) |
| Windows 11, przeglądarka (`PF_BROWSER_TESTS=1`) | **4 passed** @ `b23dcbf` (w tym test zachowania Sprintu 12: strzałki Gantta, zależności ukryte, filtr urządzeń, okno potwierdzenia) |
| Windows 11, zbudowany pakiet (ten sam plik co wyżej): instalator → 9.9.9, aktualizacja z 0.2.0-beta.1 (migracja v12 → v13, wycofanie, dokończenie przerwanego zlecenia, zatwierdzenie, odmowa starszego programu), okno launchera, **0.3.0-beta.1 → 0.3.0-beta.2** (ten sam schemat: wycofanie do kopii tej aktualizacji mimo późniejszej kopii PRE_UPGRADE) | **17 passed** (41 min 33 s; `PF_INSTALLER_TESTS=1`, `PF_INSTALLER_GUI=1`, pakiety 0.2.0-beta.1 z `dist\0.2.0-beta.1\` i 0.3.0-beta.1 z `dist\`); po przebiegu bez pozostałości (rejestr, procesy, `launcher.ini`) |
| `pip check`, scenariusze DEMO, DEMO-D (×3), DEMO-E, DEMO-F z README | bez błędów; wszystkie zakończone kodem 0 (raporty poza repozytorium) |
| GitHub Actions | uruchamiane po wypchnięciu gałęzi; wynik w szkicu PR Sprintu 12 |

Ograniczenia 0.3.0-beta.2: jak dla 0.3.0-beta.1 (niżej); dodatkowo testy aktualizacji z poprzednich wydań i okna launchera wykonano lokalnie (wymagają pakietów 0.2.0-beta.1 i 0.3.0-beta.1 oraz pulpitu Windows), a wydajność potwierdzono do ok. 2000 zadań i 4 równoczesnych użytkowników ([docs/PERFORMANCE.md](docs/PERFORMANCE.md)). Badanie z 3–5 pracownikami — nieprzeprowadzone.

---

# Poprzedni kandydat — ProjectFlow 0.3.0-beta.1 (bez zmian)

| Pole | Wartość |
|---|---|
| Wersja aplikacji | `0.3.0-beta.1` (decyzja PO, 2026-12-01) |
| Gałąź kandydata | `release/v0.3.0-beta.1` (z `feature/sprint-11`) |
| Zweryfikowane drzewo kodu (SHA) | `2fad326e50b7521271996505b5d95e0b4134b957` |
| Różnice kandydata względem zweryfikowanego SHA | wyłącznie dokumentacja wydania z wynikami (ten plik, `SPRINT_11_REPORT.md`, `STATUS.md`, `VERIFY.md`) — bez zmian w `project_flow/`, `packaging/`, `tools/`, `tests/` |
| Schemat danych / kontroli | **v13** / v23 (dane v12 → v13: rodzaj rekordu `TaskPlan`) |
| Lock zależności (SHA-256) | `7e4a1ff6ebbab37d0ed0766c53cfa281521157c4dbc37a092bc30a654c4415b7` (bez zmian względem 0.2.0-beta.1) |
| Python / SQLite | 3.12.10 / 3.49.1 |
| Identyfikatory techniczne | bez zmian: `ProjectFlowAI-Setup-x64.exe`, katalog i skrót „ProjectFlow AI”, dane `%LOCALAPPDATA%\ProjectFlowAI`, `/healthz` (`app: ProjectFlow AI`) — zgodność istniejących instalacji |

## Pakiet Windows (nieopublikowany, niepodpisany)

| Pole | Wartość |
|---|---|
| Plik | `ProjectFlowAI-Setup-x64.exe` (lokalnie `dist\`, nie jest częścią repozytorium ani wydania) |
| SHA-256 | `eca8178ba8a6ff061d3edf9bc662e15a96a2c6120123116ec62d047b666aa775` |
| Rozmiar | 39 732 224 B |
| Zbudowany z | `a22ae7a` (`dirty_sources: false`), `tools/build_windows.py`; od `a22ae7a` do `2fad326` zmienił się tylko plik `tests/test_windows_upgrade_previous.py` (poza pakietem) |
| Ładunek | 14 325 plików (103 934 957 B przed kompresją), `payload.zip` SHA-256 `a3a76c6c350c373c5425edc70a8e24b6b63f7ead4ece78f7c65dae91fa8e75cd` |
| Kompilator C# | Roslyn `/deterministic` |
| Podpis | **brak** (`signed: false`) — decyzja IT przed pilotażem |

Suma dotyczy pakietu zbudowanego na tym komputerze; inny interpreter bazowy albo inne pliki zależności dają inną sumę (zawartość opisuje wtedy `build-manifest.json` i `files.sha256` w pakiecie). Podpisany pakiet będzie miał nową sumę.

## Wyniki testów (drzewo `2fad326`, pakiet z `a22ae7a`)

| Środowisko | Wynik |
|---|---|
| Windows 11, lokalnie (`python -X warn_default_encoding -m pytest -q`) @ `2fad326` | **827 passed, 24 skipped** (5 live, 3 przeglądarkowe, 16 pakietowych — bramkowane) |
| Windows 11, przeglądarka (`PF_BROWSER_TESTS=1`) @ `a22ae7a` | **3 passed** |
| Windows 11, zbudowany pakiet 0.3.0-beta.1 (ten sam plik co w tabeli wyżej) → 9.9.9-upgrade-test (`PF_INSTALLER_TESTS=1`) | **14 passed** |
| Windows 11, aktualizacja z poprzedniego wydania (`tests/test_windows_upgrade_previous.py`, ten sam pakiet + pakiet 0.2.0-beta.1 z `f571494`) | **1 passed**: migracja v12 → v13 przy starcie (konto zachowane, start niczego nie zatwierdza), wycofanie zlecone w Centrum diagnostyki po migracji (PRE_ROLLBACK, dane v12, program 0.2.0-beta.1), dokończenie przerwanego zlecenia, zatwierdzenie, odmowa późnego wycofania, Beta 1 na danych v13 odrzucona (kod 3) |
| Windows 11, okno launchera (`PF_INSTALLER_GUI=1`, ten sam pakiet) | **1 passed** po poprawce testu (`2fad326`): launcher zamyka się po zleceniu i dokańcza przerwane wycofanie. W przebiegu zbiorczym na `a22ae7a` ten test nie przeszedł (15 passed, 1 failed): używał pliku ustawień, którego launcher nie czyta; produkt i pakiet bez zmian, test ponowiono osobno |
| GitHub Actions (Linux z przeglądarką, Windows z budową i testem pakietu) | uruchamiane przy wypchnięciu tego commita (kod identyczny z `2fad326`); w chwili zapisu bez wyniku — stan na PR #36 i #37. Poprzednie drzewo kandydata `d0c0b5b` (bez ręcznego potwierdzenia aktualizacji): zielone, runy 46737654208, 46737694248, 46737649924, 46737658039 |

Scenariusze DEMO, DEMO-D (×3), DEMO-E, DEMO-F i CLI: raporty w `docs/examples/` odtwarzalne (porównywane w CI).

## Migracje

| Baza | Wersje | Nowe od 0.2.0-beta.1 |
|---|---|---|
| dane | v1 → v13 | v13 `TaskPlan` w historii encji |
| kontrola | v1 → v23 | bez zmian |

## Ograniczenia

- Pakiet niepodpisany, nieopublikowany; integracje live niezweryfikowane; brak wysyłki poczty; tryb COMPANY zablokowany.
- Wycofanie aktualizacji (z Centrum diagnostyki albo `Maintenance.exe /rollback`) działa do zatwierdzenia przez administratora; potem — odtworzenie kopii PRE_UPGRADE przez IT ([docs/BACKUP_RESTORE_ROLLBACK.md](docs/BACKUP_RESTORE_ROLLBACK.md)).
- Test aktualizacji z poprzedniego wydania i test okna launchera wykonano lokalnie (wymagają pakietu 0.2.0-beta.1 i pulpitu Windows); CI uruchamia scenariusz 0.3.0-beta.1 → 9.9.9.
- Badanie użyteczności z 3–5 pracownikami — przed pilotażem, jeszcze nieprzeprowadzone.
- Scalenie do `main`, tag, wydanie i dystrybucja instalatora wymagają decyzji PO.

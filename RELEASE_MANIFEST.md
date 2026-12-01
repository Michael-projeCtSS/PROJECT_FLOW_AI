# Manifest wydania — ProjectFlow 0.3.0-beta.1

| Pole | Wartość |
|---|---|
| Wersja aplikacji | `0.3.0-beta.1` (decyzja PO, 2026-12-01) |
| Gałąź kandydata | `release/v0.3.0-beta.1` (z `feature/sprint-11`) |
| Zweryfikowane drzewo kodu (SHA) | `d0c0b5ba92d5428d8a9080928fdec3619eaf73f8` |
| Różnice kandydata względem zweryfikowanego SHA | wyłącznie dokumentacja wydania z wynikami (ten plik, `SPRINT_11_REPORT.md`, `STATUS.md`, `VERIFY.md`) — bez zmian w `project_flow/`, `packaging/`, `tools/`, `tests/` |
| Schemat danych / kontroli | **v13** / v23 (dane v12 → v13: rodzaj rekordu `TaskPlan`) |
| Lock zależności (SHA-256) | `7e4a1ff6ebbab37d0ed0766c53cfa281521157c4dbc37a092bc30a654c4415b7` (bez zmian względem 0.2.0-beta.1) |
| Python / SQLite | 3.12.10 / 3.49.1 |
| Identyfikatory techniczne | bez zmian: `ProjectFlowAI-Setup-x64.exe`, katalog i skrót „ProjectFlow AI”, dane `%LOCALAPPDATA%\ProjectFlowAI`, `/healthz` (`app: ProjectFlow AI`) — zgodność istniejących instalacji |

## Pakiet Windows (nieopublikowany, niepodpisany)

| Pole | Wartość |
|---|---|
| Plik | `ProjectFlowAI-Setup-x64.exe` (lokalnie `dist\`, nie jest częścią repozytorium ani wydania) |
| SHA-256 | `16ef7c8d0d8d2c0d8648a20b95a53edefa300eeee2cee60ca91b2ba38383a0a6` |
| Rozmiar | 39 711 232 B |
| Zbudowany z | `d0c0b5b` (`dirty_sources: false`), `tools/build_windows.py` |
| Ładunek | 14 325 plików (103 884 345 B przed kompresją), `payload.zip` SHA-256 `443b42a1657e681307b1420be905814f30c51dd14dd20baf93aff9c0ed0d7527` |
| Kompilator C# | Roslyn `/deterministic` |
| Podpis | **brak** (`signed: false`) — decyzja IT przed pilotażem |

Suma dotyczy pakietu zbudowanego na tym komputerze; inny interpreter bazowy albo inne pliki zależności dają inną sumę (zawartość opisuje wtedy `build-manifest.json` i `files.sha256` w pakiecie). Podpisany pakiet będzie miał nową sumę.

## Wyniki testów (drzewo `d0c0b5b`)

| Środowisko | Wynik |
|---|---|
| Windows 11, lokalnie (`python -X warn_default_encoding -m pytest -q`) | **812 passed, 23 skipped** (5 live, 3 przeglądarkowe, 15 pakietowych — bramkowane) |
| Windows 11, przeglądarka (`PF_BROWSER_TESTS=1`) | **3 passed** |
| Windows 11, zbudowany pakiet 0.3.0-beta.1 (ten sam plik co w tabeli wyżej) → 9.9.9-upgrade-test (`PF_INSTALLER_TESTS=1`) | **14 passed** (instalacja, pierwsze uruchomienie, kopia, restart, demonstracja, blokada plików, przerwana instalacja, aktualizacja przy działającej aplikacji, wycofanie, odmowa starszego programu, deinstalacja z danymi i bez) |
| Windows 11, aktualizacja z poprzedniego wydania (`tests/test_windows_upgrade_previous.py`, ten sam pakiet 0.3.0-beta.1 + pakiet 0.2.0-beta.1 zbudowany z `f571494`) | **1 passed** (łącznie z wierszem wyżej: 15 passed, 29 min): wycofanie przed pierwszym startem (Beta 1 + dane v12), migracja v12 → v13 przy starcie (konto zachowane), wycofanie po potwierdzeniu odmówione bez zmian, kopia PRE_UPGRADE v12 zweryfikowana, Beta 1 na danych v13 odrzucona (kod 3) |
| GitHub Actions (Linux z przeglądarką, Windows z budową i testem pakietu) | GitHub Actions dla `d0c0b5b` — runy 46737654208 (`push`, release), 46737694248 (`pull_request`, PR #37), 46737649924 i 46737658039 (`feature/sprint-11`): **wszystkie zielone**. Linux: 811 passed / 24 skipped + przeglądarka 3 passed; Windows: 812 passed / 23 skipped + test pakietu zbudowanego w CI 14 passed (pakiet CI ma własną sumę; test aktualizacji z 0.2.0-beta.1 wymaga pakietu poprzedniego wydania — wykonany lokalnie) |

Scenariusze DEMO, DEMO-D (×3), DEMO-E, DEMO-F i CLI: raporty w `docs/examples/` odtwarzalne (porównywane w CI).

## Migracje

| Baza | Wersje | Nowe od 0.2.0-beta.1 |
|---|---|---|
| dane | v1 → v13 | v13 `TaskPlan` w historii encji |
| kontrola | v1 → v23 | bez zmian |

## Ograniczenia

- Pakiet niepodpisany, nieopublikowany; integracje live niezweryfikowane; brak wysyłki poczty; tryb COMPANY zablokowany.
- Wycofanie aktualizacji z instalatora działa do pierwszego udanego startu nowej wersji; potem — odtworzenie kopii PRE_UPGRADE przez IT ([docs/BACKUP_RESTORE_ROLLBACK.md](docs/BACKUP_RESTORE_ROLLBACK.md)).
- Test aktualizacji z poprzedniego wydania wykonano lokalnie (wymaga pakietu 0.2.0-beta.1); CI uruchamia scenariusz 0.3.0-beta.1 → 9.9.9.
- Badanie użyteczności z 3–5 pracownikami — przed pilotażem, jeszcze nieprzeprowadzone.
- Scalenie do `main`, tag, wydanie i dystrybucja instalatora wymagają decyzji PO.

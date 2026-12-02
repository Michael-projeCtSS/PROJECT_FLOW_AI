# Manifest wydania — ProjectFlow AI 0.2.0-beta.1

| Pole | Wartość |
|---|---|
| Wersja aplikacji | `0.2.0-beta.1` |
| Gałąź kandydata | `release/v0.2.0-beta.1` (z `feature/sprint-10`) |
| Zweryfikowane drzewo kodu (SHA) | `454fde6a564986b89a59d6c559b21009231dd749` |
| Różnice kandydata względem zweryfikowanego SHA | wyłącznie dokumentacja wydania (ten plik, `SPRINT_10_REPORT.md`, `STATUS.md`, `VERIFY.md`, `TASKS.md`) — bez zmian w `project_flow/`, `packaging/`, `tools/`, `tests/` |
| Schemat danych / kontroli | v12 / v23 |
| Lock zależności (SHA-256) | `7e4a1ff6ebbab37d0ed0766c53cfa281521157c4dbc37a092bc30a654c4415b7` |
| Python / SQLite | 3.12.10 / 3.49.1 |

## Pakiet Windows (nieopublikowany, niepodpisany)

| Pole | Wartość |
|---|---|
| Plik | `ProjectFlowAI-Setup-x64.exe` (lokalnie `dist\`, nie jest częścią repozytorium ani wydania) |
| SHA-256 | `dc963aebf88be0c1f9ba5e06564a9415f3770ea259f4af768df6e0b0cf1013aa` |
| Rozmiar | 38 542 848 B |
| Zbudowany z | `454fde6` (`dirty_sources: false`), `tools/build_windows.py` |
| Ładunek | 14 290 plików (97 MB przed kompresją), `payload.zip` SHA-256 `825994cedff13fe399b357cc0d0184e20aa9c2db8919c308ee6833cf17b98227` |
| Kompilator C# | Roslyn `/deterministic` (.NET SDK 9.0.318) |
| Podpis | **brak** (`signed: false`) — decyzja IT przed pilotażem |

Suma dotyczy pakietu zbudowanego na tym komputerze. Inny interpreter bazowy albo inne pliki zależności dają inną sumę; zawartość jest wtedy opisana przez `build-manifest.json` i `files.sha256` w pakiecie. Podpisany pakiet będzie miał nową sumę, którą trzeba wpisać do notatek wydania.

Pakiet testowany w scenariuszach z [SPRINT_10_REPORT.md](SPRINT_10_REPORT.md) (14 passed) był zbudowany z drzewa `9cef2d3` + zmian zatwierdzonych jako `a875b63`. Porównanie `files.sha256` z pakietem finalnym: wszystkie 14 289 plików identyczne poza `Dokumentacja/INSTALL.md` (opis trybu bez interfejsu) i `release.json` (commit). Test powtórzony na pakiecie finalnym `dc963aeb…`: **14 passed** (17 min 40 s).

## Wyniki testów (drzewo `454fde6`)

| Środowisko | Wynik |
|---|---|
| Windows 11, lokalnie (`python -X warn_default_encoding -m pytest -q`) | **763 passed, 22 skipped** (5 live, 3 przeglądarkowe, 14 pakietowe — bramkowane); `pip check` bez błędów |
| Windows 11, przeglądarka (`PF_BROWSER_TESTS=1`) | **3 passed** |
| Windows 11, zbudowany pakiet (`PF_INSTALLER_TESTS=1`) | **14 passed** |
| Linux, GitHub Actions (z przeglądarką) | w toku (PR kandydata) |
| Windows, GitHub Actions (z budową i testem pakietu) | w toku (PR kandydata) |

Scenariusze DEMO, DEMO-D (×3), DEMO-E, DEMO-F i CLI: raporty w `docs/examples/` odtwarzalne bez różnic. Szczegóły: `VERIFY.md`, `SPRINT_10_REPORT.md`.

## Migracje

| Baza | Wersje | Nowe od Alpha 2 |
|---|---|---|
| dane | v1 → v12 | v12 zadania dodatkowe |
| kontrola | v1 → v23 | v22 znaczniki przeglądu, szkice kreatora, dostęp awaryjny z wygaśnięciem; v23 ustawienia organizacji, logo, słowniki, przegląd dostępu awaryjnego |

## Ograniczenia

- Pakiet niepodpisany, nieopublikowany. Integracje live niezweryfikowane, brak wysyłki poczty, tryb COMPANY zablokowany.
- Brak testu na fabrycznie czystym Windows i na zapełnionym dysku.
- Scalenie do `main`, tag, wydanie i dystrybucja instalatora wymagają decyzji PO ([docs/MERGE_PLAN.md](docs/MERGE_PLAN.md), [docs/RELEASE.md](docs/RELEASE.md)).

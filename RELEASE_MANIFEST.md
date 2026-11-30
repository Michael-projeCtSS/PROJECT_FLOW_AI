# Manifest wydania — ProjectFlow AI 0.1.0-alpha.2

| Pole | Wartość |
|---|---|
| Wersja aplikacji | `0.1.0-alpha.2` |
| Gałąź kandydata | `fix/alpha2-final-hardening` |
| Zweryfikowane drzewo kodu (SHA) | `53746ec18447caeff317bc49aad1a51e0b9500e8` |
| Różnice kodu kandydata względem zweryfikowanego SHA | brak — kandydat dodaje wyłącznie dokumentację |
| Schemat danych / kontroli | v11 / v21 |
| Lock zależności (SHA-256) | `7e4a1ff6ebbab37d0ed0766c53cfa281521157c4dbc37a092bc30a654c4415b7` |
| Python / SQLite (generowanie) | 3.12.10 / 3.49.1 |

## Wyniki testów

| Środowisko | Wynik |
|---|---|
| Windows 11, lokalnie (`python -X warn_default_encoding -m pytest -q`) | **670 passed, 5 skipped** (5 = testy live bramkowane); `pip check` bez błędów; świeża instalacja LOCAL z czystego checkoutu OK |
| Linux, GitHub Actions | do potwierdzenia w zakładce Checks PR gałęzi `fix/alpha2-final-hardening`; poprzedni przebieg (`3760fe8`): 1 failed, 667 passed, 6 skipped — test kopii podczas zmian konfiguracji, naprawione w `53746ec` |
| Windows, GitHub Actions | do potwierdzenia w zakładce Checks PR (limit 60 min); poprzedni przebieg (`3760fe8`): 1 failed, 668 passed, 5 skipped — surowy `PermissionError` przy odczycie podmienianego `config.json`, naprawione w `53746ec` |

Scenariusze: core CLI, DEMO (P02/P03), DEMO-D (scenariusz, end-to-end, harmonogram), DEMO-E — raporty w `docs/examples/` odtwarzalne (krok CI `git diff --exit-code`). UAT: `tests/test_uat.py`. Szczegóły: `VERIFY.md`, `AUDIT_REMEDIATION.md`.

## Migracje

| Baza | Wersje | Nowe |
|---|---|---|
| dane | v1 → v11 | v11 `source_observations`, `source_checks.observation` (PF-004) |
| kontrola | v1 → v21 | v18 `source_operators` (PF-002); v19 `mail_settings.trusted_authserv_id` (PF-003) |

## Moduły

| Moduł | Stan w kandydacie |
|---|---|
| Silnik (P00–P03) | XLSX tylko do odczytu, snapshoty, diff, routing, raporty |
| Aplikacja WWW | pulpity ról, ACL na polach i kartach (PF-001/PF-006) |
| Control | konta, projekty, operator danych (PF-002) |
| Connect | wiele źródeł, kreator 10 kroków, chronologia odczytów (PF-004) |
| Zatwierdzenia, Automate, Scheduler | bez zmian funkcjonalnych |
| Copilot i dostawcy AI | domyślnie tryb lokalny; projekcja ACL pól |
| Źródła live | foldery, SharePoint (makiety); dwie aktualności (PF-013) |
| Centrum korespondencji | Graph tylko odczyt, zaufany serwer odbiorczy (PF-003), partie (PF-010), bez wysyłki |
| Operations | kopie weryfikowane i strumieniowe (PF-005/PF-012), blokada katalogu (PF-007) |
| Integration Center | stan PARTIAL poczty jako połączenie |

## Ograniczenia

- Integracje live (tenant, SharePoint, skrzynka, SMB, płatne AI) niezweryfikowane; brak wysyłki poczty.
- Otwarte decyzje PO/IT: PF-002 dostęp awaryjny, PF-003 atestacja nagłówków, PF-006 pola współdzielone, PF-008 SLA, PF-012 nośnik i podpis kopii, PF-013 progi aktualności.
- Scalenie do `main`, tag i wydanie GitHub wymagają osobnej decyzji PO.

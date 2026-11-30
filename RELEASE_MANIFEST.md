# Manifest wydania — ProjectFlow AI 0.1.0-alpha.2

| Pole | Wartość |
|---|---|
| Wersja aplikacji | `0.1.0-alpha.2` |
| Gałąź kandydata | `release/v0.1.0-alpha.2` |
| Zweryfikowane drzewo kodu (SHA) | `80fc9b5033c3e488e5e08cec7c060a80b0fd3e6d` |
| Różnice kodu kandydata względem zweryfikowanego SHA | brak — kandydat dodaje wyłącznie dokumentację |
| Schemat danych / kontroli | v11 / v19 |
| Lock zależności (SHA-256) | `7e4a1ff6ebbab37d0ed0766c53cfa281521157c4dbc37a092bc30a654c4415b7` |
| Python / SQLite (generowanie) | 3.12.10 / 3.49.1 |

## Wyniki testów

| Środowisko | Wynik |
|---|---|
| Windows 11, lokalnie (`python -X warn_default_encoding -m pytest -q`) | **624 passed, 5 skipped** (5 = testy live bramkowane); `pip check` bez błędów |
| Linux, GitHub Actions | **623 passed, 6 skipped** — run 46423173885 na `29006bc` (kod identyczny z `80fc9b5`; 6. pominięty: Menedżer poświadczeń Windows), kroki odtwarzalności DEMO/DEMO-D/DEMO-E zielone |
| Windows, GitHub Actions | run 46455375590 / 46455364607 na `80fc9b5` (po zwiększeniu limitu czasu; wcześniejsze przebiegi przerwał limit 15 min przy 57% zielonych testów) — **wynik do potwierdzenia w zakładce Checks PR przed scaleniem** |

Scenariusze: core CLI, DEMO (P02/P03), DEMO-D (scenariusz, end-to-end, harmonogram), DEMO-E — raporty w `docs/examples/` odtwarzalne (krok CI `git diff --exit-code`). UAT: `tests/test_uat.py`. Szczegóły: `VERIFY.md`, `AUDIT_REMEDIATION.md`.

## Migracje

| Baza | Wersje | Nowe |
|---|---|---|
| dane | v1 → v11 | v11 `source_observations`, `source_checks.observation` (PF-004) |
| kontrola | v1 → v19 | v18 `source_operators` (PF-002); v19 `mail_settings.trusted_authserv_id` (PF-003) |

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

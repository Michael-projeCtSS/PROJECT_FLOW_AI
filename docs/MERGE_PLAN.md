# Plan uporządkowanego scalania stosu PR (stan 2026-11-29)

Decyzja o scalaniu należy do Product Ownera — żaden PR nie został scalony automatycznie; bez force push.

## Stos (liniowy — każdy PR ma za bazę poprzednią gałąź)
| Kolejność | PR | Gałąź | Baza | CI | Migracje |
|---|---|---|---|---|---|
| 1 | #1 | `fix/p00.1-hardening` | `main` | ✅ | — |
| 2 | #2 | `feature/p01-storage` | #1 | ✅ (jeden przebieg anulowany, ponowny ✅) | dane v1–v2 |
| 3 | #3 | `feature/p02-workflow` | #2 | ✅ | dane v3–v4 |
| 4 | #4 | `feature/p03-reporting` | #3 | ✅ | — |
| 5 | #5 | `feature/p04-web` | #4 | ✅ | kontrola v1 |
| 6 | #6 | `feature/ui-redesign-chatgpt` | #5 | ✅ | — |
| 7 | #7 | `fix/p04.1-hardening` | #6 | ✅ | — |
| 8 | #8 | `feature/control` | #7 | ✅ | kontrola v2 |
| 9 | #9 | `feature/connect` | #8 | ✅ | dane v5, kontrola v3 |
| 10 | #10 | `feature/automate` | #9 | ✅ | kontrola v4 |
| 11 | #11 | `fix/sprint05-hardening` | #10 | ✅ | dane v6, kontrola v5 |
| 12 | #12 | `feature/p05-approvals` | #11 | ✅ | dane v7, kontrola v6 |
| 13 | #13 | `fix/p05.1-approval-hardening` | #12 | ✅ | dane v8, kontrola v7 |
| 14 | #14 | `feature/automate-activation` | #13 | ✅ | dane v9, kontrola v8 |
| 15 | #15 | `feature/p06-copilot` | #14 | ✅ | kontrola v9 |
| 16 | #16 | `feature/mail-center` | #15 | ✅ | kontrola v10 |
| 17 | #17 | `feature/demo-e2e` | #16 | ✅ | — |
| 18 | #18 | `feature/scheduler` | #17 | (po wypchnięciu) | kontrola v11 |

Wszystkie otwarte PR: `MERGEABLE`. Każda gałąź zawiera wszystkie wcześniejsze commity — scalanie od dołu nie powoduje konfliktów treści.

## Zalecana procedura (zachowanie historii)
1. Scalaj **od dołu** (#1 → `main`, potem #2 …) metodą **„Create a merge commit”** — bez squash i rebase: zachowuje SHA wszystkich commitów, więc kolejne PR w stosie pozostają bez konfliktów i bez przepisywania historii.
2. Po scaleniu PR zmień bazę następnego PR na `main` (*Edit → base*) **przed** usunięciem scalonej gałęzi; poczekaj na zielone CI po zmianie bazy.
3. Alternatywa jednorazowa: przegląd całości i scalenie tylko #18 do `main` po zmianie jego bazy na `main` (jeden merge commit z całą historią); pozostałe PR zamykają się wtedy jako scalone przez zawartość — wymaga świadomej decyzji, bo pomija osobne przeglądy etapów.
4. Ryzyko konfliktów: niskie przy powyższej metodzie; wysokie przy squash (każdy kolejny PR zawierałby już „zgniecione” zmiany) — **nie używać squash** dla tego stosu.

## Migracje i dane
- Bazy aktualizują się automatycznie przy pierwszym połączeniu (`PRAGMA user_version`): dane v1→v9, kontrola v1→v11; test `tests/test_migrations.py` sprawdza każdą wersję historyczną (bez utraty wierszy i kont).
- Przed pierwszym uruchomieniem nowej wersji na bazie operacyjnej: kopia plików `runtime/*.sqlite` (ręcznie, aplikacja zatrzymana). Migracje są jednokierunkowe.
- Decyzje z aplikacji zapisane na niescalonej wersji #12 (przed v8) mają cykl 0 i nie są nakładane — dotyczy wyłącznie danych testowych.
- Tryb demo tworzy zawsze nową sesję w `runtime/demo/session-*` — istniejące bazy nie są modyfikowane.

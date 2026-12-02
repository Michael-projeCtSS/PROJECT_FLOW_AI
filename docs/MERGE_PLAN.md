# Plan zamknięcia stosu PR (stan 2026-12-01, kandydat v0.2.0-beta.1)

Decyzja o scalaniu należy do Product Ownera. **Żaden PR nie został scalony.** Bez force push, bez squash, bez rebase, bez przepisywania historii.

## Stan

- Otwarte PR #1–#33 tworzą **jeden liniowy stos**: każdy PR ma za bazę gałąź poprzedniego. Wyjątki to kandydaci `release/v0.1.0-alpha` (#20) i `release/v0.1.0-alpha.2` (#31), którzy mają bazę `main`.
- Sprint 10: `feature/sprint-10` (PR do `feature/sprint-09`) oraz kandydat **`release/v0.2.0-beta.1`** (PR do `main`, draft).
- Sprawdzone poleceniem `git merge-base --is-ancestor`: głowa **każdego** z PR #1–#33 i `origin/main` są przodkami `release/v0.2.0-beta.1`. Kandydat zawiera więc wszystkie wcześniejsze poprawki, w tym audit hardening (PF-001…PF-013), Alpha 2 final (A01–A06) i Sprint 09.

| PR | Gałąź | Baza | Zakres |
|---|---|---|---|
| #1–#19 | `fix/p00.1-hardening` … `fix/sprint08-stabilisation` | poprzedni PR (#1: `main`) | P00–P06, Control, Connect, Automate, Approvals, Copilot, Mail Center, DEMO-D, scheduler, stabilizacja Sprintu 08 |
| #20 | `release/v0.1.0-alpha` | `main` (draft) | kandydat Alpha 1 |
| #21–#29 | `feature/ai-providers` … `feature/uat` | poprzedni PR (#21: #20) | AI, źródła live, poczta live, Operations, Integration Center, DEMO-E, UAT |
| #30 | `fix/audit-hardening` | #29 | audyt PF-001…PF-013 |
| #31 | `release/v0.1.0-alpha.2` | `main` (draft) | kandydat Alpha 2 |
| #32 | `fix/alpha2-final-hardening` | #31 | A01–A06 |
| #33 | `feature/sprint-09` | #32 (draft) | Engineering Workspace & UX |
| (Sprint 10) | `feature/sprint-10` | `feature/sprint-09` (draft) | wdrożenie, konfiguracja, gotowość do pilotażu |
| (kandydat) | `release/v0.2.0-beta.1` | `main` (draft) | Beta 1 = całość powyżej |

## Zalecana procedura (po akceptacji PO)

1. **Przegląd** kandydata `release/v0.2.0-beta.1`: CI Windows i Linux, `SPRINT_10_REPORT.md`, `RELEASE_MANIFEST.md`.
2. **Scalenie jednego PR**: `release/v0.2.0-beta.1` → `main` metodą **„Create a merge commit”**. Jeden commit scalający zachowuje SHA wszystkich commitów stosu.
3. **Zamknięcie pozostałych PR**: PR z bazą `main` (#1, #20, #31) GitHub może oznaczyć jako scalone automatycznie, gdy ich commity znajdą się w `main`. Pozostałe (#2–#19, #21–#30, #32, #33, `feature/sprint-10`) zamknąć z komentarzem „zawarte w `release/v0.2.0-beta.1`, scalone do `main` w <SHA>”. Gałęzi nie usuwać przed zapisaniem SHA w komentarzu.
4. **Tag** `v0.2.0-beta.1` — tylko decyzją PO, po scaleniu, na commicie z `RELEASE_MANIFEST.md`. Instalator dołączyć do wydania dopiero po decyzji o podpisie (raport Sprintu 10).

Alternatywa: scalanie od dołu (#1 → `main`, zmiana bazy #2 na `main`, …) metodą merge commit. Daje osobny przegląd każdego etapu, ale oznacza ponad 30 cykli CI i zmian bazy. **Nie używać squash ani rebase** — każdy kolejny PR stosu zawierałby wtedy zmiany „zgniecione” i powstałyby konflikty.

## Migracje i dane

- Bazy migrują się automatycznie przy starcie (`PRAGMA user_version`): **dane v1→v12, kontrola v1→v23**. Test `tests/test_migrations.py` sprawdza każdą wersję historyczną. Szczegóły: [MIGRATIONS.md](MIGRATIONS.md).
- Przed pierwszym startem nowej wersji powstaje kopia PRE_UPGRADE (instalator i `ops.prepare`). Migracje są jednokierunkowe; wycofanie przywraca kopię ([UPGRADE.md](UPGRADE.md)).
- Tryby demonstracyjne tworzą osobne katalogi (`runtime/demo/session-*`, `ProjectFlowAI-Demo` ze znacznikiem `.pf-demo`) — istniejące bazy nie są modyfikowane.

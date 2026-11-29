# Instrukcja wydania v0.1.0-alpha

**Nie wykonuj kroków 4–6 bez osobnej zgody Product Ownera.** Bez force push; bez zmian `main` przed akceptacją.

1. **Kandydat**: gałąź `release/v0.1.0-alpha` (zawiera stos PR #1–#19 i notatki wydania). Sprawdź zielone CI gałęzi.
2. **Czysta instalacja** (nowy katalog, Python 3.12):
   ```powershell
   git clone <repo> pf-release; cd pf-release; git checkout release/v0.1.0-alpha
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock.txt
   .\.venv\Scripts\python.exe -m pip check
   .\.venv\Scripts\python.exe -m pytest -q
   .\start_demo.ps1
   ```
3. **Przegląd**: `RELEASE_NOTES.md`, `SECURITY.md`, `docs/MERGE_PLAN.md`; decyzja PO o sposobie scalenia (zalecane: kolejno PR #1→#19 metodą „merge commit”, albo jeden merge gałęzi kandydata do `main` — oba zachowują historię).
4. **Scalenie** (po zgodzie PO): według wybranej metody; bez squash/rebase.
5. **Tag** (po zgodzie PO): `git tag -a v0.1.0-alpha -m "ProjectFlow AI v0.1.0-alpha"` na commicie scalenia w `main`, potem `git push origin v0.1.0-alpha`.
6. **Wydanie GitHub** (po zgodzie PO): pre-release `v0.1.0-alpha` z treścią `RELEASE_NOTES.md`; bez dołączania baz ani danych.
7. **Po wydaniu**: kopia zapasowa baz pilotażowych przed pierwszym uruchomieniem nowej wersji; obserwacja migracji (wersje: dane 10, kontrola 12 — widoczne w Diagnostyce).

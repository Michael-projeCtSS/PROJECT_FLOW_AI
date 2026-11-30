# Instrukcja wydania v0.1.0-alpha.2

**Kroki 4–6 wymagają osobnej zgody Product Ownera.** Bez force push; `main` bez zmian przed akceptacją.

1. **Kandydat:** gałąź `release/v0.1.0-alpha.2` (z `fix/audit-hardening`, czyli `feature/uat` z usuniętymi znaleziskami audytu). Zweryfikowany SHA i wyniki: `RELEASE_MANIFEST.md`. Sprawdź zielone CI (Linux i Windows) gałęzi.
2. **Czysta instalacja i testy:** `docs/INSTALL.md` (sekcja 1) na czystym katalogu i świeżym `.venv`.
3. **Przegląd:** `RELEASE_NOTES.md`, `AUDIT_REMEDIATION.md`, `SECURITY.md`, `HANDOVER.md`, `docs/PRE_DEPLOYMENT_CHECKLIST.md`. Pull requesty do przeglądu: `fix/audit-hardening` → `feature/uat` (kod, commit na znalezisko) oraz `release/v0.1.0-alpha.2` → `main` (draft, tylko do wglądu).
4. **Scalenie (po zgodzie PO):** stos PR według `docs/MERGE_PLAN.md`, metodą „merge commit”; bez squash i rebase.
5. **Tag (po zgodzie PO):** `git tag -a v0.1.0-alpha.2 -m "ProjectFlow AI v0.1.0-alpha.2"` na commicie scalenia w `main`, potem `git push origin v0.1.0-alpha.2`.
6. **Wydanie GitHub (po zgodzie PO):** pre-release z treścią `RELEASE_NOTES.md`, bez baz i danych.
7. **Po wdrożeniu:** kopia przed pierwszym uruchomieniem (automatyczna kopia PRE_MIGRATION: dane v11, kontrola v19 — widoczne w Diagnostyce); rollback: `docs/BACKUP_RESTORE_ROLLBACK.md`.

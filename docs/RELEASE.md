# Instrukcja wydania v0.2.0-beta.1

**Kroki 4–7 wymagają osobnej zgody Product Ownera.** Bez force push. Gałąź `main` pozostaje bez zmian do akceptacji.

1. **Kandydat:** gałąź `release/v0.2.0-beta.1` (całość od P00 do Sprintu 10). Zweryfikowany SHA, schematy i suma instalatora: `RELEASE_MANIFEST.md`. Sprawdź zielone CI (Linux i Windows, w tym test zbudowanego instalatora).
2. **Instalacja z pakietu:** zbuduj `tools/build_windows.py` na SHA kandydata albo użyj pakietu z sumą z manifestu. Zainstaluj według `docs/INSTALL.md` §1. Z kodu źródłowego: §5.
3. **Przegląd:**
   - dokumenty: `SPRINT_10_REPORT.md`, `RELEASE_NOTES.md`, `SECURITY.md`, `HANDOVER.md`, `docs/PRE_DEPLOYMENT_CHECKLIST.md`;
   - pull requesty: `feature/sprint-10` → `feature/sprint-09` (kod Sprintu 10) oraz `release/v0.2.0-beta.1` → `main` (draft, do wglądu).
4. **Scalenie (po zgodzie PO):** według `docs/MERGE_PLAN.md`, metodą „merge commit”, bez squash i rebase.
5. **Tag (po zgodzie PO):** `git tag -a v0.2.0-beta.1 -m "ProjectFlow AI v0.2.0-beta.1"` na commicie scalenia w `main`, potem `git push origin v0.2.0-beta.1`.
6. **Podpis instalatora (decyzja IT):** podpis certyfikatem firmy (Authenticode ze znacznikiem czasu) na pakiecie zbudowanym z tagu. Nowa suma SHA-256 trafia do notatek wydania. Bez podpisu: dystrybucja tylko z sumą SHA-256 przekazaną osobnym kanałem.
7. **Wydanie GitHub (po zgodzie PO):** pre-release z treścią `RELEASE_NOTES.md`; instalator jako załącznik tylko po kroku 6. Bez baz i danych.
8. **Po wdrożeniu:** przy pierwszym starcie nowej wersji powstaje automatyczna kopia PRE_UPGRADE (dane v12, kontrola v23 — widoczne w Centrum diagnostyki). Wycofanie: `docs/UPGRADE.md`.

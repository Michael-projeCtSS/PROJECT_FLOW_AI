# Przekazanie — ProjectFlow AI v0.2.0-beta.1

**Autor:** Michał Gomółka (Product Owner) · stan na 1 grudnia 2026

Dokument dla osoby, która przejmuje produkt, przegląda kandydata (np. przez GitHub), przygotowuje stanowisko pilotażowe (IT) albo prowadzi pilotaż.

## Co jest przekazywane

| Element | Gdzie |
|---|---|
| Kandydat wydania | gałąź `release/v0.2.0-beta.1` — całość od P00 do Sprintu 10, historia zachowana; plan zamknięcia PR: [docs/MERGE_PLAN.md](docs/MERGE_PLAN.md) |
| Raport sprintu z dowodami i decyzjami | [SPRINT_10_REPORT.md](SPRINT_10_REPORT.md), plan: [docs/SPRINT_10.md](docs/SPRINT_10.md) |
| Instalator Windows | budowa `tools/build_windows.py` → `dist/ProjectFlowAI-Setup-x64.exe` (nieopublikowany, niepodpisany); suma i commit: [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md); [docs/PACKAGING.md](docs/PACKAGING.md) |
| Manifest i notatki wydania | [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md), [RELEASE_NOTES.md](RELEASE_NOTES.md), [docs/RELEASE.md](docs/RELEASE.md) |
| Instalacja, aktualizacja, migracje, wycofanie | [docs/INSTALL.md](docs/INSTALL.md), [docs/UPGRADE.md](docs/UPGRADE.md), [docs/MIGRATIONS.md](docs/MIGRATIONS.md), [docs/BACKUP_RESTORE_ROLLBACK.md](docs/BACKUP_RESTORE_ROLLBACK.md) |
| Instrukcje | [docs/ADMIN_GUIDE.md](docs/ADMIN_GUIDE.md), [docs/USER_GUIDE.md](docs/USER_GUIDE.md), [docs/MANAGEMENT_DEMO.md](docs/MANAGEMENT_DEMO.md) |
| Architektura wdrożenia i IT | [docs/DEPLOYMENT_ARCHITECTURE.md](docs/DEPLOYMENT_ARCHITECTURE.md), [docs/IT_INTEGRATIONS.md](docs/IT_INTEGRATIONS.md), [docs/IT_REQUIREMENTS.md](docs/IT_REQUIREMENTS.md), [docs/LICENSES.md](docs/LICENSES.md) |
| Pilotaż | [PILOT_PLAN_V2.md](PILOT_PLAN_V2.md), formularze w [docs/pilot/](docs/pilot/), [docs/PRE_DEPLOYMENT_CHECKLIST.md](docs/PRE_DEPLOYMENT_CHECKLIST.md) |
| Wcześniejsze etapy | [SPRINT_09_REPORT.md](SPRINT_09_REPORT.md), [FINAL_HARDENING.md](FINAL_HARDENING.md), [AUDIT_REMEDIATION.md](AUDIT_REMEDIATION.md) |
| Bezpieczeństwo i widoczność danych | [SECURITY.md](SECURITY.md), [docs/SECURITY.md](docs/SECURITY.md), [docs/ACL.md](docs/ACL.md), [docs/DUTIES.md](docs/DUTIES.md) |
| Wydajność | [docs/PERFORMANCE.md](docs/PERFORMANCE.md), `tools/bench_http.py` |
| Stan prac i weryfikacja | [STATUS.md](STATUS.md), [TASKS.md](TASKS.md), [VERIFY.md](VERIFY.md), [UAT.md](UAT.md) |

## Jak sprawdzić w 15 minut

1. Sprawdź SHA-256 instalatora z [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md). Zainstaluj na koncie testowym Windows ([docs/INSTALL.md](docs/INSTALL.md) §1).
2. Launcher → **Uruchom** → kod pierwszego uruchomienia → pierwszy administrator → karta „Pierwsze kroki”.
3. Launcher → Więcej → **Demonstracja dla kierownictwa** → scenariusz 5-minutowy z [docs/MANAGEMENT_DEMO.md](docs/MANAGEMENT_DEMO.md).
4. Centrum diagnostyki → podgląd pakietu diagnostycznego (zakres bez treści projektów).
5. Odinstaluj → dane zostają w `%LOCALAPPDATA%\ProjectFlowAI`.

Z kodu źródłowego: [docs/INSTALL.md](docs/INSTALL.md) §5, `pytest -q` (oczekiwany wynik w [VERIFY.md](VERIFY.md)).

## Zasady, które obowiązują dalej

- **Brak zapisu i wysyłki:**
  - Excel tylko do odczytu;
  - poczta tylko do odczytu, brak wysyłki.
- **AI bez decyzji:** model AI nie decyduje o dostępie, odbiorcach ani zatwierdzeniu.
- **Uprawnienia deterministyczne:**
  - kod: `project_flow/acl.py`, `control.py`;
  - rozdział obowiązków ENFORCED przed pilotażem;
  - treść źródeł i wiadomości to dane niezaufane.
- **Każda zmiana wymaga:**
  - testu regresyjnego;
  - pełnego `pytest`;
  - DEMO z README;
  - wpisu w STATUS.md.
- **Zmiany w pakiecie:** test zbudowanego instalatora (`PF_INSTALLER_TESTS=1`, krok CI Windows).
- **Bez zgody PO:** brak scalania, tagu, publikacji i dystrybucji instalatora.

## Otwarte decyzje (przed pilotażem)

Pełna lista z rekomendacjami: [SPRINT_10_REPORT.md](SPRINT_10_REPORT.md) → „Decyzje przed pilotażem”. Najważniejsze:

| Decyzja | Kto |
|---|---|
| Podpis instalatora certyfikatem firmy (albo dystrybucja z weryfikacją SHA-256) | IT |
| Stanowisko pilotażowe, katalog danych, nośnik i szyfrowanie kopii | IT |
| Wybór projektu i uczestników pilotażu, zgoda na start shadow | PO |
| Integracje (SharePoint Sites.Selected, Graph Mail.Read, AI) — zakres i zgody | PO + IT |
| `authserv-id` zaufanego serwera odbiorczego | IT |
| Akceptacja polityk: dostęp awaryjny 8/24 h, pola współdzielone kart, SLA | PO |
| Scalenie do `main`, tag, wydanie | PO |

## Czego nie zrobiono celowo

- **Integracje i wysyłka:**
  - nie uruchamiano integracji live (tenant, SharePoint, skrzynka, SMB, płatne AI);
  - nie włączano Mail.Send.
- **Pakiet:**
  - nie podpisano pakietu;
  - nie opublikowano wydania ani tagu.
- **Repozytorium:** nie scalano PR do `main`.
- **Wdrożenie:**
  - tryb serwerowy COMPANY zostaje zablokowany;
  - pilotażu nie rozpoczęto.

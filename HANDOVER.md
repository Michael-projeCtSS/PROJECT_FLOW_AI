# Przekazanie — ProjectFlow AI v0.1.0-alpha.2

**Autor:** Michał Gomółka (Product Owner) · stan na 30 listopada 2026

Dokument dla osoby, która przejmuje produkt, przegląda kandydata (np. ChatGPT przez GitHub) albo prowadzi pilotaż.

## Co jest przekazywane

| Element | Gdzie |
|---|---|
| Kandydat wydania | gałąź `release/v0.1.0-alpha.2` — kod z `fix/audit-hardening` i dokumentacja wydania |
| Usunięcie 13 znalezisk audytu | gałąź `fix/audit-hardening` (z `feature/uat`), jeden commit na znalezisko; [AUDIT_REMEDIATION.md](AUDIT_REMEDIATION.md) |
| Oryginalny audyt (bez zmian) | [audits/codex-initial/](audits/codex-initial/) — SHA-256 w AUDIT_REMEDIATION.md |
| Manifest i notatki wydania | [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md), [RELEASE_NOTES.md](RELEASE_NOTES.md), [docs/RELEASE.md](docs/RELEASE.md) |
| Instalacja, IT, licencje | [docs/INSTALL.md](docs/INSTALL.md), [docs/IT_REQUIREMENTS.md](docs/IT_REQUIREMENTS.md), [docs/LICENSES.md](docs/LICENSES.md) |
| Pilotaż i ciągłość działania | [docs/PILOT_PLAN.md](docs/PILOT_PLAN.md), [docs/PRE_DEPLOYMENT_CHECKLIST.md](docs/PRE_DEPLOYMENT_CHECKLIST.md), [docs/BACKUP_RESTORE_ROLLBACK.md](docs/BACKUP_RESTORE_ROLLBACK.md) |
| Bezpieczeństwo i widoczność danych | [SECURITY.md](SECURITY.md), [docs/SECURITY.md](docs/SECURITY.md), [docs/ACL.md](docs/ACL.md) |
| Wydajność | [docs/PERFORMANCE.md](docs/PERFORMANCE.md), `tools/bench_http.py` |
| Stan prac i weryfikacja | [STATUS.md](STATUS.md), [TASKS.md](TASKS.md), [VERIFY.md](VERIFY.md), [UAT.md](UAT.md) |

## Jak sprawdzić w 15 minut

1. Czysta instalacja i testy według [docs/INSTALL.md](docs/INSTALL.md), sekcja 1. Oczekiwany wynik: wszystkie testy przechodzą, 5 pominiętych testów live.
2. `.\start_demo.ps1` → zaloguj się jako `kierownik`, `zakupy`, `rozruch`, `admin` (hasła w `runtime/demo/session-*/demo-credentials.txt`). Sprawdź pulpity, karty urządzeń i kreator importu na wąskim oknie.
3. Przeczytaj tabelę w [AUDIT_REMEDIATION.md](AUDIT_REMEDIATION.md). Każde znalezisko ma commit, test i opis odtworzenia na audytowanym commicie.

## Zasady, które obowiązują dalej

- Excel tylko do odczytu; poczta tylko do odczytu; **brak wysyłki**; brak decyzji modelu AI o dostępie, odbiorcach czy zatwierdzeniu.
- Uprawnienia są deterministyczne (`project_flow/acl.py`, operator danych w `control.py`); treść źródeł i wiadomości to dane niezaufane.
- Każda zmiana: test regresyjny, pełne `pytest`, DEMO z README, wpis w STATUS.md; bez scalania i publikacji bez zgody PO.

## Otwarte decyzje (przed pilotażem)

| Decyzja | Kto | Odniesienie |
|---|---|---|
| Czas trwania i przegląd dostępu awaryjnego (mechanizm konsolowy istnieje — A01) | PO + IT | PF-002, A01, docs/DUTIES.md |
| `authserv-id` zaufanego serwera odbiorczego i sposób przekazania nagłówków przez Graph | IT | PF-003 |
| Pola współdzielone kart urządzeń między działami | PO | PF-006, `acl.RELATION_FIELDS` |
| SLA czasu odpowiedzi | PO | PF-008, docs/PERFORMANCE.md |
| Nośnik, szyfrowanie i ewentualny podpis kopii | IT | PF-012 |
| Progi aktualności biznesowej i kolumny dat w źródłach dodatkowych | PO + właściciele danych | PF-013 |
| Scalenie do `main`, tag, wydanie GitHub | PO | docs/RELEASE.md |

## Czego nie zrobiono celowo

Brak nowych modułów (zgodnie z zakresem). Nie uruchamiano integracji live (tenant, SharePoint, skrzynka, SMB, płatne AI). Nie scalano PR do `main`, nie tworzono tagu ani wydania.

# Przekazanie — ProjectFlow v0.3.0-beta.1 (propozycja kolejnego kandydata: 0.3.0-beta.2, Sprint 12)

**Autor:** Michał Gomółka (Product Owner) · stan na 1 grudnia 2026

Dokument dla osoby, która przejmuje produkt, przegląda kandydata (np. przez GitHub), przygotowuje stanowisko pilotażowe (IT) albo prowadzi pilotaż.

## Co jest przekazywane

| Element | Gdzie |
|---|---|
| Kandydat wydania | gałąź `release/v0.3.0-beta.1` — całość od P00 do Sprintu 11, historia zachowana (poprzedni kandydat: `release/v0.2.0-beta.1`); plan zamknięcia PR: [docs/MERGE_PLAN.md](docs/MERGE_PLAN.md) |
| Raport sprintu z dowodami i decyzjami | [SPRINT_11_REPORT.md](SPRINT_11_REPORT.md), plan: [docs/SPRINT_11.md](docs/SPRINT_11.md); poprzednio [SPRINT_10_REPORT.md](SPRINT_10_REPORT.md) |
| Instalator Windows | budowa `tools/build_windows.py` → `dist/ProjectFlowAI-Setup-x64.exe` (nieopublikowany, niepodpisany); suma i commit: [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md); [docs/PACKAGING.md](docs/PACKAGING.md) |
| Manifest i notatki wydania | [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md), [RELEASE_NOTES.md](RELEASE_NOTES.md), [docs/RELEASE.md](docs/RELEASE.md) |
| Instalacja, aktualizacja, migracje, wycofanie | [docs/INSTALL.md](docs/INSTALL.md), [docs/UPGRADE.md](docs/UPGRADE.md), [docs/MIGRATIONS.md](docs/MIGRATIONS.md), [docs/BACKUP_RESTORE_ROLLBACK.md](docs/BACKUP_RESTORE_ROLLBACK.md) |
| Instrukcje | [docs/ADMIN_GUIDE.md](docs/ADMIN_GUIDE.md), [docs/USER_GUIDE.md](docs/USER_GUIDE.md), [docs/MANAGEMENT_DEMO.md](docs/MANAGEMENT_DEMO.md) |
| Architektura wdrożenia i IT | [docs/DEPLOYMENT_ARCHITECTURE.md](docs/DEPLOYMENT_ARCHITECTURE.md), [docs/IT_INTEGRATIONS.md](docs/IT_INTEGRATIONS.md), [docs/IT_REQUIREMENTS.md](docs/IT_REQUIREMENTS.md), [docs/LICENSES.md](docs/LICENSES.md) |
| Pilotaż | [PILOT_PLAN_V2.md](PILOT_PLAN_V2.md), formularze w [docs/pilot/](docs/pilot/), [docs/PRE_DEPLOYMENT_CHECKLIST.md](docs/PRE_DEPLOYMENT_CHECKLIST.md) |
| Wcześniejsze etapy | [SPRINT_10_REPORT.md](SPRINT_10_REPORT.md), [SPRINT_09_REPORT.md](SPRINT_09_REPORT.md), [FINAL_HARDENING.md](FINAL_HARDENING.md), [AUDIT_REMEDIATION.md](AUDIT_REMEDIATION.md) |
| Bezpieczeństwo i widoczność danych | [SECURITY.md](SECURITY.md), [docs/SECURITY.md](docs/SECURITY.md), [docs/ACL.md](docs/ACL.md), [docs/DUTIES.md](docs/DUTIES.md) |
| Wydajność | [docs/PERFORMANCE.md](docs/PERFORMANCE.md), `tools/bench_http.py` |
| Stan prac i weryfikacja | [STATUS.md](STATUS.md), [TASKS.md](TASKS.md), [VERIFY.md](VERIFY.md), [UAT.md](UAT.md) |

## Jak sprawdzić w 15 minut

1. Sprawdź SHA-256 instalatora z [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md). Zainstaluj na koncie testowym Windows ([docs/INSTALL.md](docs/INSTALL.md) §1).
2. Launcher → **Uruchom** → kod pierwszego uruchomienia → pierwszy administrator → karta „Pierwsze kroki”.
3. Launcher → Więcej → **Demonstracja dla kierownictwa** → „Scenariusz Sprintu 11” z [docs/MANAGEMENT_DEMO.md](docs/MANAGEMENT_DEMO.md) (Pulpit, Harmonogram, Wpływ, Powiązania, Statystyki).
4. Centrum diagnostyki → podgląd pakietu diagnostycznego (zakres bez treści projektów).
5. Odinstaluj → dane zostają w `%LOCALAPPDATA%\ProjectFlowAI`.

Z kodu źródłowego: [docs/INSTALL.md](docs/INSTALL.md) §5, `pytest -q` (oczekiwany wynik w [VERIFY.md](VERIFY.md)).

## Co Product Owner powinien sprawdzić samodzielnie przed pilotażem

**Po Sprincie 12 (propozycja 0.3.0-beta.2):** krótka lista w [SPRINT_12_REPORT.md](SPRINT_12_REPORT.md) → „Co Product Owner powinien sprawdzić sam przed pilotażem”; poniższe punkty nadal obowiązują.

Na stanowisku Windows (konto testowe), na danych syntetycznych; każdy punkt to kilka minut. Wynik zapisz w formularzach [docs/pilot/](docs/pilot/).

1. **Instalacja:** SHA-256 pakietu zgodna z [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md); instalacja bez uprawnień administratora; skrót **ProjectFlow AI** uruchamia launcher; pierwszy administrator z kodu pierwszego uruchomienia.
2. **Aktualizacja z Beta 1** (jeśli masz instalację 0.2.0-beta.1): zainstaluj nowy pakiet na ten sam katalog → uruchom, zaloguj się jako administrator → Centrum diagnostyki pokazuje 0.3.0-beta.1, schemat danych 13 i panel „Aktualizacja … czeka na decyzję”. Wypróbuj **Wycofaj aktualizację** (launcher zamknie się sam; po 1–2 minutach uruchom ponownie — wraca 0.2.0-beta.1 z danymi sprzed aktualizacji), potem zainstaluj 0.3.0-beta.1 jeszcze raz i **Zatwierdź aktualizację**. Jako inżynier (np. `f-automatyk` w demonstracji) sprawdź, że nie widzisz żadnych komunikatów o aktualizacji.
3. **Demonstracja dla kierownictwa** → zaloguj się jako `f-automatyk`: czy Pulpit od razu mówi, co robić, co blokuje i co się zmieniło? Dodaj zadanie dodatkowe „bez projektu” z terminem.
4. **`f-kierownik`:** Harmonogram WTP-P1 (paski z Excela, linia dzisiaj, ścieżka krytyczna AKPiA → Automatyka → Rozruch, szczegóły zadania z zapasem), Analiza wpływu falownika 009101, Powiązania (kliknij „Montaż”), Statystyki (kliknij liczbę → lista rekordów).
5. **Uprawnienia:** jako `f-montaz` sprawdź, że nie widzisz zadań i liczb innych działów poza powiązanymi; Statystyki są niedostępne.
6. **Pomoc:** wyszukaj „harmonogram” i „zablokowane”; ikona „?” na Harmonogramie; „Pokaż ponownie wprowadzenie”.
7. **Laptop 1366×768 i tryb ciemny:** czy wszystko jest czytelne bez przewijania w poziomie.
8. **Własny harmonogram Excel (opcjonalnie):** podłącz kopię (nie oryginał) jako źródło „Harmonogram” w trybie prostym; sprawdź propozycję mapowania i odrzucenie wiersza z końcem przed startem.
9. **Odinstalowanie:** dane zostają w `%LOCALAPPDATA%\ProjectFlowAI`.

Badanie użyteczności z 3–5 pracownikami (decyzja PO) — **jeszcze nie przeprowadzone**; scenariusze: [SPRINT_11_REPORT.md](SPRINT_11_REPORT.md) → „Testy użyteczności”.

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
| Badanie użyteczności z 3–5 pracownikami przed pilotażem (decyzja podjęta; termin i uczestnicy) | PO |
| Czy w pilotażu podłączyć istniejący harmonogram Excel jako źródło „Harmonogram” (opcjonalne) | PO |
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

# ProjectFlow AI — v0.2.0-beta.1 (kandydat)

**Engineering. Connected.** — autor: Michał Gomółka.

Kandydat Beta 1 do pilotażu shadow ([PILOT_PLAN_V2.md](PILOT_PLAN_V2.md)) na danych syntetycznych lub zatwierdzonych przez PO. Gałąź `release/v0.2.0-beta.1` zawiera całą historię: Alpha 2, Alpha 2 final hardening, Sprint 09 i Sprint 10. Bez rebase i squash.

**Nie jest to wydanie opublikowane.** Scalenie do `main`, tag, wydanie GitHub i dystrybucja instalatora wymagają osobnej decyzji PO ([docs/MERGE_PLAN.md](docs/MERGE_PLAN.md), [docs/RELEASE.md](docs/RELEASE.md)). Instalator **nie jest podpisany cyfrowo**.

## Co zawiera względem v0.1.0-alpha.2

- **Alpha 2 final hardening (A01–A06, [FINAL_HARDENING.md](FINAL_HARDENING.md)):**
  - rozdział obowiązków (BOOTSTRAP/ENFORCED, wnioski o dostęp);
  - kolejność statusów źródeł;
  - zatwierdzanie importu;
  - parser nadawcy;
  - kopie zapasowe;
  - asystent bez rekordów kart udostępnionych przez relację.
- **Sprint 09 — Engineering Workspace & UX ([SPRINT_09_REPORT.md](SPRINT_09_REPORT.md)):**
  - pulpity 7 ról;
  - widoki FAT/SAT, Zmiany, Materiały, Urządzenia i I/O;
  - zadania dodatkowe;
  - kreator projektu (6 kroków, szablony, szkice);
  - prosty tryb podłączania Excela;
  - Centrum informacji;
  - praktyczny asystent;
  - DEMO-F;
  - test w prawdziwej przeglądarce.
- **Sprint 10 — wdrożenie, konfiguracja, gotowość do pilotażu ([SPRINT_10_REPORT.md](SPRINT_10_REPORT.md)):**
  - **Instalator Windows** `ProjectFlowAI-Setup-x64.exe`:
    - bez Pythona i Gita, bez uprawnień administratora;
    - wybór katalogu (spacje i polskie znaki), osobny katalog danych;
    - skróty, wpis w „Aplikacje”;
    - deinstalacja zachowuje dane;
    - tryb cichy dla IT;
    - powtarzalna budowa ([docs/PACKAGING.md](docs/PACKAGING.md)).
  - **Launcher:**
    - start, czekanie na gotowość (tożsamość instalacji), przeglądarka, bezpieczne zatrzymanie tokenem;
    - nigdy cudzy proces, wolny port z zakresu 8765–8799;
    - ikona w zasobniku, wersja, dzienniki, diagnostyka;
    - drugi administrator, demonstracja.
  - **Pierwsze uruchomienie:** kod z launchera, BOOTSTRAP/ENFORCED prostym językiem, karta „Pierwsze kroki”.
  - **Aktualizacja:**
    - zgodność wersji, integralność, kopia PRE_UPGRADE;
    - zamiana katalogów z zachowaniem poprzedniej wersji, test gotowości;
    - wycofanie (`Maintenance.exe /rollback`);
    - starszy program nie startuje na nowszych danych ([docs/UPGRADE.md](docs/UPGRADE.md)).
  - **Ustawienia organizacji:** dni robocze, próg aktualności, szablon i status nowego projektu, przypomnienia, kopie, logo (PNG) — audytowane, bez sekretów.
  - **Słowniki organizacji:**
    - nagłówki Excel Connect, statusy, wyniki FAT/SAT, skróty działów;
    - wersje, kontrola sprzeczności, podgląd wpływu (same liczby), aktywacja, przywracanie;
    - bez cichej zmiany danych historycznych.
  - **Polityki pilotażowe:**
    - dostęp awaryjny domyślnie 8 h, maks. 24 h, z rejestrem i przeglądem po fakcie;
    - pola współdzielone kart tylko do odczytu w UI;
    - SLA zmierzone ([docs/PERFORMANCE.md](docs/PERFORMANCE.md)).
  - **Centrum diagnostyki** i zanonimizowany pakiet diagnostyczny (podgląd zakresu, testy „brak sekretów”).
  - **Demonstracja dla kierownictwa** z DEMO-F w izolowanym katalogu, z resetem ([docs/MANAGEMENT_DEMO.md](docs/MANAGEMENT_DEMO.md)).
  - **Dokumentacja dla IT** ([docs/IT_INTEGRATIONS.md](docs/IT_INTEGRATIONS.md)) i instrukcje użytkownika i administratora.

## Migracje (automatyczne; przed migracją kopia PRE_UPGRADE lub PRE_MIGRATION)

| Baza | Wersja | Nowe w tym wydaniu |
|---|---|---|
| dane (`data.sqlite`) | **v12** | v12: zadania dodatkowe (`local_tasks`, historia tylko do dopisywania) |
| kontrola (`control.sqlite`) | **v23** | v22: znaczniki przeglądu, szkice kreatora, dostęp awaryjny z wygaśnięciem; v23: `org_settings`, `org_assets`, `dictionary_versions`, przegląd i polityka nadania dostępu awaryjnego |

Każda migracja jest testowana od każdej wersji historycznej ([docs/MIGRATIONS.md](docs/MIGRATIONS.md)).

## Zmiany zachowania wymagające uwagi

- **Dostęp awaryjny:**
  - maksymalnie 24 h (było 72 h), domyślnie 8 h;
  - wcześniejsze nadania nie są skracane, tylko oznaczane;
  - po zakończeniu inny administrator zapisuje przegląd.
- **Ustawienia organizacji** działają tylko po jawnym ustawieniu. Bez ustawień zachowanie jest takie jak w Alpha 2, a skróty zatwierdzeń się nie zmieniają.
- **Słowniki:**
  - klasyfikacja FAT/SAT korzysta z aktywnej wersji i pokazuje jej numer;
  - nagłówki, statusy i skróty działów działają tylko w nowych propozycjach mapowania Connect, zatwierdzanych przez człowieka.
- **Kanał launchera:**
  - `GET /healthz` bez logowania zwraca tylko status, wersję, tryb i odcisk tożsamości instancji;
  - `POST /__ops/shutdown` wymaga tokenu z `runtime.json` w katalogu danych użytkownika.

## Wymagania

Windows 10/11 x64. Instalator zawiera własne środowisko uruchomieniowe. Uruchomienie z kodu: Python 3.12 i `requirements.lock.txt` (`--require-hashes`). Instalacja: [docs/INSTALL.md](docs/INSTALL.md).

## Znane ograniczenia

- **Brak podpisu cyfrowego:**
  - SmartScreen ostrzega;
  - autentyczność potwierdza tylko SHA-256 z [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md).
- **Środowisko testów instalacji:**
  - instalację testowano na zbudowanym pakiecie na komputerze programisty i w runnerze CI Windows (środowisko bez Pythona w `PATH`);
  - nie testowano na fabrycznie czystym Windows 10, przy zapełnionym dysku ani z oprogramowaniem antywirusowym firmy.
- **Tryb COMPANY** (serwer w sieci firmowej) jest zablokowany ([docs/DEPLOYMENT_ARCHITECTURE.md](docs/DEPLOYMENT_ARCHITECTURE.md)).
- **Integracje live** nie były uruchamiane: Microsoft 365, SharePoint, skrzynka, foldery sieciowe, płatne AI. Wysyłka poczty nie istnieje.
- **Przeglądarki:** testy w przeglądarce dotyczą Chrome. Edge ma ten sam silnik (Chromium), ale nie był testowany osobno. Firefox i Safari nie były testowane.

# ProjectFlow — v0.3.0-beta.2 (propozycja kandydata, Sprint 12)

**Engineering. Connected.** — autor: Michał Gomółka.

**Propozycja numeru:** `0.3.0-beta.2`. Zakres zmian to dopracowanie i poprawki błędów bez nowych modułów i bez zmian schematów danych (dane v13, kontrola v23), więc to kolejna beta tej samej wersji. Gałąź `feature/sprint-12-polish` (z kandydata `release/v0.3.0-beta.1` @ `3b1d7fa`). Kandydat 0.3.0-beta.1 i jego gałąź pozostają bez zmian. **Nie jest to wydanie opublikowane** — scalenie, tag i dystrybucja wymagają decyzji PO. Szczegóły: [SPRINT_12_REPORT.md](SPRINT_12_REPORT.md), audyt: [docs/PRODUCT_POLISH_AUDIT.md](docs/PRODUCT_POLISH_AUDIT.md).

## Co zmienia względem v0.3.0-beta.1

- **Bezpieczeństwo aktualizacji:** wycofanie przywraca dokładnie kopię PRE_UPGRADE tej aktualizacji (zapisaną przy pierwszym starcie i związaną ze zleceniem sumą SHA-256), nigdy nowszą. Zatwierdzenie i wycofanie się wykluczają. Zatwierdzenie wcześniejszej aktualizacji nie zatwierdza kolejnej. Przerwane wycofanie można powtórzyć i dokończyć, także gdy zlecenie nie wskazuje kopii. Pakiet diagnostyczny nie zawiera fragmentów ścieżek ani loginów.
- **Wygląd:** jeden system projektowy (siedem modułów CSS zamiast sześciu nakładających się arkuszy), zwarty układ na 1366×768, wspólny nagłówek stron, poprawny kontrast w obu motywach.
- **Ekrany:** Pulpit z zadaniami na pierwszym ekranie i skrótami do 6 ostatnio używanych projektów. „Moje zadania” to jedna lista w grupach (po terminie, na dzisiaj, najbliższe 7 dni, zablokowane, pozostałe), razem z zadaniami dodatkowymi. Projekty mają status, kierownika, koniec planu i zagrożenia. Dokumentacja to tabela z odbiorem przez działy. Urządzenia to przeszukiwalna lista (TAG, nazwa, sygnał, szafa). Analiza wpływu zaczyna się od listy bieżących problemów. Asystent odpowiada po polsku, z czasem lokalnym i zwiniętymi szczegółami technicznymi.
- **Statystyki:** każda liczba odpowiada liście rekordów po kliknięciu. Zakończone i wstrzymane projekty nie trafiają do bieżących zaległości. Projekty bez aktualnych danych są wskazane. Każdy niezaliczony test jest zagrożeniem.
- **Harmonogram i mapa:** strzałki zawsze wchodzą w następnika; zależności do ukrytych wierszy są policzone; zwinięta grupa pokazuje zakres dat. Na mapie relacje nie nakładają się, a krawędzie cykli omijają węzły. Przewijanie 60 kl./s przy 5000 zadań.
- **Excel:** zera wiodące z formatu komórki, nagłówki z łamaniem wiersza i twarde spacje w liczbach są obsługiwane. Scalone komórki w danych i nowe kolumny są zgłaszane. „nan” i „inf” są odrzucane. Każdy błąd źródła jest opisany słowami, ze sposobem naprawy.
- **Błędy:** HTTP 500 w raporcie działowym, martwe odnośniki na stronie źródła administratora, odnośniki do niedostępnych stron w pomocy, podwójne zadania po podwójnym kliknięciu, okno potwierdzenia przyjmujące poprzednią odpowiedź po Esc, Projekty i Wyszukiwarka powyżej 500 ms przy 4 użytkownikach.

## Migracje i zgodność

Bez nowych migracji (dane v13, kontrola v23). `app_version.json` dostaje pole `pre_upgrade` (kopia tej aktualizacji). Starsze pliki bez tego pola działają jak dotąd. Aktualizacja z 0.3.0-beta.1 i z 0.2.0-beta.1 — [docs/UPGRADE.md](docs/UPGRADE.md).

## Znane ograniczenia

- **Badanie z 3–5 pracownikami nie zostało jeszcze przeprowadzone**; oceny i liczby kroków pochodzą z symulowanych ścieżek i pomiarów.
- Wydajność deklarowana dla ~2000 zadań i 4 użytkowników; przy ~5000 zadań harmonogram i statystyki w trakcie importów przekraczają 500 ms.
- Formuły w plikach Excel nadal blokują import (aplikacja nie przelicza formuł) — komunikat wskazuje komórkę.
- Pozostałe jak w v0.3.0-beta.1 (poniżej).

---

# ProjectFlow — v0.3.0-beta.1 (kandydat)

**Engineering. Connected.** — autor: Michał Gomółka.

Kandydat do pilotażu P10 w trybie shadow (decyzja PO, 2026-12-01). Gałąź `release/v0.3.0-beta.1` = `feature/sprint-11` (Sprint 11 + poprawki z niezależnego przeglądu) na bazie v0.2.0-beta.1, historia zachowana. **Nie jest to wydanie opublikowane** — scalenie do `main`, tag, wydanie GitHub i dystrybucja wymagają decyzji PO. Instalator **nie jest podpisany cyfrowo**. Suma SHA-256 i wyniki: [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md).

## Co zawiera względem v0.2.0-beta.1 ([SPRINT_11_REPORT.md](SPRINT_11_REPORT.md))

- **Prostsza nawigacja:** menu Pulpit · Projekty · Moje zadania · Informacje · Statystyki (kierownik) · Pomoc; w projekcie zakładki Przegląd · Harmonogram · Zadania · Dokumentacja · Materiały · Urządzenia · FAT/SAT · Zmiany · Powiązania · Więcej; administracja osobno; wyszukiwarka projektów, zadań, urządzeń i dokumentów.
- **Pulpit:** „Co mam zrobić? / Co mnie blokuje? / Co się zmieniło?” ze wszystkich projektów, skróty projektów, szybkie zadanie dodatkowe (także **bez projektu**).
- **Harmonogram (Gantt)** tworzony automatycznie z terminów, zależności, testów FAT/SAT, przekazań, dostaw i zadań dodatkowych. **Opcjonalnie** z istniejącego harmonogramu Excel (nowy typ źródła „Harmonogram”): paski od startu do końca, daty rzeczywiste, ścieżka krytyczna (wariant „CPM sieci zależności”, zapas zadań, konflikty dat). Bez tego źródła zadania są punktami w dniu terminu.
- **Powiązania** (mapa działów, zadań, dokumentacji i urządzeń) i **analiza wpływu opóźnień** (fakty ze źródeł oddzielone od wniosków systemu, bez prognoz liczby dni).
- **Statystyki kierownika:** projekty w realizacji i planowane osobno, zadania po terminie, blokady, decyzje, wykresy (postęp, statusy, liczba przypisanych zadań osób i działów, terminowość wg daty wykrycia, zaległe w czasie, materiały, FAT/SAT); każda liczba prowadzi do listy rekordów.
- **Pomoc w aplikacji** (offline, wyszukiwanie, zrzuty DEMO-F), pomoc kontekstowa „?”, opcjonalne „Pierwsze kroki”.
- **Wygląd:** nazwa „ProjectFlow”, bez ozdobników AI i haseł marketingowych; jasny/ciemny; 1366×768.
- **Poprawka Beta 1:** operacje `ops` (m.in. kopia PRE_UPGRADE) nie przerywają się na konsoli z angielską stroną kodową; instalator uruchamia środowisko z `-X utf8` (w CI Beta 1 blokowało to aktualizację).
- **DEMO-F:** 8 plików Excel (w tym harmonogram), 15 kroków, projekt w realizacji.

## Migracje (automatyczne; przed migracją kopia PRE_UPGRADE)

| Baza | Wersja | Nowe w tym wydaniu |
|---|---|---|
| dane (`data.sqlite`) | **v13** | v13: rodzaj rekordu `TaskPlan` (daty planu ze źródła „Harmonogram”); historia `entities` skopiowana bez zmian, append-only zachowane |
| kontrola (`control.sqlite`) | v23 | bez zmian |

## Zmiany zachowania wymagające uwagi

- Po zalogowaniu otwiera się **Pulpit** (wszystkie projekty), nie pulpit pierwszego projektu. Administrator techniczny bez ról projektowych trafia do Administracji.
- Zatwierdzenia i Korespondencja są w **Informacje**; Asystent, Raporty, Historia, Źródła danych — w zakładce projektu **Więcej**. Dotychczasowe adresy URL działają.
- **Aktualizację zatwierdza administrator** (Centrum diagnostyki: „Zatwierdź aktualizację” / „Wycofaj aktualizację” / „Zdecyduj później”). Pierwsze uruchomienie nowej wersji niczego nie zatwierdza; do decyzji poprzednia wersja programu i kopia PRE_UPGRADE są zachowane, a kolejna instalacja jest wstrzymana. Wycofanie zapisuje bieżące dane w kopii PRE_ROLLBACK, a dane sprzed aktualizacji odtwarza bieżący program przed zamianą katalogów; przerwane wycofanie launcher dokańcza po restarcie. Zwykli użytkownicy nie widzą komunikatów o aktualizacji.
- Program v0.2.0-beta.1 **nie uruchomi się na danych v13**; wycofanie aktualizacji przywraca kopię PRE_UPGRADE (v12) — [docs/UPGRADE.md](docs/UPGRADE.md).
- Identyfikatory techniczne bez zmian: `ProjectFlowAI-Setup-x64.exe`, katalog i skrót **ProjectFlow AI**, dane `%LOCALAPPDATA%\ProjectFlowAI`, `/healthz`.

## Znane ograniczenia

- **Testy użyteczności z udziałem 3–5 pracowników nie zostały jeszcze przeprowadzone** (decyzja PO: przed pilotażem). Wykonano wyłącznie symulowane scenariusze ścieżek użytkownika.
- Ścieżka krytyczna: dni kalendarzowe bez kalendarza dni roboczych, tylko zależności koniec→start; harmonogram w aplikacji tylko do odczytu.
- Terminowość: źródła nie mają daty wykonania — tylko datę wykrycia zakończenia w imporcie.
- Wydajność: deklarowana dla ~2000 zadań i 4 użytkowników (p95 < 500 ms); przy ~5000 zadań harmonogram w trakcie importów przekracza próg.
- Pozostałe jak w v0.2.0-beta.1 (poniżej): brak podpisu, integracje live niezweryfikowane, tryb COMPANY zablokowany, przeglądarki inne niż Chrome nietestowane.

---

# Poprzednio: ProjectFlow AI — v0.2.0-beta.1 (kandydat)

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

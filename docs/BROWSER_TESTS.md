# Testy w rzeczywistej przeglądarce — Sprint 09 / ETAP L

**Data:** 2026-11-30 · **Narzędzie:** `tools/browser_smoke.py` — systemowy Chrome (lub Edge) w trybie headless sterowany protokołem DevTools (CDP) przez minimalnego klienta WebSocket z biblioteki standardowej. **Bez nowych zależności** (Playwright nie jest zainstalowany w środowisku i nie był pobierany).

## Rodzaje testów w projekcie

| Rodzaj | Gdzie | Co sprawdza |
|---|---|---|
| Jednostkowe | np. `test_workspace.py::test_test_state_*`, `test_connect_simple.py::test_ambiguity_*`, `test_information_center.py::test_info_center_groups_*` | czyste funkcje (klasyfikacja testów, propozycja mapowania, grupowanie informacji) |
| Integracyjne | `test_workspace.py`, `test_extra_tasks.py`, `test_project_wizard.py`, `test_copilot_practical.py`, `test_demo_f.py` | projekt UAT ZK-L3 (7 ról, 7 skoroszytów) i DEMO-F; ACL każdej roli, migracje |
| HTTP | te same moduły + istniejące `test_web.py`, `test_uat.py` | formularze z CSRF, uprawnienia, przekierowania, brak martwych odnośników w menu |
| Przeglądarka rzeczywista | `tests/test_browser_smoke.py` (krok CI na Linuksie, `PF_BROWSER_TESTS=1`) i przebieg ręczny narzędziem | renderowanie, JS/CSP, przepełnienie, motyw, klawiatura, zrzuty |

## Przebieg pełny (lokalnie, Windows 11, Chrome)

Serwer `python -m project_flow.web --local` na projekcie syntetycznym ZK-L3 przygotowanym kodem UAT. Zalogowano **7 ról i administratora**; każda rola: Mój pulpit, Moje zadania, Dokumentacja, Materiały, Urządzenia i I/O, FAT/SAT, Zmiany, Centrum informacji, Asystent, Zadania dodatkowe, Źródła danych, Zatwierdzenia; administrator: Diagnostyka, Projekty, kreator projektu (wybór szablonu i krok 1), Użytkownicy, Wnioski o dostęp, Źródła danych.

| Rzutnia | Rozdzielczość | Motyw jasny | Motyw ciemny |
|---|---|---|---|
| desktop | 1920×1080 | 91 widoków | 91 widoków |
| laptop | 1366×768 | 91 | 91 |
| tablet | 768×1024 (dotyk) | 91 | 91 |
| telefon | 390×844 (dotyk) | 91 | 91 |

**Wynik: 728 widoków — wszystkie HTTP 200, 0 błędów JavaScript i CSP, 0 przypadków przewijania w poziomie, motyw ciemny zastosowany na każdym widoku.**

Klawiatura (laptop, każdy widok, 12× Tab): pierwszy fokus to odnośnik **„Przejdź do treści”** (wcześniej logo i 11–18 pozycji menu przed treścią); fokus widoczny na każdym elemencie (0 przypadków bez obrysu).

### Przed i po (pulpit, motyw jasny)

| Rola | Słowa (laptop) przed → po | Karty przed → po | Ekrany laptop przed → po | Ekrany telefon przed → po |
|---|---|---|---|---|
| kierownik | 430 → 449 | 15 → 11 | 3,9 → 3,0 | 5,5 → 4,4 |
| automatyk | 298 → 357 | 12 → 11 | 2,9 → 2,4 | 3,9 → 3,5 |
| elektryk | 296 → 296 | 12 → 10 | 3,1 → 1,8 | 4,1 → 3,0 |
| AKPiA | 281 → 282 | 11 → 9 | 2,8 → 2,0 | 4,0 → 2,8 |
| zaopatrzenie | 350 → 243 | 12 → 9 | 3,3 → 1,7 | 4,7 → 2,8 |
| montaż | 294 → 250 | 12 → 9 | 3,0 → 1,8 | 4,2 → 2,6 |
| rozruch | 278 → 313 | 11 → 9 | 2,8 → 2,3 | 3,9 → 3,1 |

Strony są krótsze dla każdej roli, a na telefonie pierwsza pozycja do zrobienia jest na pierwszym ekranie. Liczba słów kierownika, automatyka i rozruchu wzrosła: to treść nowych paneli (blokady między działami, zmiany listy I/O, testy FAT/SAT), a nie powtórzenia. Każda pozycja ma odnośnik do źródła i oznaczenie pochodzenia. Licznik odnośników menu w DOM wzrósł u kierownika (18 → 21), bo sekcja „Więcej” jest zwinięta, ale obecna w kodzie strony. Widocznych pozycji głównych jest 11.

## Zrzuty ekranu (dane syntetyczne)

`docs/screenshots/`: pulpit kierownika (desktop jasny, laptop ciemny, telefon ciemny), pulpit automatyka (laptop), pulpit montażu (telefon), Moje zadania automatyka z zadaniami dodatkowymi (telefon), FAT/SAT rozruchu (laptop), rejestr zmian kierownika (laptop), Materiały zaopatrzenia (tablet), Centrum informacji kierownika (laptop), kreator projektu: wybór szablonu (laptop jasny) i krok 1 (laptop ciemny). Zrzuty obejrzano ręcznie.

## Test automatyczny w CI

`tests/test_browser_smoke.py` uruchamia prawdziwy serwer uvicorn z projektem ZK-L3. Sprawdza kierownika, rozruch i administratora przy 1366×768 i 390 px, w obu motywach: HTTP 200, brak błędów JS/CSP, brak przepełnienia, zastosowany motyw, „Przejdź do treści” jako pierwszy fokus, widoczny fokus i 4 zrzuty. Lokalnie przechodzi (1 passed, 14 s). W zwykłym `pytest` jest pomijany bez `PF_BROWSER_TESTS=1`. W CI ma osobny krok na Linuksie. Na runnerze Linux przeglądarka startuje z `--no-sandbox` i odwiedza wyłącznie lokalny serwer testowy z danymi syntetycznymi.

## Czego nie sprawdzono (ograniczenia)

- Firefox i Safari — nie testowano (tylko silnik Chromium: Chrome, Edge).
- Automatyczny audyt dostępności (np. axe-core) i czytniki ekranu — nie wykonano. Sprawdzono kolejność i widoczność fokusu, etykiety pól formularzy w kodzie oraz kontrast motywów na zrzutach.
- Gesty dotykowe — rzutnie tablet i telefon emulują urządzenie dotykowe, ale kliknięcia były zdarzeniami myszy.
- Tryb DEMO w przeglądarce — przejścia ról wykonano w trybie LOCAL. Szablony i menu są te same, a DEMO ma inne dane i pasek trybu.
- Kreator importu w trybie prostym pokryto testami HTTP (`test_connect_simple.py`), bez przebiegu w przeglądarce, bo wymaga przesłania pliku.

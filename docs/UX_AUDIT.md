# Audyt ergonomii — Sprint 09 / ETAP A

**Stan audytowany:** `fix/alpha2-final-hardening` @ `804fc08` · **Data:** 2026-11-30 · **Autor:** Michał Gomółka (PO), wykonanie: asystent implementacji.

## Metoda

- **Środowisko LOCAL:** projekt syntetyczny ZK-L3 (7 działów, 7 skoroszytów zaimportowanych kreatorem, 3 relacje) przygotowany tym samym kodem co UAT (`tests/test_uat.py`, zmienna `PROJECT_FLOW_AI_UAT_HOME`), serwer `python -m project_flow.web --local`.
- **Przeglądarka rzeczywista:** Chrome (headless) sterowany narzędziem `tools/browser_smoke.py` (protokół DevTools, bez nowych zależności). Zalogowano kolejno 7 ról i administratora; 202 widoki przy 1366×768 i 390×844. Dla każdej strony: liczba słów w treści, liczba odnośników, kart, wysokość strony w ekranach, przepełnienie poziome, błędy JS/CSP, kolejność fokusu klawiatury. Zrzuty ekranu pulpitu kierownika i kart urządzeń obejrzane ręcznie.
- **DEMO:** te same szablony i menu co LOCAL; tryb DEMO różni się danymi (DEMO-C/DEMO-D) i paskiem trybu. Ścieżki ról przechodzono na LOCAL, bo tam jest pełny komplet 7 ról.
- **Liczenie kliknięć:** od pulpitu do wykonania czynności, z trasy w kodzie widoków i przejścia w przeglądarce.

Zmierzone wyniki (laptop 1366×768, przed zmianami):

| Widok | Kierownik | Działy (zakres) |
|---|---|---|
| Pulpit — słowa / karty / ekrany | 430 / 15 / 3,9 (telefon 5,5) | 278–350 / 11–12 / 2,8–3,3 (telefon 3,9–4,7) |
| Odnośniki w menu bocznym | 18 | 15 |
| Odnośniki w menu administratora | 19 | — |
| Karty urządzeń — odnośniki w treści | 0 | 0 |
| Fokus klawiatury: Tab do pierwszego elementu treści | 18+ naciśnięć | 15+ naciśnięć |
| Błędy JS/CSP, przepełnienie poziome 390 px | brak | brak |

## Znaleziska

| # | Kategoria | Znalezisko | Dowód | Kierunek poprawy (etap) |
|---|---|---|---|---|
| U01 | Nadmiar informacji | Pulpit kierownika ma 15 kart i 3,9 ekranu; na telefonie pierwsza rzecz do zrobienia jest dopiero na 2. ekranie (nagłówek powitalny, opis, techniczny pasek źródeł, 5 kafli z zerami). | zrzut pulpitu, metryki | Kompaktowy nagłówek; najpierw „Wymaga reakcji”, liczniki tylko niezerowe (B, C) |
| U02 | Powtarzanie | Te same przekazania pokazane dwa razy (lista „Oczekujące przekazania” i podgląd „Przepływ informacji”); kafle KPI powtarzają liczby z listy „Wymaga uwagi”. | `dashboard.html` | Jedna lista z odnośnikami; kafle tylko jako filtry (C) |
| U03 | Brak różnicowania ról | Pulpity działów są prawie identyczne (11–12 kart). Automatyk nie widzi zmian listy I/O ani gotowości do programowania, AKPiA nie widzi aparatury, rozruch nie widzi FAT/SAT. | metryki, UAT-1 | Panele zależne od roli na jednej projekcji ACL (C) |
| U04 | Ostrzeżenie bez źródła | Pozycje „Wymaga uwagi” i kafle prowadzą do kotwic na tej samej stronie; nie ma przejścia do zadania, sprawy zatwierdzenia ani źródła danych. | `dashboard.html` (`#overdue`, `#handoffs`) | Każda pozycja z odnośnikiem do rekordu / sprawy / źródła (C, I) |
| U05 | Za dużo kliknięć | Potwierdzenie przekazania: pulpit pokazuje licznik, ale bez odnośnika; trzeba wejść w „Zatwierdzenia” (sekcja „Organizacja”), znaleźć sprawę, otworzyć, zatwierdzić — 4 kliknięcia i szukanie. | UAT-03 | Pozycja „Potwierdź odbiór” prowadzi wprost do sprawy (C, I) |
| U06 | Brak widoku | FAT/SAT i zmiany projektowe widoczne tylko na kartach urządzeń (rozruch przegląda karty jedna po drugiej, bez filtra i wyszukiwania); brak listy materiałów dla działów poza zaopatrzeniem i kierownikiem. | UAT-1, metryki kart (0 odnośników) | Widoki FAT/SAT, Zmiany, Materiały (F, G, B) |
| U07 | Niejasne nazewnictwo | Menu miesza pojęcia techniczne i biznesowe: „Przepływ informacji”, „Karty urządzeń”, „Integration Center”, „Symulator reguł”, „Pulpit organizacji”; „Projekt” i „Moje zadania” to w praktyce dwie listy zadań. Pasek źródeł pokazuje identyfikatory techniczne (`ZK-L3:io-list`). | menu, zrzut | Menu według kategorii pracy; nazwy źródeł zamiast identyfikatorów (B, E) |
| U08 | Puste i nieaktualne elementy | Nagłówek menu „Wkrótce” bez pozycji; na pulpicie kierownika komunikat „Zatwierdzanie decyzji zostanie udostępnione w P05”, choć zatwierdzenia działają od Sprintu 06. | `base.html`, `dashboard.html` | Usunąć (B) |
| U09 | Menu administratora | 19 pozycji w jednej liście (źródła, szablony, lokalizacje, reguły, harmonogram, poczta, AI, diagnostyka…), wyświetlane pod menu projektu. | metryki | Osobna sekcja „Administracja” z grupami: Ludzie, Projekty i dane, Automatyzacja, System (B) |
| U10 | Formularz techniczny | Nowy projekt: jeden formularz z 9 polami, w tym ścieżka pliku `projects/…/harmonogram.xlsx`; brak szablonów i zapisu szkicu. | `/admin/projects/new` | Kreator 6 kroków, szablony, szkic (D) |
| U11 | Za dużo kroków | Podłączenie Excela: dodanie źródła (9 pól) + kreator 10 kroków; propozycja mapowania bez poziomu pewności, wiersz nagłówków wpisywany ręcznie. | kreator importu | Tryb prosty: plik → propozycja z pewnością → podgląd → zatwierdzenie (E) |
| U12 | Dostępność klawiatury | Brak odnośnika „Przejdź do treści”; do pierwszego elementu treści trzeba 15–18 razy nacisnąć Tab. | kolejność fokusu | Odnośnik pomijający menu (B) |
| U13 | Powiadomienia | „Powiadomienia” to surowa kolejka zdarzeń (typ, encja, wartości) bez odpowiedzi na pytania: dlaczego mnie to dotyczy, co zrobić, do kiedy, kto. Brak powiadomień o wnioskach o dostęp. | `/notifications` | Centrum informacji z kategoriami i grupowaniem (I) |
| U14 | Brak zadań spoza harmonogramu | Prace dodatkowe (kontakt z dostawcą, poprawka PLC) nie mają miejsca w aplikacji. | — | Zadania dodatkowe (H) |
| U15 | Asystent oderwany od ekranów | Asystent tylko jako osobna strona i 3 pytania na pulpicie; brak pytań kontekstowych na ekranach dokumentacji, urządzeń, zadań. | metryki (0 odnośników) | Akcje kontekstowe (J) |
| U16 | Błąd uruchamiania | `--local --port N` ignorował port z wiersza poleceń (używany port z `config.json`), komunikat startowy podawał inny adres niż oczekiwany. | wykryte przy audycie | Naprawione, test `test_explicit_port_wins_over_the_configuration_in_local_mode` |

## Czego nie zmieniamy (zabezpieczenia)

- Potwierdzenia przed wylogowaniem i decyzjami w zatwierdzeniach zostają (decyzje są wiążące). Usuwamy tylko potwierdzenia bez skutków.
- Podgląd importu i zatwierdzenie związane z hashem pliku i mapowania zostają także w trybie prostym.
- Rozdział obowiązków (wnioski o dostęp, ENFORCED) i ACL bez zmian; nowe widoki liczone wyłącznie na projekcji ACL.
- Brak wysyłki poczty; asystent tylko szkicuje.

## Mniejsze ekrany

Brak przepełnienia poziomego przy 390 px na wszystkich 202 widokach. Problemem jest długość: pulpit 3,9–5,5 ekranu na telefonie i treść pod nagłówkiem powitalnym. Cel Sprintu 09: pierwsza pozycja do zrobienia widoczna na pierwszym ekranie przy 390×844.

# Demonstracja dla kierownictwa — ProjectFlow

**Dane wyłącznie syntetyczne** (fikcyjna „Pompownia wody technologicznej P1”). Ekrany mają widoczny pasek „Tryb demonstracyjny · dane syntetyczne · czas zamrożony”. To nie są dane firmy ani wyniki pilotażu.

## Jak uruchomić

- **Z instalatora:** ikona ProjectFlow AI → sekcja **Demonstracja** → **Otwórz demonstrację**. Za pierwszym razem dane przygotowują się ok. 20–60 s, potem przeglądarka otwiera stronę logowania z sekcją „Konta demonstracyjne” (rola, login, hasło, przycisk „Wypełnij”; [DEMO_ACCOUNTS.md](DEMO_ACCOUNTS.md)). Zacznij od `f-kierownik`.
- **Reset:** launcher → Więcej → **Przygotuj demonstrację od nowa…** (działająca demonstracja zostaje najpierw zatrzymana). Reset usuwa i odtwarza **wyłącznie** katalog demonstracji (`%LOCALAPPDATA%\ProjectFlowAI-Demo`, znacznik `.pf-demo`). Odmawia, gdy demonstracja nadal działa albo gdy katalog nie ma znacznika. Dane lokalne (LOCAL) nie są nigdy dotykane (testy: `tests/test_management_demo.py`).
- **Bez instalatora (IT, deweloper):** `python -m project_flow.web --demo-management --home <pusty katalog>` (127.0.0.1).

## Jakie problemy firmy rozwiązuje (wartość, nie technologia)

| Problem dziś | Co widać w ProjectFlow AI |
|---|---|
| Kierownik zbiera stan projektu z wielu Exceli i maili, raport zajmuje godziny | Pulpit kierownika z jednej, aktualnej projekcji wszystkich plików; raport tygodniowy jednym kliknięciem (szkic, bez wysyłki) |
| Opóźnienie dostawy wychodzi na jaw dopiero na montażu | Opóźniony falownik (ETA po terminie montażu) od razu jako zagrożenie montażu u zaopatrzenia, montażu i kierownika |
| Działy nie wiedzą, kto na kogo czeka | „Blokady między działami” — kto czeka, na co i kto może to rozwiązać |
| Zmiana listy I/O lub rewizja schematu „ginie” w skrzynce | Zmiany listy I/O na pulpicie automatyka, nowe rewizje dokumentacji, Centrum informacji z powodem i terminem |
| Prace spoza harmonogramu (dostawca, poprawka PLC) są nigdzie | Zadania dodatkowe w aplikacji — bez ruszania plików Excel |
| Stan testów FAT/SAT tylko w arkuszu rozruchu | Widok FAT/SAT z podsumowaniem gotowości i niezgodnościami |
| Pytania „co blokuje programowanie?” wymagają telefonu do 3 osób | Asystent odpowiada z dowodami (źródło przy każdym fakcie), bez płatnego modelu |

Zasady widoczne w demonstracji: pliki Excel są tylko czytane, nic nie jest wysyłane, każda informacja ma źródło, każdy dział widzi swój zakres danych.

## Scenariusz Sprintu 11 (5 minut, nowe ekrany)

1. **Pulpit** (`f-automatyk`): trzy pytania na jednym ekranie — zadanie dodatkowe LT-1 od kierownika w „Co mam zrobić?”, programowanie PLC czeka na schematy i karty aparatury w „Co mnie blokuje?” (z przyczyną), zmiany listy I/O w „Co się zmieniło?”. ![Pulpit](screenshots/sprint11/home_light.jpg)
2. **Harmonogram** (`f-kierownik` → WTP-P1 → Harmonogram): wykres Gantta z harmonogramu Excel (8. plik demonstracji), terminy, testy FAT/SAT, dostawy jako kamienie milowe, zależności i ścieżka krytyczna P1-AK-01 → P1-AU-01 → P1-CO-01 (zerowy zapas z dat planu); montaż na bursztynowo (zagrożony dostawą). ![Harmonogram](screenshots/sprint11/schedule_light.jpg)
3. **Analiza wpływu** opóźnionego falownika 009101: bezpośrednio montaż P1-AS-01, dalej rozruch P1-CO-01, osoby odpowiedzialne, „ETA 2026-12-14 jest 4 dni po terminie zadania” — fakt ze źródła oddzielony od wniosku systemu. ![Wpływ](screenshots/sprint11/impact_light.jpg)
4. **Powiązania**: mapa działów → kliknięcie „Montaż” → zadania działu i ich zależności. ![Mapa](screenshots/sprint11/map_light.jpg)
5. **Statystyki**: wskaźniki z listą rekordów za każdą liczbą, projekt zagrożony z regułą, uczciwy komunikat „brak danych historycznych”. ![Statystyki](screenshots/sprint11/stats_light.jpg)

## Scenariusz 5 minut

1. **Pulpit kierownika** (`f-kierownik`): „Wymaga reakcji”, „Decyzje do podjęcia” (zmiana ZM-P1-02), „Blokady między działami” (montaż czeka na zaopatrzenie i elektrykę), „Braki materiałowe” (falownik). ![Pulpit kierownika](screenshots/management/f-kierownik_p_WTP-P1_dashboard_laptop_light.png)
2. **Opóźnienie materiałowe** → Materiały: falownik 009101, ETA 14.12 po terminie montażu 10.12, wpływ oznaczony „wniosek systemu”. ![Materiały](screenshots/management/f-kierownik_p_WTP-P1_materials_laptop_light.png)
3. **FAT/SAT**: 1 z 5 testów zaliczony, FC-101 „NOK — błąd kierunku obrotów” jako niezgodność. ![FAT/SAT](screenshots/management/f-kierownik_p_WTP-P1_tests_laptop_light.png)
4. **Asystent**: „Przygotuj podsumowanie tygodnia dla kierownika.” — odpowiedź ze źródłami, oznaczona jako szkic.
5. **Podsumowanie:** firma pracuje dalej na swoich plikach. ProjectFlow AI czyta je, łączy i podpowiada, ale niczego za nikogo nie wysyła ani nie zmienia.

## Scenariusz 15 minut

1. Pulpit kierownika jak wyżej (3 min) + **stan realizacji** (Więcej → Harmonogram projektu: P1-AS-01 zagrożone).
2. **Współpraca działów** (2 min): zaloguj się jako `f-automatyk` — „Zmiany w liście I/O” (nowy sygnał AI-2012, zmiana kanału), „Oczekująca dokumentacja”, „Gotowość do rozpoczęcia programowania”, zadanie dodatkowe od kierownika. ![Pulpit automatyka](screenshots/management/f-automatyk_p_WTP-P1_dashboard_laptop_light.png)
3. **Aktualizacja dokumentacji** (1 min): Dokumentacja — E-102 rew. B zatwierdzona; przekazanie do automatyki czeka na potwierdzenie.
4. **Zmiana projektowa** (2 min): Zmiany — ZM-P1-02 PROPOSED, wpływ: decyzja wymagana i otwarte testy SAT zaworu. ![Rejestr zmian](screenshots/management/f-kierownik_p_WTP-P1_changes_laptop_light.png)
5. **Zadania dodatkowe** (1 min): LT-1 „Uzgodnić z dostawcą parametry falownika FC-101 dla PLC” — w aplikacji, nie w harmonogramie. ![Zadania dodatkowe](screenshots/management/f-kierownik_p_WTP-P1_extra-tasks_laptop_light.png)
6. **FAT/SAT u rozruchu** (2 min): `f-rozruch` — filtry FAT/SAT, urządzenie, stan; przejście do karty urządzenia.
7. **Centrum informacji** (2 min): co się zmieniło, dlaczego mnie to dotyczy, co zrobić, do kiedy, kto odpowiada, skąd informacja. ![Centrum informacji](screenshots/management/f-kierownik_p_WTP-P1_notifications_laptop_light.png)
8. **Asystent i szkic dla klienta** (2 min): „Co blokuje rozpoczęcie programowania PLC?” (jako automatyk), potem jako kierownik „Przygotuj szkic odpowiedzi klientowi po polsku” → sprawa do zatwierdzenia, **bez przycisku wysyłki**.
9. **Raport dla kierownika** (1 min): Raport tygodniowy → pobranie Markdown.
10. Pytania. Reset demonstracji przed kolejnym pokazem.

## Czego demonstracja nie pokazuje

Integracji z firmową pocztą, SharePoint i modelami AI (pozostają wyłączone do akceptacji IT), prawdziwych danych i wyników pilotażu. Liczby w demonstracji to dane syntetyczne, a nie deklarowane oszczędności.

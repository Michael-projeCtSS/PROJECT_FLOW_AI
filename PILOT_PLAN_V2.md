# Plan pilotażu shadow — ProjectFlow AI Beta 1 (v0.2.0-beta.1)

**Autor:** Michał Gomółka (PO) · **Status:** propozycja do zatwierdzenia przez PO i IT. **Pilotażu nie uruchomiono.** Wszystkie dotychczasowe testy były wykonane na danych syntetycznych. Poprzednia wersja planu: [docs/PILOT_PLAN.md](docs/PILOT_PLAN.md).

## Na czym polega shadow

- Firma **pracuje dotychczasowymi metodami** (Excel, poczta, spotkania). Żadna decyzja nie zależy od ProjectFlow AI.
- ProjectFlow AI **czyta zatwierdzone źródła** (pliki projektu, opcjonalnie skrzynkę projektową — tylko odczyt). Proponuje działania, wykrywa zależności i zagrożenia.
- **Nie zmienia plików źródłowych**, **nie wysyła wiadomości**, **nie podejmuje decyzji biznesowych** (szkice i propozycje wymagają człowieka).
- Każda rozbieżność między aplikacją a rzeczywistością jest zapisywana, a nie poprawiana „po cichu”.

## Zakres

| | |
|---|---|
| Projekt | **jeden** rzeczywisty projekt automatyki przemysłowej w fazie projektowania/zakupów (przed montażem), wybrany przez PO |
| Czas | 6 tygodni: tydzień 0 przygotowanie, tygodnie 1–5 shadow, tydzień 6 ocena |
| Uczestnicy | kierownik projektu, automatyka, elektryka, AKPiA, zaopatrzenie, montaż, rozruch — po jednej osobie z działu (7) + administrator aplikacji + drugi administrator (rozdział obowiązków) |
| Źródła | harmonogram projektu (Tasks) + do 6 plików działów podłączonych trybem prostym; SharePoint/foldery tylko po atestacji IT ([docs/IT_INTEGRATIONS.md](docs/IT_INTEGRATIONS.md)) |
| Poczta, AI zewnętrzne | **domyślnie wyłączone**; włączenie wyłącznie osobną decyzją PO i IT |
| Instalacja | instalator Beta 1 na jednym stanowisku pilotażowym (LOCAL, 127.0.0.1) albo stanowisku kierownika — **nie** jako usługa w sieci firmowej (tryb COMPANY zablokowany) |

## Warunki startu (wszystkie)

1. Decyzje z `SPRINT_10_REPORT.md` → „Decyzje przed pilotażem” zamknięte na piśmie.
2. Instalator zweryfikowany przez IT (SHA-256 z `RELEASE_MANIFEST.md`), najlepiej podpisany certyfikatem firmy.
3. Tryb **ENFORCED**: drugi niezależny administrator dodany z launchera przed nadaniem ról.
4. Kopia zapasowa i próba odtworzenia na stanowisku pilotażowym; pakiet diagnostyczny przed startem.
5. Uczestnicy przeszkoleni (scenariusz 15 min z [docs/MANAGEMENT_DEMO.md](docs/MANAGEMENT_DEMO.md) + instrukcja użytkownika).

## Mierniki sukcesu (mierzone, bez z góry zakładanych wyników)

| Miernik | Jak mierzymy | Kto | Kiedy |
|---|---|---|---|
| Czas przygotowania raportu tygodniowego | czas „po staremu” (tydzień 0) vs z ProjectFlow AI (zegarek, minuty) | kierownik | co tydzień |
| Liczba wcześniej wykrytych zagrożeń | zagrożenia pokazane przez aplikację **zanim** zespół dowiedział się inną drogą (rejestr z datami) | kierownik + działy | na bieżąco |
| Poprawność informacji | próbka 20 pozycji z pulpitów porównana ze źródłem (zgodne / niezgodne / brak) | PO | tygodnie 2 i 4 |
| Fałszywe ostrzeżenia | ostrzeżenia uznane przez właściciela danych za nieuzasadnione (rejestr) | działy | na bieżąco |
| Czas podłączenia źródła | od wskazania pliku do zatwierdzenia importu (tryb prosty), liczba ręcznych poprawek mapowania | administrator | przy każdym źródle |
| Użyteczność Copilota | pytania zadane / odpowiedzi ocenione jako przydatne (1–5) / odpowiedzi błędne | uczestnicy | formularz tygodniowy |
| Ergonomia | SUS (System Usability Scale, 10 pytań) + 3 pytania otwarte | uczestnicy | tydzień 1 i 6 |
| Stabilność | awarie, restarty, błędy w Centrum diagnostyki, czas odpowiedzi (pakiet diagnostyczny) | administrator | co tydzień |
| Opinie | formularz końcowy + 30 min rozmowy z każdym działem | PO | tydzień 6 |

Wyniki zapisujemy w `docs/pilot/WYNIKI.md` (powstanie w trakcie pilotażu). **Nie** deklarujemy oszczędności przed zebraniem danych.

## Kryteria przerwania

Rozbieżność danych, której przyczyny nie da się wyjaśnić w 1 dzień roboczy. Ujawnienie danych poza zakresem roli. Utrata danych lub nieudane odtworzenie kopii. Prośba uczestnika lub IT. Każde przerwanie: zatrzymanie aplikacji, pakiet diagnostyczny, analiza, decyzja PO.

## Formularze

- Ocena tygodniowa uczestnika: [docs/pilot/FORMULARZ_TYGODNIOWY.md](docs/pilot/FORMULARZ_TYGODNIOWY.md)
- Rejestr zagrożeń i fałszywych ostrzeżeń: [docs/pilot/REJESTR_OSTRZEZEN.md](docs/pilot/REJESTR_OSTRZEZEN.md)
- Ocena końcowa (SUS + pytania otwarte): [docs/pilot/FORMULARZ_KONCOWY.md](docs/pilot/FORMULARZ_KONCOWY.md)

## Rola każdego działu w pilotażu

| Dział | Co sprawdza w ProjectFlow AI |
|---|---|
| Kierownik | pulpit, blokady między działami, decyzje, raport tygodniowy, Centrum informacji |
| Automatyka | zmiany listy I/O, dokumentacja oczekująca, gotowość programowania, pytania do asystenta |
| Elektryka | rewizje dokumentacji, przekazania, zadania zależne |
| AKPiA | aparatura, braki danych technicznych |
| Zaopatrzenie | materiały do zamówienia, opóźnione i zagrożone dostawy z wpływem na zadania |
| Montaż | zadania gotowe/zablokowane, dostępność materiałów, aktualna dokumentacja |
| Rozruch | FAT/SAT, gotowość urządzeń, niezgodności |

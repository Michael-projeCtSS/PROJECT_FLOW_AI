# UAT — testy akceptacyjne użytkownika (Sprint 08 / ETAP C)

**Projekt testowy:** ZK-L3 „Linia montażu sprężarek L3” — syntetyczny zakład (bez firm, osób i klientów rzeczywistych), generator `project_flow/uat_project.py`.
**Środowisko:** tryb LOCAL (127.0.0.1), nowy katalog danych, Windows 11, Python 3.12.10. Data wykonania: 2026-11-29.
**Sposób wykonania:**
- **A — automatycznie przez formularze WWW:** `tests/test_uat.py`. Żądania HTTP z CSRF i sesją — dokładnie to, co wysyła przeglądarka; nie są to wywołania funkcji backendu.
- **B — ręcznie w przeglądarce:** prawdziwy serwer `python -m project_flow.web --local` na środowisku przygotowanym przez A (`PROJECT_FLOW_AI_UAT_HOME`), panel 535 px.

Zdarzenia, które z założenia nie mają formularza, są symulowane: zapis skoroszytu w Excelu przez użytkownika (zapis pliku) i dostarczenie wiadomości przez dostawcę poczty.

## Dane testowe
| Plik | Typ źródła | Właściciel | Zawartość |
|---|---|---|---|
| `harmonogram.xlsx` | Tasks (P00/P02) | Kierownictwo | 7 zadań (po jednym na dział), zależności, przekazanie H-ZK1 Elektryka → Automatyka, 2 zatwierdzone fakty publiczne |
| `lista-io.xlsx` | IO List | Automatyka | 5 sygnałów (DI/DO/AI/AO), wiersz tytułowy |
| `lista-urzadzen.xlsx` | Equipment | AKPiA | silnik, przetworniki ciśnienia i temperatury, zawór |
| `lista-materialowa.xlsx` | Materials | Zaopatrzenie | falownik, PLC, przetwornik — statusy i terminy dostaw |
| `dokumentacja.xlsx` | Documents | Elektryka | E-101, E-102, K-101 (AKPiA), A-101 |
| `testy-fat-sat.xlsx` | Commissioning | Rozruch | T-FAT-01, T-FAT-02, T-SAT-01 (urządzenie, rodzaj, termin, wynik) |
| `rejestr-zmian.xlsx` | Changes | Kierownictwo | ZM-001 (APPROVED), ZM-002 (PROPOSED) |

Relacje: urządzenie → sygnały I/O, urządzenie → testy FAT/SAT, urządzenie → zmiany (1:N).

## Przebieg i wyniki

| # | Rola | Krok (co robi użytkownik) | Oczekiwany rezultat | Wynik | Sposób |
|---|---|---|---|---|---|
| 1 | Administrator | Otwiera aplikację na nowym katalogu | Każda strona prowadzi do kreatora pierwszego uruchomienia (6 pól, kod z konsoli) | PASS | A, B |
| 2 | Administrator | Podaje kod, organizację, login i hasło | Konto administratora utworzone; kreator zamknięty na stałe (403) | PASS | A |
| 3 | Administrator | Tworzy 7 kont (Użytkownicy → Dodaj) z działami | Hasła tymczasowe pokazane jednorazowo | PASS | A |
| 4 | Administrator | Tworzy projekt ZK-L3 (kreator projektu: kierownik, działy, plik harmonogramu) | Projekt aktywny | PASS | A |
| 5 | Administrator | Nadaje role projektowe 7 osobom | Komunikat „Zmieniono dostęp” | PASS | A |
| 6 | Administrator | Dodaje 6 źródeł i dla każdego przechodzi kreator importu (10 kroków: plik, arkusz, wiersz nagłówków, pola, typy, statusy, podgląd, zatwierdzenie) | Mapowanie „wersja v1 · arkusz …” dla każdego źródła | PASS | A |
| 7 | Administrator | Definiuje 3 relacje, odświeża projekt | Relacje widoczne; odświeżenie poprawne | PASS | A |
| 8 | Administrator | Integration Center, Operacje | Excel „ostatni odczyt poprawny”, AI „tryb lokalny”, żadnej fikcyjnej „połączonej”; tryb LOCAL, diagnostyka w porządku, kopia automatyczna przy starcie | PASS | A, B |
| 9 | Każdy użytkownik | Pierwsze logowanie hasłem tymczasowym | Wymuszona zmiana hasła, potem praca | PASS | A |
| 10 | Kierownik | Pulpit, projekt, przepływ, dokumentacja, karty, raporty, historia, powiadomienia, przypomnienia | Wszystkie widoki 200, dane projektu | PASS | A |
| 11 | Kierownik | Asystent: „Co blokuje montaż?” | Odpowiedź z dowodami (Źródła informacji), ZK-AS-01 | PASS | A |
| 12 | Elektryk | Moje zadania, dokumentacja | ZK-EL-01, E-101 | PASS | A |
| 13 | Elektryk | Kończy projekt elektryczny i publikuje E-101 rew. B (zapis w Excelu); administrator odświeża projekt | Nowe dane (NEW); sprawa potwierdzenia przekazania dla Automatyki | PASS | A |
| 14 | Automatyk | Centrum zatwierdzania → sprawa przekazania → Zatwierdź (wersja i powiązanie z formularza) | Przekazanie potwierdzone; ZK-AU-01 w „Moje zadania” | PASS | A |
| 15 | AKPiA | Karty urządzeń, Moje zadania | PT-1201 z sygnałem AI-1201; ZK-AK-01 | PASS | A |
| 16 | Zakupy | Moje zadania; przesuwa dostawę falownika 007101 na 15.12 (Excel), administrator odświeża | ZK-PU-01; nowy termin w modelu | PASS | A |
| 17 | Montaż | Moje zadania po zmianie dostawy | ZK-AS-01 z gotowością **„Zagrożone”** | PASS | A, B |
| 18 | Kierownik | Asystent: „Jakich materiałów brakuje?” | Odpowiedź zawiera 007101 | PASS | A |
| 19 | Rozruch | Karty urządzeń, Moje zadania | Testy T-FAT-01/T-FAT-02/T-SAT-01 i zmiana ZM-001 na kartach urządzeń (relacje); ZK-CO-01 | PASS | A, B |
| 20 | Kierownik | Wiadomość klienta [ZK-L3] (dostarczona przez dostawcę) → Centrum korespondencji | Nadawca „uwierzytelniony”; brak przycisku wysyłki | PASS | A, B |
| 21 | Kierownik | „Przygotuj szkic” → Centrum zatwierdzania → Zatwierdź | Sprawa zatwierdzona; wiadomość „zatwierdzony, nie wysłano” | PASS | A, B |
| 22 | Montaż / Elektryk / Rozruch | Próby wejścia do administracji, poczty, cudzego projektu | 403 (administracja, Integration Center), 403 (poczta bez roli kierownika), brak dostępu do DEMO-A | PASS | A, B |

## Znaleziska UAT i ich obsługa
| ID | Znalezisko | Waga | Obsługa |
|---|---|---|---|
| UAT-1 | Lista FAT/SAT i rejestr zmian nie mają własnych widoków | średnia | Bez nowego modułu: widoczne w **Kartach urządzeń** przez jawne relacje (urządzenie → testy, urządzenie → zmiany) i w modelu dla asystenta; pola testów (`test_id`, `test_type`, `planned_date`, `test_result`) dopisane do listy dozwolonych pól AI (INTERNAL). Dedykowany widok testów — propozycja na kolejny etap. |
| UAT-2 | Długie ścieżki w `<code>` (katalog danych na stronie Operacje) powodowały przewijanie poziome na wąskim ekranie | niska | Poprawione (`main code { overflow-wrap: anywhere; }`), sprawdzone w przeglądarce (520/535 px). |
| UAT-3 | (z ETAPU H) Układ katalogu LOCAL: pliki źródeł trafiałyby do `projects/projects/` | wysoka | Poprawione w `b7b5a26` z testem regresji; UAT działa na poprawionym układzie. |
| UAT-4 | (z ETAPU G) Integration Center oferował administratorowi bez roli niedziałający odnośnik do Centrum korespondencji | niska | Akcja oznaczona jako niedostępna z powodem. |

## Zakres niesprawdzony w tym UAT
- Rzeczywisty dostawca AI, tenant Microsoft 365, udział SMB i skrzynka pocztowa — bramki testów w `docs/INTEGRATION_TESTS.md`; tu asystent działał w trybie regułowym, a poczta przez dostawcę syntetycznego.
- Przegląd w przeglądarce objął role: administrator, kierownik, montaż, rozruch oraz kreator. Pozostałe role sprawdzono przez formularze (A), bez osobnego przeglądu wizualnego.
- Wydajność dla dużych projektów (setki źródeł, tysiące wierszy) — nie mierzono.

## Powtórzenie UAT
```powershell
.venv\Scripts\python.exe -m pytest -q tests/test_uat.py
```
Ręcznie w przeglądarce (środowisko przygotowane przez test):
```powershell
$env:PROJECT_FLOW_AI_UAT_HOME = "$env:TEMP\projectflow-uat"; .venv\Scripts\python.exe -m pytest -q tests/test_uat.py
```
```powershell
.venv\Scripts\python.exe -m project_flow.web --local --home "$env:TEMP\projectflow-uat"
```
Konta testowe i hasła są w `tests/test_uat.py` (wyłącznie środowisko testowe, dane syntetyczne).

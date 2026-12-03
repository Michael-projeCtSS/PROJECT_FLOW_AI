# Walidacja inżynierska — ProjectFlow w projekcie automatyki przemysłowej (Sprint 12)

**Zakres:** jak ProjectFlow sprawdza się w typowym projekcie automatyki, AKPiA i elektryki. Badanie obejmuje pełny cykl projektu, dziesięć sytuacji z praktyki (E01–E10) i osiem ról.
**Metoda:** syntetyczny zakład ZK-L3 (7 działów, 7 skoroszytów: harmonogram z zależnościami i przekazaniem, lista I/O, lista urządzeń, lista materiałowa, rejestr dokumentacji, lista testów FAT/SAT, rejestr zmian) oraz demonstracja DEMO-F. Każda sytuacja przechodzi przez prawdziwe formularze: inżynier zapisuje plik Excel, administrator odświeża źródła, każda rola sprawdza swoje widoki. Testy: `tests/test_engineering_scenarios.py` (10 scenariuszy, wszystkie przechodzą).
**Granice:** bez PLC, SCADA, sterowania instalacją i danych klientów. ProjectFlow nie jest systemem sterowania ani systemem bezpieczeństwa funkcjonalnego, nie zatwierdza bezpieczeństwa instalacji, nie zastępuje testów technicznych ani odpowiedzialności inżyniera. **Nie deklarujemy oszczędności czasu**: pomiary z pracownikami nie zostały jeszcze przeprowadzone, a liczby kroków poniżej policzono na ścieżkach w aplikacji, nie na ludziach.

## 1. Cykl projektu — co ProjectFlow wie i czego nie wie

| Etap | Co pokazuje ProjectFlow | Skąd | Czego nie robi |
|---|---|---|---|
| 1. Uzgodnienia i wymagania klienta | Korespondencja (podgląd, szkice odpowiedzi do zatwierdzenia), zmiany projektowe | poczta (tylko odczyt), rejestr zmian | nie zarządza wymaganiami ani specyfikacją; nie wysyła wiadomości |
| 2. Projekt technologiczny | Zadania, terminy i zależności działu | harmonogram | nie przechowuje dokumentów — tylko rewizję, status i lokalizację |
| 3. Dobór aparatury AKPiA | Lista urządzeń z kartami, sygnałami i testami; zadania AKPiA | lista urządzeń, lista I/O | nie dobiera aparatury, nie liczy zakresów |
| 4. Listy urządzeń i sygnałów I/O | Wyszukiwanie po TAG, nazwie, sygnale, szafie; zmiany z historią | lista urządzeń, lista I/O | nie generuje list; nie łączy rekordów bez relacji zdefiniowanej przez administratora |
| 5. Schematy elektryczne (EPLAN) | Rewizja, status zatwierdzenia, odbiór przez działy (bieżąca rewizja) | rejestr dokumentacji, przekazania | nie czyta plików EPLAN; lokalizacja jest tekstem |
| 6. Zamówienia materiałów | Status, ETA, zadanie, wpływ opóźnienia na kolejne etapy | lista materiałowa | nie jest systemem ERP; nie prognozuje dostaw |
| 7. Budowa szaf | Gotowość zadania montażu (materiał, dokumentacja, poprzednik) | harmonogram + materiały + przekazania | — |
| 8. Programowanie PLC | Na co czeka program (dokumentacja, I/O, urządzenia, zmiany) w jednym miejscu; asystent „Co blokuje programowanie PLC?” | j.w. | nie łączy się z PLC i nie przechowuje programu |
| 9. HMI/SCADA | jak 8 (zadania i zależności) | harmonogram | nie łączy się ze SCADA |
| 10. FAT | Wynik testu, niezgodności, powiązanie z urządzeniem i dokumentacją, ryzyko projektu | lista testów | **zaliczenie testu ≠ odbiór**; nie zmienia statusu zadania |
| 11. Montaż obiektowy | Zadania montażu, zależności, braki materiałowe | harmonogram, materiały | — |
| 12. Testy I/O | Lista I/O z kanałami i szafami | lista I/O | nie rejestruje wyników sprawdzeń pętli (brak źródła) |
| 13. SAT | jak 10 | lista testów | jak 10 |
| 14. Rozruch | Zadania rozruchu, zadania dodatkowe z obiektu, historia | harmonogram, zadania w aplikacji | — |
| 15. Usterki i niezgodności | Niezgodności z listy testów; dalsze działania jako zadania dodatkowe z osobą i terminem | lista testów, zadania w aplikacji | brak osobnego rejestru usterek (backlog B-02) |
| 16. Dokumentacja powykonawcza | Rewizje i status | rejestr dokumentacji | brak oznaczenia „powykonawcza” (zależy od kolumny statusu w pliku) |
| 17. Odbiór projektu | Zatwierdzenia z historią decyzji; status projektu „zakończony” | zatwierdzenia, administracja | nie zatwierdza odbioru za uprawnioną osobę |

**Wiele projektów równocześnie:** Pulpit i „Moje zadania” łączą wszystkie projekty użytkownika i porządkują je według pilności. Wyszukiwarka i przełącznik projektu działają w granicach uprawnień (E08). Statystyki obejmują wszystkie kierowane projekty, z filtrem projektu.

## 2. Sytuacje z praktyki (E01–E10)

| Nr | Sytuacja | Co sprawdzono | Wynik | Uwagi i ograniczenia |
|---|---|---|---|---|
| E01 | Zmiana czujnika PT-1201 (zakres 0–25 bar, sygnał HART) | lista urządzeń (AKPiA), lista I/O (automatyka), rejestr zmian, karta urządzenia z testem FAT, test → schemat sygnału, wyszukiwarka | **spełnione** | powiązania tylko przez relacje zdefiniowane przez administratora; ProjectFlow nie sprawdza, czy nowy zakres pasuje do karty wejścia |
| E02 | Nowa rewizja schematu E-101 (C) | rejestr pokazuje rewizję C i status; historia działu i kierownika; nowa rewizja wymaga ponownego odbioru (E10) | **spełnione** | „zmiana EPLAN” = zmiana w rejestrze dokumentacji; pliki EPLAN nie są czytane |
| E03 | Opóźnienie falownika (ETA po terminie montażu) | „dostawa po terminie zadania”, montaż zagrożony, analiza wpływu: montaż → rozruch (FAT/SAT), różnica dwóch dat ze źródeł, bez prognozy dni; programowanie nie jest wskazane, bo nie zależy od dostawy | **spełnione** | wpływ wynika wyłącznie z zależności zapisanych w harmonogramie i z przypisania materiału do zadania |
| E04 | Programista PLC szuka danych | z Przeglądu projektu jedno kliknięcie do: dokumentacji, urządzeń i sygnałów, zmian, harmonogramu; asystent wskazuje zadania i dokumenty, na które czeka program | **spełnione** | dokumenty otwiera się poza aplikacją (lokalizacja do skopiowania) |
| E05 | FAT niezaliczony (NOK) | „Niezaliczony” u rozruchu i kierownika, odnośnik do karty urządzenia, ryzyko w statystykach, zadanie dodatkowe „poprawić kierunek obrotów”, status zadania niezmieniony, tekst „zaliczenie testów nie jest odbiorem” | **spełnione** | brak osobnego rejestru niezgodności z cyklem życia (B-02) |
| E06 | Dodatkowa praca podczas rozruchu | zadanie dodatkowe z osobą, terminem, projektem i historią; widoczne dla kierownika; inny dział go nie otworzy; plik Excel bez zmian | **spełnione** | zadanie nie wraca do harmonogramu Excel (świadomie) |
| E07 | Nieaktualny / zablokowany Excel | 1. próba: „ostatnia próba odroczona — pokazano ostatni poprawny stan”; po 3 próbach „Źródło niedostępne” z przyczyną słowami; rekordy nie są pokazywane jako aktualne; inne źródła działają; po naprawie pliku dane wracają | **spełnione** (po poprawce H-01) | — |
| E08 | Inżynier w trzech projektach | Pulpit: przyciski trzech projektów zamiast trzech wierszy odnośników; „Moje zadania”: grupy po terminie → pozostałe, w grupach rosnąco po terminie; filtr projektu; wyszukiwarka | **spełnione** | „Moje zadania” = zadania działów użytkownika (B-01) |
| E09 | Odebranie uprawnienia (zaopatrzenie) | 19 widoków projektu, API mapy, raport JSON, statystyki → 403/404; Pulpit, zadania, informacje, projekty, wyszukiwarka, zatwierdzenia — bez danych projektu | **spełnione** | — |
| E10 | Przekazanie → odrzucenie → poprawka → ponowne zatwierdzenie | stan zawsze dla bieżącej rewizji: odrzucenie B nie dotyczy C; potwierdzenie C się liczy; rewizja D znów „do potwierdzenia” | **spełnione** | — |

## 3. Role — przydatność na co dzień

Liczby kroków: kliknięcia od Pulpitu po zalogowaniu (wpisywanie tekstu nie liczy się), zmierzone na ścieżkach w DEMO-F (`tests/test_usability_paths.py`). Wymagania budżetu: ≤ 3.

| Rola | Problem dziś (bez narzędzia) | Co rozwiązuje ProjectFlow | Gdzie zostaje zbędna praca | Czego brakuje do codziennego użycia | Zbędne w tej roli | Typowa czynność (kroki) |
|---|---|---|---|---|---|---|
| Kierownik projektu | stan projektu z kilku plików i telefonów; zagrożenia widać za późno | Pulpit (zagrożenia, decyzje), Statystyki z listą rekordów, Gantt ze ścieżką krytyczną, analiza wpływu, zatwierdzenia | aktualizacja plików nadal ręczna u właścicieli; decyzje bez filtra działu | portfel projektów z terminami kamieni milowych (częściowo: Projekty) | korespondencja, gdy poczta niepodłączona | zagrożenie → osoba odpowiedzialna: **1**; statystyki → rekordy: **2** |
| Automatyk | szukanie aktualnej listy I/O, rewizji schematu i zmian w wielu folderach | Pulpit (co blokuje), zakładki Urządzenia / Dokumentacja / Zmiany, asystent „Co blokuje PLC?” | otwieranie dokumentów poza aplikacją | powiadomienie o zmianie sygnału jego urządzenia (jest w historii i na Pulpicie, bez filtra „moje sygnały”) | statystyki (niedostępne — słusznie) | znaleźć sygnały urządzenia: **1** (Urządzenia + wpisanie TAG) |
| Elektryk | kto czeka na schemat, czy odbiór potwierdzony | Dokumentacja z odbiorem przez działy, „kto czeka na mój dział” | numer rewizji wpisywany ręcznie w rejestrze | — | mapa dokumentów (rzadko) | stan odbioru dokumentu: **1** |
| AKPiA | zmiany zakresów i sygnałów rozjeżdżają się między listami | karta urządzenia: dane + sygnały + testy + zmiany | relacje między listami definiuje administrator | kontrola spójności zakresu z kartą wejścia (poza zakresem) | — | zmiana urządzenia i jej skutki: **1–2** |
| Zaopatrzenie | które opóźnienie zatrzyma montaż | materiały z wpływem na zadania, analiza wpływu | ETA aktualizowana w Excelu ręcznie | — | harmonogram (czytelny, ale rzadko potrzebny) | wpływ opóźnionej dostawy: **2** |
| Montaż | czy szafa, materiał i dokumentacja są gotowe | gotowość zadania z przyczyną, materiały | — | lista „gotowe do rozpoczęcia” jest na Przeglądzie projektu, nie na Pulpicie | asystent (rzadko) | czy mogę zaczynać: **0–1** |
| Rozruch | wyniki FAT/SAT i usterki w osobnych plikach | FAT/SAT z niezgodnościami, zadania dodatkowe z obiektu | usterki bez cyklu życia | rejestr usterek (B-02) | — | dodać zadanie z obiektu: **0** (Pulpit) |
| Administrator | konfiguracja źródeł, kont, kopii | kreator projektu, tryb prosty importu z uwagami o arkuszu, kopie z weryfikacją, potwierdzanie aktualizacji, diagnostyka | relacje między źródłami definiowane ręcznie | — | statystyki i treść projektów (niedostępne — rozdział obowiązków) | dodać źródło Excel: **3–4** kroki kreatora |

## 4. Poprawki w ramach istniejącej architektury (zrobione w tym sprincie)

Odczyt odroczony widoczny dla użytkownika (H-01), zera wiodące i scalone komórki w Excelu (J-01, J-02), „zaliczenie ≠ odbiór” (D-11), jedna lista zadań z grupami pilności (D-03), wyszukiwanie urządzeń (D-06), lista problemów w analizie wpływu (D-09). Szczegóły: [PRODUCT_POLISH_AUDIT.md](PRODUCT_POLISH_AUDIT.md).

## 5. Backlog — większe propozycje (niezrealizowane, z uzasadnieniem)

| Nr | Propozycja | Wartość biznesowa | Dlaczego nie teraz |
|---|---|---|---|
| B-01 | „Moje zadania” osobiste: powiązanie pola „odpowiedzialny” z kontem (słownik osób) | inżynier widzi tylko swoje zadania, nie całego działu | wymaga decyzji, jak mapować tekst z Excela na konta (słownik organizacji) |
| B-02 | Rejestr usterek i niezgodności z cyklem (zgłoszona → w naprawie → zweryfikowana) | śledzenie usterek FAT/SAT i rozruchu do zamknięcia | nowy rodzaj danych i źródła; dziś zadania dodatkowe |
| B-03 | Kalendarz dni roboczych w CPM (święta, przestoje) | realistyczna ścieżka krytyczna | źródła nie zawierają kalendarza; potrzebna decyzja o jego pochodzeniu |
| B-04 | Typy zależności SS/FF i opóźnienia | pełniejszy model harmonogramu | dane źródłowe mają tylko koniec→start |
| B-05 | Filtr „moje urządzenia / moje sygnały” w historii zmian | szybsza informacja o zmianie dotyczącej programu | wymaga przypisania urządzeń do osób |
| B-06 | Lista „gotowe do rozpoczęcia” na Pulpicie | montaż i rozruch zaczynają dzień od tego, co mogą zrobić | do decyzji PO, by nie wydłużać Pulpitu |
| B-07 | Status „powykonawcza” w rejestrze dokumentacji | etap 16 cyklu | zależy od konwencji w plikach firmy |
| B-08 | Badanie z 3–5 pracownikami (decyzja PO) | rzeczywiste czasy i błędy użytkowników | przed pilotażem; nie przeprowadzone |

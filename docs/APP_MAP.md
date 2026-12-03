# Mapa aplikacji — Product Experience Rebuild, bramka 2 (propozycja do akceptacji)

Stan: **propozycja**, nic z tej mapy nie jest jeszcze zaimplementowane. Zgodnie z §6 specyfikacji PO mapa powstaje przed przebudową nawigacji. Zasady: każda funkcja ma jedno miejsce; żadna działająca funkcja nie znika; istniejące adresy URL działają dalej (stare adresy przekierowują do nowego miejsca); szczegóły techniczne tylko w administracji (stopniowe ujawnianie, poziomy 1–4 z uzupełnienia PO).

## 1. Struktura docelowa

```
Menu główne                      Administracja (tylko administrator)      Zawsze widoczne
  Pulpit                           Integracje                               Pomoc (?)
  Projekty                         Użytkownicy i dostęp                     Szukaj
  Moje zadania                     Ustawienia organizacji                   Moje konto (menu użytkownika)
  Powiadomienia                    Diagnostyka
  Raporty (kierownik, administrator)

Wewnątrz projektu (zakładki)
  Przegląd · Zadania · Harmonogram · Dokumentacja · Urządzenia i I/O · Materiały · Testy FAT/SAT · Zmiany
  Powiązania i analiza wpływu — z kontekstu (projekt, zadanie, urządzenie, blokada), nie jako osobne zakładki
```

Dziś: menu główne Pulpit, Projekty, Moje zadania, Informacje, Statystyki, Pomoc + wybór projektu w górnym pasku; 9 zakładek projektu + 9 pozycji „Więcej”; administracja w 5 grupach i 19 pozycjach (w tym „Integracje”, „Poczta — konfiguracja”, „Dostawcy AI”, „Lokalizacje źródeł”, „Źródła danych” i „Szablony importu” osobno).

## 2. Mapa funkcji: stare → nowe miejsce

Kolumna „Kto”: I — inżynier (elektryk, automatyk, AKPiA, montaż, rozruch, zakupy), K — kierownik projektu, A — administrator, O — operator danych.

### Praca codzienna

| Funkcja (adres) | Stare położenie | Nowe położenie | Kto | Ścieżka | Uzasadnienie |
|---|---|---|---|---|---|
| Pulpit (`/home`) | menu: Pulpit | menu: **Pulpit** — dwa warianty: inżyniera (§13) i kierownika (§14) | I, K | Pulpit | jedno miejsce startu; zawartość zależna od roli zamiast jednego pulpitu dla wszystkich |
| Pulpit organizacji (`/organization`) | link z pulpitu kierownika | **Pulpit kierownika** → „Projekty wymagające uwagi” | K | Pulpit | ta sama informacja co pierwsza sekcja pulpitu kierownika — dziś dwa miejsca |
| Lista projektów (`/projects`) | menu: Projekty | menu: **Projekty** (+ „Nowy projekt” dla uprawnionych) | wszyscy | Projekty | bez zmian; tworzenie projektu w tym samym miejscu, nie tylko w administracji |
| Wybór projektu (`/switch`) | górny pasek, lista rozwijana | nagłówek projektu: „Zmień projekt” | wszyscy | projekt → nagłówek | drugi sposób wejścia w projekt w każdym widoku dublował „Projekty” |
| Moje zadania (`/tasks`) | menu: Moje zadania (wszystkie zadania działu) | menu: **Moje zadania** z filtrem **moje / mojego działu / nieprzypisane** | I, K | Moje zadania | §13: „moje” = przypisane mnie (jawne powiązanie osoby ze źródła z kontem, §4) |
| Moje zadania w projekcie (`/p/{pid}/my-tasks`) | projekt → Więcej | **Moje zadania** z filtrem projektu; w projekcie: Zadania → filtr „moje” | I | Moje zadania / projekt → Zadania | to samo w dwóch miejscach |
| Zadania osobiste i dodatkowe (`/tasks/{key}`, `/p/{pid}/extra-tasks`) | Moje zadania + projekt → Więcej | **Moje zadania** („Dodaj zadanie”) i projekt → **Zadania** (rodzaj: dodatkowe) | I, K | Moje zadania → Dodaj zadanie | zadanie to zadanie — jedna lista, rodzaj jako filtr |
| Informacje (`/info`) | menu: Informacje | menu: **Powiadomienia** | wszyscy | Powiadomienia | nazwa ze specyfikacji; jedna skrzynka zdarzeń |
| Centrum informacji projektu (`/p/{pid}/notifications`) | projekt → Więcej | **Powiadomienia** z filtrem projektu | wszyscy | Powiadomienia → projekt | to samo w dwóch miejscach |
| Przypomnienia (`/p/{pid}/reminders`) | projekt → Więcej | **Powiadomienia** → filtr „Przypomnienia” | I, K | Powiadomienia | rodzaj powiadomienia, nie osobny widok |
| Zatwierdzenia (`/approvals`) | Informacje → Zatwierdzenia | **Powiadomienia** → „Do decyzji” (kierownik widzi też na pulpicie) | K, A | Powiadomienia → Do decyzji | decyzja to powiadomienie wymagające działania |
| Poczta projektowa (`/mail-center`) | Informacje → Poczta | **Powiadomienia** → „Poczta” — widoczne dopiero, gdy poczta jest skonfigurowana | K | Powiadomienia → Poczta | bez pustej zakładki przy nieskonfigurowanej poczcie |
| Statystyki (`/stats`, `/stats/records`) | menu: Statystyki (kierownik) | menu: **Raporty** → Statystyki | K, A | Raporty | jedna sekcja raportów zamiast dwóch |
| Raporty projektu (`/p/{pid}/reports`) | projekt → Więcej | **Raporty** z filtrem projektu | K, A | Raporty → projekt | jw. |
| Szukaj (`/search`) | górny pasek | bez zmian | wszyscy | górny pasek | — |
| Pomoc (`/help`) | menu: Pomoc (i odnośniki w widokach) | **„?” w górnym pasku** na każdym ekranie + pomoc kontekstowa | wszyscy | ? | „zawsze w oczywistym miejscu” |
| Moje ustawienia, zmiana hasła (`/settings`, `/account/password`) | menu użytkownika | bez zmian | wszyscy | menu użytkownika | — |

### Projekt

| Funkcja (adres) | Stare położenie | Nowe położenie | Kto | Ścieżka | Uzasadnienie |
|---|---|---|---|---|---|
| Przegląd (`/p/{pid}/dashboard`) | zakładka Przegląd | **Przegląd**: czym jest projekt, kierownik, działy, **skąd dane i czy aktualne**, zagrożenia, działania (§15) | wszyscy | projekt → Przegląd | §15 — dziś brak informacji o źródłach i kierowniku na wejściu |
| Zadania (`/p/{pid}/project`) | zakładka Zadania | **Zadania** (filtry: moje / działu / nieprzypisane / dodatkowe) | I, K | projekt → Zadania | — |
| Harmonogram, Gantt (`/p/{pid}/schedule`) | zakładka Harmonogram | **Harmonogram**; brak dat → „Podłącz harmonogram Excel” | wszyscy | projekt → Harmonogram | §15 pusty wykres zawsze z działaniem |
| Dokumentacja (`/p/{pid}/documents`) | zakładka Dokumentacja | **Dokumentacja** | wszyscy | projekt → Dokumentacja | — |
| Karty urządzeń, I/O (`/p/{pid}/cards`) | zakładka Urządzenia (tylko gdy jest źródło) | **Urządzenia i I/O** — zawsze; bez źródła: „Podłącz listę urządzeń / I/O” | I, K | projekt → Urządzenia i I/O | stałe zakładki = przewidywalność; zmiana decyzji ze Sprintu 11 (ukrywanie) na rzecz pustego stanu z działaniem |
| Materiały (`/p/{pid}/materials`) | zakładka Materiały | **Materiały** | I (zakupy), K | projekt → Materiały | — |
| Testy FAT/SAT (`/p/{pid}/tests`) | zakładka FAT/SAT (tylko gdy jest źródło) | **Testy FAT/SAT** — zawsze, pusty stan z działaniem | I (rozruch), K | projekt → Testy FAT/SAT | jak urządzenia |
| Rejestr zmian (`/p/{pid}/changes`) | zakładka Zmiany | **Zmiany** | I, K | projekt → Zmiany | — |
| Mapa powiązań (`/p/{pid}/flow`) | zakładka Powiązania | z kontekstu: Przegląd → „Powiązania”, zadanie/urządzenie → „Powiązania” | I, K | projekt → Przegląd → Powiązania | §6 „łatwo dostępne w kontekście” zamiast osobnej demonstracji |
| Analiza wpływu (`/p/{pid}/impact`) | projekt → Więcej | z kontekstu: blokada/opóźnienie → „Wpływ” | I, K | blokada → Wpływ | jw. (przycisk „Wpływ” już istnieje na pulpicie) |
| Historia zmian danych (`/p/{pid}/history`) | projekt → Więcej | Przegląd → „Co się zmieniło” → „Pełna historia” | I, K | projekt → Przegląd | historia odczytów źródła należy do „co się zmieniło” |
| Źródła danych projektu (`/p/{pid}/data-sources`) | projekt → Więcej | Przegląd → **„Źródła danych”** i **„Dodaj źródło danych” → Excel** (§9) | K, A | projekt → Przegląd → Dodaj źródło danych | najważniejsza ścieżka konfiguracji w jednym, oczywistym miejscu |
| Asystent projektu (`/p/{pid}/assistant`) | projekt → Więcej | nagłówek projektu: „Zapytaj asystenta” (z informacją, czy używa modelu AI i jakie dane wysyła) | wszyscy | projekt → Zapytaj asystenta | funkcja kontekstowa; przejrzystość AI zachowana |

### Administracja

| Funkcja (adres) | Stare położenie | Nowe położenie | Kto | Uzasadnienie |
|---|---|---|---|---|
| Pulpit administratora (`/admin`) | System → Pulpit administratora | **Diagnostyka** → „Stan” (czy działa, źródła, dostęp, kopie, co naprawić) | A | pytania administratora z §3 na jednym ekranie |
| Centrum diagnostyki, pakiet diagnostyczny (`/admin/diagnostics…`) | System | **Diagnostyka** → „Stan”, „Pakiet dla wsparcia”; potwierdzenie/wycofanie aktualizacji bez zmian | A | — |
| Operacje i kopie (`/admin/operations`) | System | **Diagnostyka** → „Kopie zapasowe” | A | — |
| Historia operacji (`/admin/audit`) | System | **Diagnostyka** → „Historia operacji” | A | — |
| Integracje (`/admin/integrations`) | System → Integracje | **Integracje** — jedno centrum: Excel, Outlook, SharePoint, foldery sieciowe, Asystent projektu (§8, stany z §8) | A | dziś konfiguracja w 6 miejscach |
| Poczta — konfiguracja (`/admin/mail`) | System | **Integracje → Outlook** (z wyjaśnieniem §10 i instrukcją dla IT) | A | jw. |
| Dostawcy AI (`/admin/ai`) | System | **Integracje → Asystent projektu** (opcjonalny, domyślnie wyłączony model) | A | jw. |
| Lokalizacje źródeł (`/admin/source-locations`) | Projekty i dane | **Integracje → Foldery sieciowe / SharePoint** | A | jw. |
| Źródła danych — wszystkie (`/admin/sources…`), import | Projekty i dane | **Integracje → Excel** (lista wszystkich plików, stan, ostatni odczyt); import uruchamiany z projektu (§9) | A, K | jw. |
| Szablony importu (`/admin/templates`) | Projekty i dane | **Integracje → Excel → Zaawansowane** | A | poziom 3–4 |
| Harmonogram zadań — odświeżanie, raporty (`/admin/scheduler`) | Automatyzacja | **Integracje → Odświeżanie i zadania w tle** (zaawansowane) | A | dotyczy synchronizacji źródeł |
| Reguły automatyzacji (`/admin/automation…`) | Automatyzacja | **Ustawienia organizacji → Reguły powiadomień** (zaawansowane) | A, K | to zasady, kto o czym się dowiaduje |
| Użytkownicy (`/admin/users…`) | Ludzie i dostęp | **Użytkownicy i dostęp** → Użytkownicy (+ powiązanie z osobą ze źródeł, §13) | A | — |
| Wnioski o dostęp (`/admin/access-requests`) | Ludzie i dostęp | **Użytkownicy i dostęp** → Wnioski | A | — |
| Polityki dostępu (`/admin/policies`) | Organizacja | **Użytkownicy i dostęp** → Zasady dostępu | A | dotyczą dostępu, nie organizacji |
| Ustawienia organizacji, logo (`/admin/settings`) | Organizacja | **Ustawienia organizacji** → Ogólne i wygląd | A | — |
| Działy (`/admin/organization`) | Organizacja | **Ustawienia organizacji** → Działy | A | — |
| Słowniki (`/admin/dictionaries`) | Organizacja | **Ustawienia organizacji** → Słowniki (zaawansowane) | A | — |
| Projekty — administracja, kreator (`/admin/projects…`) | Projekty i dane | menu **Projekty** (akcje administratora: nowy, archiwizacja, ustawienia projektu) | A, K | projekt zakłada się tam, gdzie się go szuka |
| Pierwsze uruchomienie (`/setup`) | osobna strona (kod z launchera) | krok 1 kreatora **„Przygotowanie środowiska”** (§7): organizacja i administrator → pierwszy projekt → źródła → użytkownicy → start; wznawialny, potem znika | A | §7 |

## 3. Nowe elementy (małe, na istniejących mechanizmach)

1. **Przygotowanie środowiska** (§7): lista 5 kroków dla administratora, każdy z „po co / czego potrzebuje / co się stanie / czy można pominąć”; krok wykonany = rzeczywisty stan w bazie (organizacja, projekt, źródło, użytkownicy), nie znacznik w ustawieniach. Wykorzystuje istniejący kreator konfiguracji, kreator projektu, import i zarządzanie użytkownikami.
2. **Powiązanie osoby ze źródła z kontem** (§13): wartość z kolumny odpowiedzialnego w Excelu (np. „J. Kowalski”, „AKPiA-1”) wiąże z kontem jawnie administrator lub kierownik projektu; bez zgadywania po podobieństwie nazwisk. Wymaga małej migracji bazy kontrolnej (tabela powiązań) — do akceptacji.
3. **Wybór roli w DEMO** (§12): lista ról + „Uruchom demonstrację jako wybrana rola”; zwykłe logowanie (formularz, CSRF, hasło z bieżącej sesji demonstracji po stronie serwera); w LOCAL/COMPANY sekcja nie istnieje (test).

## 4. Plan bramki 2 i punkty akceptacji

1. **Akceptacja tej mapy** (punkt A).
2. **System wizualny**: przepisanie istniejących modułów CSS (nie kolejna warstwa) — typografia, odstępy, gęstość, komponenty (nagłówek strony z jednym głównym działaniem, tabela/lista, status, pusty stan z działaniem, panel szczegółów, sekcja rozwijana), kolor tylko dla nawigacji, głównego działania, statusów, ostrzeżeń i wykresów; tryb jasny i ciemny.
3. **Ekrany reprezentatywne** (uzupełnienie PO §7): logowanie, pulpit inżyniera, pulpit kierownika, przegląd projektu, harmonogram, centrum integracji — rzeczywiste zrzuty przed/po z oceną według kryteriów PO → **punkt B: akceptacja kierunku wizualnego przed wdrożeniem we wszystkich modułach**.
4. Nawigacja według mapy (przekierowania starych adresów), pozostałe ekrany w nowym systemie, przygotowanie środowiska, centrum integracji, powiązanie osób z kontami, wybór roli DEMO.
5. Dowody: regresja, testy przeglądarkowe (wiele kart i instancji, oba motywy, skalowanie, laptopy), rzeczywiste zrzuty, pakiet testowy → **punkt C: zatrzymanie rozbudowy wizualnej, pakiet do oceny przez PO** (§18).

Bez zmian: silnik, ACL, rozdział obowiązków, kopie, wycofanie, Excel tylko do odczytu, brak `Mail.Send`, brak połączenia z prawdziwym tenantem, informacja o rzeczywistym użyciu AI i przesyłaniu danych.

# ProjectFlow Automate Foundation (Sprint 05, etap D)

Zakres tego etapu: **edytor reguł i symulator**. Aktywacja reguł w silniku wymaga cyklu akceptacji (P05: sprawy do przeglądu, zatwierdzanie) oraz harmonogramu i transportu powiadomień wewnętrznych (P09: przypomnienia, eskalacje) — dlatego nie jest włączona. Obecne powiadomienia (status PLANNED) nadal wynikają wyłącznie z konfiguracji workflow projektu.

## Reguła (dane, nie kod)
- **Zdarzenie**: jeden z typów `workflow.EVENT_TYPES`.
- **Warunki** (wszystkie muszą być spełnione): pole zdarzenia (`field`, `old`, `new`, `entity_kind`, `entity_key`) lub pole rekordu `entity.<pole>`; operatory: równa się, różne od, jedna z listy, zawiera, większe/mniejsze (porównanie tekstowe, daty RRRR-MM-DD), puste, niepuste. Bez `eval`, wyrażeń regularnych i wykonywania kodu; wartość ≤ 200 znaków, maks. 10 warunków.
- **Zakres**: projekt albo cała organizacja; opcjonalnie działy właściciela zdarzenia.
- **Odbiorcy logiczni**: role i selektory workflow (`owner`, `receivers`, `sender`, `dependents`, `impacted`, `coordinator`) — bez osób i adresów.
- **Priorytet**: LOW / NORMAL / HIGH.
- **Planowana akcja** (lista zamknięta): powiadomienie wewnętrzne, sprawa do przeglądu (P05), propozycja przypomnienia (P09), uwzględnienie w raporcie. Brak akcji typu wysyłka SMTP, polecenie systemowe, wywołanie URL, zmiana PLC.
- **Eskalacja**: po 1–720 godzinach do wskazanych odbiorców logicznych (planowana, niewykonywana).

## Wersje
Tabela `automation_rules` (migracja kontrolna v4): każda zmiana = nowa wersja (`rule_key`, `version`), definicja wersji niezmienna (wyzwalacz `IMMUTABLE_VERSION`), brak usuwania (`APPEND_ONLY`). Status wersji: szkic, **zatwierdzona do aktywacji** (maks. jedna na regułę — indeks unikalny), wycofana. Każdy zapis i zmiana statusu w audycie.

## Symulator
Dla wybranego projektu: ostatnie zdarzenia z historii (`change_events`) albo zdarzenie testowe. Odbiorcy ustalani przez istniejący `workflow.route` na bieżącym stanie skonsolidowanym projektu; wynik porównany z obecnym routingiem (kolumna „nowi względem routingu”), z eskalacją i problemami routingu dla koordynatora. Symulacja niczego nie zapisuje (test porównuje liczbę zdarzeń i powiadomień przed i po). Administrator widzi typy zdarzeń, identyfikatory rekordów i role — bez wartości komórek.

## Uprawnienia
Edytor i symulator tylko dla roli systemowej ADMIN; CSRF w każdym formularzu; walidacja po stronie serwera (fail closed).

## Aktywacja (Sprint 07) — `project_flow/automation_runtime.py`
- Reguła działa w projekcie wyłącznie, gdy jednocześnie: globalny **kill switch** jest wyłączony (domyślnie włączony, migracja kontrolna v8), reguła nie jest zablokowana, wersja ma status „zatwierdzona do aktywacji”, a sprawa **AUTOMATION_ACTIVATION** dla (reguła, wersja, projekt) jest zatwierdzona przez kierownika projektu, nie wygasła (30 dni) i jej powiązanie (konfiguracja workflow + skrót definicji reguły) jest aktualne. Wniosek składa administrator; sprawa zawiera **podgląd wpływu** na ostatnich 100 zdarzeniach. Administrator techniczny nie zatwierdza aktywacji.
- Akcje: powiadomienie wewnętrzne (PLANNED w `notifications`), sprawa do decyzji (`PROJECT_DECISION`), propozycja przypomnienia (`REMINDER_PROPOSAL`), oznaczenie zdarzenia w raporcie (`automation_highlights` w raporcie dziennym/tygodniowym JSON).
- **Rejestr wykonań** `automation_runs` (dane v9, tylko dopisywanie): wynik CREATED / SUPERSEDED / LIMITED / FAILED; deduplikacja (zdarzenie, wersja reguły, akcja, odbiorca); błędy ponawiane maks. 3 razy; **limity** operacji na przebieg i na regułę dziennie; **konflikty** tej samej akcji i odbiorcy dla jednego zdarzenia rozstrzyga priorytet (HIGH > NORMAL > LOW, potem klucz reguły); **pętle** niemożliwe — akcje nie tworzą zdarzeń zmian, przebieg obejmuje tylko zdarzenia istniejące na jego początku i późniejsze od zatwierdzenia aktywacji.
- Wyzwalanie: przycisk „Przetwórz zdarzenia teraz” (administrator) lub zadanie harmonogramu AUTOMATION_PROCESSING. Stan projektu do warunków i selektorów: bieżący model skonsolidowany. Eskalacje czasowe: harmonogram P09.

# ProjectFlow Connect — architektura wielu źródeł (Sprint 05, etap C)

Cel: projekt korzysta z wielu istniejących Exceli firmowych (harmonogram, lista I/O, rejestr dokumentacji, lista materiałowa, testy rozruchowe…) bez przepisywania ich do jednego arkusza.

## Model
- **Źródło** (`data_sources` w bazie kontrolnej): stabilne `source_id`, projekt, nazwa, typ (Tasks, Documents, Materials, Dependencies, Handoffs, Changes, Equipment, IO List, Commissioning), dział właściciela, monitorowana ścieżka w `projects/<PROJEKT>/`, konfiguracja arkusza i mapowania (`config_json`), wersja mapowania, priorytet. Źródło główne Tasks używa kontraktu P00/P02; pozostałe — mapowania.
- **Import = odczyt źródła w istniejącym silniku**: zmapowane wiersze stają się encjami (`Document`, `Material`, `Dependency`, `Handoff`, `Change`, `Equipment`, `IOPoint`, `Commissioning`) w snapshocie tego źródła. Wykorzystywane są bez zmian: `snapshots` (tożsamość po hashu), `source_checks` (każdy odczyt, `SOURCE_UNAVAILABLE`/`SOURCE_RECOVERED`), `snapshot_activations` (historia per źródło), `change_events` + routing + kolejka powiadomień. Brak drugiego silnika workflow.
- **Kopia przesłanego pliku** trafia do `projects/<PROJEKT>/uploads/<sha256>.xlsx` (podgląd i import początkowy); **monitorowanie** dotyczy zatwierdzonej ścieżki źródła — to dwa odrębne pliki.
- **Konsolidacja** (`connect.consolidated_state`): stan projektu = stan surowy źródła głównego + encje bieżących snapshotów pozostałych dostępnych źródeł, łączone deterministycznie według jawnego priorytetu (niższa liczba wygrywa; konflikt pól zapisywany w diagnostyce z pochodzeniem). Źródło niedostępne lub nieaktualne nie wnosi danych (brak fałszywych usunięć: jego historia zostaje w bazie), a widoki pokazują je jako niedostępne wraz z danymi zależnymi.
- **Relacje** (`source_relations`): jawne pola kluczy między źródłami (1:1 lub 1:N); karta urządzenia łączy rekordy po kluczu (np. TAG). Bez zgadywania po podobnych nazwach. Diagnostyka: brakujące klucze, duplikaty, niejednoznaczności (1:1 z wieloma dopasowaniami), rekordy osierocone.

## Kreator importu
Plik (upload do katalogu projektu albo zatwierdzone źródło) → arkusz → wiersz nagłówków → podgląd → mapowanie kolumn (typ, wymagalność, normalizacja statusów) → klucz biznesowy → walidacja → **podgląd skutków** (poprawne/błędne, nowe/zmienione/usunięte, konflikty, wpływ na relacje) → zatwierdzenie konfiguracji → import. Podgląd nie zmienia aktywnego stanu. Zatwierdzenie jest związane z hashem pliku i hashem mapowania — zmiana któregokolwiek wymaga nowego podglądu.

## Tryb prosty (Sprint 09 / ETAP E)

Domyślny wybór w formularzu przesłania pliku (oraz przy „Użyj pliku monitorowanego”). `connect.propose` deterministycznie proponuje:

- **arkusz i wiersz nagłówków** — spośród pierwszych 15 wierszy wygrywa ten z największą liczbą rozpoznanych nagłówków (przy remisie: więcej wypełnionych komórek, potem wcześniejszy wiersz); wiersze tytułowe są pomijane;
- **mapowanie kolumn** według typu źródła (ten sam nagłówek „Nazwa” to tytuł dokumentu, nazwa urządzenia albo opis materiału), dla nagłówków PL i EN (TAG, Oznaczenie, Nazwa urządzenia, Device, Description, Status, Termin, Due Date, ETA, Revision/Rewizja, Ilość/Quantity, Osoba odpowiedzialna/Owner, kolumny list FAT/SAT i list I/O);
- **poziom pewności** każdej kolumny: z zatwierdzonego mapowania / pewne (znany nagłówek) / prawdopodobne (częściowe dopasowanie) / **niejednoznaczne — wybierz ręcznie** / brak propozycji. Nagłówek pasujący do kilku pól i dwie kolumny wskazujące to samo pole **nie dostają wartości domyślnej**;
- klucz rekordu i zamianę polskich statusów („zamówiony” → `ORDERED`) — pokazane przed potwierdzeniem.

Nic nie jest stosowane automatycznie: użytkownik zatwierdza „Sprawdziłem propozycję mapowania” i może wybrać tylko pola z listy (inne nazwy — tryb zaawansowany). Propozycja jest odtwarzana z zapisanego pliku po stronie serwera (formularz nie przenosi konfiguracji). Dalej działa **ten sam** `validate_config` → podgląd (krok 9) → zatwierdzenie związane z hashem pliku i mapowania (krok 10). Uprawnienie operatora danych (PF-002), rezerwacja i saga importu bez zmian. Testy: `tests/test_connect_simple.py` (m.in. sześć skoroszytów UAT odtworzonych dokładnie). Widok „Źródła danych” projektu (`/p/{pid}/data-sources`) pokazuje każdemu członkowi projektu nazwę, właściciela, stan odczytu, ostatni poprawny odczyt, aktualność biznesową, liczbę rekordów i zmian w jego zakresie oraz komunikat błędu zrozumiały dla użytkownika.

## Bezpieczeństwo
Ochrony P00.1 dla każdego pliku (rozmiar, rozpakowanie, metadane pakietu, makra, połączenia zewnętrzne, formuły), limit wysyłki, nazwy plików nadawane przez system (hash), ścieżki tylko względne w katalogu projektu, bez dowiązań; dane Excela są danymi, nigdy poleceniami; SQL parametryzowany; GUI escapowane.

## Kryteria akceptacji
1. Wiele źródeł jednego projektu z niezależną historią i stanem aktualności.
2. Ponowny import tego samego pliku nie tworzy zdarzeń; zmiana rekordu tworzy jedno zdarzenie z wartością poprzednią i aktualną.
3. Awaria jednego pliku: pozostałe źródła działają, dane awaryjnego źródła nie są pokazywane jako aktualne, historia nie jest usuwana; po przywróceniu jedno zdarzenie odzyskania.
4. Podgląd bez skutków ubocznych; import wymaga zgodności hasha pliku i mapowania z podglądem.
5. Zera wiodące, puste wartości, typy (tekst, liczba, data, logiczne), polskie/angielskie nagłówki, duplikaty kluczy — obsłużone jawnie.
6. Relacje tylko jawne; diagnostyka braków, duplikatów, niejednoznaczności i sierot.
7. Szablony mapowania wersjonowane i wielokrotnego użytku.
8. Zgodność z istniejącymi widokami, raportami i API (encje Document/Material z importu są widoczne w dokumentacji i przepływie).

## Stan realizacji (Sprint 05)
- `project_flow/connect.py`: walidacja konfiguracji mapowania, parsowanie (tekst z zerami wiodącymi, liczba z przecinkiem dziesiętnym, data ISO / DD.MM.RRRR / data Excela, tak/nie), normalizacja statusów, wymagane pola per typ, duplikaty identyfikatorów, podgląd (`import_previews`, token jednorazowy), import związany z hashem pliku i mapowania, monitorowany odczyt (`ingest`), konsolidacja, karty urządzeń z diagnostyką, wersjonowane szablony, administracja źródłami i relacjami (audyt każdej operacji).
- Propozycje nagłówków PL/EN (`connect.suggest`): najpierw zatwierdzone mapowanie źródła, potem słownik synonimów, na końcu bezpieczny identyfikator z nagłówka — zawsze tylko propozycja zatwierdzana przez administratora.
- Web (`project_flow/web/connect_views.py`): Źródła danych (lista projektów, źródła projektu ze stanem aktualności, dodawanie, edycja, wyłączanie, odświeżanie pojedynczego źródła i całego projektu, relacje), kreator importu w 10 krokach (projekt, typ, plik, arkusz, wiersz nagłówków, kolumny i identyfikator, typy i pola wymagane, normalizacja statusów, podgląd i walidacja z zapisem szablonu, zatwierdzenie), Szablony importu, Karty urządzeń (`/p/<projekt>/cards`). Przesyłanie pliku: `multipart/form-data` czytany biblioteką standardową, osobny limit `max_upload` (5 MB + narzut formularza), CSRF w formularzu; stan kreatora jest ponownie walidowany w każdym kroku.
- Widoki projektu (`data.snapshot`) używają stanu skonsolidowanego, gdy projekt ma źródła dodatkowe; każde źródło dodatkowe musi samo być dostępne i aktualne (próg `source_max_age_days`).
- Routing powiadomień (`store.record_source(..., context=...)`): encje pozostałych źródeł projektu służą wyłącznie do ustalenia odbiorców (np. zmiana ETA materiału trafia do działu zadania z harmonogramu — selektor `impacted`); wykrywanie zmian dotyczy tylko importowanego źródła.
- Uprawnienia (audyt PF-002): administracja techniczna źródeł (dodawanie, lokalizacje, relacje, odświeżanie, diagnostyka) — ADMIN. Treść pliku (lista arkuszy, komórki, próbki, wartości statusów, podgląd zmian, błędne wiersze) i zatwierdzenie importu — wyłącznie **operator danych** projektu: aktywne konto ADMIN wyznaczone dla projektu przez innego administratora (`Administracja → Użytkownicy → Operator danych źródeł`, migracja kontroli v18, tabela `source_operators`). Nikt nie może wyznaczyć siebie ani nadać sobie roli w projekcie (także jako kierownik nowego projektu); próby są odrzucane i zapisywane w audycie z wynikiem DENIED. Uprawnienie operatora jest sprawdzane w każdym kroku kreatora, przy podglądzie i ponownie w transakcji rezerwacji importu — odwołanie po podglądzie blokuje zatwierdzenie. Strona źródła pokazuje administratorowi technicznemu kod błędu odczytu bez szczegółów zawierających nazwy arkuszy lub kolumn pliku. W DEMO konto `admin` jest operatorem danych projektów demonstracyjnych (ustawienie syntetyczne skryptu demo). Karty urządzeń: kierownik widzi wszystkie karty i diagnostykę; dział — karty z co najmniej jednym własnym rekordem, rekordy innych działów tylko w polach współdzielonych przez relację (PF-006, [ACL.md](ACL.md)), bez diagnostyki.
- DEMO-D (`python -m project_flow.demo_d`): 7 działów, harmonogram + 4 skoroszyty o różnych układach (lista I/O z nagłówkami EN i tytułem, rejestr dokumentacji PL, lista materiałowa z zerami wiodącymi i datami DD.MM.RRRR, lista urządzeń), relacje 1:N, 16 kroków; przebieg: `docs/examples/DEMO-D-scenariusz.md`.

## Sprint 06 — utwardzenie (C01–C10)
- **Tożsamość snapshotu (C01):** `snapshots.sha256` = tożsamość znormalizowanego snapshotu; dla źródła głównego równa hashowi pliku, dla źródła mapowanego obejmuje hash pliku, hash mapowania, dział właściciela i typ (`connect.snapshot_identity`). Osobno zapisywane: `file_sha256`, `mapping_version`, `mapping_hash` (migracja danych v6 uzupełnia historię). Ten sam plik z innym mapowaniem lub innym właścicielem = nowy snapshot.
- **Spójność importu (C02):** saga między bazami: walidacja zatwierdzenia → kopia pliku → rezerwacja tokenu (`COMMITTING`) → zapis snapshotu (idempotentny po tożsamości) → finalizacja w jednej transakcji bazy kontrolnej (mapowanie + użycie tokenu + audyt). Błąd zapisu danych zwalnia token (`PENDING`, audyt `SOURCE_IMPORT_FAILED`); błąd finalizacji zostawia `COMMITTING`, a `connect.recover_imports()` dokańcza import (gdy aktywny snapshot ma tożsamość importu) albo zwalnia token. Częściowy import nigdy nie jest komunikowany jako sukces.
- **Podgląd (C03):** zatwierdzenie związane z użytkownikiem, projektem, źródłem, hashem pliku, hashem i wersją mapowania, wersją ustawień źródła (`config_version`), stanem źródła użytym do skutków (aktywacja) i czasem ważności (30 min, zegar bezpieczeństwa). Retencja (`connect.cleanup`): wygasłe podglądy, kopie plików bez otwartego podglądu i bez ostatniego importu źródła (po 24 h).
- **Jeden model (C04–C06):** `project_flow/model.py` — `project_state()` używane przez widoki, pulpit, raporty, eksporty, API, karty urządzeń, kontekst routingu i symulator; kompletność FULL / PARTIAL / STALE / UNAVAILABLE / NOT_INGESTED; pochodzenie każdej encji, konflikty, użyte snapshoty. Źródło wyłączone, nieaktualne, uszkodzone lub niedostępne nie jest używane jako aktualne.
- **Zdarzenia skonsolidowane (C09):** gotowość i ryzyko liczone na pełnym modelu (`connect.detect_consolidated` → `store.record_consolidated`): jedno zdarzenie `TASK_READINESS_CHANGED` na rzeczywistą zmianę (deduplikacja po ostatnim znaczniku `consolidated_marks`), z pochodzeniem (źródła i snapshoty, `waiting_on`). Gdy jakiekolwiek źródło jest niedostępne lub nieaktualne — detekcja jest pomijana (brak fałszywych zdarzeń). Projekty wieloźródłowe nie generują już gotowości z widoku pojedynczego źródła.

## Ograniczenia (świadome)
- Encje tego samego typu z różnych źródeł łączą się po identyfikatorze; konflikt pól rozstrzyga priorytet (źródło główne zawsze wygrywa), bez scalania pól.
- Źródło główne (Tasks) pozostaje w kontrakcie P00/P02 — nie jest mapowane kreatorem; raport zewnętrzny korzysta tylko z zatwierdzonych faktów publicznych źródła głównego.
- Odświeżanie źródeł monitorowanych jest ręczne (przycisk) — harmonogram odczytów to P09; CLI P00 (`--ingest`) bez dostawcy rejestru nie uruchamia detekcji skonsolidowanej.
- Tylko lokalne pliki XLSX; SharePoint/SMB — P07.

## Zatwierdzanie importu a równoległe zapisy (A03)
- Aktualność podglądu (`state_ref` = ostatnia aktywacja źródła) jest sprawdzana **w transakcji danych, która zapisuje snapshot**. Jeśli między podglądem a zapisem inny proces zapisał nowsze dane (import automatyczny, drugi podgląd, powrót B→C→B), zatwierdzenie zostaje odrzucone. Token wraca do stanu `PENDING`, w audycie pojawia się `SOURCE_IMPORT_STALE`, nie powstają żadne zdarzenia.
- Wersja ustawień źródła jest sprawdzana w transakcji rezerwacji. W trakcie zatwierdzania (`COMMITTING`) ustawień źródła nie można zmienić.
- Finalizacja zapisuje mapowanie tylko na wersji ustawień, z której powstał podgląd. Nowszych ustawień nigdy nie nadpisuje (`SOURCE_IMPORT_CONFIG_KEPT`).
- Przerwanie między rezerwacją a finalizacją dokańcza `recover_imports`.
- Testy: `tests/test_import_commit_race.py`.

## Sprint 11 — źródło typu „Harmonogram” (daty planu)

Istniejący harmonogram Excel (np. eksport z MS Project lub arkusz kierownika) podłącza się jak każde źródło dodatkowe: typ **Harmonogram** (`Schedule`) → rodzaj rekordu `TaskPlan`, klucz `task_id` (kod zadania z arkusza zadań projektu). Pola: `planned_start`, `planned_finish`, `actual_start`, `actual_finish` (daty), `milestone` (tak/nie), `title`, `owner`, `updated_at`. Tryb prosty rozpoznaje nagłówki PL/EN („Start”, „Koniec”, „Rozpoczęcie”, „Planned finish”, „Kamień milowy”…).

- Wiersz z końcem wcześniejszym niż start (plan lub rzeczywisty) jest **błędem importu** w podglądzie — nigdy nie jest rysowany.
- Rekord `TaskPlan` jest widoczny dokładnie wtedy, gdy widoczne jest zadanie (ACL), routing zmian → dział zadania.
- Plik pozostaje tylko do odczytu; harmonogram w aplikacji jest tylko do odczytu (zmiany planu wprowadza się w Excelu).
- Rekord harmonogramu bez zadania o tym kodzie nie tworzy zadania — widok Gantta opiera się na zadaniach z arkusza zadań.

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
- Uprawnienia: administracja źródłami, import, szablony i relacje — tylko ADMIN. Kreator pokazuje administratorowi zawartość pliku, który sam przesyła (nagłówki, próbka wierszy); stanu projektu dotyczą tylko identyfikatory rekordów nowych/zmienionych/usuniętych. Karty urządzeń: kierownik widzi wszystkie karty i diagnostykę; dział — tylko karty zawierające rekordy jego działu, bez diagnostyki.
- DEMO-D (`python -m project_flow.demo_d`): 7 działów, harmonogram + 4 skoroszyty o różnych układach (lista I/O z nagłówkami EN i tytułem, rejestr dokumentacji PL, lista materiałowa z zerami wiodącymi i datami DD.MM.RRRR, lista urządzeń), relacje 1:N, 16 kroków; przebieg: `docs/examples/DEMO-D-scenariusz.md`.

## Ograniczenia (świadome)
- Gotowość i ryzyka liczone ze stanu skonsolidowanego są widoczne w widokach, ale nie powstaje z nich osobne zdarzenie (zdarzenia wykrywa każde źródło osobno). Raporty P03 i analityka nadal liczą się ze źródła głównego.
- Encje tego samego typu z różnych źródeł łączą się po identyfikatorze; konflikt pól rozstrzyga priorytet (źródło główne zawsze wygrywa), bez scalania pól.
- Źródło główne (Tasks) pozostaje w kontrakcie P00/P02 — nie jest mapowane kreatorem.
- Odświeżanie źródeł monitorowanych jest ręczne (przycisk) — harmonogram odczytów to P09.
- Tylko lokalne pliki XLSX; SharePoint/SMB — P07.

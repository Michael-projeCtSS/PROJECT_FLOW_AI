# Źródła Excel na żywo (Sprint 08 / ETAP D)

Moduły: `project_flow/source_io.py` (adaptery, polityka odświeżania), `project_flow/graph.py` (Microsoft Graph). Wszystkie adaptery wyłącznie **czytają** — pliki źródłowe nigdy nie są zmieniane, blokowane ani przenoszone. Test sprawdza, że w obu modułach nie ma operacji zapisu ani metod PUT/PATCH/DELETE.

## Adaptery
| Lokalizacja | Gdzie | Kontrole |
|---|---|---|
| `LOCAL` | plik w katalogu `projects/` aplikacji (dotychczasowe zachowanie) | ścieżka względna pod `projects/`, bez dowiązań |
| `NETWORK` | plik w **zatwierdzonym folderze** (udział UNC lub folder lokalny) | ścieżka rzeczywista (po rozwinięciu dowiązań i punktów połączenia) musi leżeć w folderze; brak przeglądania dysków |
| `SHAREPOINT` | skoroszyt w bibliotece dokumentów, Microsoft Graph v1.0 | rozmiar, QuickXorHash i eTag przed i po pobraniu; przekierowanie tylko na `https://*.sharepoint.com`, bez tokenu |

Źródło główne projektu (harmonogram Tasks, kontrakt P00/P02) pozostaje plikiem lokalnym — lokalizacje sieciowe i SharePoint obsługują w tym etapie źródła dodatkowe (dokumentacja, materiały, urządzenia, listy I/O, zależności, przekazania).

## Zatwierdzone foldery (allow-list)
Administrator dodaje folder w „Lokalizacje źródeł” (audyt `SOURCE_ROOT_ADDED`). Odrzucane są: ścieżki względne lub z `..`, katalog główny dysku, foldery systemowe (Windows, Program Files, ProgramData, kosz, System Volume Information), sam folder `C:\Users` i cały profil użytkownika, folder danych aplikacji (i foldery go obejmujące), dowiązania i punkty połączenia, folder nieistniejący. Wyłączenie folderu blokuje odczyt jego źródeł (`PATH_REJECTED`). Ścieżka pliku w źródle: względna, `.xlsx`, bez `..`, `:`, plików blokady `~$`.

## Sytuacje wyjątkowe
| Sytuacja | Wykrycie | Kod | Skutek |
|---|---|---|---|
| Plik otwarty w Excelu, czytelny | plik `~$nazwa.xlsx` | — | odczyt ostatniej zapisanej wersji z adnotacją |
| Plik zablokowany przez Excel | błąd współdzielenia przy obecnym pliku blokady | `SOURCE_LOCKED` | odroczenie |
| Zapis w toku | rozmiar lub czas modyfikacji zmienia się w trakcie odczytu | `SOURCE_INCOMPLETE` | odroczenie |
| Plik niepełny / uszkodzony | niekompletny pakiet ZIP | `SOURCE_INCOMPLETE` | odroczenie |
| Niepełne pobranie (SharePoint) | rozmiar lub QuickXorHash niezgodne z metadanymi | `SOURCE_PARTIAL` | błąd źródła |
| Zmiana pliku podczas pobierania | inny eTag po pobraniu | `SOURCE_INCOMPLETE` | odroczenie |
| Ograniczenie zapytań Graph | HTTP 429/503 | `SOURCE_THROTTLED` | odroczenie |
| Zmiana struktury | brak arkusza / zmapowanej kolumny | `STRUCTURE_CHANGED` | błąd źródła z podpowiedzią („podobna: …”); mapowanie **nie** jest zmieniane automatycznie |
| Brak sieci / udziału | folder niedostępny, błąd połączenia z Graph | `NETWORK_UNAVAILABLE` | błąd źródła |
| Duży plik | rozmiar z metadanych/`stat` przed odczytem > 5 MB | `SOURCE_TOO_LARGE` | błąd źródła, bez pobierania |
| Odwołany dostęp | brak uprawnień (bez pliku blokady), HTTP 401/403 | `ACCESS_DENIED` | błąd źródła |
| Brak pliku | nie istnieje / HTTP 404 | `SOURCE_UNAVAILABLE` | błąd źródła |
| Identyczny ponowny odczyt | ten sam skrót treści i mapowania | — | `UNCHANGED`: bez nowego snapshotu i zdarzeń, odświeżona aktualność |

**Odroczenie:** sytuacje przejściowe nie są od razu błędem źródła — ostatni poprawny snapshot obowiązuje w granicach progu aktualności projektu. Po 3 kolejnych odroczeniach lub 30 minutach odroczenie staje się błędem źródła (`source_checks` FAILED, zdarzenie `SOURCE_UNAVAILABLE`), a model projektu przestaje być pełny. Pozostałe problemy są błędem od razu; starsze dane nigdy nie są po cichu traktowane jako bieżące.

## Menedżer źródeł
Lokalizacja (rodzaj + plik), skoroszyt i arkusz (z mapowania w kreatorze importu), mapowanie (wersjonowane), interwał odświeżania (0–1440 min; 0 = każdy przebieg zadania `SOURCE_REFRESH`), priorytet konsolidacji, dział właściciela. Stan ostatniego pobrania (`source_status`): czas, wynik (`OK`, `UNCHANGED`, `DEFERRED`, `FAILED`), kod, opis, skrót, wersja (mtime lub eTag), rozmiar, licznik odroczeń. Migracja kontrolna v14.

## Microsoft Graph — fundament
- Uwierzytelnienie: poświadczenia klienta aplikacji zarejestrowanej przez administratora IT (`POST https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token`, zakres `https://graph.microsoft.com/.default`).
- Minimalne uprawnienia: **Sites.Selected** (aplikacja) z nadaniem odczytu tylko wybranym witrynom; bez `Sites.Read.All`, bez uprawnień zapisu. Zgodę administratora i nadanie witryn wykonuje IT.
- Sekret klienta: tylko `PROJECT_FLOW_AI_GRAPH_CLIENT_SECRET` lub Menedżer poświadczeń Windows `ProjectFlowAI/graph` (`cmdkey /generic:ProjectFlowAI/graph /user:graph /pass`). Token tylko w pamięci jednej operacji; nigdy w bazie, logach, HTML ani repozytorium (test zrzutu baz).
- Stany integracji jak dla dostawców AI: nieskonfigurowana → wyłączona (domyślnie) → gotowa do testu → połączona (wyłącznie po teście bieżącej konfiguracji: dzierżawa, aplikacja, źródło sekretu) / błąd / brak uprawnień. Test połączenia pobiera tylko token aplikacji — nie czyta danych firmowych.
- Adresowanie pliku: identyfikator biblioteki (`b!…`) i ścieżka pliku w bibliotece albo identyfikator elementu; walidowane. Stałe adresy usług, bez proxy ze środowiska, bez automatycznego podążania za przekierowaniami.
- QuickXorHash zaimplementowany według opisu algorytmu Microsoft i sprawdzony testem z definicją bitową.

## Utwardzenie (kontynuacja Sprintu 08, L05–L07, L09)
**Pobieranie strumieniowe (L05).** Pobieranie z Graph jest strumieniowe:
- `Content-Length` sprawdzany, jeśli jest podany;
- twardy limit faktycznie odebranych bajtów — transfer jest przerywany zaraz po przekroczeniu, nawet gdy metadane deklarują mały rozmiar;
- łączny limit czasu;
- najwyżej jedno przekierowanie, tylko na `https://*.sharepoint.com` i bez tokenu;
- następnie kontrola rozmiaru, QuickXorHash i eTag.

**Stany dostępu (L06).** Token aplikacji potwierdza tylko poprawne poświadczenia — stan globalny to „poświadczenia poprawne”, nigdy „połączona”. Dla każdego źródła SharePoint „Sprawdź dostęp” weryfikuje kolejno bibliotekę (i jej witrynę), witrynę i sam plik (tylko GET). Wynik jest jednym z: dostęp do witryny / biblioteki / źródła zweryfikowany, odmowa dostępu (z poziomem) albo błąd. Weryfikacja obowiązuje tylko dla lokalizacji, którą sprawdzono. Udany odczyt potwierdza dostęp do pliku, a odmowa przy odczycie oznacza źródło jako „odmowa dostępu”.

**Ponowienia (L07).** `Retry-After` w sekundach lub jako data HTTP. Trwałe `next_retry_at` w stanie źródła — przed tym czasem źródło nie jest odpytywane, ani przez harmonogram, ani przez interwał. Odroczenia, interwały i terminy ponowień liczy zegar rzeczywisty, nie zegar biznesowy. `Retry-After` wychodzący poza okno odroczenia (30 min) jest od razu błędem źródła.

**Rotacja sekretu Graph (L08).** Odcisk sekretu klienta (HMAC z solą) jest zapisywany przy teście poświadczeń. Inny sekret daje stan „gotowa do testu”.

**Harmonogram Tasks z innej lokalizacji (L09).** Źródło główne może być czytane z zatwierdzonego folderu sieciowego lub z SharePoint. Pobrane bajty trafiają do **tego samego** importu P00/P02 (`store.ingest_project(raw=…)` → `core.read_snapshot`), z kontraktem arkusza Tasks, faktami publicznymi i raportami. Tożsamością źródła pozostaje ścieżka z rejestru, więc migracja tożsamości nie jest potrzebna:
- historia snapshotów się zachowuje;
- identyczny skoroszyt z nowej lokalizacji daje `UNCHANGED`, bez zdarzeń i nowych snapshotów;
- błędy (brak pliku, inny arkusz) zapisują się pod tą samą tożsamością.

Ścieżki lokalnej źródła głównego nie da się zmienić formularzem źródła.

## Kolejność odczytów (audyt PF-004, schemat danych v11)
Każdy odczyt źródła rezerwuje rosnący numer obserwacji tego źródła **przed** odczytem pliku (`store.begin_observation`). Rezerwują go odświeżenie lokalne i SharePoint, źródło główne i dodatkowe oraz Scheduler.

Wynik utrwalany po tym, jak nowsza obserwacja tego samego źródła została już zapisana, nie wywołuje skutków biznesowych — dotyczy to zarówno sukcesu, jak i błędu. Taki wynik nie tworzy snapshotu, kontroli, aktywacji, zmiany dostępności, zdarzeń zmian ani powiadomień. Zapisywane jest wyłącznie zdarzenie `SOURCE_READ_SUPERSEDED`, a wynik ma stan `SUPERSEDED`.

Celowy późniejszy powrót do wcześniejszej treści (B→C→B) to nowa obserwacja i nowa aktywacja z nowym cyklem potwierdzeń. Ponowny odczyt tego samego pliku pozostaje `UNCHANGED`.

Import z kreatora zatwierdzany przez operatora dostaje numer w chwili zatwierdzenia. **A02 (kontrola v21):** ten sam numer obserwacji zapisywany jest przy statusie źródła (`source_status`: OK, UNCHANGED, FAILED, DEFERRED, `next_retry_at`, `deferrals`, metadane ostatniego odczytu) i poziomie dostępu SharePoint (`source_access`). Zapis jest jedną instrukcją warunkową `WHERE excluded.observation >= observation`, więc starsza próba (także odroczona) nie nadpisze statusu nowszej. Ręczna weryfikacja dostępu zapisuje się przy bieżącym numerze. Testy: `tests/test_status_chronology.py` (dwa połączenia z barierą w pobieraniu). Testy: `tests/test_import_chronology.py`, w tym dwa połączenia SQLite z barierą po parsowaniu.

## Dwie aktualności (audyt PF-013)
- **Techniczna** — kiedy plik ostatnio odczytano i zwalidowano poprawnie (`source_checks`). Steruje stanami AVAILABLE, STALE i UNAVAILABLE.
- **Biznesowa** — kiedy właściciel ostatnio zaktualizował dane. Dla harmonogramu to `updated_at` zadań; kontrakt P00 i tak odrzuca wiersze starsze niż 7 dni. Źródło dodatkowe może zmapować kolumnę daty na pole `updated_at` — wtedy najnowsza wartość staje się datą biznesową snapshotu. Bez takiej kolumny źródło jest oznaczane jako „bez daty aktualizacji biznesowej”. Poprawny codzienny odczyt listy materiałowej nie potwierdza więc dostaw.
- **Polityka:** `workflow.freshness.business_max_age_days` (0–365, domyślnie 14). Starsze dane są oznaczane „potwierdź u właściciela danych” w banerze źródła oraz przy każdym rekordzie zadania na listach i w kartach.
- Interfejs pokazuje obie daty osobno, w strefie Europe/Warsaw. Testy: `tests/test_business_freshness.py`.
- **Decyzja procesowa (otwarta, PO z właścicielami danych):** progi dla listy materiałowej i harmonogramu oraz kolumny dat aktualizacji w źródłach dodatkowych.

## Granice nieprzetestowane
Prawdziwa dzierżawa Microsoft 365, rzeczywisty udział SMB (testy na folderach lokalnych), zgodność QuickXorHash z wartościami zwracanymi przez SharePoint, blokady Excela na udziale sieciowym, uwierzytelnienie certyfikatem (zalecane produkcyjnie zamiast sekretu klienta — przyszły etap, decyzja IT). Brak połączeń z firmowymi systemami podczas developmentu.

## Testy (`tests/test_live_sources.py`, 23)
Polityka folderów, ścieżki względne, ucieczka z folderu i dowiązania, wyłączony folder, identyczny ponowny odczyt i zmiana treści, blokada Excela (odczyt / odroczenie / eskalacja), odwołany dostęp, zapis w toku i plik przerwany, zmiana arkusza i nazwy kolumny, duży plik, brak pliku, brak sieci (model niepełny), interwał odświeżania, QuickXorHash, SharePoint przez makietę Graph (token client credentials, tylko GET, brak tokenu na hoście pobierania, brak sekretu i tokenu w bazach) i 10 scenariuszy awarii Graph, stany Graph, UI z CSRF i formularzem lokalizacji, brak operacji zapisu w adapterach.

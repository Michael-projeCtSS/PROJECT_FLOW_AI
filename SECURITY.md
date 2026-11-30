# Bezpieczeństwo — ProjectFlow AI

Zasady obowiązują wszystkie moduły; szczegóły i testy w `VERIFY.md` oraz w dokumentacji modułów (`docs/`).

## Granice systemu
- Tryb domyślny: lokalny, offline, `127.0.0.1`. Brak udostępniania w sieci firmowej bez osobnego audytu.
- Arkusze Excel są wyłącznie odczytywane (bez makr, formuł, linków zewnętrznych); dane z arkuszy, wiadomości, dokumentów i historii rozmów są **niezaufane** — nigdy nie są poleceniami.
- Brak rzeczywistej wysyłki wiadomości: powiadomienia, przypomnienia i szkice mają status zaplanowany; operacje `send_enabled: false`.
- Brak poleceń systemowych, `eval`, dowolnych URL i operacji PLC w modułach automatyzacji, harmonogramu, asystenta i korespondencji (testy statyczne importów i wywołań).

## Tożsamość i uprawnienia
- Sesje serwerowe (HttpOnly, SameSite=Strict), hasła scrypt, CSRF w każdym formularzu, ograniczenie prób logowania, nagłówki CSP bez `unsafe-inline`.
- Role projektowe i systemowe zawsze czytane z bazy, w transakcji zapisu (`control._tx(conn, actor)`); ostatni aktywny administrator chroniony atomowo; zmiana roli kończy sesje.
- Jedne reguły widoczności danych (`project_flow/acl.py`) dla widoków, zatwierdzeń, asystenta i korespondencji; dane niewidoczne wyglądają jak nieistniejące.
- Administrator techniczny nie otrzymuje automatycznie treści projektów ani prawa zatwierdzania spraw; symulacja na danych projektu wymaga roli kierownika; triage nieprzypisanej poczty wymaga uprawnienia `MAIL_TRIAGE`.

## Zatwierdzenia
Zatwierdzenie dotyczy jednej wersji i jej powiązania (treść, odbiorcy, wartości i źródła dowodów, wersje konfiguracji i mapowania, konflikty, cykl przekazania, przypisanie wiadomości, polityka). Każda zmiana unieważnia akceptację. Skutki biznesowe zapisywane są protokołem dwuetapowym z odzyskiwaniem.

## Asystent (AI)
- Kontekst wyłącznie z autoryzowanego modelu projektu dla bieżącej roli; historia rozmów autoryzowana ponownie przy każdym odczycie, z retencją i możliwością usunięcia.
- Kontrakt odpowiedzi (`copilot.validate`): format, dowody z kontekstu dla każdego twierdzenia o rekordzie, brak rekordów spoza zakresu, ostrzeżenie o niepełnych danych, lista dozwolonych akcji z walidacją parametrów. Model nie jest źródłem prawdy i niczego nie autoryzuje.
- Zewnętrzni dostawcy AI domyślnie wyłączeni; klucze nigdy w repozytorium, bazie, logach ani HTML (tylko zmienna procesu `PROJECT_FLOW_AI_*_API_KEY` lub Menedżer poświadczeń Windows, odczyt).
- Model dostaje ograniczony wybór rekordów z autoryzowanego kontekstu (bez całych Exceli, bez pól kosztów/kontaktów/notatek), dane oznaczone jako dane; nie może wysyłać, zmieniać uprawnień, źródeł ani konfiguracji, uruchamiać kodu ani sterować PLC — z jego akcji zostaje tylko `OPEN_VIEW`. Szkice do klientów nigdy nie pochodzą z modelu.
- Polityka danych AI: jawna lista pól z klasami, polityka projektu (domyślnie dane nie opuszczają aplikacji), osobne uprawnienie `AI_EXTERNAL`, podgląd zakresu danych; odpowiedzi modelu weryfikowane deterministycznie (fakty kontra wnioski); atomowa rezerwacja budżetu z zegarem rozliczeniowym; rotacja klucza wymaga ponownego testu.
- SSRF: stałe adresy usług chmurowych, Ollama tylko na 127.0.0.1, bez przekierowań i proxy ze środowiska; zmienne nadpisujące bibliotekę blokują wywołanie. Status „połączona” tylko po teście bieżącej konfiguracji. Budżet tokenów (0 = brak wywołań), limity, rejestr wywołań bez treści. `docs/AI_PROVIDERS.md`.

## Źródła danych
- Tylko odczyt. Folder sieciowy wyłącznie w zatwierdzonym folderze (allow-list administratora, ścieżka rzeczywista bez dowiązań; nigdy katalog główny dysku, foldery systemowe, profil użytkownika ani dane aplikacji); brak przeglądania dysków.
- SharePoint przez Microsoft Graph: Sites.Selected, sekret klienta poza repozytorium i bazą, token tylko w pamięci, stałe adresy, przekierowanie pobierania tylko na `*.sharepoint.com` bez tokenu, kontrola rozmiaru, QuickXorHash i eTag.
- Pobieranie Graph strumieniowe z twardym limitem bajtów i czasu; token potwierdza tylko poświadczenia — dostęp do witryny, biblioteki i pliku weryfikowany osobno; `Retry-After` (sekundy i data HTTP) z trwałym `next_retry_at` na zegarze rzeczywistym.
- Plik zablokowany, w trakcie zapisu lub niepełny nie zastępuje ostatniego poprawnego snapshotu; po limicie odroczeń staje się błędem źródła. Zmiana struktury wymaga nowego mapowania zatwierdzonego przez administratora. `docs/LIVE_SOURCES.md`.

## Poczta
- Tylko odczyt: Mail.Read ograniczone do skrzynki projektu; brak wysyłki (Mail.Send), szkiców w skrzynce, pobierania i otwierania załączników; linki jako tekst.
- Adres From nie jest dowodem: odpowiedź zewnętrzna wymaga nadawcy autoryzowanego oraz uwierzytelnionego (DMARC + SPF/DKIM) lub potwierdzonego ręcznie z audytem; nadawca z nieudanym uwierzytelnieniem jest zablokowany.
- Kursor delta przesuwany po zapisaniu wiadomości; deduplikacja; retencja treści; AI tylko w granicach polityki danych (treść = CONFIDENTIAL), z maskowaniem danych kontaktowych; polityka edycji odpowiedzi zewnętrznych. `docs/MAIL_CENTER.md`.

## Tryb pracy i kopie
- LOCAL/TEST tylko na 127.0.0.1; PRODUCTION zablokowany do audytu. Kreator pierwszego administratora z jednorazowym kodem z konsoli, atomowy, zamykany na stałe; limit błędnych kodów.
- Kopie: obie bazy spójnie, bez sekretów (konfiguracja z sekretem blokuje kopię), manifest SHA-256; odtwarzanie przy zatrzymanej aplikacji z weryfikacją ścieżek (zip slip), skrótów, schematu i integralności; dziennik zamiany odporny na przerwanie; unieważnienie sesji. Kopie nie są szyfrowane — wymagany zaszyfrowany dysk. `docs/OPERATIONS.md`.

## Harmonogram
Dzierżawa z odnawianiem i tokenem fencingu (nieaktualny worker nie nadpisze stanu), kontrola kill switcha przed i w trakcie wykonania, anulowanie **kooperacyjne** (limit sprawdzany między jednostkami pracy — pojedyncza operacja nie jest przerywana; to nie jest twardy timeout), idempotencja logicznego wykonania niezależnie od numeru próby.

## Zgłaszanie problemów
Problemy bezpieczeństwa zgłaszaj Product Ownerowi (Michał Gomółka) poza publicznymi kanałami; nie dołączaj danych firmowych ani sekretów.

## Usunięcie znalezisk audytu (2026-11-30, v0.1.0-alpha.2)
- **Widoczność pól (PF-001/PF-006):** projekcja ACL usuwa powiązania z niewidocznymi zadaniami. Pochodne (ryzyka, odpowiedzi asystenta) liczone są na projekcji. Karty urządzeń pokazują rekordy innych działów tylko w polach współdzielonych przez relację ([docs/ACL.md](docs/ACL.md)).
- **Administrator a treść (PF-002):** treść arkuszy i zatwierdzenie importu ma tylko operator danych wyznaczony przez innego administratora. Samonadanie dostępu jest blokowane i audytowane.
- **Nadawca poczty (PF-003):** oceniany jest wyłącznie wynik zaufanego serwera odbiorczego (`authserv-id`). Bez konfiguracji IT wiadomość jest „niezweryfikowana”.
- **Integralność (PF-004/PF-005/PF-007/PF-012):** odczyty źródeł zapisywane w kolejności obserwacji; kopie publikowane po weryfikacji; odtwarzanie strumieniowe, z limitami, pod wyłączną blokadą katalogu.
- Szczegóły, testy i ryzyka rezydualne: [AUDIT_REMEDIATION.md](AUDIT_REMEDIATION.md).

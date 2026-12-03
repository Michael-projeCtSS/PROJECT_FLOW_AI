# Product Experience Rebuild — Bramka 1 (P0): logowanie, instalator, launcher

Gałąź `feature/product-experience-rebuild`. Zakres bramki 1 ze specyfikacji PO: niezawodne logowanie, działający instalator, poprawiony launcher, rzeczywisty proces instalacja → uruchomienie → logowanie. Silnik, zabezpieczenia (CSRF, ACL, rozdział obowiązków, kopie, wycofanie aktualizacji) i funkcje nie zostały usunięte ani osłabione. Wszystkie zrzuty pochodzą z rzeczywistych okien zbudowanego pakietu i rzeczywistej przeglądarki — nie z makiet.

## 1. Zgłoszenia PO i stan po bramce 1

| Zgłoszenie PO | Przyczyna (odtworzona) | Stan |
|---|---|---|
| Część kont demonstracyjnych, m.in. kierownik, nie może się zalogować | Logowanie w **dwóch kartach** jednej przeglądarki: pierwszy formularz kończył się błędem. Logowanie w **drugiej instancji** (np. aplikacja i demonstracja dla kierownictwa z launchera — dwa porty 127.0.0.1) wylogowywało pierwszą (wspólne nazwy ciasteczek). Każde konto logowało się poprawnie, gdy logowano po kolei w jednej karcie (R7). | Naprawione (`9db5a7b`) — R1–R7 poniżej |
| „Sesja formularza wygasła” | Jak wyżej: drugi formularz logowania zastępował token pierwszego. | Naprawione — karty współdzielą token; nieaktualny formularz wraca do strony logowania z komunikatem, bez błędu |
| Strona błędu proponuje pulpit osobie niezalogowanej | Strona błędu zawsze pokazywała powłokę aplikacji i „Wróć do pulpitu”. | Naprawione — bez powłoki, „Przejdź do logowania” |
| Błędy graficzne instalatora, ucięte opisy | Jedno okno o stałym rozmiarze: ucięte akapity, pusty surowy dziennik na środku, pola bez skalowania. | Przebudowane — kreator w 4 krokach (§3) |
| Launcher wygląda jak plac zabaw dewelopera | 7 równorzędnych przycisków, hasło marketingowe, pytanie Tak/Nie o katalog danych. | Przebudowany — jedna główna akcja w każdym stanie (§4) |
| Nie wiadomo, gdzie zacząć | Brak wskazówki pierwszego uruchomienia w launcherze. | Launcher: „Uruchom i skonfiguruj” + kod pierwszego uruchomienia w oknie z „Kopiuj kod”. Pełny pierwszy przebieg w aplikacji, centrum integracji i mapa aplikacji — **bramka 2** |

Możliwa dodatkowa przyczyna zgłoszenia „kierownik nie może się zalogować” (niepotwierdzona z PO): w demonstracji zespołu login to `kierownik`, a w demonstracji dla kierownictwa `f-kierownik` ([DEMO_ACCOUNTS.md](DEMO_ACCOUNTS.md)). Wybór konta DEMO bez wpisywania loginu (§12 specyfikacji) jest w zakresie bramki 2.

## 2. Logowanie — odtworzenie przed i po poprawce

Rzeczywista przeglądarka (Chrome bez interfejsu, jeden profil), demonstracja dla kierownictwa (DEMO-F), te same kroki na kodzie przed i po `9db5a7b`:

| Scenariusz | Przed | Po |
|---|---|---|
| R1 strona logowania w dwóch kartach, logowanie w pierwszej | „Sesja formularza wygasła” (powłoka aplikacji, „Wróć do pulpitu”) | zalogowany, `/home` |
| R2 odświeżenie i ponowna próba | zalogowany | zalogowany |
| R3 logowanie w drugiej instancji (inny port 127.0.0.1), potem powrót do pierwszej | pierwsza **wylogowana** | obie zalogowane |
| R4 formularz pierwszej instancji po otwarciu formularza drugiej | „Sesja formularza wygasła” | zalogowany |
| R5 `localhost` zamiast `127.0.0.1` | zalogowany | zalogowany |
| R6 „Wstecz” po zalogowaniu | zalogowany | zalogowany |
| R7 wszystkie 9 kont po kolei (`admin`, `f-kierownik`, `f-elektryk`, `f-automatyk`, `f-akpia`, `f-zakupy`, `f-montaz`, `f-rozruch`, `f-operator`) | 9/9 | 9/9 |

Poprawka: nazwy ciasteczek sesji i logowania związane z instancją (`pf_session_<klucz>`, `pf_login_<klucz>`), jeden token logowania na przeglądarkę i instancję (kontrola double-submit bez zmian), nieaktualny formularz niczego nie uwierzytelnia. Testy: `tests/test_login_isolation.py` (11) i scenariusz w `tests/test_browser_smoke.py`. CSRF nie został wyłączony ani złagodzony.

| Przed | Po |
|---|---|
| ![R1 przed: „Sesja formularza wygasła” z powłoką aplikacji](screenshots/gate1/logowanie-przed-R1-dwie-karty.png) | ![R1 po: zalogowany kierownik projektu](screenshots/gate1/logowanie-po-R1-dwie-karty.png) |

## 3. Instalator — kreator w 4 krokach

Powitanie → Katalog → Instalacja → Zakończenie (pasek kroków u góry, przyciski zawsze w stopce).

- **Powitanie:** co zostanie zainstalowane, że dane są oddzielone od programu, że pakiet jest niepodpisany (SHA-256 do porównania z manifestem). Przy aktualizacji: obecna i nowa wersja, kopia zapasowa przed aktualizacją, możliwość wycofania.
- **Katalog:** katalog programu z oceną na żywo (wolne miejsce, istniejąca wersja, katalog niebędący instalacją ProjectFlow, **zbyt długa ścieżka** — przycisk nieaktywny z wyjaśnieniem), katalog danych bez zmian, skróty.
- **Instalacja:** rzeczywiste etapy z `Core` (sprawdzenie pakietu i miejsca → rozpakowanie i sumy SHA-256 → zgodność danych i kopia → umieszczenie programu → skróty i rejestracja). Stan każdego etapu: oczekuje / w toku / gotowe / nie dotyczy / przerwano. Pasek postępu wyłącznie przy rozpakowaniu, z rzeczywistą liczbą plików („Sprawdzone pliki: 672 z 14 327”); bez fikcyjnych procentów. Dziennik techniczny ukryty — „Pokaż szczegóły” w stopce powiększa okno o dziennik.
- **Zakończenie:** wynik, „Co dalej?”, katalog programu i danych, „Uruchom ProjectFlow AI teraz”, ścieżka dziennika instalacji. Błąd: komunikat, konkretna rada zależna od kodu błędu (np. zamknij działającą aplikację, zwolnij miejsce, wybierz inny katalog) i „Wstecz”.
- **Pierwsze uruchomienie po instalacji:** przycisk zmienia się na „Uruchamianie…”, okno pozostaje responsywne i zamyka się dopiero po rzeczywistym starcie launchera (patrz §7 — program antywirusowy).

| Przed (0.3.0-beta.2) | Po |
|---|---|
| ![instalator przed](screenshots/gate1/przed-instalator.png) | ![instalacja w toku](screenshots/gate1/instalator-3-instalacja.png) |

Kolejne kroki (pakiet `0.4.0-dev.gate1` z `012fc2d`, skalowanie 100%):

| 1. Powitanie | 2. Katalog | 2. Zbyt długa ścieżka |
|---|---|---|
| ![powitanie](screenshots/gate1/instalator-1-powitanie.png) | ![katalog](screenshots/gate1/instalator-2-katalog.png) | ![zbyt długa ścieżka](screenshots/gate1/instalator-2b-za-dluga-sciezka.png) |
| **3. „Pokaż szczegóły”** | **4. Zakończenie** | **4. Uruchamianie launchera** |
| ![szczegóły](screenshots/gate1/instalator-3b-szczegoly.png) | ![zakończenie](screenshots/gate1/instalator-4-zakonczenie.png) | ![uruchamianie](screenshots/gate1/instalator-4b-uruchamianie.png) |

## 4. Launcher

- Stan aplikacji na górze (zatrzymana / uruchamianie / działa / błąd) i **jedna główna akcja**: „Uruchom i skonfiguruj” (pierwsze uruchomienie), „Uruchom”, „Otwórz w przeglądarce”.
- Kod pierwszego uruchomienia w oknie launchera z „Kopiuj kod” (dodatkowo jednorazowy komunikat po starcie).
- Katalog danych: osobne okno z wyjaśnieniem zamiast komunikatu Tak/Nie.
- Demonstracja w osobnej sekcji z jasnym opisem („Twoje dane pozostają bez zmian”); reset demonstracji w „Więcej”.
- Stopka: Pomoc, Folder danych, Diagnostyka, Więcej. Usunięte hasło marketingowe; zachowana informacja, że aplikacja działa lokalnie i nie wysyła poczty.

| Przed | Po |
|---|---|
| ![launcher przed](screenshots/gate1/przed-launcher-zatrzymana.png) | ![launcher po](screenshots/gate1/launcher-zatrzymana.png) |
| ![pytanie o katalog przed](screenshots/gate1/przed-launcher-pytanie.png) | ![launcher działa, kod](screenshots/gate1/launcher-dziala-kod.png) |

## 5. Odinstalowanie i wycofanie aktualizacji

Jedno okno: potwierdzenie → rzeczywiste etapy operacji → wynik. Wcześniej (0.3.0-beta.2): komunikat Tak/Nie/Anuluj, w którym „Nie” oznaczało usunięcie także danych, potem brak jakiejkolwiek informacji w trakcie pracy i komunikat na końcu; wycofanie — komunikat OK/Anuluj.

- **Odinstalowanie:** etapy „Zatrzymanie aplikacji”, „Usunięcie skrótów i plików programu”, „Wyrejestrowanie z systemu Windows” (+ „Usunięcie danych aplikacji”, tylko po zaznaczeniu i drugim potwierdzeniu). Wynik podaje, gdzie zostały dane; usunięcie danych jest zgłaszane tylko, gdy katalog rzeczywiście zniknął; katalog, który nie wygląda na dane ProjectFlow, nie jest usuwany (i wynik to mówi).
- **Wycofanie aktualizacji:** obecna wersja i wersja po przywróceniu, wyjaśnienie, co stanie się z danymi; etapy: zatrzymanie, weryfikacja kopii sprzed aktualizacji, kopia obecnych danych i przywrócenie, przywrócenie programu, kontrola zgodności i rejestracja.
- Okna nie można zamknąć w trakcie operacji; Enter = Anuluj na stronie potwierdzenia.

| Potwierdzenie | W toku | Wynik |
|---|---|---|
| ![odinstalowanie](screenshots/gate1/odinstalowanie-1-potwierdzenie.png) | ![odinstalowywanie](screenshots/gate1/odinstalowanie-2-w-toku.png) | ![odinstalowano](screenshots/gate1/odinstalowanie-3-wynik.png) |
| ![wycofanie — pytanie](screenshots/gate1/wycofanie150-1-pytanie.png) | ![wycofanie w toku](screenshots/gate1/wycofanie150-2-w-toku.png) | ![wycofanie — wynik](screenshots/gate1/wycofanie150-3-wynik.png) |

## 6. Skalowanie, polskie znaki, długie ścieżki

- Okna są świadome DPI (per monitor) i rozmieszczają elementy w pikselach logicznych; tekst jest mierzony, nie wpisany w stałe ramki. Strona dłuższa niż okno (np. podsumowanie aktualizacji przy dużym powiększeniu) powiększa okno w granicach ekranu, zamiast pokazywać pasek przewijania — błąd znaleziony na zrzucie przy 150% i poprawiony w tej bramce.
- **Uczciwa uwaga:** komputer testowy ma 96 DPI (100%). Powiększenia 125/150/200% były **emulowane** zmienną `PROJECTFLOW_UI_SCALE` — ta sama ścieżka kodu co przy rzeczywistym DPI (współczynnik skali, czcionki, układ), ale nie jest to zmiana skalowania w ustawieniach Windows. Kontrola na monitorze z rzeczywistym skalowaniem 125/150% pozostaje do wykonania przez PO/IT.
- Ścieżki testowe zawierały spacje i polskie litery (`pf ąę …\Programy ść\ProjectFlow AI`, `Dane Użytkownika`). Zbyt długa ścieżka programu jest odrzucana przed jakąkolwiek zmianą (kreator: stan na stronie Katalog; tryb cichy: `test_01_long_program_path_is_refused_before_any_change`).

| 125% — powitanie | 125% — instalacja | 125% — zakończenie | 125% — launcher |
|---|---|---|---|
| ![125 powitanie](screenshots/gate1/skala125-instalator-powitanie.png) | ![125 instalacja](screenshots/gate1/skala125-instalator-instalacja.png) | ![125 zakończenie](screenshots/gate1/skala125-instalator-zakonczenie.png) | ![125 launcher](screenshots/gate1/skala125-launcher-dziala.png) |
| **150% — aktualizacja: powitanie** | **150% — katalog** | **150% — w toku** | **150% — zakończona** |
| ![150 powitanie](screenshots/gate1/aktualizacja150-1-powitanie.png) | ![150 katalog](screenshots/gate1/aktualizacja150-2-katalog.png) | ![150 w toku](screenshots/gate1/aktualizacja150-3-w-toku.png) | ![150 zakończona](screenshots/gate1/aktualizacja150-4-zakonczona.png) |
| **200% — launcher** | **150% — odinstalowanie** | | |
| ![200 launcher](screenshots/gate1/skala200-launcher-dziala.png) | ![150 odinstalowanie](screenshots/gate1/skala150-odinstalowanie.png) | | |

## 7. Program antywirusowy na komputerze testowym (Norton 360)

Obserwacja z rzeczywistych okien: nowy, **niepodpisany** program (launcher po instalacji, narzędzie konserwacji przy każdym uruchomieniu) Norton uruchamia dwukrotnie — kopię w swojej piaskownicy (pokazuje okno, jej zmiany nie są zachowywane, po ok. 25 s jest kończona) oraz właściwy program, wstrzymany bez okna do werdyktu. Skutki dla użytkownika: pierwsze uruchomienie po instalacji trwa do 1–2 minut („Uruchamianie…”), okno launchera może raz zniknąć po kilkudziesięciu sekundach, a pierwsze kliknięcie „Odinstaluj” może trafić w kopię z piaskownicy (opisane w [INSTALL.md](INSTALL.md)).

- Ustawień programu antywirusowego **nie zmieniano**. Sterownik testów okien (`tools/windows_ui.ps1`) rozpoznaje takie „bliźniacze” procesy i czeka na właściwy.
- Rozwiązanie docelowe: **podpis cyfrowy pakietu certyfikatem firmy** albo wyjątek zatwierdzony przez IT — decyzja IT (bez zmian w kodzie).

## 8. Proces rzeczywisty end-to-end (okna + przeglądarka)

Okna sterowane przez ich domyślne akcje ułatwień dostępu (bez ruchu myszy i klawiatury), zrzuty z pikseli okna (`PrintWindow`). Ustawienia launchera (`launcher.ini`) tworzone tylko, gdy ich nie było, i usuwane po teście; skróty niezaznaczone; po teście brak wpisu w rejestrze, procesów i katalogów.

Pakiet testowy bramki 1: `ProjectFlowAI-Setup-x64.exe` **0.4.0-dev.gate1** z `012fc2d` (`dirty_sources: false`, niepodpisany), SHA-256 `2116b0a608b5f28a57e8d8ce7f9a85a4cfc8b896abb6754e5f5f7fc8aacf85f3`. To pakiet do oceny, nie wydanie.

| Przebieg | Kroki | Wynik |
|---|---|---|
| Nowa instalacja, 100% | kreator (w tym zbyt długa ścieżka) → „Uruchom teraz” → launcher → „Uruchom i skonfiguruj” → kod z okna → pierwsze uruchomienie i logowanie w przeglądarce → „Zatrzymaj” → okno odinstalowania | instalacja i start launchera 65 s; 1 launcher; port 8765; logowanie OK; odinstalowanie 58 s; program i wpis w rejestrze usunięte, dane zachowane, katalog testowy usunięty |
| Nowa instalacja, 125% | jw. | jw. (66 s, 58 s) |
| Aktualizacja 0.3.0-beta.2 → 0.4.0-dev.gate1, 150% | kreator aktualizacji → launcher 200% (działa) i 150% (zatrzymana) → okno odinstalowania (Anuluj) → okno wycofania → przywrócenie | aktualizacja OK, poprzednia wersja zachowana, 1 kopia PRE_UPGRADE, serwer 0.4.0-dev.gate1; Anuluj nie usuwa programu; wycofanie → 0.3.0-beta.2; sprzątanie bez pozostałości |
| `tests/test_windows_installer.py` (14), `test_windows_upgrade_previous.py` (2, w tym okno launchera), `test_windows_upgrade_candidate.py` (1, poprzedni kandydat 0.3.0-beta.2) | tryb cichy + launcher, aktualizacje z wycofaniem | **17 passed** (jeden przebieg 45 min 39 s razem z testem niżej) |
| `tests/test_windows_wizard_gui.py` | rzeczywiste okna: kreator → launcher → konfiguracja i logowanie z kodem odczytanym z okna → zatrzymanie → odinstalowanie | pierwsze dwa przebiegi: **failed** z powodu błędów testu, nie programu — (1) asercja oczekiwała 200 na `/`, a aplikacja poprawnie przekierowuje administratora bez projektów do `/admin` (303); (2) sterownik wywołany przez `powershell.exe -File` z argumentem `-` kończy się kodem 5 bez komunikatu. Po poprawce testu i sterownika (asercja sprawdza teraz przekierowanie i zalogowaną stronę `/admin`) na tym samym pakiecie: **1 passed** (3 min 4 s) |

Po wszystkich przebiegach: brak wpisu w rejestrze, brak `launcher.ini`, brak procesów ProjectFlow, brak katalogów testowych.

## 9. Znane ograniczenia i ryzyka

- Pakiet niepodpisany (§7) — decyzja IT.
- Skalowanie 125/150/200% emulowane (§6).
- Odinstalowanie uruchomione w chwili, gdy launcher dopiero startuje (pierwsze sekundy), nie zostało osobno przetestowane ani obsłużone.
- Test okien (`tests/test_windows_wizard_gui.py`) uruchamia się tylko lokalnie (`PF_INSTALLER_TESTS=1`, `PF_INSTALLER_GUI=1`) — wymaga pulpitu; nie działa w CI.
- Nazwa użytkownika Windows na zrzutach „przed” została zasłonięta (szary prostokąt); zrzuty „po” wykonano w katalogach testowych poza profilem użytkownika (`C:\Users\Public`).

## 10. Dalej — bramka 2

Mapa aplikacji i nowa architektura informacji, pierwszy przebieg w aplikacji, centrum integracji (Excel, Outlook/M365 bez `Mail.Send`), system wizualny, logowanie z wyborem konta DEMO, pulpity. Po bramce 2 — zatrzymanie rozbudowy wizualnej i podgląd do akceptacji kierunku przez PO.

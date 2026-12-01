# ProjectFlow AI — niezależny audyt techniczny

**30 listopada 2026 · Michał Gomółka, Product Owner · Engineering. Connected.**

**Audytowany commit** `5a241cb2bf1fa32bc77159b26acfa1c507947f84`, gałąź `feature/uat`. **Decyzja** GO dla lokalnych testów na danych syntetycznych, NO-GO dla pilotażu firmowego i produkcji. Najważniejsze blokery to widoczność danych działowych i treści arkuszy, kolejność aktywacji snapshotów oraz backup. Weryfikacja nadawcy dodatkowo blokuje pocztę live.

[Decyzja dla PO](EXECUTIVE_SUMMARY.md) · [Znaleziska i kryteria](FINDINGS.json) · [Kolejność prac](CLAUDE_TASKS.md)

## 1. Inwentaryzacja i zakres

- Drzewo przed audytem było czyste. Lokalnie była jedna gałąź. Origin zwrócił 30 gałęzi i 0 tagów. Lokalne śledzenie obejmowało te 30 referencji i symboliczny `origin/HEAD`. Główna gałąź pozostaje na `bf2d8f7`. `feature/uat` na originie i lokalnie wskazują ten sam HEAD. Najnowsze commity na tej ścieżce to `5a241cb` UAT, `48fd90c` DEMO-E, `b7b5a26` katalog LOCAL, `fe02eb5` Integration Center i `84ca451` Operations.
- `release/v0.1.0-alpha` to `09f991c`, przodek badanego HEAD o 12 commitów. Różnica obejmuje 86 plików oraz 7621 dodanych i 140 usuniętych wierszy. Starsze wydanie ma lokalne źródła, rdzeń, Workspace, reguły, zatwierdzenia, regułowy Copilot, podgląd poczty i Scheduler. HEAD dodaje AI Providers, żywe źródła, Graph Mail, Operations, Integration Center i scenariusze DEMO-E/UAT. W HEAD schematy to 10 dla danych i 17 dla Control. UI nadal identyfikuje aplikację jako `0.1.0-alpha`. Brak nowszego commitu na `feature/uat`, brak `release/v0.1.0-alpha.2` i brak opublikowanego wydania w odczycie `gh release list`. [Starszy baseline](https://github.com/Michael-projeCtSS/PROJECT_FLOW_AI/pull/20) · [Porównanie baseline i HEAD](https://github.com/Michael-projeCtSS/PROJECT_FLOW_AI/compare/09f991c...5a241cb)
- Repozytorium ma pełny klon, 48 osiągalnych commitów i jeden korzeń `77ef8ee`. `git fsck --full --no-reflogs` zakończył się kodem 0. Dane te opisują osiągalną historię i referencje widoczne w czasie audytu.
- Otwarte PR #1–#29, wszystkie ze stanem `CLEAN` z `gh pr list`. Jedyny draft w odczycie to #20, starsza gałąź wydania do `main`. #29 bazuje na `feature/demo-e`, jest otwarty i `MERGEABLE`. Dwa zielone przebiegi HEAD mają odpowiednio zdarzenia push i pull_request. W tym drugim Actions sprawdził tymczasowy merge `cccdbd4` do `48fd90c`. Oba logi potwierdziły 535 PASS i 6 SKIP. CI starszego baseline także ma zielony push i PR. [Otwarte PR](https://github.com/Michael-projeCtSS/PROJECT_FLOW_AI/pulls) · [PR #29](https://github.com/Michael-projeCtSS/PROJECT_FLOW_AI/pull/29) · [CI push](https://github.com/Michael-projeCtSS/PROJECT_FLOW_AI/actions/runs/46323322564) · [CI PR](https://github.com/Michael-projeCtSS/PROJECT_FLOW_AI/actions/runs/46323347747) · [CI baseline](https://github.com/Michael-projeCtSS/PROJECT_FLOW_AI/actions/runs/46247149258)
- Przejrzano README, STATUS, TASKS, VERIFY, UAT, obie dokumentacje SECURITY, CLAUDE, RELEASE_NOTES, ADR, instrukcję wydania oraz specyfikacje modułów i integracji. Wersjonowane `.claude/launch.json` i `.claude/settings.json` opisują start DEMO oraz granice dostępu i Git. Przejrzano również definicje dwóch lokalnych umiejętności Claude. Weryfikacja nie zależała od ich wyników. README, TASKS i starsze RELEASE_NOTES wymagają uzgodnienia z faktycznym drzewem (PF-011).
- Wykonano analizę kodu i ścieżek testowych na jednym SHA. Kopie robocze i środowiska DEMO/LOCAL były syntetyczne i odizolowane od katalogu operacyjnego. Nie uruchamiano procesów Claude, testów integracyjnych live, konsolidacji przez prawdziwy tenant, usług firmowych ani płatnego AI. Podczas renderowania Integration Center funkcja statusu aplikacji może sprawdzić obecność poświadczenia Graph przez standardowy magazyn procesu lub Windows. Audyt nie pobierał ręcznie wartości poświadczeń i nie utrwalał ich w wynikach. Śledzony kod aplikacji i konfiguracja Git pozostały bez zmian.

## 2. Testy i dowody

Python 3.12.10 z repozytoryjnego `.venv`, SQLite 3.49.1, Windows x64. `pip check` nie wykrył uszkodzonych zależności. Użyto osobnych katalogów w TEMP. Trzy bramki testów live usunięto ze środowiska procesu regresji, a dla pełnej regresji także opcjonalną ścieżkę zachowania UAT.

| Weryfikacja | Wynik |
|---|---|
| Windows, pełna regresja | **536 PASS, 5 SKIP**, exit 0, 154,78 s. |
| Linux, logi GitHub Actions | **535 PASS, 6 SKIP**. Push 176,36 s, PR 185,53 s. |
| Przebieg ukierunkowany | **80 PASS**, exit 0, 35,36 s. Control, hardening importów i zatwierdzeń, poczta, Operations i stabilizacja. |
| Generator i formularze UAT | **8 PASS**, exit 0, 4,41 s. `UAT.md` grupuje 22 kroki biznesowe pod tymi ścieżkami i wcześniejszą inspekcją ręczną. Audyt osobno wykonał wybrane ścieżki w Chrome. |
| Core CLI | `DRAFT_REVIEW`, `send_enabled=false`, exit 0. DEMO-C również exit 0. |
| DEMO-D import | 16 kroków, exit 0. Odtworzony raport równy repozytorium po ujednoliceniu zakończeń linii. |
| DEMO-D end-to-end | 16 kroków, exit 0, raport równy repozytorium. |
| Scheduler DEMO-D | 10 kroków, exit 0, raport równy repozytorium. |
| DEMO-E | 12 kroków oraz 8 przypadków negatywnych, exit 0, raport równy repozytorium. |
| Próby audytowe | Potwierdzenie rozbieżności ACL, reguł zaufania, opóźnionego importu, awarii i nieweryfikowalnej kopii, konfliktu zapisu SQLite i zachowania UI. Dowody przy odpowiednich znaleziskach. |

Pominięto pięć testów świadomie bramkowanych w `tests/live`: OpenAI, Anthropic, Ollama, SMB i SharePoint. Linux pominął też test Windows Credential Manager z syntetycznym nieistniejącym wpisem. W teście dowiązania gałąź Windows zależy od uprawnień tworzenia linku. Zielony test nie dowodzi zachowania pełnego zestawu typów reparse point.

Główne polecenia, po uruchomieniu z katalogu repozytorium i przygotowaniu zmiennej `$auditTemp` wskazującej izolowany katalog tymczasowy.

```powershell
git status --short --branch
git log -12 --decorate --oneline
git branch -avv
git ls-remote --heads --tags origin
git rev-parse --is-shallow-repository
git rev-list --all --count
git fsck --full --no-reflogs
git diff --shortstat origin/release/v0.1.0-alpha HEAD
git merge-base --is-ancestor origin/release/v0.1.0-alpha HEAD
gh pr list --state open --limit 100 --json number,headRefName,baseRefName,isDraft,mergeStateStatus,url
gh pr view 29 --json headRefOid,headRefName,baseRefName,state,mergeable,statusCheckRollup
gh run view 46323347747 --job 141536342975 --log
gh run view 46323322564 --job 141536259498 --log
gh run list --branch release/v0.1.0-alpha
gh release list --limit 5
.\.venv\Scripts\python.exe -VV
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -X warn_default_encoding -m pytest -q
.\.venv\Scripts\python.exe -X warn_default_encoding -m pytest -q tests/test_uat.py
.\.venv\Scripts\python.exe -X warn_default_encoding -m pytest -q tests/test_control.py tests/test_approvals_hardening.py tests/test_live_mail.py tests/test_operations.py tests/test_stabilisation.py tests/test_hardening.py
.\.venv\Scripts\python.exe -m project_flow --root fixtures --mail fixtures/mail/status_en.json --as-of 2026-11-28
.\.venv\Scripts\python.exe -m project_flow.demo --workdir "$auditTemp/demo-c-cli"
.\.venv\Scripts\python.exe -m project_flow.demo_d --report "$auditTemp/DEMO-D-scenariusz.md"
.\.venv\Scripts\python.exe -m project_flow.demo_e2e --report "$auditTemp/DEMO-D-end-to-end.md"
.\.venv\Scripts\python.exe -m project_flow.demo_scheduler --report "$auditTemp/DEMO-D-harmonogram.md"
.\.venv\Scripts\python.exe -m project_flow.demo_e --report "$auditTemp/DEMO-E-pilot.md"
```

Dla Chrome wykorzystano Playwright Core zainstalowany poza repozytorium. Uruchomiono `python -m project_flow.web --demo --port 18764` z roboczego katalogu TEMP i `python -m project_flow.web --local --home <izolowany-katalog>` dla UAT i odrębnego pierwszego uruchomienia. Porty LOCAL w syntetycznej konfiguracji to 18765 i 18766. Domyślny port był zajęty, więc wznowiono próbę na własnych portach. Próby syntetyczne i benchmark używały interpretera `.venv`, lokalnych baz i skryptów w TEMP. Polecenia prób w tej sesji uruchamiały `python <TEMP>/invariants.py`, `python <TEMP>/import-race.py`, `python <TEMP>/approved-edit.py`, `python <TEMP>/bench.py`, `python <TEMP>/bench-http.py`, `node <TEMP>/browser.cjs` i `node <TEMP>/browser-extra.cjs` w podkatalogu audytowym. Pierwsza próba własnego skryptu inwariantów potwierdziła obserwacje, ale końcowe sprzątanie na Windows wymagało zamknięcia uchwytu loggera. Powtórka zakończyła się kodem 0. Szczegółowy opis odtworzenia przypadków jest w odpowiednich wpisach listy znalezisk.

### Jakość testów

- Wartościowe są testy z dwoma niezależnymi połączeniami SQLite dla decyzji, test cofnięcia dostępu istniejącej sesji i odmowy dla niedozwolonych dowodów, historyczne migracje, awaria po zapisie efektu i przerwana zamiana katalogu przy restore. Większość sprawdza stan trwały i wynik domeny.
- Testy integracyjne Graph i AI podstawiają transport, co pozwala weryfikować kontrakt, błędy i brak połączeń. Nie rozstrzygają m.in. wiarygodnego pochodzenia nagłówków, faktycznych zakresów tenanta, wersji pakietów odpowiedzi ani rachunku dostawcy. Stosowana implementacja testowa syntetyzuje sukces wewnątrz adaptera.
- Część testów sprawdza treść odpowiedzi HTTP przy użyciu samego identyfikatora lub etykiety. Przykład `tests/test_uat.py:159` akceptuje samą obecność zadania montażu. W tej wersji Chrome potwierdził etykietę „Zagrożone”, ale obecna asercja nie wychwyciłaby błędnej gotowości. Statyczne testy zakazu importów i operacji wspierają przegląd braku wysyłki, a zakres uprawnień potwierdza przede wszystkim test zachowania i sam adapter.
- Priorytet brakujących regresji to macierz ACL per rekord i pole, biznesowy porządek wyników współbieżnych odczytów, tworzona kopia podczas zmiany pliku, odporność restore na wyścig startu, kursory wielostronicowe i browser smoke na Windows. Żaden wynik offline nie zastępuje testu granic dopuszczonej integracji.

## 3. Architektura i model danych

Repozytorium jest modularnym monolitem. `core` i `contract` walidują dane wejściowe. `store` wersjonuje fakty, encje, aktywacje, zdarzenia i decyzje. `workflow` wyprowadza zależności, przekazania i gotowość. `control` i baza autoryzacji utrzymują role, rejestr, konfigurację, sprawy i stan harmonogramu. Adaptery źródeł i dostawców leżą za rozpoznawalnymi granicami. FastAPI i Jinja renderują lokalny panel. SQLite obsługuje obie bazy tego samego procesu.

`model.project_state()` jest główną projekcją wewnętrzną. Łączy dostępne źródła według priorytetu, opisuje konflikt i proweniencję, nakłada decyzje zgodne z cyklem i oblicza stan. Czytają ją m.in. raporty wewnętrzne, większość panelu, silnik zatwierdzeń, Copilot i reguły. `connect.project_state` i `consolidated_state` delegują do modelu. Rozdzielenie trwałego zapisu od pochodnej daje odtwarzalność i ułatwia testowanie.

Założenie o wyłącznym źródle stanu wymaga uściślenia:

1. Raport zewnętrzny i starszy CLI używają odrębnej projekcji zatwierdzonych pól z głównego skoroszytu. Dzienna walidacja dla odbiorcy zewnętrznego ma bardziej restrykcyjny kontrakt świeżości. To uzasadniona brama publikacji. Wspólne pojęcia źródła i znacznika czasu powinny zostać jawnie powiązane z modelem.
2. Karty ponownie czytają surowe rekordy dla relacji, nawet gdy inny widok używa wartości zwycięskiej po konsolidacji. Karta i asystent mogą inaczej potraktować jeden klucz. Filtr karty stosuje zakres działu do kompletnego obiektu zamiast osobnych relacji i pól (PF-006).
3. Różnicowanie samego źródła i wykrywanie różnic w modelu skonsolidowanym służą różnym zdarzeniom. `store._after_activation` i `connect.detect_consolidated` wymagają jednak wspólnego kontraktu kolejności i przypadku `PARTIAL`. Blokada SQLite serializuje zapis, a dopiero logika domenowa musi zapewnić porządek obserwacji (PF-004).
4. `acl` centralizuje zasady licznych modułów, ale HTTP używa też własnych filtrów dla raportów, powiadomień, historii i kart. Znaleziono konkretną rozbieżność dla materiałów i treści źródeł. Przy kolejnych zmianach należy testować regułę na granicach serializacji oraz z kontekstem innego działu (PF-001, PF-002, PF-006).

Podział na dwie bazy ma zaletę izolowania danych biznesowych od tożsamości i konfiguracji. Kosztem są sagi importu, efektów zatwierdzeń i kopii. Sagi zapewniają retry i rekoncyliację w sprawdzonych punktach przerwania. Nie zabezpieczają automatycznie równoczesnych odczytów ani spójności żywych plików backupu. Granice błędów są przeważnie jawne (stany niedostępności, konflikty, odroczone pobranie, oczekujący skutek). Administrator powinien widzieć status trwającej pracy i sposób bezpiecznego ponowienia szczególnie dla importu i kopii.

SQLite jest odpowiedni do testów z jednym katalogiem LOCAL i niewielką liczbą autorów zapisu. Obecny pomiar wskazuje najpierw profilowanie ponownych konsolidacji i blokującego I/O. Zmiana silnika bazy dopiero po rzetelnym pomiarze współbieżności i wymaganiach hostowania. Brak uzasadnienia dla wymiany frameworka, rozproszonego schedulera lub przebudowy całej architektury w następnym sprincie.

## 4. Ocena modułów

| Moduł | Stan sprawdzony i ograniczenie |
|---|---|
| 1. Core | Offline czyta Tasks, rozpoznaje projekt oraz dopuszczonego nadawcę i składa szkic z publicznych pól. Parser odrzuca formuły, błędne wiersze i aktywne części pakietu. Weryfikacja na danych i datach syntetycznych. |
| 2. Storage i snapshoty | Działają migracje, deduplikacja pliku/mapowania, aktywacje, trwałe dowody i historia. Potwierdzono ryzyko późnego wyniku w dwóch połączeniach (PF-004). |
| 3. Workflow | Terminy, zależności, gotowość, przekazania, odrzucenia i rejestr zmian z arkusza działają. Zależności i stan gotowości zależą od wiarygodności danych wejściowych i spójnej kolejności odczytów. |
| 4. Information Flow | Widok diagramu i API oparte o dane, filtry i zoom. Dystrybucja do ról tworzy wewnętrzne pozycje. Powiadomienia są rejestrowane lokalnie. |
| 5. Workspace | Dashboard, lista, Kanban, terminy, historia, dokumenty, wyszukiwanie i karty renderują się. Kanban służy przeglądaniu. Excel pozostaje miejscem zmiany danych. Pulpit zakupów i karty wymagają ujednolicenia ACL. |
| 6. Control | Użytkownicy, działy, role, cykl życia projektu, audyt, zmiana i reset hasła działają. Uprawnienia są odczytywane na bieżąco. Podgląd Connect może ujawnić dane administratorowi bez przypisania do projektu (PF-002). |
| 7. Connect | Wieloźródłowy import XLSX, mapowania, szablony i relacje są implementacją trwałą. Zmiana mapowania dla tych samych bajtów daje nowy snapshot. Saga ma testy wznowienia, wąski ekran przepełnia się (PF-009). |
| 8. Analytics | Raporty dzienne, działowe, tygodniowe, analityczne i publiczne oraz eksport działają offline. Publiczny raport opiera się na zatwierdzonych polach głównego pliku. Brak dowodu uzgodnionego SLA jakości danych w prawdziwym projekcie. |
| 9. Approvals | Sprawy, wersje, binding, decyzje i odzyskanie skutku. Wersja i jej dane są powiązane z akceptacją. Nowe dane wymagają ponownej oceny. Przekazanie po zmianie rewizji dostaje nowy cykl. |
| 10. Automate | Edytor i symulator oraz faktyczne wewnętrzne wykonanie aktywowanej reguły z limitem, deduplikacją i kill switchem. Brak zewnętrznych akcji w domyślnym kontrakcie. |
| 11. Scheduler | Harmonogram Europe/Warsaw, dzierżawy, fencing, retry i restart sprawdzone w demonstracji i testach. Limit czasu jest kooperacyjny. Wykonywana jednostka I/O może skończyć się już po anulowaniu. |
| 12. Copilot | Deterministyczne odpowiedzi, zakres dowodów, ograniczona nawigacja, historia i fallback. W Chrome odpowiedział z dowodami. Model językowy badany makietą. Jakość inferencji w realnym środowisku niezweryfikowana. |
| 13. AI Providers | Adaptery OpenAI, Anthropic i Ollama istnieją. Budżet, rezerwacje, walidacja kontraktu i rotacja poświadczeń mają testy. Rzeczywiste wywołania i koszty nie zostały uruchomione. |
| 14. Live Excel Sources | Lokalne monitorowane XLSX, weryfikacja struktury, odroczenia, rejestrowanie błędu na źródle i brak podmieniania prawidłowego snapshotu uszkodzonym. Semantyka dat biznesowych do uzgodnienia (PF-013). |
| 15. SharePoint i foldery sieciowe | Foldery i read-only Graph mają adaptery. Makiety sprawdziły dostęp, redirect, limit bajtów, eTag i QuickXorHash, lokalne próby plikowe sprawdziły politykę folderu. Brak SMB/UNC i tenantowego testu negatywnego izolacji. |
| 16. Mail Center | Dostawca syntetyczny, przypisanie, ręczna weryfikacja, szkic, akceptacja i retencja działają lokalnie. Delta Graph istnieje i ma testy transportu. Wymagane domknięcie pochodzenia weryfikacji nadawcy i wznawiania stron (PF-003, PF-010). |
| 17. Operations | Kreator, trwałe LOCAL, kopie, diagnostyka, retencja i journal restore. Otwieranie i konfiguracja lokalna sprawdzone w Chrome. Ryzyka łączenia kopii z żywym plikiem i startu/restore (PF-005, PF-007, PF-012). |
| 18. Integration Center | Czyta status źródeł z ich modułów, odróżnia źródło syntetyczne i poświadczenie od potwierdzonego odczytu. Działają odnośniki do konfiguracji i stan akcji rolą. Prawdziwy status live niezweryfikowany. |
| 19. DEMO-D | Zmiana ETA i rewizji, błąd pojedynczego źródła, odzyskanie oraz brak duplikatu przy ponownym imporcie. End-to-end pokazuje też potwierdzenie i unieważniony szkic. |
| 20. DEMO-E | Trwały LOCAL, workflow i awarie przechodzą z symulatorami Graph i AI. Nie weryfikuje tenanta ani rozliczeń modelu. |
| 21. UAT | Syntetyczny zakład ZK-L3, siedem ról, siedem skoroszytów i trzy relacje. Osiem testów HTTP z CSRF oraz wybrane kroki w Chrome. Asercje części wymagań wymagają wzmocnienia (PF-011). |

## 5. Bezpieczeństwo

| Obszar | Mechanizmy i wynik oceny |
|---|---|
| Logowanie, administrator, sesja | scrypt, losowy token z hashem w bazie, TTL, HttpOnly, SameSite Strict, ogranicznik prób, hasło tymczasowe i wymuszona zmiana. Reset oraz dezaktywacja kończą sesje. LOCAL HTTP na loopback jest granicą wdrożenia. Zewnętrzny hosting, TLS i odporność limitera przy wielu procesach są poza zweryfikowanym zakresem. |
| Cofnięcie dostępu i izolacja projektów | Testy aktywnej sesji Control, spraw, historii Copilota i poczty odczytują bieżące role. Potwierdzono odmowy adminowi na ekranie projektu i kierownikowi na ekranach admin. Cofnięcie działa od następnego sprawdzenia i nie odwołuje bajtów już dostarczonych w odpowiedzi. Nie przeprowadzono osobnego pomiaru requestu będącego w trakcie zmiany roli. |
| Zakres działu i poufność administratora | Wspólna ACL działa m.in. dla dokumentów i dowodów. Materiały na pulpicie zakupów wychodzą poza jej decyzję. Administrator bez roli dostaje metadane operacyjne i ma dostęp do zawartości monitorowanego skoroszytu przez podgląd. Niezależne zatwierdzanie samonadania roli nie jest zapewnione (PF-001, PF-002, PF-006). |
| CSRF / XSS | Formularze modyfikujące stan chronione tokenem, konfiguracja startowa jednorazowym kodem, limit rozmiaru ciała, zaufany Host, brak cache dla treści, CSP, wysyłka plain text, autoescape Jinja. Testy sesji, CSRF, Host i escapingu sprawdzone w regresji. Brak pełnego fuzzingu wszystkich pól i dróg do DOM. |
| SQL injection | Przejrzane odczyty i zapisy parametrów przechodzą przez bindy SQLite. Składane fragmenty dotyczą stałych list nazw lub zaufanych gałęzi zapytań. W badanych ścieżkach brak potwierdzonej iniekcji. |
| Path traversal, dowiązania, junctions | Identyfikatory i ścieżki źródeł walidowane, zatwierdzone korzenie, `resolve` i sprawdzanie właściwego katalogu oraz zakazy wybranych lokalizacji. Testy odrzucenia ucieczki i dowiązań częściowo zależą od Windows. Pozostaje sprawdzenie wymiany ścieżki podczas odczytu oraz junctions na NTFS/SMB. Archive restore sprawdza nazwy i skróty. Potrzebne limity rozpakowania (PF-012). |
| Import XLSX i ZIP | Próg pliku 5 MiB i 30 MiB deklarowanej zawartości, walidacja opakowania OPC, odrzucenie aktywnych i zewnętrznych części, `openpyxl` read-only i rygor nagłówków. Syntetyczne złe dane odrzucane. Kopie ZIP mają inny kod i potrzebują niezależnego budżetu. |
| SSRF i Graph | Stałe hosty, Ollama na loopback, adaptery bez domyślnego proxy, kontrola łącza Graph i kontrolowany redirect pliku do SharePoint bez przekazania bearera. Zakres Sites.Selected i ograniczenie skrzynki zależą od konfiguracji IT. Brak sprawdzenia na prawdziwym tenancie oraz rzeczywistym udziale. |
| Sekrety i logowanie danych | Przeznaczone miejsce na poświadczenia to środowisko procesu lub Windows Credential Manager. Logi i UI celowo opisują źródło i status, maskują błędy dostawców. Backup zawiera dane i hashe kont, a przechowywanie wymaga kontroli katalogu i szyfrowanego nośnika. Kod statusu Graph sprawdza magazyn nawet przy niepełnej konfiguracji. Inspekcja dotyczyła kodu i danych syntetycznych. |
| Uwierzytelnienie nadawcy i poufność maila | Allowlista nadawców jest oddzielna od stanu uwierzytelnienia. Pobranie tekstu, retencja, brak pobierania załączników i ACL ról. Parser może błędnie oznaczyć niepełny wynik jako VERIFIED. Przed live ustalić źródło wiarygodnych nagłówków i poprawić klasyfikację (PF-003). |
| Szkic po zatwierdzeniu | Wersja jest niezmienna, a hash obejmuje treść, odbiorców i dowody oraz inne zależności ze sprawy. Silnik nie ma przejścia EDIT dla APPROVED. Zmiana dowodów w DEMO-D E2E unieważniła akceptację. Edycja tworzy nową wersję po dozwolonym przejściu i kieruje ją ponownie do zatwierdzenia. |
| Wysyłka poczty | Aktualne adaptery nie mają metody wysłania, kod nie udostępnia jej przez API ani automatykę. Dostęp Graph służy do odczytu. CLI dał `send_enabled=false`, a rzeczywisty Chrome w LOCAL pokazał „nie wysłano” dla zatwierdzonego szkicu i brak przycisku wysyłki. Uprawnienie rzeczywistej aplikacji Graph nie było podłączone. |
| Prompt injection i dane przekazywane AI | Kontekst z ACL i allowlistą pól, odrębny limit klas projektu i `AI_EXTERNAL`, domyślnie zewnętrzna klasa NONE, kontrola dowodów, dozwolone akcje nawigacji i deterministyczne szkice. Filtrowanie wolnego tekstu ma charakter heurystyczny. Przy dopuszczeniu wyższej klasy cel testów obejmuje nazwy własne i poufność bez wzorców kontaktowych. |
| Budżet i autoryzacja AI | Atomowa rezerwacja, limity per użytkownik/globalne, polityka tokenów i opcjonalna taryfa. Testy współbieżnych rezerwacji, retry i niepewnego wyniku. Zgoda w aplikacji i autoryzacja skutku są domenowe. Model nie może zatwierdzać, wykonywać poleceń ani komunikować się z PLC. Kwoty i billing live pozostają poza audytem. |
| Scheduler, integralność, backup/restore | Wewnętrzne efekty są deduplikowane, lease chroni zapis statusu przebiegu, anulowanie jest kooperacyjne. Testy odtworzyły przerwane restore. Luki ordering, pliki kopiowane w trakcie zmian i blokada home wymagają pracy przed pilotażem. |

## 6. Integralność biznesowa

| Przypadek | Wynik i dowód |
|---|---|
| Ten sam Excel, inne mapowanie tego samego pliku | Idempotencja bez fałszywych zdarzeń w DEMO-D. Zmienione mapowanie tworzy nową identyfikację snapshotu w `test_same_file_with_changed_mapping_is_a_new_snapshot`. |
| Skoroszyt uszkodzony, struktura zmieniona | Testy Connect / Live Sources odrzucają niepoprawny ZIP, niepasujące kolumny i błędne wiersze. Wymagają ponownego mapowania lub kończą fail-closed. |
| Utrata i powrót źródła, dane nieaktualne | Błąd I/O w DEMO-D izolowany od innych odczytów i pojedyncze zdarzenia niedostępności oraz powrotu. Test `test_source_failure_and_recovery_create_no_false_readiness_events` oraz testy stale potwierdzają brak prezentowania starego snapshotu jako aktualnego po wykryciu awarii. Czas kontroli i aktualizacja rekordu pozostają dwiema miarami (PF-013). |
| Konflikt między źródłami | Testy priorytetu i kompletności potwierdzają regułę primary i jawne źródło wygrywające. Karty używają relacji przy odrębnej projekcji (PF-006). |
| Zmiana ETA | DEMO-D pokazuje `MATERIAL_ETA_CHANGED` i jedno `TASK_READINESS_CHANGED`, a w Chrome w UAT zmiana dostawy faktycznie daje zadanie „Zagrożone”. |
| B→C→B, inny odbiorca, odrzucenie i ponowne przekazanie | Testy `test_b_c_b_starts_new_cycles_and_never_restores_an_earlier_receipt`, `test_acceptance_bound_to_sender_receiver_deliverable_and_revision` i `test_rejection_is_a_business_decision_with_reason_and_rehandover` przechodzą. Celowa sekwencja kolejnych rewizji różni się od przywrócenia stanu przez spóźniony transport. |
| Zmiana danych po decyzji i równoczesna akceptacja | Odtworzone unieważnienie szkicu i nowa wersja w DEMO-D E2E. Na niezależnej kopii zatwierdzonej sprawy ZK-L3 silnik odrzucił EDIT, a stan APPROVED, wersja 1, propozycja i binding pozostały identyczne. Test dwóch decydentów potwierdził jeden skuteczny zapis. Test przerwania efektu rejestruje stan oczekujący i odzyskanie po restarcie. |
| Wyścig odczytów | Dwa połączenia i dwie realne syntetyczne wersje. Po podstawowym terminie 01.12 nowsza obserwacja dała 08.12, spóźniona starsza 05.12. Obie zapisane jako NEW, 05.12 aktywne i dwa rekordy zmiany terminu, chociaż druga zmiana nie była nowym odczytem źródła (PF-004). |
| Awaria importu i restart | Testy sagi dla nieudanego zapisu pliku/danych oraz przerwania przed finalizacją. Powrót tokena lub finalizacja po wznowieniu, bez zadeklarowania sukcesu po nieudanej próbie. |
| Awaria automatyzacji / Scheduler | DEMO-E odtwarza porzucony przebieg, a test awarii po efekcie sprawdza retry logicznego uruchomienia bez duplikatu. Testy dzierżaw korzystają z kontrolowanego zegara, makiet i izolowanej bazy. |
| Awaria backupu | Wstrzyknięta awaria zapisu zachowała wcześniejszą sprawdzoną kopię. Został nieopublikowany plik .part. Niezależna zmiana zawartości między skrótem a pakowaniem pozostawiła finalny plik z niespójnym manifestem (PF-005). |
| Przerwane odtwarzanie | DEMO-E i `tests/test_operations.py` odtwarzają operację journalem i weryfikują unieważnienie sesji. Nie wykonano testu odcięcia zasilania. Wspólna blokada start–restore wymaga potwierdzenia międzyprocesowego (PF-007). |

## 7. UI i UX

Chrome 158.0.8127.37, tryb headless z rzeczywistym silnikiem przeglądarki, szerokości 1440 i 390 px. Zbadano kliknięcia i nawigację oraz odczytano zrzuty wizualne. Żądania przeglądarki ograniczono do lokalnych stron testowych.

- **Logowanie i start LOCAL** — formularz działa w DEMO i LOCAL. Na czystym LOCAL ekran `/setup` otworzył się po wejściu, zarejestrował administratora przez formularz, przekierował na logowanie, a powrót do kreatora dał 403. Widok miał szerokość 390 px. Sam admin po zalogowaniu trafia na ustawienia, co utrudnia odkrycie pierwszego kroku konfiguracji projektu, choć nawigacja admina jest dostępna.
- **Workspace** — zalogowano kierownika i administratora w obu trybach. Dashboard, Projekty, Moje zadania, dokumentacja, raporty i historia zwróciły właściwe widoki. Działa przełączenie Kanban / Terminy, kliknięcie karty i otwarcie panelu szczegółów, zoom przepływu i zmiana jasny→ciemny zachowana po odświeżeniu. W badanych widokach brak zarejestrowanych błędów wykonania JavaScript. Przepływ wiąże linki i terminy z danymi projektu.
- **Sprawy, Copilot, Mail Center** — centrum decyzji działa jako kolejka. Wysłanie pytania przez formularz Copilota pokazało źródła. Mail Center pokazał stan zatwierdzonego szkicu dla klienta bez wysyłki. Sprawdzenie zakresów HTTP potwierdziło odmowę kierownikowi dla admin oraz adminowi dla pulpitu i poczty bez właściwej roli.
- **Karty** — montaż widział zadanie ZK-AS-01 jako zagrożone. Rozruch widział T-FAT-01, T-SAT-01 i ZM-001 na kartach. Dostępność tych danych zależy od konfiguracji relacji, co ma wartość w kontekście urządzenia i ogranicza odkrywanie pełnej listy protokołów.
- **Administracja, Operations i import** — sprawdzono panel, projekty, użytkowników, źródła, audyt, Scheduler, Integration Center i Operations. Krok 3 importu rozszerzył stronę do 505 px w viewportcie 390 px. Przycisk ze ścieżką blokuje pełną widoczność własnego tekstu. Kliknięcie monitorowanego pliku i wybór arkusza doprowadziły do podglądu, potwierdzając także PF-002.
- **Ocena ergonomii** — czytelna hierarchia ryzyk, skróty do istotnych ekranów i zachowanie motywu ułatwiają pracę. Ustawianie projektu, wielu mapowań i ról wciąż wymaga znacznej uwagi. Osobny przegląd dostępności, fizycznego telefonu, innych przeglądarek oraz wszystkich 22 opublikowanych kroków biznesowych nie wchodził do tego przebiegu Chrome. Pełna ścieżka importu i nadawanie ról były wykonywane automatycznie w UAT HTTP.

## 8. Wydajność i współbieżność

Jedna lokalna maszyna Windows z Ryzen 7 9850X3D, 8 rdzeni / 16 wątków, około 31,1 GiB RAM. Wygenerowano poprawne XLSX i importowano normalnym wejściem do aplikacji. Zmierzono główny import z walidacją i zapisem, medianę 3 odczytów projekcji, jedną budowę i render raportu HTML oraz medianę 3 żądań z autoryzowaną sesją dla roli kierownika. Etap generowania XLSX wyłączono z czasu importu. SQL to liczba poleceń z callbacka śledzenia w tej samej sesji, osobno dla projekcji i raportu. Pamięć to working set procesu, z lokalnymi klientami i już uruchomionym Pythonem. MiB dla pojedynczych plików po zamknięciu połączeń.

| Projekty i dane | Import główny | Projekcja / SQL | Raport / SQL | Pulpit TestClient | Dane / Control | Working set / maks. dotychczas |
|---|---:|---:|---:|---:|---:|---:|
| 1 × 100 zadań | 12,7 ms | 1,1 ms / 9 | 1,9 ms / 13 | 16,2 ms | 0,242 / 0,324 MiB | 67,5 / 82,6 MiB |
| 1 × 1000 zadań | 82,8 ms | 7,5 ms / 9 | 9,5 ms / 13 | 35,5 ms | 0,867 / 0,324 MiB | 72,8 / 87,5 MiB |
| 1 × 10 000 zadań | 697,8 ms | 82,4 ms / 9 | 90,8 ms / 13 | 294,2 ms | 7,285 / 0,324 MiB | 116,4 / 127,3 MiB |
| 4 × 1000 zadań, 3 dodatkowe źródła z 10 000 rekordów w PF-01 | 77,2–103,5 ms / projekt | 48,5 ms / 27 | 52,6 ms / 31 | 163,9 ms | 7,426 / 0,344 MiB | 130,4 / 180,3 MiB |

- Źródła dodatkowe 4000, 3000 i 3000 wierszy. Podgląd 110,6 / 73,6 / 71,3 ms, zatwierdzenie z zapisaniem snapshotu 183,8 / 151,2 / 151,0 ms. Wszystkie przyjęte jako NEW.
- Cztery równoczesne sesje w zestawie czterech projektów, jeden pulpit PF-01. TestClient zwrócił cztery HTTP 200 po 5,48–5,52 s. Niezależny przebieg po HTTP przez jeden proces Uvicorn na 127.0.0.1 dał dla jednej sesji 166,6–195,8 ms i łącznie 8 × 200 z dwóch czteroelementowych fal po 4,87–5,19 s. Wynik wskazuje koszt równoległego odczytu w tym środowisku. Pomiar nie izoluje jeszcze czasu GIL, dysku, SQL i renderowania.
- Dwa równoczesne reimporty dwóch projektów ukończyły się jako UNCHANGED po 78,6 i 115,2 ms bez timeoutu. Osobny kontrolowany eksperyment z utrzymanym `BEGIN IMMEDIATE` i krótkim limitem 0,8 s dał `SQLITE_BUSY` po 933,5 ms w drugim połączeniu. To pomiar celowo wymuszonej blokady. Test spóźnionego odczytu pokazuje odrębną lukę logiki kolejności mimo serializacji zapisów.
- Ograniczenia pomiaru obejmują pojedynczą maszynę, krótki przebieg, aktywny tylko jeden proces serwera i uproszczone dane. Nie zmierzono długiej historii kontroli ani ruchu podczas działania realnych konektorów, backupu, dużych kart z relacjami czy masowego odtwarzania. Model ładuje wszystkie kontrole dla źródła w ustalonym momencie. Karty kolejno przeszukują rekordy w relacjach. Te ścieżki są kandydatami do profilowania przy historii większej niż w audycie (PF-008).

## 9. Ocena dla biura automatyki przemysłowej

| Rola | Wartość i koszt pracy |
|---|---|
| Kierownik projektu | Raporty i wspólny widok terminów skracają ręczne zbieranie statusu. Powinien rozumieć świeżość, pochodzenie i przyczynę blokady. Ocena szkicu klienta pozostaje zadaniem kierownika. |
| Automatyk | Widoczność gotowości, rewizji i odbiorów upraszcza start zadania. Arkusz I/O i narzędzie inżynierskie pozostają miejscem aktualizacji, więc relacje i identyfikatory muszą być stabilne. |
| Elektryk | Potwierdzenia przekazań i widoczność rewizji zmniejszają ręczne przypominanie. Wprowadzenie decyzji i odrzucenia wymaga spójnego procesu z istniejącym rejestrem dokumentacji. |
| AKPiA | Karta urządzenia scala przydatne powiązania z listą I/O, testami i dokumentacją. Największym kosztem jest uzgodnienie kluczy i mapowania między arkuszami. |
| Zaopatrzenie | Efekt przesunięcia ETA trafia do montażu bez ręcznej kompilacji raportu. Zakres materiałów i jego role wymagają poprawki przed danymi firmowymi. |
| Monter | Wąski widok gotowości i dokumentacji pomaga przygotować kolejność prac. Czytelność zależy od kompletności reakcji na zmianę dostawy i obsługi telefonu. |
| Rozruch | FAT/SAT i zmiany są dostępne przez urządzenia. Lista odbiorów do filtracji po stanie i terminie byłaby łatwiejsza do przeglądu całej instalacji. |
| Administrator IT | Polityka, dzienniki, statusy i diagnostyka ograniczają zgadywanie. Tworzenie kont, mapowanie oraz zabezpieczenie kopii to realna praca. Potrzebne rozdzielenie zarządzania konfiguracją od uprawnienia do treści. |

Pierwszy krok dla FAT/SAT to widok listy istniejących rekordów i ich dowodów, z filtracją po instalacji, terminie, urządzeniu, wyniku i wymaganych poprawkach. Dedykowany moduł zasadny po potwierdzeniu potrzeby przebiegów ponownego testu, protokołu, podpisów i odpowiedzialności. Dla rejestru zmian najpierw widok powiązań i śladu decyzji z istniejącymi kluczami. Utrzymywanie dwóch ręcznie edytowanych rejestrów podwyższyłoby koszt uzgadniania.

## 10. Znaleziska i gotowość

**13 wpisów.** 5 HIGH, 7 MEDIUM, 1 LOW. 6 potwierdzonych testem, 6 potwierdzonych analizą i 1 hipoteza dotycząca oczekiwań wobec świeżości biznesowej. Nie stwierdzono CRITICAL w zbadanym zakresie. Wysokie ryzyka wymagają zamknięcia lub decyzji o wyłączeniu odpowiedniej funkcji pilotażowej. W przypadku rdzenia dotyczącego ról, aktualnego snapshotu i kopii wyłączenie funkcji odbiera zasadniczą wartość pilota. [Znaleziska](FINDINGS.json)

| Decyzja | Warunek |
|---|---|
| **GO — lokalne testy** | DEMO lub odizolowany LOCAL na danych syntetycznych, z domyślnym trybem offline. |
| **NO-GO — pilotaż firmowy** | Zamknąć PF-001, PF-002, PF-004 i PF-005, sprawdzić scenariusze odbioru i odtworzenia na wskazanym kandydacie. Jeżeli zakres ma pocztę live, zamknąć także PF-003 i potwierdzić granice skrzynki z IT. Zmierzyć wydajność podczas typowej pracy pilota. |
| **NO-GO — produkcja** | Oprócz warunków pilotażu brak udokumentowanej walidacji rzeczywistych integracji oraz zatwierdzonego modelu hostowania, ochrony kopii i niezależności ról. Tryb PRODUCTION jest blokowany przez konfigurację Operations. |

Proponowana kolejność sprintu to izolacja treści i ról, porządek importów, publikacja sprawdzonych kopii, wiarygodność nadawcy i ponowna bramka wydania. Pomiary, checklistę dowodów i scenariusze odświeżania uzgodnić dla jednego projektu shadow mode po zamknięciu blokerów. Zadania opisują kryteria akceptacji i zależności bez potrzeby przebudowy aplikacji. [Zadania](CLAUDE_TASKS.md)

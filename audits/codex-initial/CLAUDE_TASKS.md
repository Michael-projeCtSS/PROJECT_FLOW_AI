# Zadania dla Claude Code

Audyt dotyczy `5a241cb2bf1fa32bc77159b26acfa1c507947f84`. Każdy identyfikator odpowiada osobnemu zadaniu. Pole `status` i kryteria w [FINDINGS.json](FINDINGS.json) stanowią część kontraktu przy przekazaniu. Kolejność wewnątrz tej samej grupy priorytetu wynika z wpływu na pilotaż. Poniższy zakres zakłada testy offline na danych syntetycznych.

## CT-01 — Domknąć widoczność danych w widokach działowych

- **Priorytet** — HIGH
- **Znaleziska** — PF-001, PF-006
- **Problem** — Pulpit zakupów pomija wspólną regułę materiałów. Karty filtrują całe karty, a polityka wspólna filtruje pojedyncze rekordy.
- **Wynik** — Każdy ekran respektuje uzgodniony zakres roli i jawne wyjątki dla widoczności rekordów powiązanych.
- **Zakres** — `acl.py`, builder materiałów i kart, szablony, źródłowa projekcja danych kart. Zachować potrzebne informacje o sygnałach I/O i FAT/SAT przy ograniczonym zestawie pól.
- **Akceptacja** — Materiały i dane powiązanych zadań z obcego zakresu nie pojawiają się w HTML ani payloadach. Na kartach proweniencja i wynik priorytetu źródeł są jednoznaczne. Kierownik ma dostęp do pełnej projekcji. Odebranie roli działa przy następnym żądaniu.
- **Testy** — Test kontraktu ACL na dwóch projektach i działach, test widoku zakupów, relacje o różnych poziomach jawności, konflikt źródeł, powtórzenie `tests/test_uat.py`.
- **Zależności** — Dla kart Product Owner wskazuje pola potrzebne działom współpracującym. Poprawkę pulpitu można dostarczyć niezależnie.

## CT-02 — Oddzielić administrację techniczną od obsługi treści źródeł

- **Priorytet** — HIGH
- **Znaleziska** — PF-002
- **Problem** — Konto administracyjne bez roli projektu może obejrzeć komórki w podglądzie i przydzielić sobie dostęp.
- **Wynik** — Konfiguracja techniczna pozostaje dostępna administratorowi. Odczyt i zatwierdzanie danych są dostępne tylko osobie wyznaczonej dla projektu.
- **Zakres** — Dostęp do podglądu, wyboru danych, walidacji i finalizacji importu. Przejrzeć identyfikatory i próbki w komunikatach. Zaprojektować przydział ról własnemu kontu oraz kontrolowany dostęp awaryjny.
- **Akceptacja** — Sam `ADMIN` nie otrzymuje komórek ani próbek, także po wznowieniu kreatora. Operator danych kończy mapowanie. Zmiana uprawnień po podglądzie wyklucza późniejsze zatwierdzenie. Działania delegowane mają audyt.
- **Testy** — Oddzielne sesje administratora, operatora dwóch projektów i użytkownika po cofnięciu dostępu. Kontrola podglądu, błędów i trwałych efektów. Test przeglądarkowy pełnego kreatora.
- **Zależności** — Decyzja PO o modelu delegacji i właścicielu decyzji awaryjnej. Użyć kontraktu ról z CT-01 tam, gdzie jest wspólny.

## CT-03 — Zapisywać wyniki odczytu źródła w poprawnej kolejności

- **Priorytet** — HIGH
- **Znaleziska** — PF-004
- **Problem** — Starszy odczyt utrwalony później może aktywować starszy stan i wygenerować zdarzenia.
- **Wynik** — Aktualny snapshot, stan błędu, zdarzenia i decyzje odnoszą się do monotonicznej sekwencji obserwacji konkretnego źródła.
- **Zakres** — Import główny i dodatkowy, nieudane odczyty, odświeżanie ręczne i Scheduler, następstwa dla konsolidacji i sagi mapowania.
- **Akceptacja** — Opóźniony wynik nie wpływa na aktywny stan, gotowość ani akceptacje. Powtórny ten sam plik pozostaje idempotentny. Rzeczywisty powrót B→C→B rejestruje nową aktywację i wymaga nowej decyzji.
- **Testy** — Dwa realne połączenia SQLite i bariery dla par sukces–sukces i sukces–błąd, próby w obu kierunkach, ponowienie po przerwaniu, dotychczasowe testy wersji i wysyłki wewnętrznych zdarzeń.
- **Zależności** — Brak. Jeżeli będzie migracja, przetestować wszystkie wspierane wersje wejściowe.

## CT-04 — Publikować wyłącznie sprawdzone kopie

- **Priorytet** — HIGH
- **Znaleziska** — PF-005
- **Problem** — Zawartość pliku projektu może zmienić się między obliczeniem skrótu a pakowaniem.
- **Wynik** — Backup jest odtwarzalny na końcu operacji, a awaria zostawia ostatnią poprawną kopię.
- **Zakres** — Stabilizacja wersji kopiowanych plików, skróty rzeczywistych elementów ZIP, weryfikacja przed publikacją, sprzątanie i retencja.
- **Akceptacja** — Zmiana lub utrata pliku w trakcie pracy daje spójny komplet albo czytelny błąd. Weryfikacja opublikowanego backupu natychmiast przechodzi. Retencja nie usuwa ostatniej sprawdzonej kopii.
- **Testy** — Kontrolowana zmiana pliku, wyjątek przy pakowaniu, weryfikacji i publikacji, współbieżne tworzenie kopii, odtworzenie i retencja na Windows.
- **Zależności** — Brak. CT-06 rozszerza gwarancje cyklu życia katalogu i weryfikacji.

## CT-05 — Zweryfikować pochodzenie danych o uwierzytelnieniu nadawcy

- **Priorytet** — HIGH
- **Znaleziska** — PF-003
- **Problem** — Niepełne metadane mogą dać `VERIFIED`. Pochodzenie nagłówków wymaga niezależnej weryfikacji w realnym tenancie.
- **Wynik** — Jednolity kontrakt zaufanego wyniku odbioru wiadomości i klasyfikacja fail-closed.
- **Zakres** — Adapter, parser i kwalifikacja do szkicu. Utrzymać osobne sprawdzenie autoryzowanego nadawcy, ręczne potwierdzenie i brak zdolności wysłania.
- **Akceptacja** — Niekompletne, sprzeczne i pochodzące z nieustalonego źródła metadane nie dają `VERIFIED`. Dopuszczony zestaw metadanych ma udokumentowanego wystawcę i zgodną domenę. Każdy szkic nadal podlega autoryzacji i akceptacji.
- **Testy** — Syntetyczne wiadomości i makieta transportu z przypadkami granicznymi oraz test braku skutków dla wiadomości niezweryfikowanej. Atestacja sposobu przekazywania metadanych w osobnym etapie integracji po zgodzie IT.
- **Zależności** — Dla testu odbiorczego IT potwierdza źródło wiarygodnych metadanych. Implementacja domyślnej odmowy jest niezależna.

## CT-06 — Zabezpieczyć cykl życia LOCAL i odtwarzanie kopii

- **Priorytet** — MEDIUM
- **Znaleziska** — PF-007, PF-012
- **Problem** — Jeden check PID nie serializuje startu z odtwarzaniem. Weryfikacja archiwum ma nieograniczony odczyt elementów do pamięci.
- **Wynik** — Wyłączność prac na katalogu LOCAL i ograniczona zasobowo weryfikacja przy zachowanym recovery.
- **Zakres** — Blokada międzyprocesowa, walidacja manifestu i ścieżek, strumieniowy odczyt, limity, diagnostyka.
- **Akceptacja** — Dwie operacje nie modyfikują jednocześnie home. Po przerwaniu można bezpiecznie kontynuować dziennik. Wadliwy manifest i przekroczenie limitu kończą operację przed zmianą danych.
- **Testy** — Dwa procesy, start podczas restore, restart po przerwaniu, zestaw małych archiwów z niskimi limitami testowymi, kopia brzegowa ze sprawdzoną pamięcią.
- **Zależności** — CT-04. IT uzgadnia politykę dostępu do kopii i granice rozmiaru.

## CT-07 — Kontynuować synchronizację poczty po limicie przebiegu

- **Priorytet** — MEDIUM
- **Znaleziska** — PF-010
- **Problem** — Duży backlog może powodować wielokrotny odczyt tych samych stron bez zapisu postępu.
- **Wynik** — Wznawianie partiami i przywracanie działania po utracie kursora.
- **Zakres** — Checkpoint, transakcja partii z deduplikacją, invalidacja checkpointu przy zmianie konfiguracji, diagnostyka stanu.
- **Akceptacja** — Zbiór większy od budżetu przebiegu zostaje zaimportowany w kilku iteracjach, bez utraty i bez duplikatów po przerwaniu.
- **Testy** — Makieta Graph z ponad 20 stronami, błąd w połowie partii, restart, 410, ponowienie i zmiana skrzynki.
- **Zależności** — CT-05 przed dopuszczeniem Graph Mail do pilotażu.

## CT-08 — Skrócić ścieżkę odczytu i ustalić pojemność LOCAL

- **Priorytet** — MEDIUM
- **Znaleziska** — PF-008, PF-013
- **Problem** — Pulpit powtarza konsolidację. Przy fali czterech żądań obserwowano wielosekundowe czasy. Etykieta aktualności dotyczy technicznego sprawdzenia źródła.
- **Wynik** — Profil wydajności zgodny z założeniem pojedynczego LOCAL i czytelne czasy aktualizacji danych.
- **Zakres** — Telemetria czasu SQL i renderowania, usunięcie zbędnych odczytów, obsługa ciężkich operacji, ograniczenie kosztu sprawdzeń. Doprecyzowanie świeżości po rozmowie z właścicielem procesu.
- **Akceptacja** — Wyniki HTTP dla jednego i równoczesnych użytkowników oraz czytania podczas importu i backupu są mierzalne i porównane z uzgodnionym SLA. UI odróżnia ostatni poprawny odczyt od daty aktualizacji biznesowej tam, gdzie ta data jest znana.
- **Testy** — Zestawy 100, 1000, 10 000, osobne XLSX i wieloprojektowość, konkurencja odczytów i zapisów, stare lub bezdatowe rekordy, asercje identycznej widoczności i provenance.
- **Zależności** — CT-01 i CT-03 przed zmianami ścieżki konsolidacji. PO ustala oczekiwane SLA.

## CT-09 — Ujednolicić wydanie i dowody odbioru

- **Priorytet** — MEDIUM
- **Znaleziska** — PF-011
- **Problem** — Informacja o zakresie, wersji i migracjach jest rozproszona między starszą notą i nowszymi gałęziami.
- **Wynik** — Powtarzalna akceptacja na konkretnym SHA z raportami Windows i Linux.
- **Zakres** — README, informacje wydania, manifest releasu, bramki CI, asercje UAT i przeglądarkowe smoke. Zgodnie z repozytorium utrzymywać rozdział testów offline i live.
- **Akceptacja** — Zwięzły manifest zawiera SHA, stan modułów, schematy i ograniczenia. Windows i Linux weryfikują to samo drzewo. UAT sprawdza m.in. gotowość zadania, aktualność akceptacji i widoczność negatywną. Publikacja jest odrębnym zadaniem po decyzji PO.
- **Testy** — Czysta instalacja z lockiem, migracje historyczne, DEMO-D, DEMO-E, Scheduler, UAT i rzeczywisty smoke Chrome przy małej szerokości.
- **Zależności** — Wzmocnienie asercji może ruszyć od razu. Manifest finalny po zamknięciu bramek dla wybranego kandydata.

## CT-10 — Zmniejszyć szerokość kreatora importu na małych ekranach

- **Priorytet** — LOW
- **Znaleziska** — PF-009
- **Problem** — Ścieżka osadzona w przycisku rozciąga dokument i zderza się z panelem szczegółów poza viewportem.
- **Wynik** — Operacje importu mieszczą się na wąskim ekranie.
- **Zakres** — Widok kroku 3 i styl ścieżek, pomiary pozostałych kroków formularza.
- **Akceptacja** — Brak przewijania całej strony przy 320, 390 i 535 px na krokach 3–10. Ścieżka i pełna nazwa akcji są czytelne. Klawiatura zachowuje widoczny fokus.
- **Testy** — Chrome z rzeczywistymi kliknięciami dla monitorowanego pliku i uploadu. Weryfikacja szerokości dokumentu i dostępności przycisków.
- **Zależności** — Można wykonać niezależnie od CT-02. Test end-to-end ma używać aktualnej polityki dostępu.


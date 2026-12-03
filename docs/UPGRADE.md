# Aktualizacja ProjectFlow (ręczna, z zatwierdzonego pakietu, z potwierdzeniem administratora)

Aktualizacja jest **ręczna**. Aplikacja niczego nie pobiera sama. Pakiet wskazuje użytkownik albo IT po sprawdzeniu sumy SHA-256 z `RELEASE_MANIFEST.md` (`Get-FileHash .\ProjectFlowAI-Setup-x64.exe`). Pakiet nie jest podpisany cyfrowo — zob. [INSTALL.md](INSTALL.md).

## Co robi instalator przy aktualizacji (kolejność)

1. **Zgodność wersji** — odczyt wersji zainstalowanej (`release.json`) i nowej.
2. **Pochodzenie i integralność pakietu** — każdy plik sprawdzany sumą SHA-256 z manifestu pakietu (`files.sha256`). Autentyczność (podpis) — tylko po podpisaniu certyfikatem firmy.
3. **Bezpieczne zatrzymanie aplikacji** — tokenem sterującym z `runtime.json` (tylko „swoja” instancja, rozpoznana po tożsamości). Launcher musi być zamknięty.
4. **Kopia PRE_UPGRADE** — wykonuje ją **nowy** program po sprawdzeniu (`ops check-upgrade`), że wolno mu otworzyć dane. Starszy program na nowszych danych → instalacja przerwana (kod 3), nic nie zmienione.
5. **Instalacja nowych plików** — rozpakowanie do katalogu tymczasowego obok programu, potem zamiana katalogów: stary → `ProjectFlow AI.prev`, nowy → `ProjectFlow AI`. Błąd przy zamianie przywraca stary katalog.
6. **Kontrolowana migracja** — przy pierwszym starcie nowej wersji: kolejna kopia (PRE_UPGRADE przy zmianie wersji programu, PRE_MIGRATION przy samej zmianie schematu), migracje transakcyjne, zapis `app_version.json`.
7. **Test gotowości** — launcher czeka na `/healthz` z tożsamością instalacji.
8. **Decyzja administratora (od 0.3.0-beta.1)** — pierwsze udane uruchomienie **niczego nie zatwierdza**. Poprzednia wersja programu (`ProjectFlow AI.prev`) i kopia PRE_UPGRADE są zachowane, dopóki administrator nie wybierze w **Administracja → Centrum diagnostyki**: „Zatwierdź aktualizację”, „Wycofaj aktualizację” albo „Zdecyduj później”. Szczegóły: „Potwierdzenie i wycofanie aktualizacji” poniżej.

Stara wersja nie jest usuwana przed decyzją administratora. Kolejna aktualizacja jest odmawiana (kod 4), dopóki poprzednia nie zostanie zatwierdzona albo wycofana.

## Jak zaktualizować

1. Zamknij launcher (ikona w zasobniku → Zakończ launcher). Aplikację instalator zatrzyma sam.
2. Uruchom nowy `ProjectFlowAI-Setup-x64.exe` → ten sam katalog programu → Zainstaluj.
3. Uruchom ProjectFlow AI, zaloguj się jako administrator, sprawdź Centrum diagnostyki (wersja, schematy, kontrole) i pracę aplikacji.
4. W Centrum diagnostyki zdecyduj: **Zatwierdź aktualizację** (gdy wszystko działa) albo **Wycofaj aktualizację**. Możesz też odłożyć decyzję — aplikacja działa normalnie, a pulpit administratora przypomina o niej. Użytkownicy nie widzą żadnych komunikatów o aktualizacji.

IT, bez interfejsu: `ProjectFlowAI-Setup-x64.exe /S /D=<katalog programu> /LOG=<plik>`. Kody wyjścia: 0 OK, 2 błąd, 3 dane z nowszego programu, 4 aplikacja/launcher działa albo pliki w użyciu, 5 brak miejsca, 6 integralność pakietu, 7 nieprawidłowy katalog, 8 ścieżka za długa.

## Aktualizacja 0.3.0-beta.1 → 0.3.0-beta.2

Bez migracji (dane v13, kontrola v23). Instalator robi kopię PRE_UPGRADE; pierwsze uruchomienie 0.3.0-beta.2 zapisuje ją jako kopię tej aktualizacji. Aktualizacja czeka na decyzję administratora jak dotąd. Jeśli 0.3.0-beta.1 sama czeka jeszcze na decyzję, instalator odmawia (kod 4) — najpierw zatwierdź albo wycofaj poprzednią aktualizację.

## Aktualizacja 0.2.0-beta.1 → 0.3.0-beta.1

- Schemat danych **v12 → v13** (nowy rodzaj rekordu `TaskPlan` — daty planu ze źródła Excel „Harmonogram”); schemat kontrolny bez zmian (v23). Migracja przy pierwszym starcie nowej wersji, po kopii PRE_UPGRADE; historia (`entities`) kopiowana bez zmian.
- Wycofanie (z Centrum diagnostyki albo `Maintenance.exe /rollback`) przywraca program 0.2.0-beta.1 i kopię PRE_UPGRADE z danymi v12 — także po pierwszym starcie i migracji, aż do zatwierdzenia. Dane zmienione po aktualizacji nie są przenoszone do wycofanej wersji; zostają w kopii PRE_ROLLBACK.
- Program 0.2.0-beta.1 **nie uruchomi się** na danych v13 (kod 3 instalatora / odmowa launchera) — to zabezpieczenie, nie błąd.
- Przetestowano na zbudowanych pakietach (`tests/test_windows_upgrade_previous.py`): instalacja Beta 1, dane v12, aktualizacja i start (migracja, bez automatycznego zatwierdzenia), wycofanie zlecone w Centrum diagnostyki, dokończenie przerwanego zlecenia, zatwierdzenie, odmowa późnego wycofania, odmowa starszego programu (`VERIFY.md`).

## Potwierdzenie i wycofanie aktualizacji (od 0.3.0-beta.1)

Panel w **Administracja → Centrum diagnostyki** (tylko administrator; każda decyzja i odmowa w dzienniku audytu) pokazuje wersję obecną i poprzednią oraz kontrole: program i dane w tej samej wersji, schemat bazy zgodny z programem, poprzednia wersja programu zachowana, kopia PRE_UPGRADE zgodna ze schematem poprzedniej wersji.

- **Zatwierdź aktualizację** — dostępne, gdy program i dane są zgodne. Usuwa poprzednią wersję programu; wycofanie nie będzie już możliwe z instalatora. Kopie zapasowe (także PRE_UPGRADE) zostają. Zapis: `upgrade_decision.json` w katalogu danych.
- **Wycofaj aktualizację** — dostępne, gdy poprzednia wersja i zgodna kopia PRE_UPGRADE istnieją. Wymaga zaznaczenia, że zmiany wprowadzone po aktualizacji (importy, zadania, decyzje) nie wrócą do starszej wersji. Aplikacja sprawdza wersje i schematy oraz w pełni weryfikuje kopię PRE_UPGRADE, zapisuje zlecenie (`upgrade_rollback.request`) i uruchamia `Maintenance.exe /rollback`. Launcher zamyka się sam; narzędzie zatrzymuje aplikację i wykonuje kroki opisane niżej. Po 1–2 minutach uruchom ProjectFlow AI ponownie (poprzednia wersja). Wynik: `upgrade_rollback.result.json`, dziennik w `logs\rollback-*.log`. Windows może przez kilkadziesiąt sekund wstrzymać pierwsze uruchomienie świeżo zainstalowanego narzędzia — aplikacja odpowiada w kilka sekund, a launcher zamyka się wcześniej. Nieudane wycofanie anuluje zlecenie i jest opisane w tym samym panelu razem z przyczyną; można spróbować ponownie.
- **Zdecyduj później** — nic nie zmienia.

**Awaria lub restart komputera:** zlecenie wycofania jest zapisane w katalogu danych. Launcher (okno) przy następnym uruchomieniu dokańcza je automatycznie; tryb bez interfejsu (`--start`) odmawia uruchomienia aplikacji, dopóki wycofanie się nie zakończy (IT: `Maintenance.exe /rollback /S`). Odtwarzanie danych jest prowadzone z dziennikiem (dokończenie przerwanej zamiany przy kolejnym starcie). Jeśli awaria nastąpi dokładnie podczas zamiany katalogów programu, oba katalogi (`ProjectFlow AI.failed`, `ProjectFlow AI.prev`) zostają — dane nie są zmieniane; IT przywraca nazwy według dziennika `logs\rollback-*.log`.

**IT, z konsoli:** `runtime\python.exe -I -X utf8 -m project_flow.ops upgrade-status --home <katalog danych>` (stan) oraz `... confirm-upgrade --home <katalog danych> --username <aktywny administrator>` (zatwierdzenie, w dzienniku audytu).

## Wycofanie aktualizacji (rollback) — kroki narzędzia

`Maintenance.exe /rollback` w katalogu programu (to nie jest „Odinstaluj”; IT: `Maintenance.exe /rollback /S /LOG=<plik>`; z aplikacji: z `/WAITLAUNCHER` — czeka do 3 min na zamknięcie launchera):

0. **Którą kopię (od 0.3.0-beta.2):** kopię tej aktualizacji, czyli wykonaną, gdy nowa wersja pierwszy raz otworzyła dane (`app_version.json: pre_upgrade`). Zlecenie z Centrum diagnostyki zapisuje jej nazwę i sumę SHA-256; zlecenie bez nazwy kopii (np. zapisane przez 0.3.0-beta.1) oznacza kopię zapisaną dla tej aktualizacji. Narzędzie nigdy nie bierze innej kopii zamiast niej: późniejsza kopia PRE_UPGRADE, podmieniona treść albo brak pliku przerywają wycofanie bez zmian. Zatwierdzona aktualizacja nie może zostać wycofana, a zatwierdzenie i wycofanie się wykluczają (jedna decyzja naraz).
1. Poprzedni program sprawdza tę kopię (`ops verify`) **zanim** cokolwiek zostanie zmienione. Brak lub błąd kopii → wycofanie przerwane, nic nie zmienione.
2. **Bieżący** program (`ops rollback-prepare`): kopia PRE_UPGRADE musi mieć dokładnie schemat poprzedniego programu; bieżące dane są zapisywane w kopii **PRE_ROLLBACK** (punkt odzyskiwania, nie podlega rotacji), potem kopia PRE_UPGRADE jest odtwarzana (z dziennikiem). Poprzedni program nigdy nie otwiera danych nowszego schematu.
3. Zamiana katalogów: bieżący → `ProjectFlow AI.failed`, poprzedni → `ProjectFlow AI`; poprzedni program potwierdza zgodność danych (`ops check-upgrade`). Dane należą od tej chwili do poprzedniej wersji (`app_version.json`), więc kolejna aktualizacja wykona i zapisze własną kopię. Przerwane wycofanie można powtórzyć: odtworzona zostanie ta sama kopia, a każda kopia PRE_ROLLBACK zostaje.
4. Starszy program nigdy nie startuje na nowszej bazie (kontrola przy starcie i w instalatorze).

## Przetestowane scenariusze (pakiet zbudowany, nie kod źródłowy)

`tests/test_windows_installer.py` (Windows, `PF_INSTALLER_TESTS=1`, krok CI na Windows): aktualizacja przy działającej aplikacji, kopia PRE_UPGRADE, poprzednia wersja zachowana, wycofanie, odmowa starszego programu na nowszych danych, zajęte pliki, przerwana instalacja, ponowne uruchomienie instalatora. **Brak miejsca na dysku** — kontrola w kodzie (przed jakąkolwiek zmianą), bez testu na rzeczywiście zapełnionym dysku.

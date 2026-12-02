# Aktualizacja ProjectFlow AI (ręczna, z zatwierdzonego pakietu)

Aktualizacja jest **ręczna**. Aplikacja niczego nie pobiera sama. Pakiet wskazuje użytkownik albo IT po sprawdzeniu sumy SHA-256 z `RELEASE_MANIFEST.md` (`Get-FileHash .\ProjectFlowAI-Setup-x64.exe`). Pakiet nie jest podpisany cyfrowo — zob. [INSTALL.md](INSTALL.md).

## Co robi instalator przy aktualizacji (kolejność)

1. **Zgodność wersji** — odczyt wersji zainstalowanej (`release.json`) i nowej.
2. **Pochodzenie i integralność pakietu** — każdy plik sprawdzany sumą SHA-256 z manifestu pakietu (`files.sha256`). Autentyczność (podpis) — tylko po podpisaniu certyfikatem firmy.
3. **Bezpieczne zatrzymanie aplikacji** — tokenem sterującym z `runtime.json` (tylko „swoja” instancja, rozpoznana po tożsamości). Launcher musi być zamknięty.
4. **Kopia PRE_UPGRADE** — wykonuje ją **nowy** program po sprawdzeniu (`ops check-upgrade`), że wolno mu otworzyć dane. Starszy program na nowszych danych → instalacja przerwana (kod 3), nic nie zmienione.
5. **Instalacja nowych plików** — rozpakowanie do katalogu tymczasowego obok programu, potem zamiana katalogów: stary → `ProjectFlow AI.prev`, nowy → `ProjectFlow AI`. Błąd przy zamianie przywraca stary katalog.
6. **Kontrolowana migracja** — przy pierwszym starcie nowej wersji: kolejna kopia (PRE_UPGRADE przy zmianie wersji programu, PRE_MIGRATION przy samej zmianie schematu), migracje transakcyjne, zapis `app_version.json`.
7. **Test gotowości** — launcher czeka na `/healthz` z tożsamością instalacji.
8. **Potwierdzenie albo wycofanie** — po udanym starcie launcher usuwa `ProjectFlow AI.prev` (tylko gdy `app_version.json` potwierdza nową wersję). Wcześniej można wycofać aktualizację.

Stara wersja nie jest usuwana przed potwierdzeniem możliwości odzyskania. Kolejna aktualizacja jest odmawiana, dopóki poprzednia nie zostanie potwierdzona albo wycofana.

## Jak zaktualizować

1. Zamknij launcher (ikona w zasobniku → Zakończ launcher). Aplikację instalator zatrzyma sam.
2. Uruchom nowy `ProjectFlowAI-Setup-x64.exe` → ten sam katalog programu → Zainstaluj.
3. Uruchom ProjectFlow AI, zaloguj się, sprawdź Centrum diagnostyki (wersja, schematy, kontrole).

IT, bez interfejsu: `ProjectFlowAI-Setup-x64.exe /S /D=<katalog programu> /LOG=<plik>`. Kody wyjścia: 0 OK, 2 błąd, 3 dane z nowszego programu, 4 aplikacja/launcher działa albo pliki w użyciu, 5 brak miejsca, 6 integralność pakietu, 7 nieprawidłowy katalog, 8 ścieżka za długa.

## Wycofanie aktualizacji (rollback)

Do wycofania służy `Maintenance.exe /rollback` w katalogu programu (to nie jest „Odinstaluj”; IT: `Maintenance.exe /rollback /S /LOG=<plik>`):

1. Poprzedni program sprawdza swoją kopię PRE_UPGRADE (`ops verify`) **zanim** cokolwiek zostanie zamienione. Brak lub błąd kopii → wycofanie przerwane, nic nie zmienione.
2. Zamiana katalogów: bieżący → `ProjectFlow AI.failed`, poprzedni → `ProjectFlow AI`.
3. Poprzedni program odtwarza kopię PRE_UPGRADE (`ops rollback-upgrade`, wymaga schematu **równego** swojemu) — dane wracają do stanu sprzed aktualizacji. Zmiany wprowadzone po aktualizacji są tracone (są w kopii PRE_RESTORE).
4. Starszy program nigdy nie startuje na nowszej bazie (kontrola przy starcie).

## Przetestowane scenariusze (pakiet zbudowany, nie kod źródłowy)

`tests/test_windows_installer.py` (Windows, `PF_INSTALLER_TESTS=1`, krok CI na Windows): aktualizacja przy działającej aplikacji, kopia PRE_UPGRADE, poprzednia wersja zachowana, wycofanie, odmowa starszego programu na nowszych danych, zajęte pliki, przerwana instalacja, ponowne uruchomienie instalatora. **Brak miejsca na dysku** — kontrola w kodzie (przed jakąkolwiek zmianą), bez testu na rzeczywiście zapełnionym dysku.

# Sprint 10 — Deployment, Configuration & Pilot Readiness (cel: Beta 1)

**Product Owner:** Michał Gomółka · **Baza:** `feature/sprint-09` @ `b1f6f53` (dane v12, kontrola v22; CI PR #33 zielone na zdarzeniu `pull_request` — run 46524976553) · **Gałąź:** `feature/sprint-10` · kandydat: `release/v0.2.0-beta.1`.

Stan wejściowy sprawdzony: przebieg `push` 46524900254 tego samego commita miał niestabilny test przeglądarkowy na Linuksie (Chrome nie zapisał portu DevTools w 10 s) — naprawione na początku sprintu (45 s, ponowienie, stderr w komunikacie).

## Decyzje technologiczne (uzasadnienie)

| Obszar | Wybór | Dlaczego (zweryfikowane na tym komputerze i w CI) | Odrzucone |
|---|---|---|---|
| Środowisko wykonawcze | kopia oficjalnego CPython 3.12 z maszyny budującej (`sys.base_prefix`) + zależności z `requirements.lock.txt` (domknięcie zależności wykonawczych, bez pytest) | ten sam interpreter, na którym przechodzą testy; brak bootloadera, brak „zgadywania” importów dynamicznych (FastAPI/Jinja2/szablony/zasoby); licencja PSF pozwala na redystrybucję | PyInstaller — nie jest zainstalowany (wymaga pobrania), analiza importów i zasobów dla FastAPI/Jinja2/pydantic wymaga ręcznych wyjątków, bootloader bywa oznaczany przez AV; Python embeddable — wymaga pobrania z sieci |
| Launcher | natywny WinForms (C#), kompilowany kompilatorem z .NET Framework 4.x wbudowanym w Windows albo Roslyn z .NET SDK (`/deterministic`) | .NET Framework 4.8 jest częścią Windows 10/11 — zero dodatkowego środowiska u użytkownika; ikona w zasobniku przez `NotifyIcon` bez dodatkowych bibliotek | Tkinter (wygląd odbiegający od Windows, wymaga Tcl/Tk w pakiecie), Electron/Node (nowy stos, rozmiar) |
| Instalator | własny instalator WinForms (C#) z pakietem ZIP jako zasobem: instalacja na użytkownika (bez administratora), wybór katalogu, skróty, wpis „Aplikacje i funkcje”, deinstalator zachowujący dane, tryb cichy do testów | wszystkie narzędzia są w systemie i w runnerze CI (bez pobierania zewnętrznych binariów); pełna kontrola nad aktualizacją, kopią PRE_UPGRADE i wycofaniem z kontrolą zgodności schematu | Inno Setup / NSIS / WiX — dojrzałe, ale niezainstalowane (wymagają pobrania i zgody); można je przyjąć później decyzją IT, kontrakt pakietu (`release.json`, układ katalogów) zostaje ten sam |
| Podpis cyfrowy | **brak** (nie ma certyfikatu firmy) — bez fikcyjnego podpisu | SmartScreen pokaże ostrzeżenie „nieznany wydawca”; IT weryfikuje SHA-256 z manifestu | samopodpisany certyfikat (mylący) |
| Baza danych | SQLite (bez zmian) | pomiary Sprintu 09/10 mieszczą się w SLA; tryb COMPANY wymaga osobnej decyzji (zob. DEPLOYMENT_ARCHITECTURE.md) | automatyczna migracja do PostgreSQL |

## Kolejność etapów i zależności

| # | Etap | Zależy od | Wynik | Stan |
|---|---|---|---|---|
| 0 | baseline, naprawa niestabilnego testu przeglądarkowego | — | commit | zrobione — `68cea5e` |
| A | `docs/DEPLOYMENT_ARCHITECTURE.md` (DEMO / LOCAL / COMPANY, ograniczenia SQLite) | 0 | dokument | zrobione — `188da06` |
| C (część serwerowa) | kanał sterowania launchera: `/healthz`, `runtime.json`, zatrzymanie z tokenem, bezpieczny wybór portu, kod pierwszego uruchomienia przekazany przez launcher | A | kod + testy | zrobione — `515f964` |
| B, C | runtime + launcher + instalator + deinstalator, `tools/build_windows.py`, odtwarzalny build | C | `dist/ProjectFlowAI-Setup-x64.exe` | zrobione — `7ccee42`; poprawki z testów pakietu w commicie „fix(packaging)” |
| E | aktualizacja: zgodność wersji, PRE_UPGRADE, zamiana katalogów, test gotowości, wycofanie | B | kod + testy instalacyjne | zrobione — `515f964`, `7ccee42` |
| D | pierwsze uruchomienie: tryb, organizacja, konto, działy, katalog danych (launcher), kopie, projekt albo DEMO; BOOTSTRAP/ENFORCED prostym językiem; drugi administrator z launchera | C | kod + testy | zrobione — launcher (`7ccee42`), strona i „Pierwsze kroki” (`405f610`) |
| H | polityki pilotażowe: dostęp awaryjny 8 h / maks. 24 h z przeglądem po fakcie, polityka pól współdzielonych, SLA | — | migracja kontroli v23 + testy | zrobione — `2f46914` |
| G | słowniki organizacji (wersje, podgląd wpływu, konflikty, audyt, przywracanie) | — | kod + testy | zrobione — `2f46914` |
| F | ustawienia organizacji | G, H | kod + testy | zrobione — `2f46914` |
| J | Centrum diagnostyki + zanonimizowany pakiet diagnostyczny | C | kod + testy „brak sekretów” | zrobione — `2f46914` |
| I | demonstracja dla kierownictwa (DEMO-F jako tryb, izolowany reset) | B, C | kod + `docs/MANAGEMENT_DEMO.md` + zrzuty | zrobione — `f709bc3` |
| K | dokumentacja integracji dla IT (M365/SharePoint, Graph Mail, foldery, AI) | — | dokument | zrobione — `30dffb3` |
| L | `PILOT_PLAN_V2.md` + formularze oceny | — | dokumenty | zrobione — `30dffb3` |
| M | testy instalacyjne na zbudowanym pakiecie (lokalnie + CI Windows) | B, E | testy + raport | zrobione — `tests/test_windows_installer.py`, krok CI Windows |
| N | kandydat `release/v0.2.0-beta.1`, plan PR, dokumentacja wydania | wszystkie | gałąź + manifest | zrobione — ta gałąź, dokumentacja `76f3a94` |
| O | końcowa regresja + `SPRINT_10_REPORT.md` | N | raport | zrobione — `SPRINT_10_REPORT.md` |

## Kryteria akceptacji

1. `ProjectFlowAI-Setup-x64.exe` zbudowany skryptem, instaluje się bez Pythona i Gita, bez uprawnień administratora, do katalogu ze spacjami i polskimi znakami; skrót na pulpicie i w menu Start; dane w osobnym katalogu; deinstalacja nie usuwa danych bez wyraźnej zgody.
2. Launcher: wykrywa działającą instancję (tożsamość instancji, nie sam port), czeka na gotowość, otwiera przeglądarkę, bezpiecznie zatrzymuje, nie zatrzymuje obcego procesu, pokazuje wersję i diagnostykę.
3. Aktualizacja zachowuje dane (PRE_UPGRADE, migracja, test gotowości); wycofanie przywraca program i zgodną kopię; starszy program nie startuje na nowszej bazie.
4. Słowniki organizacji: wersje, podgląd wpływu, konflikty, audyt, przywracanie; wartości wbudowane zostają; nierozpoznane dane nadal pokazywane dosłownie.
5. Pakiet diagnostyczny bez haseł, kluczy, tokenów, treści wiadomości, komórek Excela, kopii baz i pełnych ścieżek (testy).
6. Demonstracja dla kierownictwa z izolowanym resetem (nie dotyka LOCAL).
7. CI Windows i Linux zielone (z testem instalacyjnym na zbudowanym pakiecie w CI Windows); wszystko, czego nie dało się potwierdzić, opisane wprost.

## Ryzyka

| Ryzyko | Ograniczenie |
|---|---|
| Brak czystej maszyny Windows | test na zbudowanym pakiecie w runnerze CI (inny komputer, katalog spoza repozytorium, środowisko bez zmiennych Pythona, `-I`); weryfikacja, że moduły ładują się wyłącznie z katalogu instalacji; ograniczenie opisane |
| SmartScreen bez podpisu | opis dla IT, SHA-256 w manifeście, podpis firmowym certyfikatem przed pilotażem |
| Zablokowane pliki przy aktualizacji | zatrzymanie aplikacji tokenem, zamiana katalogów na tym samym woluminie, wycofanie zamiany przy błędzie |
| Rozmiar pakietu | domknięcie zależności wykonawczych, bez testów i narzędzi deweloperskich, kompresja |
| Zakres sprintu | etapy jako commity; ten plik i STATUS.md jako punkt wznowienia |

## Punkt wznowienia

`git log --oneline feature/sprint-09..feature/sprint-10`, tabela etapów powyżej i STATUS.md.

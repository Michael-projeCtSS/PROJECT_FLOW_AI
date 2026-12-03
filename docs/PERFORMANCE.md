# Wydajność ścieżki odczytu i pojemność LOCAL (audyt PF-008)

## Pomiar

Narzędzie `tools/bench_http.py` uruchamia prawdziwy serwer Uvicorn na 127.0.0.1 i mierzy czasy HTTP pulpitu kierownika na syntetycznym projekcie DEMO-C rozszerzonym do 2008 zadań. Mierzone scenariusze: jeden użytkownik, czterech użytkowników równolegle, odczyt w trakcie importów (administrator odświeża źródło w pętli, za każdym razem z inną treścią: nowy snapshot, wykrywanie zmian, routing) oraz odczyt w trakcie kopii zapasowych w pętli.

```powershell
$env:PYTHONPATH='.'; .\.venv\Scripts\python.exe tools\bench_http.py --tasks 2000 --rounds 20
```

Środowisko: Windows 11, AMD Ryzen (16 wątków), Python 3.12.10, SQLite 3.49, ten sam komputer i te same dane dla obu przebiegów. Wartości to mediana / p95 / maksimum w milisekundach.

| Scenariusz | `5a241cb` (audyt) | `fix/audit-hardening` |
|---|---:|---:|
| 1 użytkownik (kierownik), kolejno | 70 / 72 / 73 | 40 / 42 / 42 |
| 4 użytkowników równolegle | 1523 / 2062 / 2136 | 149 / 163 / 166 |
| kierownik podczas importów (administrator odświeża w pętli) | 459 / 479 / 481 | 150 / 191 / 196 |
| kierownik podczas kopii zapasowych w pętli | 99 / 106 / 112 | 53 / 56 / 57 |

## Przyczyny i zmiany

1. **Jedna projekcja na żądanie.** Pulpit liczył model `model.project_state` trzy razy: w migawce źródła, w raporcie i w banerze źródła. Baner był liczony przez `ctx.setdefault(...)`, które oblicza argument zawsze, także w każdym innym widoku projektu. Teraz model jest liczony raz i przekazywany do raportu (`reports.build(..., projection=...)`).
2. **Historia kontroli.** `model.source_status` wczytywał wszystkie kontrole źródła. Teraz czyta ostatnią kontrolę i ostatnią udaną (`LIMIT 1`), więc koszt nie rośnie z długością historii.
3. **Konwój GIL.** Projekcja to kod Pythona obciążający CPU, a `sqlite3` zwalnia GIL przy każdym wierszu. Cztery równoległe budowy widoku w puli wątków trwały razem ok. 3,5 raza dłużej niż cztery kolejne (próba: 405 ms zamiast 120 ms). Widoki projektu są więc obliczane po jednym naraz (`view_gate` w `project_page`), a każde żądanie czeka najwyżej na budowy przed nim.
4. **Pętla zdarzeń.** Ciężkie operacje działały w handlerach `async def` i blokowały wszystkich użytkowników: kreator importu, odświeżanie źródeł, weryfikacja i test Graph, kopia zapasowa, synchronizacja i streszczenie poczty, asystent, test AI, ręczne uruchomienie zadań harmonogramu. Działają teraz jako zwykłe funkcje w puli wątków FastAPI, a ciało żądania czyta asynchroniczna zależność `web/forms.py`. Zachowanie tych operacji się nie zmienia: sprawdzają te same uprawnienia i CSRF, a zapisy nadal przechodzą przez blokady SQLite.

Testy mechanizmów: `tests/test_performance_paths.py` — jedna projekcja na żądanie, ciężkie trasy w puli wątków, prawdziwy serwer z wolnym odświeżaniem (pulpit innego użytkownika nie czeka), `source_status` przy 2000 kontrolach. Poprawność widoków potwierdza pełna regresja.

## SLA i granice

- **SLA pilotażu nie zostało jeszcze uzgodnione (decyzja PO).** Propozycja do uzgodnienia: pulpit poniżej 500 ms (p95) dla 5 równoczesnych użytkowników jednego projektu do 2000 zadań, w tym w trakcie importu i kopii.
- Pomiar obejmuje jeden komputer, jeden proces serwera i krótki przebieg. Nie mierzono długiej historii (lata kontroli), realnych łączy SMB i SharePoint ani dużych kart z relacjami.
- SQLite pozostaje odpowiedni dla jednego katalogu LOCAL. Zmiana silnika bazy jest uzasadniona dopiero przy wielu procesach serwera lub hostingu współdzielonym.

## Sprint 09 — nowe widoki a wydajność (pomiar 2026-11-30)

Ten sam komputer, te same dane (DEMO-C rozszerzone do 2008 zadań), `tools/bench_http.py --tasks 2000 --rounds 20`, kolejno: drzewo Alpha 2 (`804fc08`, tymczasowy worktree) i `feature/sprint-09`. Mediana / p95 / maksimum w ms.

| Scenariusz | Alpha 2 (`804fc08`) | Sprint 09 |
|---|---:|---:|
| 1 użytkownik (kierownik), kolejno | 50 / 57 / 58 | 58 / 62 / 64 |
| 4 użytkowników równolegle | 199 / 213 / 216 | 232 / 243 / 245 |
| kierownik podczas importów (administrator odświeża w pętli) | 212 / 252 / 270 | 199 / 302 / 308 |
| kierownik podczas kopii zapasowych w pętli | 73 / 95 / 102 | 82 / 89 / 90 |

Pulpit Sprintu 09 liczy więcej (panele ról, karty urządzeń na tej samej projekcji, sprawy do decyzji, zadania dodatkowe, korespondencja kierownika, znacznik przeglądu). Kosztuje to ok. 8 ms na żądanie pojedynczego użytkownika (+16%). Przy równoległych użytkownikach koszt mnoży się przez kolejkę `view_gate` (PF-008), a podczas importów p95 wynosi 302 zamiast 252 ms. Wszystkie wartości są wyraźnie poniżej proponowanego SLA (500 ms p95). Model projektu jest nadal liczony **raz** na żądanie (test `test_dashboard_and_project_page_compute_the_model_once_per_request` bez zmian). Nowe widoki (FAT/SAT, Zmiany, Materiały, Źródła danych, Centrum informacji) korzystają z tej samej, jednej projekcji. Nie wprowadzono nowej bazy, usług ani frameworka — modularny monolit z SQLite nadal spełnia wymagania przy tej skali. Uwaga: pomiary bezwzględne zależą od obciążenia komputera (porównanie z tabelą powyżej z innego dnia nie jest miarodajne; miarodajne jest porównanie dwóch drzew w jednym przebiegu).

## Sprint 10 — SLA pilotażu (pomiar 2026-12-01, `feature/sprint-10`)

Ten sam komputer (Windows 11, AMD Ryzen, 16 wątków), Python 3.12.10, SQLite 3.49. Narzędzie: `tools/bench_http.py --tasks N --users U --rounds 20`; nowa opcja `--users` otwiera U równoległych sesji kont ról. Mierzony jest pulpit kierownika DEMO-C rozszerzonego o N zadań: mediana / p95 / maksimum w ms.

**SLA do potwierdzenia przez PO:** p95 < 500 ms dla 4 użytkowników przy ~2000 zadań — **spełnione**, także w trakcie importów i kopii.

| Zadania | Użytkownicy | 1 użytkownik | U użytkowników równolegle | w trakcie importów | w trakcie kopii |
|---:|---:|---:|---:|---:|---:|
| 2008 | 4 | 44 / 47 / 60 | **183 / 218 / 220** | **159 / 235 / 243** | 62 / 66 / 66 |
| 2008 | 8 | 45 / 47 / 47 | 358 / 375 / 379 | 169 / 282 / 282 | 63 / 70 / 81 |
| 5008 | 4 | 94 / 103 / 116 | 394 / 418 / 425 | 420 / **517** / 679 | 133 / 144 / 146 |
| 5008 | 8 | 87 / 89 / 90 | **737 / 769** / 772 | 447 / **624** / 646 | 118 / 124 / 125 |

**Wnioski (bez gwarancji poza zmierzoną skalą):**
- Czas pulpitu rośnie liniowo z liczbą zadań, około 2× przy 2,5× zadań.
- Przy równoległych użytkownikach czas rośnie z długością kolejki widoków (`view_gate`, PF-008): około 45 ms na każdego czekającego użytkownika przy 2000 zadań i około 90 ms przy 5000.
- **Powyżej zakresu SLA próg 500 ms jest przekraczany:** przy 5000 zadań w trakcie importów (p95 517 ms) oraz przy 8 użytkownikach i 5000 zadań (p95 769 ms).
- Pilotaż (jeden projekt, ≤ 8 osób, harmonogram rzędu setek–2000 zadań) mieści się w zmierzonym zakresie.
- Większe projekty albo więcej równoczesnych użytkowników wymagają nowego pomiaru na stanowisku pilotażowym. Ewentualnie trzeba zmienić model obliczeń: projekcja przyrostowa lub buforowana — osobny etap.

## Sprint 11 — nowe strony (Harmonogram, Pulpit, Statystyki, Powiązania) — 2026-12-01

`$env:PYTHONPATH='.'; .\.venv\Scripts\python.exe tools\bench_http.py --tasks 2000 --rounds 20 --users 4 --page <strona>` (nowa opcja `--page`), ten sam komputer co Sprint 10, bez innego obciążenia (regresja i budowa pakietu zakończone przed pomiarem). Mediana / p95 / maks. w ms.

| Strona (≈2000 zadań) | 1 użytkownik | 4 użytkowników | podczas importów | podczas kopii |
|---|---:|---:|---:|---:|
| `/p/DEMO-C/schedule` | 47 / 61 / 67 | 131 / 149 / 156 | 162 / 223 / 276 | 66 / 78 / 84 |
| `/home` | 35 / 45 / 46 | 138 / 156 / 161 | 181 / 277 / 284 | 47 / 53 / 66 |
| `/stats` | 58 / 69 / 71 | 235 / 258 / 268 | 246 / 350 / 352 | 84 / 89 / 103 |
| `/p/DEMO-C/flow` | 31 / 33 / 35 | 137 / 145 / 156 | 136 / 222 / 238 | 44 / 50 / 69 |
| `/p/DEMO-C/dashboard` | 49 / 62 / 63 | 198 / 223 / 224 | 169 / 243 / 245 | 63 / 75 / 80 |

Harmonogram przy ≈5000 zadań (`--tasks 5000 --rounds 10 --users 4 --page schedule`): 1 użytkownik 103 / 124 / 124, 4 użytkowników 307 / 329 / 343, podczas importów 392 / 530 / 530, podczas kopii 141 / 147 / 147.

**Wnioski:** przy ~2000 zadań i 4 użytkownikach wszystkie nowe strony mieszczą się w progu pilotażowym p95 < 500 ms (najwolniej Statystyki w trakcie importów). Przegląd projektu (pulpit) bez regresji względem Sprintu 10 (p95 223 ms vs 218 ms). Przy ~5000 zadań harmonogram w trakcie importów przekracza próg (p95 530 ms) — zgodnie ze Sprintem 10 nie deklarujemy pojemności powyżej ~2000 zadań / 4 użytkowników.

**Przeglądarka (Chrome headless, 1366×768, 5008 zadań):** strona harmonogramu gotowa po ~160 ms (`loadEventEnd`), w DOM 31 wierszy i 517 elementów (wirtualizacja — rysowane tylko widoczne wiersze), przewinięcie 40 klatek w 0,66 s (~16 ms/klatkę), bez błędów JavaScript.

## Sprint 12 — wszystkie podstawowe strony, renderowanie w przeglądarce — 2026-12-03

`$env:PYTHONPATH='.'; .\.venv\Scripts\python.exe tools\bench_http.py --tasks 2000 --rounds 20 --users 4 --page <strona>` (nowe strony: `tasks`, `projects`, `search`). Wartości: mediana / p95 / maks. [ms], ten sam komputer, bez innego obciążenia.

| Strona (≈2000 zadań) | 1 użytkownik | 4 użytkowników | podczas importów | podczas kopii |
|---|---:|---:|---:|---:|
| Przegląd projektu `/p/DEMO-C/dashboard` | 42 / 44 / 44 | 173 / 198 / 199 | 163 / 224 / 229 | 57 / 62 / 70 |
| Pulpit `/home` | 32 / 33 / 33 | 115 / 125 / 127 | 132 / 223 / 239 | 45 / 51 / 53 |
| Moje zadania `/tasks` | 30 / 31 / 34 | 166 / 179 / 180 | 121 / 182 / 218 | 45 / 48 / 49 |
| Projekty `/projects` — przed poprawką O-01 | 28 / 29 / 29 | 442 / **507** / 514 | 128 / 186 / 207 | 42 / 50 / 53 |
| Projekty `/projects` — po poprawce | 36 / 40 / 40 | 123 / 138 / 144 | 157 / 258 / 260 | 46 / 53 / 54 |
| Statystyki `/stats` | 51 / 66 / 72 | 196 / 199 / 217 | 223 / 311 / 338 | 78 / 82 / 86 |
| Harmonogram `/p/DEMO-C/schedule` | 45 / 56 / 62 | 129 / 148 / 149 | 137 / 226 / 305 | 62 / 77 / 85 |
| Powiązania `/p/DEMO-C/flow` | 30 / 31 / 31 | 108 / 121 / 124 | 123 / 185 / 198 | 42 / 48 / 48 |
| Wyszukiwarka `/search` — przed poprawką O-01 | 29 / 30 / 32 | 449 / **500** / 504 | 118 / 181 / 227 | 41 / 45 / 45 |
| Wyszukiwarka `/search` — po poprawce | 31 / 34 / 35 | 102 / 116 / 127 | 108 / 212 / 227 | 40 / 44 / 52 |

**O-01:** Projekty i Wyszukiwarka budowały projekcje projektów poza wspólną kolejką widoków (PF-008), więc przy czterech równoczesnych użytkownikach przekraczały próg. Teraz korzystają z tej samej kolejki (`test_edge_cases.py::test_o01_…`). Po poprawce wszystkie strony przy ~2000 zadań i 4 użytkownikach mają p95 < 500 ms (najwolniej Statystyki podczas importów: 311 ms).

**≈5000 zadań** (`--tasks 5000 --rounds 10`):

| Strona | 1 użytkownik | 4 użytkowników | podczas importów | podczas kopii |
|---|---:|---:|---:|---:|
| `/home` | 60 / 61 / 61 | 223 / 236 / 237 | 310 / 423 / 423 | 87 / 92 / 92 |
| `/p/DEMO-C/schedule` | 95 / 110 / 110 | 281 / 298 / 303 | 363 / **506** / 506 | 123 / 155 / 155 |
| `/stats` | 107 / 119 / 119 | 429 / 488 / 496 | 517 / **666** / 666 | 161 / 178 / 178 |
| `/tasks` | 56 / 57 / 57 | 341 / 351 / 352 | 318 / 417 / 417 | 83 / 89 / 89 |

Przy ~5000 zadań harmonogram i statystyki w trakcie importów przekraczają 500 ms — bez zmian względem Sprintu 11. Nie deklarujemy pojemności powyżej ~2000 zadań i 4 użytkowników.

**Renderowanie harmonogramu w przeglądarce** (Chrome headless, 1366×768, plan z datami i zależnościami; pomiar wykonano dwukrotnie):

| Zadań | Dane JSON | Pierwsze narysowanie | Wiersze w DOM | Klatka przewijania (śr. / maks.) | Filtr | Zwinięcie grup |
|---:|---:|---:|---:|---:|---:|---:|
| 20 | 10 kB | 12–22 ms | 26 | 16,7 / 17,6 ms | 16 ms | 16 ms |
| 200 | 94 kB | 24 ms | 31 | 16,7 / 17,7 ms | 17 ms | 15 ms |
| 2000 | 942 kB | 26–30 ms | 31 | 16,6 / 18,0 ms | 17 ms | 14 ms |
| 5000 | 2,3 MB | 47–56 ms | 31 | 16,4 / 17,8 ms | 17 ms | 12 ms |

16,6 ms = 60 klatek/s (granica odświeżania ekranu). **F-05:** pierwsza wersja poprawionych strzałek (trasa wokół nakładających się zadań, linie przerywane) dawała przy 2000 zadań 386 ms na klatkę, a przy 5000 zawieszała przewijanie, bo przerywane linie biegły przez dziesiątki tysięcy pikseli. Po przycięciu linii do widocznego okna wyniki są jak w tabeli. Dla porównania wersja wyjściowa `3b1d7fa` tą samą metodą: 2000 zadań 21 / 41 ms, 5000 zadań 19 / 35 ms.

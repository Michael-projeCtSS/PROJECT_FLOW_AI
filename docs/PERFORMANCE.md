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

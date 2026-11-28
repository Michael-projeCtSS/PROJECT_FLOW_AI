# Stan projektu — punkt wznowienia

- P00: lokalny demonstrator zweryfikowany ponownie 2026-11-28 (ETAP 0): testy i demo zielone, 4 znaleziska otwarte (VERIFY.md, F1–F4). Poprawki zaproponowane, niewdrożone.
- Następne: decyzja o P00.1 (poprawki F1–F4 + korekty dokumentacji), propozycja `.claude/settings.json`, pierwszy commit (czeka na lokalną tożsamość Git), potem P01 — SQLite, snapshoty, idempotencja (plan przedstawiony, implementacja po akceptacji).
- Decyzje: Excel read-only; lokalny dry-run; brak modelu/realnej poczty w P00; Microsoft 365 tylko hipoteza do potwierdzenia; brak autonomicznych odpowiedzi klientom; **Python 3.12 oficjalną wersją projektu (kod zgodny z 3.11+)**; zależności instalowane z `requirements.lock.txt` (`--require-hashes`).
- Otwarte: rzeczywiste formaty plików, dostawca poczty, licencje, role i odpowiedzialność, polityka AI/RODO, sposób hostowania.
- Przed kolejną zmianą: sprawdź git status, uruchom testy bazowe, odczytaj spec wskazaną przez TASKS.md.

Po każdym etapie dopisz: datę, ID, zmienione pliki, decyzje, komendy i rzeczywiste wyniki testów, ograniczenia, kolejny krok. Nie wpisuj niezweryfikowanych sukcesów.

## Dziennik

### 2026-11-28 — ETAP 0 (inicjalizacja środowiska + audyt P00)
- Środowisko: Python 3.12.10 (python.org, instalacja per-user, bez zmian PATH i launchera; podpis PSF Valid, SHA256 = digest z sigstore). Python 3.15.0 pozostawiony. `.venv` na 3.12.10 (zweryfikowane `sys.version`, `sys.base_prefix`).
- Zależności (.venv): openpyxl 3.1.5, et-xmlfile 2.0.0, pytest 9.2.0, pluggy 1.7.0, iniconfig 2.3.1, packaging 26.4, pygments 2.21.0, colorama 0.4.6; pip 25.0.1. `pip check`: No broken requirements found. Lock zweryfikowany instalacją w czystym venv z `--require-hashes` + `pip check`.
- Git: `git init` (bez commita, bez zmian konfiguracji globalnej, bez remote). `.gitignore` sprawdzony `git check-ignore` (.env*, private/, runtime/, logs/, *.sqlite*, *.db, .venv/, settings.local.json ignorowane; .env.example śledzony).
- Zmienione/dodane pliki: `requirements.lock.txt` (nowy), `README.md` (sekcja startu: 3.12 + lock), `STATUS.md`, `VERIFY.md`. Kod i testy bez zmian.
- Wyniki: `python -m pytest -q` → 21 passed. Demo: status_en, status_pl, unknown, injection → exit 0; wyniki JSON identyczne z `fixtures/demo_output_{en,pl,blocked}.json` (różnica bajtowa wyłącznie CRLF z stdout Windows). Injection → DRAFT_REVIEW identyczny z EN (treść maila zignorowana).
- Problemy: F1 kodowanie w testach (locale cp1250), F2 omijanie blokady `externalLinks` wielkością liter, F3 brak odrzucania połączeń danych, F4 brak testów części granic bezpieczeństwa; niespójności dokumentacji D1–D3 (szczegóły i poprawki: VERIFY.md).
- Ograniczenia: sandbox Claude Code niedostępny na natywnym Windows; brak narzędzia coverage (nie instalowano dodatkowych bibliotek); prompts/ oraz PRODUCT/WORKFLOWS/INTEGRATIONS/SOURCES nieczytane (nie dotyczą P00).
- Następny krok: akceptacja P00.1 i propozycji zabezpieczeń, tożsamość Git + pierwszy commit, akceptacja planu P01.

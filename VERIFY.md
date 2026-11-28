# Raport weryfikacyjny

## 2026-11-28 — ETAP 0: środowisko + audyt P00

**Środowisko:** Windows 11 Pro, Python 3.12.10 (`.venv`, base `%LOCALAPPDATA%\Programs\Python\Python312`), SQLite 3.49.1 (bundled), Git 2.56.0. Python 3.15.0 zainstalowany obok, nieużywany przez projekt. Zależności: openpyxl 3.1.5, et-xmlfile 2.0.0, pytest 9.2.0, pluggy 1.7.0, iniconfig 2.3.1, packaging 26.4, pygments 2.21.0, colorama 0.4.6, pip 25.0.1.

**Polecenia i wyniki**
| Polecenie | Wynik |
|---|---|
| instalator `python-3.12.10-amd64.exe` z python.org | Authenticode: Valid (Python Software Foundation); SHA256 `67b5635e…95fb` = digest z oficjalnego `.sigstore`; exit 0 |
| `py -3.12 -m venv .venv`; `python -c "import sys; print(sys.version)"` | 3.12.10 |
| `pip install -r requirements.txt`; `pip check` | exit 0; No broken requirements found |
| `pip install --require-hashes -r requirements.lock.txt` (czysty venv) + `pip check` | exit 0; No broken requirements found |
| `git init`; `git check-ignore` (11 ścieżek) | sekrety, runtime, DB, .venv ignorowane; `.env.example` śledzony |
| `python -m pytest -q` | **21 passed** (0.74 s) |
| `python -m project_flow --root fixtures --mail fixtures/mail/<m>.json --as-of 2026-11-28` dla status_en, status_pl, unknown, injection | exit 0; en/pl/unknown == `demo_output_{en,pl,blocked}.json` (równość JSON; bajtowo po CRLF→LF); injection = DRAFT_REVIEW, draft identyczny z EN |
| `python -X warn_default_encoding -W error::EncodingWarning -m pytest -q` | 20 failed, 1 passed → znalezisko F1 |
| sonda granic na kopiach tymczasowych (skrypt poza repo) | 12/14 zgodne, 2 luki → F2, F3 |

**Audyt — wynik pozytywny:** identyfikacja projektu (dokładnie jeden kod, pełny temat, allowlista nadawców, duplikat projektu w rejestrze → MANUAL_REVIEW); izolacja (wiersz innego projektu → CROSS_PROJECT_ROW, także gdy rejestr wskaże cudzy skoroszyt; evidence wyłącznie z bieżącego projektu; ścieżki absolutne i `../` → INVALID_SOURCE_PATH); dane prywatne poza szkicem; formuły/błędy komórek odrzucone; limity 5 MB / 30 MB działają; treść maila nie wpływa na wynik; wszystkie wyjątki mapowane na kody bez danych wrażliwych; plik źródłowy niezmieniony.

**Znaleziska (poprawki zaproponowane, niewdrożone)**
| ID | Waga | Przyczyna | Minimalna poprawka |
|---|---|---|---|
| F1 | średnia | `tests/test_core.py:14,80,81` — `read_text()/write_text()` bez `encoding`; na tej maszynie locale = cp1250. Fixture UTF-8 z „Ł” lub „Ę” → `UnicodeDecodeError`; obecny `status_pl.json` dekoduje się jako mojibake (test przechodzi, bo body jest ignorowane). | `encoding='utf-8'` w 3 miejscach (poprawność testu, nie osłabienie). |
| F2 | niska–średnia | `core.py:61` — `startswith('xl/externalLinks/')` rozróżnia wielkość liter, a nazwy części OPC nie. `xl/ExternalLinks/…` → DRAFT_REVIEW. Brak wykonania kodu (`keep_links=False`), ale łamie kontrakt „no links”. | Porównywać `x.filename.lower()` z prefiksami w małych literach. |
| F3 | niska (decyzja) | Połączenia danych (`xl/connections.xml`, `xl/queryTables/`) nie są odrzucane — wartości odświeżane z zewnętrznych źródeł wyglądają jak literały. | Dodać do warunku ACTIVE_CONTENT (wymaga decyzji: EXCEL.md dopuszcza „trusted refreshed exports”). |
| F4 | niska | Brak testów regresji dla: ACTIVE_CONTENT, SOURCE_TOO_LARGE, MISSING_SHEET, SCHEMA_MISMATCH, INVALID_ROW, INVALID_DATE, INVALID_PUBLIC_SUMMARY, MISSING_PUBLIC_STATUS, EMPTY_SNAPSHOT, UNSUPPORTED_LANGUAGE, nieznany projekt, uszkodzony rejestr. Pierwsze dwa to granice bezpieczeństwa (CLAUDE.md: testy najpierw). | Dodać testy parametryzowane (najpierw F2/F3 jako czerwone). |

**Niespójności dokumentacji:** D1 EXCEL.md: `public_status` „optional”, kod wymaga go przy `public_approved=YES`. D2 EXCEL.md: „blank public_summary means private”, kod przy YES odrzuca cały snapshot. D3 EXCEL.md/README: „exact project_id”, kod akceptuje `[demo-a]` (normalizacja do wielkich liter). D4 README tworzył venv przez `py -3` (tu 3.15) — poprawione. D5 poprzedni raport bez wersji Pythona — uzupełnione. D6 provenance: tylko data `as_of`, brak znacznika UTC odczytu — do P01 (`fetched_at`).

**Obserwacje bez zmiany kodu:** `except Exception` → `INPUT_OR_SOURCE_ERROR` bez diagnostyki (do P01: zapis klasy błędu w `source_checks`); CLI zawsze exit 0; adnotacja `mail: dict` przy akceptowanym `None`; `public_summary` może zawierać znaki nowej linii (pole zatwierdzane, przegląd człowieka).

**Propozycje oczekujące na akceptację**
- `.gitignore`: dopisać `*.xls`, `*.xlsx`, `*.xlsm`, `!fixtures/**/*.xlsx`, `~$*`, `*.eml`, `*.msg` (ochrona przed przypadkowym commitem realnych danych).
- `.claude/settings.json` — reguły to zabezpieczenie pomocnicze, nie izolacja. Według dokumentacji Claude Code: reguły `Read` obejmują narzędzia wbudowane oraz rozpoznawane `cat/head/tail/sed/tee` w Bash, ale **nie** skrypty Python/Node otwierające pliki ani polecenia bez nazwy pliku (`grep -r`); sandbox OS działa tylko na macOS/Linux/WSL2 (na natywnym Windows polecenia są niesandboxowane). Prawdziwe sekrety i dane firmowe muszą pozostać poza tą maszyną/katalogiem.
```json
{
  "permissions": {
    "disableBypassPermissionsMode": "disable",
    "deny": [
      "Read(.env)", "Read(.env.*)", "Read(!.env.example)",
      "Read(./private/**)", "Read(./runtime/**)", "Read(./logs/**)",
      "Read(**/secrets/**)", "Read(*.pem)", "Read(*.key)", "Read(*.pfx)", "Read(*.p12)",
      "Read(~/.ssh/**)", "Read(~/.aws/**)", "Read(~/.azure/**)", "Read(~/.git-credentials)",
      "Edit(./.claude/settings.json)", "Edit(./.claude/settings.local.json)",
      "PowerShell(Get-Content *.env*)", "PowerShell(Get-Content *private*)", "PowerShell(Get-Content *runtime*)",
      "PowerShell(Select-String *.env*)", "PowerShell(Copy-Item *.env*)"
    ],
    "ask": [
      "Bash(git commit *)", "Bash(git push *)", "Bash(git remote *)",
      "PowerShell(git commit *)", "PowerShell(git push *)", "PowerShell(git remote *)"
    ]
  }
}
```
  Mocniejsza izolacja (opcja): Claude Code w WSL2 z `sandbox.enabled: true`, `sandbox.filesystem.denyRead` dla powyższych ścieżek, `sandbox.network.allowedDomains` tylko na czas instalacji (pypi.org, files.pythonhosted.org), `sandbox.allowUnsandboxedCommands: false`.

**Ograniczenia:** brak pomiaru coverage (bez dodatkowych bibliotek); logika MISSING_SHEET…EMPTY_SNAPSHOT zweryfikowana tylko czytaniem kodu; nie przetestowano świeżej instalacji na innej maszynie ani wywołania skilli `.claude`; brak sieci/Graph/SMTP/AI/DB w P00 (zgodnie z zakresem).

---

## 2026-11-28 — weryfikacja dostawcy starter kitu (historyczna, wersja Pythona niepodana)

Executed in local Python environment with openpyxl 3.1.5 and pytest 9.0.2.

- `python -m pytest -q`: 21 passed. Initial run exposed missing worksheet dimensions in fixture exports; reader fixed to support absent dimension metadata while checking row/header width. Tests rerun successfully.
- English CLI demo: DRAFT_REVIEW, 4 evidence references, no private fields, no unapproved internal date, send_enabled=false.
- Unauthorized project CLI demo: MANUAL_REVIEW, no evidence or draft.
- Polish, invalid snapshots, stale/future dates, formula rejection, duplicate IDs, path traversal, unauthorized sender, mail injection ignored, read-only source: covered by regression tests.
- No network calls or runtime model in demonstrator. No live Graph, SMTP, database, dashboard, concurrency, identity verification or actual AI integration tested. P00 is a reference core, not security certification or production-ready.
- Public summary text is supplied by trusted fixture authors; actual access controls and approval for that field are required before production. CLI sender is simulated. Exact status subject only; ignores body and requires review against original message. Snapshot staleness rule is deliberately conservative.
- Python dependencies were available locally; fresh Windows install and Claude Code skills invocation not executed in this environment. Commands provided for reproduction.

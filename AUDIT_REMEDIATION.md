# ProjectFlow AI — usunięcie znalezisk audytu

**Autor:** Michał Gomółka (Product Owner) · implementacja: Claude Code · 30 listopada 2026

**Zakres:** audyt Codex commitu `5a241cb` (gałąź `feature/uat`), 13 znalezisk ([oryginał audytu](audits/codex-initial/AUDIT_REPORT.md)). Poprawki są na gałęzi `fix/audit-hardening`, opartej na `feature/uat`.

**Wynik:** wszystkie 13 znalezisk zamknięto technicznie i potwierdzono testami regresyjnymi. Każdy błąd odtworzono najpierw na audytowanym `5a241cb` w osobnym worktree, potem przygotowano test, poprawkę i pełną regresję. Pięć znalezisk wymaga jeszcze decyzji Product Ownera lub IT, opisanych w sekcji „Ryzyka i decyzje”. Nie jest to decyzja wydania: publikacja, tag i scalenie do `main` wymagają osobnej zgody PO.

## Oryginalne raporty — bez zmian

Raporty audytu zapisano w commicie `61621a0` bajt w bajt (`.gitattributes`: `audits/codex-initial/** -text`).

| Plik | SHA-256 |
|---|---|
| `AUDIT_REPORT.md` | `637a4ccdf0ca7dea7df8154fd5a96dc8a02c3338a6db8e47f2a8c7995c42c4ed` |
| `CLAUDE_TASKS.md` | `829e91185520f3bc81a9727b68c93e5e75c88590e92328783c3263b3d6a3f619` |
| `EXECUTIVE_SUMMARY.md` | `afe57f805313a640522bf280d306c546e7a2f71db26e5a783e22249fe17b15ad` |
| `FINDINGS.json` | `ef5d699f6511bafc92e83c9b20f1246c3e80805d1a12ae8b0de6410a54ecba7c` |

## Tabela znalezisk

| ID | Prio | Znalezisko | Status | Commit | Główne zmienione pliki | Test regresyjny | Odtworzenie na `5a241cb` |
|---|---|---|---|---|---|---|---|
| PF-001 | HIGH | Pulpit zakupów pomija ACL materiałów | Zamknięte | `a8a81f8` | `acl.py`, `web/data.py`, `reports.py`, `copilot.py`, `dashboard.html` | `tests/test_purchasing_acl.py` (8) | materiał Rozruchu i ID ukrytego zadania na pulpicie zakupów oraz w Copilocie (5/7 testów pada) |
| PF-002 | HIGH | Administrator ma dostęp do treści arkusza przez kreator | Zamknięte · ryzyko rezydualne | `443eaa3` | `control.py`, `connect.py`, `web/connect_views.py`, `web/admin.py`, `web/auth.py` (kontrola v18) | `tests/test_admin_content_isolation.py` (5) | ADMIN bez roli widział `SN-000731` w kroku 5 kreatora |
| PF-003 | HIGH | VERIFIED bez dowodu zgodności domeny | Zamknięte offline · atestacja IT | `a7c3c50` | `mail_providers.py`, `mailcenter.py`, `web/auth.py` (kontrola v19), `admin_mail.html` | `tests/test_sender_trust.py` (26) | brak `header.from`, brak domen i obcy nagłówek → VERIFIED |
| PF-004 | HIGH | Spóźniony import zastępuje nowszy snapshot | Zamknięte | `1e89e8f` | `store.py` (dane v11), `connect.py`, `source_io.py` | `tests/test_import_chronology.py` (5) | starszy odczyt zapisany po nowszym → NEW, termin 05.12 zamiast 08.12 |
| PF-005 | HIGH | Backup zgłasza sukces dla nieweryfikowalnego archiwum | Zamknięte | `bfe1eec`, `aeb210e` | `ops.py` | `tests/test_backup_integrity.py` (5) | opublikowany ZIP odrzucony przez `verify_backup`, pozostały `.part`, kolizja nazw |
| PF-006 | MEDIUM | Karty urządzeń z osobną projekcją i widocznością | Zamknięte · lista pól do PO | `4aee19d` | `acl.py`, `connect.py`, `connect_views.py`, `cards.html`, `docs/ACL.md` | `tests/test_device_cards_acl.py` (4) | rozruch widział numery seryjne AKPiA; brak proweniencji (4/4 testów pada) |
| PF-007 | MEDIUM | Rezerwacja LOCAL nie wyklucza startu i restore | Zamknięte | `562658b` | `ops.py`, `web/__main__.py` | `tests/test_home_lock.py` (3, prawdziwe procesy) | drugi proces wykonał `prepare` w trakcie cudzego odtwarzania |
| PF-008 | MEDIUM | Powtarzane odczyty i blokujące I/O | Zamknięte · SLA do PO | `2273c62` | `web/app.py`, `web/data.py`, `model.py`, `reports.py`, `web/forms.py`, 5 modułów widoków, `tools/bench_http.py` | `tests/test_performance_paths.py` (4) | 3 projekcje na pulpit, odświeżanie blokowało pulpit innego użytkownika o 1,27 s |
| PF-009 | LOW | Przycisk importu poszerza ekran | Zamknięte | `8803aad` | `import.html` | `tests/test_import_layout.py` (1) + Chromium 320/390/535 px | ścieżka w przycisku (audyt: 505 px przy 390 px) |
| PF-010 | MEDIUM | Graph nie kontynuuje po limicie stron | Zamknięte offline | `868e7bd` | `mail_providers.py`, `mailcenter.py`, `integrations.py` | `tests/test_mail_sync_batches.py` (4) | skrzynka 25 stron: każdy przebieg FAILED, 0 wiadomości |
| PF-011 | MEDIUM | Dokumentacja i bramki bez jednej wersji wydania | Zamknięte | `2c5dd3e` + dokumenty wydania | CI Windows + Linux, `test_uat.py` (UAT-05), `admin.py` (wersja), manifest wydania | UAT-05 sprawdza AT_RISK; CI na obu systemach | asercja UAT sprawdzała tylko obecność zadania; CI tylko Linux |
| PF-012 | MEDIUM | Weryfikacja kopii bez limitów i walidacji struktury | Zamknięte | `599d3ba` | `ops.py` | `tests/test_backup_verification.py` (14) | 12/14 przypadków: duplikaty, budżety, schemat, miejsce, pełny odczyt 48 MiB do pamięci |
| PF-013 | MEDIUM (hipoteza) | Świeżość odczytu a świeżość biznesowa | Zamknięte technicznie · progi do PO | `6185b94` | `model.py`, `core.py`, `web/data.py`, `_ui.html`, `dashboard.html`, `project.html` | `tests/test_business_freshness.py` (6) | widoczny był tylko czas odczytu (6/6 testów pada) |

## Co zmieniono — w skrócie

- **PF-001 i PF-006 — izolacja działów.**
  - `acl.filter_state` rzutuje teraz pola, nie tylko rekordy: usuwa powiązania z niewidocznymi zadaniami.
  - Ryzyka materiałowe liczone są na tej projekcji. Test nieingerencji: zmiana ukrytego zadania nie zmienia niczego, co widzi zakup.
  - Karty urządzeń oceniają każdy rekord osobno. Rekordy innych działów mają tylko pola współdzielone przez relację, a konflikt źródeł jest pokazany wprost.
  - Szczegóły: [docs/ACL.md](docs/ACL.md).
- **PF-002 — administrator a treść danych.**
  - Treść arkuszy widzi i import zatwierdza tylko operator danych wyznaczony przez innego administratora.
  - Uprawnienie jest sprawdzane w każdym kroku kreatora i ponownie w transakcji zatwierdzenia.
  - Samonadanie roli, wyznaczenia operatora i roli kierownika nowego projektu jest odrzucane i audytowane.
- **PF-004 — chronologia importów.** Numer obserwacji jest rezerwowany przed odczytem pliku. Wynik starszy od już zapisanego, zarówno sukces, jak i błąd, nie wywołuje skutków (`SUPERSEDED`).
- **PF-005 i PF-012 — kopie zapasowe.**
  - Każdy plik jest czytany raz, a skrót liczony z tych samych bajtów.
  - `.part` przechodzi weryfikację przed publikacją; błąd usuwa `.part` bez naruszania poprzednich kopii.
  - Weryfikacja i odtwarzanie działają strumieniowo, z budżetem zasobów, walidacją manifestu i kontrolą miejsca na dysku przed jakąkolwiek zmianą.
- **PF-007 — blokada katalogu.** Systemowa blokada `home.lock` obejmuje start, migracje i odtwarzanie. Po awarii procesu kolejny przejmuje blokadę i dokańcza dziennik.
- **PF-003 i PF-010 — poczta.**
  - Oceniany jest tylko wynik zaufanego serwera odbiorczego (`authserv-id`) — fail-closed.
  - Synchronizacja działa partiami z trwałym checkpointem `nextLink`.
- **PF-008 i PF-013 — odczyt.**
  - Jedna projekcja na żądanie; widoki projektu liczone po jednym naraz (konwój GIL); ciężkie operacje w puli wątków.
  - Aktualność techniczna i biznesowa są pokazywane osobno, a stare rekordy oznaczone „potwierdź u właściciela”.
  - Pomiary: [docs/PERFORMANCE.md](docs/PERFORMANCE.md).
- **PF-009 — kreator importu.** Ścieżka pliku przeniesiona poza przycisk. W przeglądarce (DEMO-D, kroki 3–10, 320/390/535 px) `scrollWidth` był równy `clientWidth` w każdym kroku.
- **PF-011 — wydanie.**
  - CI na Linux i Windows dla tego samego drzewa.
  - UAT-05 sprawdza gotowość zadania, nie tylko jego obecność.
  - Wersja 0.1.0-alpha.2, manifest wydania z SHA, schematami i wynikami.

## Zmiany istniejących testów (bez osłabiania asercji)

- `tests/test_control.py`: oczekiwana wersja schematu kontroli 17 → 19 (migracje v18 i v19).
- `tests/test_uat.py`:
  - fixture: import przez kreator wykonuje wyznaczony operator danych (PF-002);
  - UAT-07: kompletne metadane uwierzytelnienia z zaufanej makiety (PF-003), asercja „uwierzytelniony” bez zmian;
  - UAT-05: **wzmocniona** asercja gotowości (PF-011).
- `tests/test_live_mail.py`: pomocnik Graph konfiguruje zaufany serwer makiety; nagłówek SPOOF pochodzi od zaufanego serwera, który zgłasza błąd. Asercje bez zmian.

Każda z tych zmian dotyczy danych wejściowych lub konfiguracji wymaganej przez nową, ostrzejszą regułę. Żadna asercja nie została usunięta ani poluzowana.

## Weryfikacja końcowa

| Obszar | Polecenie lub dowód | Wynik |
|---|---|---|
| Pełna regresja, Windows | `python -X warn_default_encoding -m pytest -q` | **624 passed, 5 skipped** (live, bramkowane) |
| Regresja, Linux (GitHub Actions) | job `pytest (ubuntu-latest)` | zob. [VERIFY.md](VERIFY.md) i manifest wydania |
| Core CLI | `python -m project_flow --root fixtures --mail fixtures/mail/status_en.json --as-of 2026-11-28` | exit 0, `send_enabled: false`; zapis trwały: drugi przebieg `already_processed: true` |
| DEMO (P02/P03) | `python -m project_flow.demo` + raporty przykładowe | exit 0, 11 kroków, raporty bez zmian |
| DEMO-D | `demo_d`, `demo_e2e`, `demo_scheduler` | exit 0; raporty odtwarzalne (dwa przebiegi identyczne); e2e zawiera podstawę zaufania nadawcy |
| DEMO-E | `python -m project_flow.demo_e` | exit 0; schematy dane 11 / kontrola 19; odtwarzalny |
| UAT | `tests/test_uat.py` (8) | PASS, w tym UAT-05 z gotowością AT_RISK |
| Bezpieczeństwo i ACL | `test_purchasing_acl`, `test_device_cards_acl`, `test_admin_content_isolation`, `test_sender_trust` + dotychczasowe | PASS |
| Integralność i współbieżność | `test_import_chronology` (dwa połączenia SQLite z barierą), `test_home_lock` (procesy), `test_performance_paths` (serwer Uvicorn) | PASS |
| Backup i restore | `test_backup_integrity`, `test_backup_verification`, `test_operations` | PASS |
| Przeglądarka | Chromium (panel przeglądarki), DEMO, kreator 3–10 przy 320/390/535 px | brak przewijania poziomego |

## Ryzyka i decyzje

| Obszar | Ryzyko lub decyzja | Właściciel |
|---|---|---|
| PF-002 | Przy jednym administratorze, który zakłada konta i widzi hasła tymczasowe, rozdział obowiązków jest organizacyjny (przegląd audytu). Do ustalenia: model dostępu awaryjnego i właściciel decyzji. | PO + IT |
| PF-003 | `authserv-id` zaufanego serwera w tenancie i sposób przekazania nagłówków przez Graph wymagają atestacji. Do tego czasu poczta Graph jest „niezweryfikowana” (fail-closed). | IT |
| PF-006 | Lista pól współdzielonych przez relację to wartość domyślna pilotażu (`acl.RELATION_FIELDS`). | PO |
| PF-008 | SLA pilotażu nie jest uzgodnione; propozycja w `docs/PERFORMANCE.md`. Pomiar z jednej maszyny. | PO |
| PF-012 | Manifest wykrywa uszkodzenie, nie pochodzenie. Wymagany zaufany nośnik i szyfrowanie; podpis kopii to decyzja na etap pilotażu. | IT |
| PF-013 | Progi aktualności biznesowej i kolumny dat w źródłach dodatkowych ustala PO z właścicielami danych. | PO |
| Integracje live | Bez prawdziwego tenantu, SMB, płatnego AI i wysyłki (zgodnie z zasadami projektu). | IT po zgodzie |

Szczegóły pochodzenia każdej decyzji: [audits/codex-initial/FINDINGS.json](audits/codex-initial/FINDINGS.json).

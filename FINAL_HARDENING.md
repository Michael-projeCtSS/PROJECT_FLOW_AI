# ProjectFlow AI — Alpha 2 final hardening

**Autor:** Michał Gomółka (Product Owner) · implementacja: Claude Code · 30 listopada 2026

**Baza:** kandydat `release/v0.1.0-alpha.2` @ `9b86b99`, który niezależna kontrola potwierdziła (Windows CI 624/5, Linux CI 623/6). **Gałąź:** `fix/alpha2-final-hardening`.

**Metoda:** każde znalezisko najpierw odtworzono testem na `9b86b99` albo wykazano, dlaczego nie jest błędem. Dalsze kroki: poprawka, osobny commit i pełna regresja. Statusy: CONFIRMED, FIXED, NOT_REPRODUCIBLE, ACCEPTED_RESIDUAL_RISK, BLOCKED.

## Wynik

| ID | Prio | Obszar | Status | Dowód | Commit | Testy |
|---|---|---|---|---|---|---|
| A01 | HIGH | Rozdział obowiązków | CONFIRMED → **FIXED**; tryb BOOTSTRAP i administrator systemu operacyjnego: **ACCEPTED_RESIDUAL_RISK** | HTTP na `9b86b99`: konto założone przez administratora dostaje rolę i treść projektu (200); reset hasła kierownika daje logowanie jako kierownik (303); samonadanie MAIL_TRIAGE przechodzi | `bf49853` | `tests/test_duty_separation.py` (8) |
| A02 | HIGH | Chronologia statusów integracji | ścieżka DEFERRED: CONFIRMED → **FIXED**; FAILED i spóźniony sukces: **NOT_REPRODUCIBLE** (chronione już przez SUPERSEDED z PF-004) | dwa połączenia z barierą w pobieraniu: spóźnione DEFERRED nadpisało nowszy UNCHANGED | `dc8bdae` | `tests/test_status_chronology.py` (4) |
| A03 | HIGH | Zatwierdzanie importu | CONFIRMED → **FIXED** | drugie połączenie zapisuje dane w trakcie parsowania przy zatwierdzaniu: starszy podgląd zapisany ponad nowszym importem, ponad B→C→B i ponad innym podglądem; ustawienia zmienialne w trakcie importu | `416bcbd` | `tests/test_import_commit_race.py` (6) |
| A04 | MEDIUM | Parser Authentication-Results | CONFIRMED → **FIXED** | VERIFIED dla samego `header.i`, powtórzonych właściwości, sprzecznych wyników DKIM, niezamkniętego komentarza i domeny nadrzędnej `header.d=com` | `ea5ca91` | `tests/test_sender_trust_parser.py` (14) |
| A05 | MEDIUM | Spójność kopii | CONFIRMED → **FIXED** (+ błąd zapisu konfiguracji w Windows znaleziony testem) | `verify_backup` akceptował kopię z uszkodzoną bazą i niezgodnym schematem przy zgodnych skrótach; zapis `config.json` w trakcie kopii zgłaszał `PermissionError`; odczyt podmienianego `config.json` przez kopię zgłaszał surowy `PermissionError` (Windows CI) zamiast ponowienia | `0a5a6f0`, `19e8040`, poprawka CI | `tests/test_backup_consistency.py` (6) |
| A06 | MEDIUM | ACL kart urządzeń | wyciek przez pole złączenia: **NOT_REPRODUCIBLE**; rodzaje bez listy i konfiguracja relacji: CONFIRMED → **FIXED** | wartość złączenia zawsze równa się kluczowi karty z własnego rekordu (sprawdzone dla każdej roli UAT); przekazanie innych działów pokazane z identyfikatorem; relacja na numerze seryjnym przyjęta | `41b71db` | `tests/test_card_relation_fields.py` (5) |
| A06+ | — | Spójność z asystentem | znalezione przy A06, CONFIRMED → **FIXED** | „Lista I/O” automatyka kończyła się HTTP 500 (walidator dowodów odrzucał własne dane) | `5c7e60c` | `tests/test_copilot_consistency.py` (2) |

Żadne znalezisko nie ma statusu BLOCKED.

## Co zmieniono

### A01 — rozdział obowiązków

- **Kontrola v20:**
  - `users.credential_issuer`: kto wydał bieżące hasło; dla istniejących kont odtworzone z audytu;
  - `organization.duty_separation`: BOOTSTRAP → ENFORCED, bez powrotu;
  - `access_requests`: trwałe wnioski.
- **Tryb ENFORCED** włącza się, gdy istnieje dwóch niezależnych administratorów (żaden nie wydał hasła drugiemu). Uprzywilejowane zmiany stają się wnioskami:
  - role w projektach, także kierownik nowego projektu;
  - operator danych;
  - MAIL_TRIAGE i AI_EXTERNAL;
  - rola i nowe konto ADMIN;
  - reset hasła i reaktywacja kont uprzywilejowanych.
- **Zatwierdzenie:** inny i niezależny administrator, nie cel wniosku i nie wystawca hasła celu. Reguły są sprawdzane ponownie w transakcji wykonania, odmowa trafia do audytu.
  - Gdy wnioskodawca sam wydał hasło celu, zatwierdzenie wydaje nowe hasło, które widzi tylko zatwierdzający.
  - Reset hasła konta uprzywilejowanego pokazuje hasło tylko zatwierdzającemu.
- **Tryb BOOTSTRAP** (nowa instalacja) pozwala skonfigurować system jednej osobie. Uprzywilejowane zmiany są oznaczone w audycie i w interfejsie. Samonadanie roli, operatora danych, MAIL_TRIAGE i roli kierownika jest odrzucane zawsze.
- **Konsola systemu operacyjnego:** `--add-user` tworzy niezależnego administratora (wystawca `console`); `ops emergency-access` to dostęp awaryjny z uzasadnieniem i wpisem w audycie. Szczegóły: [docs/DUTIES.md](docs/DUTIES.md).

### A02 — chronologia statusów

**Kontrola v21:** pole `observation` w `source_status` i `source_access`. Zapis statusu to jedna warunkowa instrukcja `UPSERT ... WHERE excluded.observation >= observation`. Obejmuje OK, UNCHANGED, FAILED, DEFERRED, `next_retry_at`, `deferrals`, poziom dostępu i metadane ostatniego odczytu. Czas ostatniego sukcesu jest przenoszony w SQL, bez wyścigu odczyt–zapis.

### A03 — zatwierdzanie importu

- Aktualność podglądu jest sprawdzana w transakcji danych, która zapisuje snapshot (`expected_activation`). Nieaktualny podgląd daje błąd `STALE_PREVIEW`, token wraca do `PENDING` i nie powstają zdarzenia.
- Wersja ustawień jest sprawdzana w transakcji rezerwacji. Zmiana ustawień jest zablokowana, gdy import jest w stanie `COMMITTING`.
- Finalizacja nie nadpisuje nowszych ustawień.
- `recover_imports` po restarcie: zachowanie bez zmian, teraz pokryte testem.

### A04 — parser

- Komentarze, także zagnieżdżone, są usuwane w całości.
- Niejednoznaczne dane dają UNVERIFIED: niezbalansowane nawiasy, powtórzona właściwość, niepoprawna domena, sprzeczny DKIM tej samej domeny.
- DKIM liczy się tylko z `header.d`.
- Wyrównanie domen: ta sama domena albo jej subdomena, nigdy domena nadrzędna (bez listy sufiksów publicznych).
- Poczta live pozostaje wyłączona do atestacji IT.

### A05 — kopie

- Weryfikacja przed publikacją, w `ops verify` i przed odtworzeniem rozpakowuje bazy i sprawdza:
  - `integrity_check`;
  - `foreign_key_check`;
  - zgodność `user_version` z manifestem.
- Kopie wykonane podczas importów odtwarzają się do świeżego katalogu i są spójne po `recover_imports`.
- Zapis konfiguracji w trakcie kopii czeka zamiast zgłaszać błąd.
- Sprawdzono też prawdziwe odtworzenie i ponowne uruchomienie przez HTTP.

### A06 — karty urządzeń

- Rodzaje rekordów bez listy pól współdzielonych są domyślnie ukryte.
- Pole złączenia nie jest już dopuszczane automatycznie.
- `add_relation` przyjmuje tylko pola z listy współdzielonej danego rodzaju. Relacje I/O, FAT/SAT, zmian i dokumentów (UAT, DEMO-D) działają bez zmian.
- Asystent, wyszukiwanie i raporty stosują regułę rekordową.

## Zmiany istniejących testów (bez osłabiania asercji)

- `tests/test_control.py`: oczekiwana wersja schematu kontroli 19 → 21 (migracje v20 i v21).
- `tests/test_backup_verification.py`: „poprawne archiwum” w teście schematu manifestu zawiera teraz prawdziwe małe bazy SQLite. Fałszywe bajty słusznie przestały być poprawną kopią; asercje bez zmian.

## Weryfikacja końcowa

| Obszar | Polecenie lub dowód | Wynik |
|---|---|---|
| Pełna regresja (Windows) | `python -X warn_default_encoding -m pytest -q` | **669 passed, 5 skipped** (live, bramkowane); `pip check` bez błędów |
| PF-001–PF-013 (regresja) | pliki testów remediacji audytu Codex w pełnym przebiegu | PASS |
| ACL | `test_purchasing_acl`, `test_device_cards_acl`, `test_card_relation_fields`, `test_copilot_consistency`, `test_admin_content_isolation`, `test_duty_separation` | PASS |
| Współbieżność | `test_import_chronology`, `test_status_chronology`, `test_import_commit_race`, `test_home_lock`, `test_performance_paths` | PASS |
| Kopie i odtwarzanie | `test_backup_integrity`, `test_backup_verification`, `test_backup_consistency`, `test_operations` | PASS |
| UAT | `tests/test_uat.py` | PASS |
| Demonstracje | core CLI (`send_enabled: false`), DEMO (11 kroków), DEMO-D scenariusz, end-to-end, harmonogram, DEMO-E | exit 0; raporty odtwarzalne; DEMO-E: schemat kontroli 21 |
| Świeża instalacja LOCAL | czysty checkout: `ops init` → kreator przez HTTP → BOOTSTRAP → administrator z konsoli → ENFORCED (v21) → `ops backup` + `verify` + `diagnose` | OK |

## Ryzyka rezydualne (ACCEPTED_RESIDUAL_RISK)

| Ryzyko | Uzasadnienie i kontrola |
|---|---|
| Administrator systemu operacyjnego z dostępem do plików SQLite, katalogu danych lub konsoli | poza granicą aplikacji: może czytać bazy, tworzyć konta z konsoli i nadawać dostęp awaryjny. Ochrona: uprawnienia systemu plików, BitLocker, przegląd audytu (`USER_CREATED_CONSOLE`, `EMERGENCY_ACCESS_GRANTED`) |
| Tryb BOOTSTRAP (instalacja z jednym niezależnym administratorem) | jedna osoba może nadać dostęp do danych, co jest konieczne do skonfigurowania nowej instalacji. Stan jawny w interfejsie i audycie; ENFORCED po dodaniu drugiego administratora z konsoli |
| Wiarygodność osoby, której nadaje się dostęp | aplikacja wymusza dwie niezależne osoby i ponowne wydanie hasła; czy konto należy do realnej osoby, ocenia wnioskodawca i zatwierdzający |
| Wyrównanie domen bez listy sufiksów publicznych | odrzucane są domeny nadrzędne i dane niejednoznaczne. Część poprawnej poczty (np. podpis domeną nadrzędną) bywa „niezweryfikowana”, a kierownik potwierdza ją innym kanałem |
| Integracje live | bez tenantu, SharePoint, skrzynki, SMB i płatnego AI (zakaz w tym etapie) |

## Rekomendacja — Sprint 09 (bez implementacji w tym etapie)

1. **Pilotaż w trybie shadow** według [docs/PILOT_PLAN.md](docs/PILOT_PLAN.md) na jednym projekcie. Warunek: decyzje PO/IT z [HANDOVER.md](HANDOVER.md) i instalacja w trybie ENFORCED (drugi administrator z konsoli przed nadaniem ról).
2. **Atestacja integracji z IT (bez kodu):** `authserv-id` i przekazywanie nagłówków przez Graph (PF-003/A04), Sites.Selected, Mail.Read z RBAC; testy `tests/live` na tenancie testowym po zgodzie.
3. **Operacyjne bramki jakości:**
   - nocny przebieg Windows w CI (Windows jest ok. 8 razy wolniejszy);
   - smoke Chrome dla 7 ról w CI (Playwright offline);
   - pomiar `tools/bench_http.py` na stanowisku pilotażowym i formalne SLA.
4. **Usprawnienia pod pilotaż, bez nowych modułów:**
   - widok listy FAT/SAT z filtrami (rekomendacja audytu Codex dla rozruchu);
   - powiadomienie w aplikacji o oczekujących wnioskach o dostęp;
   - wygasanie dostępu awaryjnego (dziś tylko audyt i ręczne odebranie).
5. **Decyzje PO do domknięcia:**
   - lista pól współdzielonych kart (PF-006/A06);
   - progi aktualności biznesowej (PF-013);
   - polityka kopii: nośnik i ewentualny podpis (PF-012);
   - model dostępu awaryjnego (czas trwania, kto zatwierdza po fakcie).

Scalenie do `main`, tag i publikacja wydania wymagają osobnej decyzji PO.

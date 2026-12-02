# Backlog — kolejność obowiązkowa, jedno zadanie na sesję

Każdy etap: testy regresji + demo + aktualizacja STATUS.md; zaakceptowany diff przed kolejnym etapem. P00 to dostarczony rdzeń; kolejne etapy nie są ukończone.

| ID | Zakres | Kryterium ukończenia | Czytaj |
|---|---|---|---|
| P00 | Offline XLSX → szkic | Testy w repo, brak sieci | EXCEL, ACCEPTANCE |
| P01 | SQLite: snapshoty i idempotencja | ponowne przetworzenie ID nie duplikuje zdarzeń; atomowe transakcje; identyczny hash nie zmienia statusu | ARCHITECTURE, ACCEPTANCE |
| P02 | Diff i routing przekazań | status/revizja/termin zmieniony → zdarzenie do właściwego właściciela; deduplikacja; nieusuwanie danych po błędzie odczytu | WORKFLOWS, EXCEL |
| P03 | Raporty i kontrola terminów | raport dzienny z opóźnieniami, brakami, potwierdzeniami, bez fikcyjnych procentów; clock injectable | WORKFLOWS |
| P04 | Panel FastAPI + HTML | widok projektów, kolejka, źródła, błędy; role/ACL testowane, lokalny interfejs | PRODUCT, SECURITY |
| P05 | Cykl akceptacji | draft → review → approval/reject; blokada po zmianie treści, odbiorcy lub snapshotu; symulowany outbox | SECURITY, ARCHITECTURE |
| P06 | Adapter LLM (mock + wybrany API) | JSON schema, timeout, retry, walidacja claim IDs, budżet; brak modelowych decyzji o ACL/wysyłce | SECURITY, INTEGRATIONS |
| P07 | Adapter plików SharePoint (test tenant) lub lokalny SMB | tylko allowlista, odczyt stabilnego snapshotu; brak zapisu; 429 i awarie obsłużone | INTEGRATIONS, EXCEL |
| P08 | Adapter poczty (test tenant) | polling delta, durable cursor, poprawny reply draft, mailbox scope; brak Mail.Send | INTEGRATIONS, SECURITY |
| P09 | Harmonogram + powiadomienia wewnętrzne | outbox, retry/backoff, dedup, digest, cisza nocna; fake transport, osobna akceptacja IT dla realnej wysyłki | WORKFLOWS, SECURITY |
| P10 | Pilotaż | 1 projekt, 1 skrzynka, shadow mode; backup/restore, audyt, runbook, akceptacja IT | ACCEPTANCE, SECURITY |
| P11 | Opcjonalna wysyłka po akceptacji | osobny feature flag, sprawdzone odbiorcy i snapshot, reconciliation dla niepewnego wyniku, kill switch | SECURITY, INTEGRATIONS |

Stan (2026-11-28): P00 zweryfikowany; P00.1 — PR #1; P01 — PR #2 (baza: P00.1); P02 + P02.1 — PR #3 (baza: P01); P03 + P03.1 — PR #4 (baza: P02); P04 — PR #5 (baza: P03). Sprint 05: Workspace 03 — PR #6 (baza: P04); P04.1 — PR #7 (baza: Workspace 03); Control — PR #8 (baza: P04.1); Connect + DEMO-D — PR #9 (baza: Control); Automate Foundation — PR #10 (baza: Connect). Sprint 06: Sprint 05 Hardening — PR #11 (baza: Automate); P05 Approvals — PR #12 (baza: Hardening); Sprint 07: P05.1 — PR #13, Automate Activation — PR #14, P06 Copilot — PR #15, Mail Center — PR #16, DEMO-D end-to-end — PR #17, lokalny scheduler — PR #18; Sprint 08: stabilizacja — PR #19, kandydat wydania v0.1.0-alpha — draft PR #20 (do `main`, bez scalania), dostawcy AI (ETAP C: Anthropic/OpenAI/Ollama przez mock transport, Centrum konfiguracji AI, asystent z modelem, `docs/AI_PROVIDERS.md`) — PR #21 z bazą `release/v0.1.0-alpha`; źródła Excel na żywo (ETAP D: zatwierdzone foldery, SharePoint przez makiety Graph, odroczenia, `docs/LIVE_SOURCES.md`) — PR z bazą `feature/ai-providers`; kolejne: E poczta, F tryb pracy, G Integration Center, H DEMO-E; plan scalania: `docs/MERGE_PLAN.md`; Automate Activation, P06 Copilot Foundation, Mail Center Preview — kolejne zależne PR. Żaden PR nie jest scalony; kolejne etapy (P04+) dopiero po audycie. P03: raporty dzienny/działu/tygodniowy/analityka/zewnętrzny, JSON/Markdown/HTML, bez wysyłki (harmonogram 07:00/07:30/piątek i digest — P09). P02 zrealizowany etapami: diff i routing Tasks → zależności → przekazania → Documents/Materials/Changes (kryteria akceptacji per arkusz: `docs/EXCEL.md`, Contract v2). Poza zakresem P02: harmonogram, terminy względem zegara i digest (P03), transport (P09).

Audyt Codex `5a241cb` (2026-11-30): CT-01…CT-10 / PF-001…PF-013 zrealizowane na `fix/audit-hardening` — stan, commity i testy w `AUDIT_REMEDIATION.md`. Kandydat: `release/v0.1.0-alpha.2`. Otwarte decyzje przed pilotażem (P10): dostęp awaryjny i delegacja ról (PF-002), atestacja nagłówków poczty w tenancie (PF-003), pola współdzielone kart (PF-006), SLA (PF-008), nośnik i podpis kopii (PF-012), progi aktualności biznesowej (PF-013).

Alpha 2 final hardening (2026-11-30): A01–A06 na `fix/alpha2-final-hardening` — `FINAL_HARDENING.md` (statusy, dowody, ryzyka, rekomendacja Sprintu 09). Przed pilotażem: drugi niezależny administrator z konsoli (tryb ENFORCED).

Sprint 09 (2026-11-30): Engineering Workspace & UX na `feature/sprint-09` (z `804fc08`) — audyt ergonomii, menu według kategorii pracy, pulpity 7 ról, FAT/SAT, rejestr zmian, materiały, źródła danych, zadania dodatkowe, Centrum informacji, wygasanie dostępu awaryjnego, kreator projektu, tryb prosty Excel Connect, asystent kontekstowy, DEMO-F, testy w przeglądarce, pomiar wydajności — `docs/SPRINT_09.md`, `SPRINT_09_REPORT.md`. Dalej: pilotaż shadow i decyzje PO z raportu.

Sprint 10 (2026-12-01): Deployment, Configuration & Pilot Readiness na `feature/sprint-10` (z `b1f6f53`) — instalator Windows, launcher, pierwsze uruchomienie, aktualizacja z PRE_UPGRADE i wycofaniem, ustawienia organizacji, słowniki, polityki pilotażowe (dostęp awaryjny 8/24 h), Centrum diagnostyki, demonstracja dla kierownictwa, dokumentacja IT, PILOT_PLAN_V2, testy zbudowanego pakietu — `docs/SPRINT_10.md`, `SPRINT_10_REPORT.md`. Kandydat: `release/v0.2.0-beta.1`. Dalej: P10 (pilotaż shadow) po decyzjach PO i IT z raportu Sprintu 10.

Sprint 11 (2026-12-01): Professional Simplicity & Project Planning na `feature/sprint-11` (z `f571494`) — menu główne (Pulpit, Projekty, Moje zadania, Informacje, Statystyki, Pomoc) i zakładki projektu, Pulpit „co mam zrobić / co mnie blokuje / co się zmieniło”, szybkie zadania (także bez projektu), statystyki kierownika z listą rekordów za każdą liczbą, automatyczny Gantt (źródło Excel typu Harmonogram, ścieżka krytyczna tylko z kompletnych danych), mapa powiązań, analiza wpływu opóźnień, pomoc offline i kontekstowa, nazwa „ProjectFlow”, dane v13 — `docs/SPRINT_11.md`, `SPRINT_11_REPORT.md`. Dalej: decyzje PO z raportu, P10 (pilotaż shadow).

Po P10 dopiero rozważ automatyczne zewnętrzne potwierdzenia, integrację ERP i inne pliki. Nie rozszerzaj zakresu bez zgody. Każde zadanie można dzielić na mniejsze podzadania; nie pomijaj bram bezpieczeństwa.

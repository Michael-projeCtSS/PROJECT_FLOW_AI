# ProjectFlow AI — decyzja dla Product Ownera

**30 listopada 2026 · Michał Gomółka · audyt `feature/uat` / `5a241cb`**

ProjectFlow AI obsługuje lokalny przepływ danych z Excela przez przekazania między działami, pulpit ryzyk, zatwierdzenia i szkice klienta. Windows zaliczył 536 testów przy 5 świadomie pominiętych testach live. Linux CI zaliczył 535 przy 6 pominiętych. Cztery udokumentowane scenariusze demonstracyjne odtworzyły raporty. W UAT zaliczono 8 testów formularzy. Chrome potwierdził pierwszy start, główne widoki i wybrane działania w DEMO i odizolowanym LOCAL. [PR #29](https://github.com/Michael-projeCtSS/PROJECT_FLOW_AI/pull/29) · [Linux CI](https://github.com/Michael-projeCtSS/PROJECT_FLOW_AI/actions/runs/46323347747)

| Środowisko | Decyzja | Uzasadnienie |
|---|---|---|
| Lokalne testy na danych syntetycznych | **GO** | Aplikacja działa na loopback, obsługuje najważniejsze scenariusze, a demo i regresja dają powtarzalną bazę do poprawek. |
| Pilotaż firmowy z danymi projektowymi | **NO-GO** | Luki widoczności ról, cofnięcie aktualnego stanu przez spóźniony import i ryzyko nieweryfikowalnej kopii. Poczta live ma dodatkową blokadę weryfikacji nadawcy. |
| Produkcja | **NO-GO** | Oprócz blokerów pilotażu brakuje weryfikacji granic w tenancie i na SMB, zatwierdzonego modelu operacyjnego i identyfikowalnego wydania gotowego do wdrożenia. |

**Największa wartość.** Kierownik i montaż widzą wpływ zmiany dostawy na gotowość zadania. Elektryka i automatyka mogą potwierdzić właściwą rewizję, a akceptacja jest związana z wersją i dowodami. Poczta kończy się zatwierdzonym lokalnym szkicem. Aktualna aplikacja nie ma zdolności wysłania go do klienta.

**Najważniejsze ryzyka.** Na danych syntetycznych pulpit zakupów pokazał materiał spoza wspólnej reguły ACL. Administrator techniczny bez roli projektowej widział komórki skoroszytu w kreatorze importu. Starszy równoległy odczyt cofnął termin i wygenerował drugie zdarzenie, a kopia wykonana przy zmianie pliku odpadła na weryfikacji. Adapter poczty sklasyfikował niepełne metadane jako `VERIFIED`. Wpływ na prawdziwy tenant pozostaje niezweryfikowany. [Znaleziska](FINDINGS.json)

**Następny sprint.** Zacząć od dostępu działowego i delegowania podglądu importu, kolejności aktywacji snapshotów, weryfikacji kopii przed publikacją i klasyfikacji nadawcy. Zamknąć sprint dowodami z dokładnego SHA na Windows i Linuksie oraz testami cofania dostępu, równoległego importu i odtwarzania. Integracje firmowe rozpatrzyć po zamknięciu właściwych blokerów. [Zadania](CLAUDE_TASKS.md)

**Kierunek produktu.** Zmierzyć czas przygotowania raportu, czas oczekiwania na przekazanie i liczbę kolizji danych na jednym projekcie. FAT/SAT i rejestr zmian dziś działają jako rejestry XLSX powiązane z urządzeniami. W pierwszej kolejności ocenić osobną listę z filtrami i odnośnikami do dowodów. Rozbudowa do pełnego procesu odbioru ma sens po potwierdzeniu potrzeby podpisów, protokołów i historii powtórnych testów.

Na originie gałąź `release/v0.1.0-alpha` jest starszym baseline'em. `release/v0.1.0-alpha.2` i tagi wydania nie istnieją w widocznych referencjach. Decyzje powyżej dotyczą drzewa `5a241cb` i danych syntetycznych. [Raport techniczny](AUDIT_REPORT.md)


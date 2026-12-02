# Checklista przedwdrożeniowa — v0.2.0-beta.1

Każdy punkt: data, osoba, wynik. Pilotaż startuje, gdy wszystkie punkty mają wynik „OK” albo zaakceptowaną decyzję PO.

## Kod, pakiet i weryfikacja

- [ ] SHA kandydata z [RELEASE_MANIFEST.md](../RELEASE_MANIFEST.md); zielone CI Linux i Windows na tym SHA (w tym krok testu zbudowanego instalatora).
- [ ] Instalator zbudowany z tego SHA; suma SHA-256 zgodna z manifestem, przekazana innym kanałem niż pakiet; decyzja IT o podpisie ([PACKAGING.md](PACKAGING.md)).
- [ ] Instalacja na stanowisku pilotażowym bez uprawnień administratora; katalog danych na dysku lokalnym ([INSTALL.md](INSTALL.md)).
- [ ] Antywirus/EDR firmy nie blokuje `ProjectFlow AI.exe`, `Maintenance.exe` i `runtime\python.exe` (wyjątki tylko decyzją IT).
- [ ] Demonstracja dla kierownictwa obejrzana przez PO ([MANAGEMENT_DEMO.md](MANAGEMENT_DEMO.md)).

## Bezpieczeństwo i dostęp

- [ ] Tryb **ENFORCED**: drugi niezależny administrator dodany z launchera; operator danych wyznaczony przez drugiego administratora (PF-002, [DUTIES.md](DUTIES.md)).
- [ ] Polityka dostępu awaryjnego zaakceptowana (8 h domyślnie, maks. 24 h, przegląd po fakcie) i jej właściciel wskazany.
- [ ] Role projektowe nadane zgodnie z działami; przegląd ekranów każdej roli (ACL — [ACL.md](ACL.md)).
- [ ] Lista pól współdzielonych przez relacje kart potwierdzona przez PO (PF-006, Administracja → Polityki dostępu).
- [ ] Nasłuch tylko na 127.0.0.1; tryb COMPANY nieużywany ([DEPLOYMENT_ARCHITECTURE.md](DEPLOYMENT_ARCHITECTURE.md)).
- [ ] Sekrety (jeśli integracje) wyłącznie w Menedżerze poświadczeń Windows; konfiguracja bez sekretów.

## Dane i źródła

- [ ] Źródła z zatwierdzonych folderów; skoroszyty tylko do odczytu, bez makr.
- [ ] Mapowania zatwierdzone przez operatora danych; relacje sprawdzone w diagnostyce kart.
- [ ] Słownik organizacji (nazwy kolumn, statusy, wyniki FAT/SAT, skróty działów) — wersja aktywna sprawdzona podglądem wpływu.
- [ ] Progi aktualności biznesowej i dni robocze ustawione w Ustawieniach organizacji z właścicielami danych (PF-013).
- [ ] Integracje (jeśli w zakresie): Sites.Selected, Mail.Read z RBAC, `authserv-id` wpisany i zatwierdzony przez IT (PF-003); brak Mail.Send ([IT_INTEGRATIONS.md](IT_INTEGRATIONS.md)).

## Ciągłość działania

- [ ] Polityka kopii ustawiona; pierwsza kopia utworzona i zweryfikowana (`ops verify`); nośnik zaszyfrowany (PF-012).
- [ ] Próba odtworzenia na kopii katalogu zakończona powodzeniem ([BACKUP_RESTORE_ROLLBACK.md](BACKUP_RESTORE_ROLLBACK.md)).
- [ ] Procedura aktualizacji i wycofania przeczytana ([UPGRADE.md](UPGRADE.md)); kopia PRE_UPGRADE istnieje po aktualizacji.
- [ ] Pakiet diagnostyczny wykonany przed startem i zachowany jako punkt odniesienia.
- [ ] SLA (p95 < 500 ms dla 4 użytkowników, ~2000 zadań) potwierdzone pomiarem `tools/bench_http.py` na stanowisku pilotażowym ([PERFORMANCE.md](PERFORMANCE.md)).

## Decyzje formalne

- [ ] PO: zgoda na start pilotażu ([PILOT_PLAN_V2.md](../PILOT_PLAN_V2.md)); decyzje z [SPRINT_10_REPORT.md](../SPRINT_10_REPORT.md) zamknięte na piśmie.
- [ ] IT: zgoda na stanowisko, instalator i integracje w zakresie (lub ich wyłączenie).
- [ ] Bez scalania do `main`, tagu i publikacji wydania bez osobnej decyzji PO.

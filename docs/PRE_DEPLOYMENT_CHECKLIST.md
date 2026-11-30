# Checklista przedwdrożeniowa — v0.1.0-alpha.2

Każdy punkt: data, osoba, wynik. Pilotaż startuje, gdy wszystkie punkty mają wynik „OK” albo zaakceptowaną decyzję PO.

## Kod i weryfikacja

- [ ] SHA kandydata z [RELEASE_MANIFEST.md](../RELEASE_MANIFEST.md); zielone CI Linux i Windows na tym SHA.
- [ ] Czysta instalacja z locka na stanowisku pilotażowym; `pip check` bez błędów; `pytest -q` przechodzi ([INSTALL.md](INSTALL.md)).
- [ ] DEMO uruchomione i obejrzane przez PO: pulpity ról, kreator importu, karty, poczta bez wysyłki.

## Bezpieczeństwo i dostęp

- [ ] Dwa konta administratora; operator danych wyznaczony przez drugiego administratora (PF-002).
- [ ] Ustalony dostęp awaryjny i jego właściciel (decyzja PO/IT).
- [ ] Role projektowe nadane zgodnie z działami; przegląd ekranów każdej roli (ACL — [ACL.md](ACL.md)).
- [ ] Lista pól współdzielonych przez relacje kart potwierdzona przez PO (PF-006).
- [ ] Nasłuch tylko na 127.0.0.1; brak `--allow-remote`.
- [ ] Sekrety (jeśli integracje) wyłącznie w Menedżerze poświadczeń Windows; konfiguracja bez sekretów.

## Dane i źródła

- [ ] Źródła z zatwierdzonych folderów; skoroszyty tylko do odczytu, bez makr.
- [ ] Mapowania zatwierdzone przez operatora danych; relacje sprawdzone w diagnostyce kart.
- [ ] Progi aktualności biznesowej (`workflow.freshness`) i kolumny dat w źródłach dodatkowych ustalone z właścicielami danych (PF-013).
- [ ] Integracje Graph (jeśli w zakresie): Sites.Selected, Mail.Read z RBAC, `authserv-id` wpisany i zatwierdzony przez IT (PF-003); brak Mail.Send.

## Ciągłość działania

- [ ] Pierwsza kopia utworzona i zweryfikowana (`ops verify`); nośnik zaszyfrowany (PF-012).
- [ ] Próba odtworzenia na kopii katalogu zakończona powodzeniem ([BACKUP_RESTORE_ROLLBACK.md](BACKUP_RESTORE_ROLLBACK.md)).
- [ ] Procedura rollbacku przeczytana; kopia PRE_MIGRATION istnieje po aktualizacji.
- [ ] SLA czasów odpowiedzi uzgodnione (PF-008); pomiar `tools/bench_http.py` na stanowisku zapisany.

## Decyzje formalne

- [ ] PO: zgoda na start pilotażu ([PILOT_PLAN.md](PILOT_PLAN.md)).
- [ ] IT: zgoda na integracje w zakresie (lub ich wyłączenie).
- [ ] Bez scalania do `main`, tagu i publikacji wydania bez osobnej decyzji PO.

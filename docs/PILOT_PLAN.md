# Plan pilotażu — v0.1.0-alpha.2 (shadow mode)

**Cel:** sprawdzić, czy ProjectFlow AI skraca ręczne zbieranie statusu i przekazań w jednym projekcie, bez zmiany źródeł prawdy. Excel pozostaje miejscem zmian danych, poczta — kanałem komunikacji. Aplikacja tylko czyta i proponuje, niczego nie wysyła.

## Warunki wejścia (wszystkie wymagane)

1. Zamknięte decyzje z [AUDIT_REMEDIATION.md](../AUDIT_REMEDIATION.md):
   - dostęp awaryjny i właściciel decyzji (PF-002);
   - pola współdzielone kart (PF-006);
   - SLA (PF-008);
   - nośnik kopii (PF-012);
   - progi aktualności biznesowej (PF-013).
   - Jeśli pilotaż obejmuje pocztę live, także atestacja IT nagłówków (PF-003).
2. [Checklista przedwdrożeniowa](PRE_DEPLOYMENT_CHECKLIST.md) podpisana przez PO i IT.
3. Zielone CI (Linux + Windows) na SHA z [RELEASE_MANIFEST.md](../RELEASE_MANIFEST.md) i lokalne `pytest` na stanowisku pilotażowym.

## Zakres

- **Jeden projekt**, jedna instalacja LOCAL, 3–7 osób z rolami: kierownik, 2–4 działy, operator danych, administrator.
- **Źródła:** harmonogram (Tasks) i do 4 źródeł dodatkowych z zatwierdzonego folderu. SharePoint wyłącznie po zgodzie IT (Sites.Selected).
- **Poczta:** na start syntetyczna; Graph tylko do odczytu po atestacji PF-003. Szkice odpowiedzi do klienta wyłącznie w obiegu zatwierdzania, **bez wysyłki**.
- **AI:** tryb lokalny. Model zewnętrzny tylko przy polityce danych projektu i uprawnieniu `AI_EXTERNAL`.

## Przebieg (4 tygodnie)

| Tydzień | Działania | Dowód |
|---|---|---|
| 0 | instalacja ([INSTALL.md](INSTALL.md)), konta, operator danych, mapowanie źródeł, pierwsza kopia i próbne odtworzenie na kopii katalogu | diagnostyka OK, kopia zweryfikowana, protokół odtworzenia |
| 1 | shadow: zespół pracuje jak dotąd, kierownik porównuje pulpit i raport dzienny z ręcznym statusem | lista rozbieżności (źródło, rekord, przyczyna) |
| 2–3 | działy korzystają z „Moje zadania”, potwierdzeń przekazań i kart urządzeń; harmonogram odświeżania włączony | czasy odpowiedzi (`tools/bench_http.py` na stanowisku), audyt, liczba odroczeń źródeł |
| 4 | ocena: KPI, incydenty, decyzja o kolejnym etapie | raport PO |

## Kryteria sukcesu

- Zero przypadków ujawnienia danych spoza zakresu roli (przegląd audytu i zgłoszeń).
- Raport dzienny zgodny z ręcznym statusem; każda rozbieżność wyjaśniona źródłem.
- Pulpit w ramach SLA uzgodnionego przez PO.
- Każda kopia zweryfikowana; próbne odtworzenie zakończone powodzeniem.
- Brak wysłanych wiadomości (kontrola: brak uprawnienia Mail.Send, `send_enabled: false`).

## Warunki przerwania i rollback

Przerwij pilotaż przy:
- ujawnieniu danych spoza roli;
- uszkodzeniu lub niespójności danych bez wyjaśnienia;
- nieudanym odtworzeniu kopii;
- działaniu zewnętrznym bez zatwierdzenia.

Procedura: [BACKUP_RESTORE_ROLLBACK.md](BACKUP_RESTORE_ROLLBACK.md). Ponieważ aplikacja nie zmienia źródeł, zespół wraca do pracy wyłącznie na Excelu i poczcie bez utraty danych biznesowych.

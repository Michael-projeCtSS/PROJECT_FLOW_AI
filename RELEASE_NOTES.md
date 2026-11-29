# ProjectFlow AI — v0.1.0-alpha (kandydat)

**Engineering. Connected.** — autor: Michał Gomółka. Wydanie wewnętrzne do pilotażu lokalnego na danych syntetycznych. Gałąź kandydata: `release/v0.1.0-alpha` (pełna historia sprintów 0–8; stos PR #1–#19 bez zmian).

## Zakres funkcjonalny
- **Silnik (P00–P03)**: odczyt arkuszy XLSX tylko do odczytu, snapshoty z historią aktywacji, idempotencja, diff i routing zdarzeń, przekazania i zależności, raporty dzienne/działów/tygodniowe/analityczne/zewnętrzne.
- **Aplikacja WWW (P04, Workspace 03)**: pulpity zależne od roli, przepływ informacji, dokumentacja, karty urządzeń, historia, raporty; tryb jasny/ciemny; ACL po stronie serwera.
- **Control**: organizacja, działy, użytkownicy, projekty z cyklem życia, rejestr operacyjny, centrum audytu.
- **Connect**: wiele źródeł Excel na projekt, kreator importu w 10 krokach, mapowania i szablony, relacje i karty urządzeń, jeden model skonsolidowany (`model.project_state`), saga importu z odzyskiwaniem.
- **Automate**: edytor, symulator i kontrolowana aktywacja reguł wewnętrznych (kill switch, zgoda kierownika, rejestr wykonań).
- **Zatwierdzenia (P05)**: sprawy 8 typów, niezmienne wersje, powiązanie akceptacji z danymi, potwierdzanie przekazań w aplikacji, unieważnianie przy zmianach.
- **Asystent projektu (P06 Foundation)**: lokalny asystent regułowy z dowodami (bez modelu LLM), interfejs przyszłych dostawców.
- **Centrum korespondencji (podgląd)**: wiadomości syntetyczne, przypisanie z autoryzacją nadawcy, szkice odpowiedzi do zatwierdzenia — bez wysyłki.
- **Harmonogram**: lokalne zadania (odświeżanie, raporty, utrzymanie, reguły, przypomnienia, odzyskiwanie) z fencingiem, idempotencją i kill switchem; **przypomnienia i eskalacje wewnętrzne**.

## Bezpieczeństwo
Zob. `SECURITY.md`. Najważniejsze: brak rzeczywistej wysyłki, brak połączeń z pocztą/SharePoint/modelami AI, nasłuch 127.0.0.1, sekrety poza repozytorium, autoryzacja w transakcjach, dane z arkuszy i wiadomości jako niezaufane.

## Migracje
Automatyczne przy pierwszym połączeniu: baza danych v1→v10, baza kontrolna v1→v12 (test z każdej wersji historycznej). Przed aktualizacją istniejącej bazy wykonaj kopię plików `runtime/*.sqlite` (aplikacja zatrzymana); migracje są jednokierunkowe.

## Wymagania
Windows 10/11, Python 3.12 (zgodność 3.11+), zależności z `requirements.lock.txt` (`--require-hashes`). Uruchomienie demo: `start_demo.ps1`.

## Znane ograniczenia
- Asystent rozpoznaje intencje słowami kluczowymi (bez LLM); integracje z rzeczywistymi dostawcami AI, Microsoft Graph i pocztą — kolejne etapy, domyślnie wyłączone.
- Limit czasu zadań harmonogramu jest kooperacyjny (nie przerywa pojedynczej operacji).
- Raport zewnętrzny korzysta tylko z faktów publicznych źródła głównego.
- Ostrzeżenie testów: Starlette oznacza klienta testowego na `httpx` jako przestarzały (bez wpływu na działanie).

## Weryfikacja kandydata
Wyniki czystej instalacji, testów i uruchomienia: `VERIFY.md` (sekcja „Release baseline v0.1.0-alpha”).

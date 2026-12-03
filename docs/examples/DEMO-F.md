# DEMO-F — projekt automatyki przemysłowej (Sprint 09)

Projekt **WTP-P1** — Pompownia wody technologicznej P1 (projekt syntetyczny). Dane wyłącznie syntetyczne; instalacja LOCAL; wszystkie kroki przez formularze WWW (HTTP, CSRF, sesje). Zegar biznesowy: 2026-12-02 08:30 (Europe/Warsaw). Nic nie jest wysyłane.

Uruchomienie: `python -m project_flow.demo_f --report docs/examples/DEMO-F.md` (CI porównuje raport).

## 1. Projekt z kreatora (szablon „Automatyka przemysłowa”), zespół w tym samym kreatorze
- **utworzono**: True
- **działy**: 7
- **role**:
  - f-akpia: INSTRUMENTATION_ENGINEERING
  - f-automatyk: AUTOMATION_ENGINEERING
  - f-elektryk: ELECTRICAL_ENGINEERING
  - f-kierownik: PROJECT_MANAGER
  - f-montaz: ASSEMBLY
  - f-rozruch: COMMISSIONING
  - f-zakupy: PURCHASING
- **status_projektu**: ACTIVE

## 2. Osiem plików Excel o różnych strukturach (w tym harmonogram z datami planu) — tryb prosty Excel Connect (propozycja z pewnością, potwierdzenie operatora danych)
- **propozycje**:
  - Lista urządzeń: {'Oznaczenie': 'pewne', 'Nazwa urządzenia': 'pewne', 'Szafa': 'pewne', 'Nr seryjny': 'pewne', 'Lokalizacja': 'pewne'}
  - Lista I/O: {'Signal tag': 'pewne', 'Device': 'pewne', 'Signal type': 'pewne', 'Cabinet': 'pewne', 'Channel': 'pewne', 'Drawing': 'pewne'}
  - Lista materiałowa: {'Indeks': 'pewne', 'Opis': 'pewne', 'Zadanie': 'pewne', 'Ilość': 'pewne', 'Status': 'pewne', 'Termin dostawy': 'pewne'}
  - Rejestr dokumentacji: {'Document no': 'pewne', 'Title': 'pewne', 'Revision': 'pewne', 'Status': 'pewne', 'Discipline': 'pewne'}
  - Lista testów FAT/SAT: {'Nr testu': 'pewne', 'Urządzenie': 'pewne', 'Rodzaj': 'pewne', 'Planowany termin': 'pewne', 'Wynik': 'pewne', 'Wykonawca': 'pewne', 'Uwagi': 'pewne'}
  - Rejestr zmian: {'Nr zmiany': 'pewne', 'Opis zmiany': 'pewne', 'Status': 'pewne', 'Urządzenie': 'pewne', 'Zadania': 'pewne'}
  - Harmonogram Excel (daty planu): {'Zadanie': 'pewne', 'Nazwa zadania': 'pewne', 'Start': 'pewne', 'Koniec': 'pewne', 'Start rzeczywisty': 'pewne'}
- **źródła_aktualne**: 9

## 3. Aktualizacja dokumentacji: E-102 rew. B zatwierdzona, schematy elektryczne zakończone
- **asystent**:
  - Zmiany w dokumentacji od 2026-12-01:
  - 2026-12-02 08:30 Przekazanie gotowe do potwierdzenia (status: Oczekuje na rezultat → Do potwierdzenia) — przekazanie H-P1-1
  - 2026-12-02 08:30 Zatwierdzono rewizję dokumentacji (rewizja: A → B) — dokument E-102

## 4. Zmiana listy I/O: nowy sygnał AI-2012, zmiana kanału AI-2011 — panel automatyka
- **zmiany**:
  - AI-2011
  - AI-2012

## 5. Opóźniona dostawa falownika (ETA 2026-12-14 po terminie montażu 2026-12-10)
- **zakupy_dostawy_zagrożone**: True
- **gotowość_montażu**: AT_RISK
- **montaż_dostępność_materiałów**: True

## 6. Zadanie dodatkowe dla automatyka (w aplikacji, poza harmonogramem i plikami)
- **klucz**: LT-1
- **na_pulpicie_automatyka**: True
- **w_harmonogramie**: False

## 7. Zmiana projektowa ZM-P1-02 (PROPOSED) — rejestr zmian: fakty ze źródła i wpływ jako wniosek systemu
- **wpływ**:
  - wymaga decyzji (status PROPOSED w rejestrze)
  - otwarte testy FAT/SAT urządzenia: T-SAT-02

## 8. Wyniki FAT ze źródła rozruchu (zaliczony, NOK z uwagą) — widok FAT/SAT
- **zaliczone**: 1/5
- **niezaliczone**: 1
- **uwaga_ze_źródła**: True

## 9. Pytania do asystenta (lokalny, deterministyczny, z dowodami)
- **automatyk_plc**:
  - Co wpływa na rozpoczęcie programowania (zadania w Twoim zakresie):
  - P1-AU-01 Program PLC i ekrany HMI pompowni — do zrobienia, termin 2026-12-16, gotowość: oczekuje
  - — czeka na: przekazanie H-P1-1 od Elektryka: do potwierdzenia
  - — czeka na: zadanie P1-AK-01 (AKPiA): w realizacji, termin 2026-12-05
  - Otwarta zmiana ZM-P1-01 Zmiana zakresu pomiaru PT-202 na 0–16 bar: zatwierdzona — może wpływać na program
  - Otwarta zmiana ZM-P1-02 Zawór FCV-302: zmiana charakterystyki na stałoprocentową: do decyzji — może wpływać na program
- **rozruch_testy**:
  - Otwarte testy FAT/SAT (4 z 5):
  - T-FAT-02 FAT urządzenie FC-101: Niezaliczony („NOK”), plan 2026-12-11
  - T-FAT-03 FAT urządzenie FT-201: Nieprzeprowadzony („oczekuje”), plan 2026-12-12
  - T-SAT-01 SAT urządzenie XV-301: Nieprzeprowadzony („oczekuje”), plan 2026-12-19
  - T-SAT-02 SAT urządzenie FCV-302: Brak danych, plan 2026-12-19
- **automatyk_dzisiaj**:
  - Nie znaleziono zadań harmonogramu z terminem do 3 dni w danych dostępnych dla Twojej roli.
  - Zadania dodatkowe przypisane do Ciebie:
  - LT-1 Uzgodnić z dostawcą parametry falownika FC-101 dla PLC — zadanie w aplikacji (nie z harmonogramu), otwarte, termin 2026-12-04, priorytet wysoki

## 10. Szkic odpowiedzi do klienta z faktów publicznych — sprawa do zatwierdzenia, bez wysyłki
- **sprawa**: AC-000002
- **tylko_fakty_publiczne**: True
- **przycisk_wysyłki**: False

## 11. Raport tygodniowy i podsumowanie dla kierownika; centrum informacji
- **sekcje_raportu**:
  - Zakończone zadania
  - Nowe zadania
  - Zmiany projektowe
  - Najważniejsze problemy
  - Otwarte decyzje
  - Zagrożenia kolejnego tygodnia
  - Opóźnienia w przekazywaniu informacji
  - Zadania dodatkowe (aplikacja)
- **podsumowanie**:
  - Podsumowanie tygodnia 2026-11-25 – 2026-12-02 (cały projekt, dane: pełne).
  - Zakończone w tym tygodniu:
  - P1-EL-01
  - Nowe zagrożenia i blokady:
- **centrum_informacji**:
  - Wymagane działanie: 1
  - Zatwierdzenie: 0
  - Zagrożenie terminowe: 2
  - Ostrzeżenie: 1
  - Informacja: 7

## 12. Harmonogram (wykres Gantta) generowany automatycznie — paski z dat planu, terminy, kamienie milowe, zależności
- **paski**: 7
- **kamienie_milowe**: 10
- **zależności**: 6
- **po_terminie**:
  - —
- **zagrożone**:
  - P1-AS-01
- **zakończone_po_aktualizacji**:
  - P1-EL-01
- **dostawa_009101**: 2026-12-14
- **ścieżka_krytyczna**:
  - P1-AK-01
  - P1-AU-01
  - P1-CO-01

## 13. Analiza wpływu opóźnionej dostawy falownika 009101 — bezpośrednio montaż, dalej rozruch
- **bezpośrednio**: True
- **dalsze_etapy**: True
- **porównanie_dat**:
  - ETA 2026-12-14 jest 4 dni po terminie zadania P1-AS-01

## 14. Statystyki kierownika — wskaźniki z odnośnikami do rekordów, bez danych fikcyjnych
- **wskaźniki**:
  - Projekty w realizacji: 1
  - Projekty planowane: 0
  - Projekty zagrożone: 1
  - Zadania zakończone: 1
  - Zadania po terminie: 0
  - Otwarte blokady: 0
  - Oczekujące decyzje: 1
- **zaległe_w_czasie**: False

## 15. Pulpit automatyka: Co mam zrobić? Co mnie blokuje? Co się zmieniło?
- **sekcje**:
  - Co mam zrobić?
  - Co mnie blokuje?
  - Co się zmieniło?
- **zadanie_dodatkowe**: True

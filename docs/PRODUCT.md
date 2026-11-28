# Product / zakres

Projekt dla biura automatyki i elektryki. Najpierw infoflow, później automatyzacje inżynierskie. Pracownik wpisuje dane jeden raz w projekcie, system wyciąga statusy, przypomina i przygotowuje odpowiedzi. Nie zastępuje ERP, EPLAN, PLC ani procesu zatwierdzania dokumentacji.

## Role (do potwierdzenia z firmą)
- Kierownik projektu: zakres, priorytety, zatwierdzone terminy, zewnętrzne zobowiązania.
- AKPiA/elektryka: dokumentacja, rewizje, aparatura, listy I/O, przekazanie do automatyki i montażu.
- Automatyka: programowanie, testy, zależności, techniczne odpowiedzi zatwierdzane przez inżyniera.
- Zakupy/magazyn: zamówienia, ETA, kompletność, przekazanie do montażu.
- Montaż/uruchomienia: gotowość, usterki, odbiór dokumentacji, protokoły.
- Administrator IT: konfiguracja konektorów, kont, logów, polityki, wyłączenie systemu. Nie automatyczna rola kierownika.
- Klient: tylko jawne, zatwierdzone informacje z przypisanego projektu.

## MVP
FR01 katalog projektów, aliasy i autoryzowani nadawcy; FR02 odczyt wersjonowanych XLSX; FR03 klasyfikacja maili i zapytania o status; FR04 odpowiedź PL/EN z dowodami; FR05 kolejka decyzji i zatwierdzeń; FR06 wykrycie zmiany, przekazania i zależności; FR07 raporty dzienne i tygodniowe per rola; FR08 monitoring braków danych i terminów; FR09 audit log; FR10 uprawnienia per projekt. P00 implementuje tylko offline podzbiór FR01–04.

## UI później (P04)
Pulpit: projekty, blokady, decyzje, niepotwierdzone przekazania, wiek danych. Inbox: oryginalna wiadomość, projekt, dowody, proponowany szkic, powód eskalacji, edycja i akceptacja. Projekt: źródła, snapshoty, zmiany i zależności. Nie pokazuj procentu postępu bez zdefiniowanej metody liczenia. Na telefonie: prosty widok spraw do potwierdzenia. Minimalny HTML/Jinja, dopiero później SPA gdy uzasadnione.

## Pomiar pilotażu
Porównaj 2 tygodnie bazowe z 2 tygodniami shadow mode: czas odpowiedzi na klienta, ręczne minuty na raporty, czas oczekiwania między działami, % niepotwierdzonych przekazań, liczba błędnych przypisań, liczba szkiców wymagających korekty, liczba przecieków (cel 0). Cel pilotażu: 100% dowodów dla publikowanych faktów i zero wysyłek bez uprawnienia. Inne cele ustalić po pomiarze bazowym.

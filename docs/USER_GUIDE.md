# Instrukcja użytkownika — ProjectFlow (Sprint 11)

ProjectFlow czyta pliki projektu (Excel) i pokazuje, co jest ważne dla Twojej roli. **Nie zmienia plików Excel i nie wysyła wiadomości.** Każda informacja ma źródło. Pełna pomoc z wyszukiwaniem i zrzutami ekranu jest **w aplikacji: menu → Pomoc** (działa bez internetu).

## Start

Ikona **ProjectFlow AI** (nazwa skrótu instalacji) → **Uruchom** (albo **Otwórz w przeglądarce**, jeśli już działa) → zaloguj się. Przy pierwszym logowaniu ustawisz własne hasło. Po zalogowaniu widzisz **Pulpit**.

## Menu główne

| Pozycja | Do czego |
|---|---|
| **Pulpit** | trzy pytania dla wszystkich Twoich projektów: **Co mam zrobić? Co mnie blokuje? Co się zmieniło?**; szybkie dodanie zadania (nazwa, projekt albo „bez projektu”, osoba, termin); skróty do projektów |
| Projekty | lista Twoich projektów (Przegląd, Harmonogram) |
| Moje zadania | zadania Twoich działów ze wszystkich projektów + zadania dodatkowe |
| Informacje | powiadomienia ze wszystkich projektów; zakładki **Zatwierdzenia** i (kierownik) **Korespondencja** — bez wysyłki |
| Statystyki | (kierownik) wskaźniki i wykresy kierowanych projektów; każda liczba prowadzi do listy rekordów |
| Pomoc | krótkie instrukcje z wyszukiwaniem; „Pokaż ponownie wprowadzenie” |

## Zakładki projektu

Przegląd · **Harmonogram** (wykres Gantta) · Zadania · Dokumentacja · Materiały · Urządzenia · FAT/SAT · Zmiany · **Powiązania** (mapa działów, zadań, dokumentów i urządzeń, wpływ opóźnienia) · **Więcej** (Analiza wpływu, Centrum informacji, Raporty, Historia zmian, Przypomnienia, Źródła danych, Asystent). Zakładki Urządzenia i FAT/SAT są widoczne tylko w projektach, które mają takie listy.

## Harmonogram i analiza wpływu

- Pasek = zadanie z datą startu i końca (ze źródła Excel typu „Harmonogram”); kropka = sam termin (bez wymyślania daty startu); romb = kamień milowy (test FAT/SAT, przekazanie, dostawa).
- Kolory: niebieski zaplanowane, zielony zakończone, czerwony po terminie, bursztynowy zagrożone, szary oczekujące. Czerwona linia pionowa = dzisiaj.
- Ścieżka krytyczna jest pokazywana tylko wtedy, gdy wszystkie powiązane zadania mają daty planu i nie ma cyklu zależności.
- **Analiza wpływu** (przycisk „Wpływ”): kogo może dotknąć opóźnienie — „fakty ze źródła” oddzielone od „wniosków systemu”; bez prognozowania liczby dni.

## Jak czytać pulpit

- **„źródło: …”** — fakt z pliku (np. „Lista materiałowa”).
- **„wniosek systemu”** — coś, co aplikacja wywnioskowała (np. dostawa po terminie zadania). Reguła jest podana obok.
- Kliknięcie pozycji otwiera rekord, sprawę albo źródło.
- **„Oznacz jako przejrzane”** — od tej chwili nowe zmiany będą wyróżnione.

## Informacje (ikona dzwonka)

Każda pozycja odpowiada na pytania: co się zmieniło, dlaczego Cię to dotyczy, czy musisz coś zrobić, do kiedy, kto odpowiada i skąd jest informacja. Kategorie: wymagane działanie, zatwierdzenie, zagrożenie terminowe, ostrzeżenie, informacja.

## Asystent

Przykłady: „Co mam dzisiaj do zrobienia?”, „Co blokuje rozpoczęcie programowania PLC?”, „Które testy FAT/SAT są jeszcze otwarte?”, „Jakie materiały mogą opóźnić montaż?”, „Przygotuj podsumowanie tygodnia dla kierownika.” Asystent odpowiada tylko na podstawie danych Twojej roli. Gdy brakuje mu danych, mówi o tym wprost. Szkic odpowiedzi do klienta trafia do zatwierdzenia i **nie jest wysyłany**.

## Gdy coś się nie zgadza

Sprawdź pasek aktualności danych (data odczytu pliku i data aktualizacji przez właściciela). Jeśli informacja różni się od pliku, zgłoś to kierownikowi lub administratorowi — w pilotażu wpisz to do rejestru ostrzeżeń.

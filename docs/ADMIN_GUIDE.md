# Instrukcja administratora — ProjectFlow 0.3.0-beta.1

## Pierwsze uruchomienie (LOCAL)

1. Zainstaluj (`ProjectFlowAI-Setup-x64.exe`, bez uprawnień administratora Windows) → uruchom **ProjectFlow AI** z pulpitu.
2. Launcher pyta o **katalog danych** (domyślnie `%LOCALAPPDATA%\ProjectFlowAI`, dysk lokalny — nie udział sieciowy). Dane są oddzielone od programu.
3. Launcher pokazuje **kod pierwszego uruchomienia** i otwiera przeglądarkę. Na stronie: kod, nazwa organizacji, Twoje konto administratora (hasło min. 12 znaków; kolejne konta — min. 10).
4. **Działy:** Administracja → Organizacja → Działy (domyślne: kierownictwo, elektryka, automatyka, AKPiA, zaopatrzenie, montaż, rozruch — dopasuj nazwy).
5. **Kopie zapasowe:** Ustawienia organizacji → Kopie zapasowe (liczba kopii, kopia automatyczna co N godzin).
6. **Pierwszy projekt:** Administracja → Projekty → **Nowy projekt** (kreator: szablon, kod i nazwa, klient i daty, kierownik i uczestnicy, działy, harmonogram, podsumowanie). Szkic zapisuje się przy każdym kroku. Albo najpierw **Demonstracja dla kierownictwa** z launchera (osobne dane syntetyczne).
7. Integracje (SharePoint, poczta, AI) **nie są wymagane** — zostają wyłączone do decyzji IT ([IT_INTEGRATIONS.md](IT_INTEGRATIONS.md)).

## BOOTSTRAP i ENFORCED — prostym językiem

- **BOOTSTRAP** (na początku): jest tylko jeden niezależny administrator. Może sam nadawać uprawnienia, bo inaczej nie dałoby się skonfigurować nowej instalacji. Stan jest widoczny w Centrum diagnostyki i w historii operacji.
- **ENFORCED** (docelowo przed pilotażem): są dwaj niezależni administratorzy. Każda zmiana dająca dostęp do danych (rola w projekcie, operator danych, uprawnienie, nowy administrator, reset hasła administratora, reaktywacja) staje się **wnioskiem**, który zatwierdza **druga** osoba.
- **Drugi administrator:** launcher → Więcej → **Dodaj drugiego administratora…** Konto powstaje z konsoli systemu (osoba przy tym komputerze), więc jest niezależne od administratorów aplikacji. Tryb przechodzi w ENFORCED. Nie da się tego obejść w aplikacji: administrator nie może sam zostać „drugą osobą”.
- **Administrator techniczny nie widzi treści projektów.** Treść importu widzi tylko wyznaczony operator danych projektu.

## Codzienna administracja

| Gdzie | Co |
|---|---|
| Centrum diagnostyki | wersja, schematy, miejsce na dysku, ostatnia kopia, harmonogram, źródła, integracje, tryb bezpieczeństwa, wnioski, dostępy awaryjne; **pakiet diagnostyczny** (zanonimizowany, podgląd przed pobraniem) |
| Wnioski o dostęp | zatwierdzanie / odrzucanie wniosków drugiej osoby (licznik w menu) |
| Ustawienia organizacji | dni robocze, próg aktualności biznesowej, szablon i status nowego projektu, przypomnienia, kopie, logo (PNG) |
| Słowniki | firmowe nazwy kolumn, statusy, wyniki FAT/SAT, skróty działów: wersja robocza → kontrola sprzeczności → podgląd wpływu → aktywacja; przywracanie wcześniejszej wersji |
| Polityki dostępu | pola współdzielone kart urządzeń (tylko odczyt), dostęp awaryjny (8 h / maks. 24 h), rejestr i przeglądy |
| Źródła danych | dodanie źródła, import (tryb prosty z propozycją mapowania albo zaawansowany), relacje kart urządzeń; **opcjonalnie** typ „Harmonogram” (istniejący harmonogram Excel: kod zadania, start, koniec, kamień milowy) — paski i ścieżka krytyczna na wykresie Gantta; bez niego Gantt działa na terminach zadań |
| Operacje i kopie | kopia na żądanie, lista kopii; odtwarzanie: [BACKUP_RESTORE_ROLLBACK.md](BACKUP_RESTORE_ROLLBACK.md) |

## Dostęp awaryjny (break-glass)

Tylko z konsoli systemu, z uzasadnieniem: `runtime\python.exe -I -m project_flow.ops emergency-access --home <dane> --username <login> --project <kod> --role PROJECT_MANAGER --reason "<uzasadnienie>" --hours 8` (z katalogu programu). Wygasa automatycznie (maks. 24 h). Po wygaśnięciu inny administrator zapisuje przegląd na pulpicie administratora.

## Aktualizacja, wycofanie, odinstalowanie

**Od 0.3.0-beta.1 aktualizację zatwierdza administrator.** Po instalacji nowej wersji i pierwszym uruchomieniu pulpit administratora pokazuje „Aktualizacja … czeka na Twoją decyzję”. W **Centrum diagnostyki** wybierz „Zatwierdź aktualizację”, „Wycofaj aktualizację” (z ostrzeżeniem o utracie zmian po aktualizacji; bieżące dane trafiają do kopii PRE_ROLLBACK) albo „Zdecyduj później”. Do decyzji poprzednia wersja i kopia PRE_UPGRADE są zachowane, a kolejna aktualizacja jest wstrzymana. Szczegóły: [UPGRADE.md](UPGRADE.md).


[UPGRADE.md](UPGRADE.md) · [INSTALL.md](INSTALL.md) (odinstalowanie zachowuje dane) · [MIGRATIONS.md](MIGRATIONS.md).

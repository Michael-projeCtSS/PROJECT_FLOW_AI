# Rozdział obowiązków (A01, Alpha 2 final hardening)

Trzy obowiązki: **administracja techniczna** (źródła, harmonogram, kopie, konta bez uprawnień), **tożsamość** (hasła) i **dostęp do danych projektowych** (role w projektach, operator danych, MAIL_TRIAGE, AI_EXTERNAL, rola ADMIN).

## Tryby

| Tryb | Kiedy | Zachowanie |
|---|---|---|
| **BOOTSTRAP** | nowa instalacja: mniej niż dwóch niezależnych administratorów | jedna osoba może skonfigurować instalację; każda uprzywilejowana zmiana ma w audycie `"duty_separation": "BOOTSTRAP"`, a strona „Wnioski o dostęp” pokazuje, że rozdział jest nieaktywny |
| **ENFORCED** | istnieje dwóch **niezależnych** administratorów — trwale, także gdy jeden zostanie potem dezaktywowany | każda uprzywilejowana zmiana staje się wnioskiem (`access_requests`, kontrola v20) zatwierdzanym przez drugiego administratora |

**Niezależność:** żaden z dwóch administratorów nie wydał hasła drugiemu (`users.credential_issuer`: `setup` — kreator, `console` — CLI systemu operacyjnego, `system` — konfiguracje syntetyczne lub nieznane, albo login administratora, który założył lub zresetował konto). Drugiego niezależnego administratora tworzy się z konsoli serwera:

```powershell
.\.venv\Scripts\python.exe -m project_flow.web --add-user LOGIN --admin --home KATALOG
```

## Zmiany uprzywilejowane (ENFORCED)

Wnioskiem zatwierdzanym przez drugiego administratora stają się:
- rola w projekcie, także kierownik nowego projektu;
- operator danych;
- MAIL_TRIAGE i AI_EXTERNAL;
- nadanie roli ADMIN i nowe konto administratora;
- reset hasła i reaktywacja konta uprzywilejowanego.

Odbieranie uprawnień i dezaktywacja działają natychmiast. Wniosek wygasa po 7 dniach.

**Zatwierdzający** musi spełniać wszystkie warunki:
- jest aktywnym administratorem;
- nie jest wnioskodawcą ani celem wniosku;
- jest niezależny od wnioskodawcy;
- nie wydał bieżącego hasła celu.

Warunki są sprawdzane ponownie w transakcji wykonania. Odmowa trafia do audytu (`ACCESS_REQUEST_APPROVAL_DENIED`).

**Ponowne wydanie hasła:** gdy wnioskodawca sam wydał bieżące hasło celu (np. założył konto), zatwierdzenie wydaje nowe hasło tymczasowe. Widzi je tylko zatwierdzający, a sesje konta zostają zakończone. Reset hasła konta uprzywilejowanego pokazuje hasło wyłącznie zatwierdzającemu. Do przejęcia konta lub utworzenia figuranta z dostępem potrzeba więc dwóch osób.

**Samonadanie** roli w projekcie, operatora danych, MAIL_TRIAGE i roli kierownika nowego projektu jest zawsze odrzucane, także w trybie BOOTSTRAP. AI_EXTERNAL nie daje dostępu do treści (pozwala przekazać modelowi dane, które użytkownik już widzi), więc w trybie BOOTSTRAP może być nadane sobie, a w ENFORCED wymaga zatwierdzenia.

## Dostęp awaryjny

Wyłącznie z konsoli systemu operacyjnego, z pisemnym uzasadnieniem, zapisany w audycie jako `EMERGENCY_ACCESS_GRANTED` (aktor `console`):

```powershell
.\.venv\Scripts\python.exe -m project_flow.ops emergency-access --home KATALOG --username LOGIN --project KOD --role PROJECT_MANAGER --reason "uzasadnienie" --hours 8
```

**Wygasanie (Sprint 09):** dostęp awaryjny jest ważny od 1 do 72 godzin (domyślnie 8). Po terminie przestaje działać od razu przy kolejnym żądaniu (sprawdzenie w sesji według zegara rzeczywistego), a utrzymanie (`maintenance.run_once`, harmonogram lub przycisk „Uruchom utrzymanie”) przywraca poprzednią rolę albo odbiera przypisanie i zapisuje `EMERGENCY_ACCESS_EXPIRED` (aktor `system`). Jeśli w międzyczasie rola została zmieniona zwykłą, zatwierdzoną ścieżką, wygaśnięcie jej nie cofa (`SUPERSEDED`). Aktywne nadania z terminem wygaśnięcia są na stronie Diagnostyka w bloku „Wymaga uwagi administratora”, razem z liczbą wniosków o dostęp czekających na drugą osobę (także licznik przy pozycji menu „Wnioski o dostęp”).

## Granice

- Administrator systemu operacyjnego z dostępem do plików SQLite, katalogu danych lub konsoli jest **poza** kontrolą aplikacji: może czytać bazy, tworzyć konta z konsoli i nadawać dostęp awaryjny. Ochrona to uprawnienia systemu plików, szyfrowanie dysku i przegląd audytu.
- W trybie BOOTSTRAP rozdziału nie ma, bo konfiguruje jedna osoba. Instalacja jest używalna, a stan jest jawny w interfejsie i audycie.
- Gdy wnioskodawca sam założył konto i zalogował się nim przed użytkownikiem, ponowne wydanie hasła przy zatwierdzeniu unieważnia tę wiedzę. Wiarygodność osoby, której nadaje się dostęp, ocenia jednak wnioskodawca i zatwierdzający: aplikacja tego nie rozstrzygnie.

Testy HTTP prób obejścia: `tests/test_duty_separation.py`.

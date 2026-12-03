# Konta demonstracyjne — gdzie są i dlaczego logowanie mogło nie działać

Hasła demonstracyjne są dostępne **wyłącznie w uruchomionej, lokalnej demonstracji**: na stronie logowania (sekcja „Konta demonstracyjne”), a dla `start_demo` także w konsoli. Ten dokument nie zawiera haseł.

## Tryby i zestawy kont

| Tryb | Jak uruchomić | Dane | Konta | Hasła |
|---|---|---|---|---|
| DEMO (zespół, DEMO-C/A/D) | `start_demo.bat` (dwuklik), `start_demo.ps1` lub `python -m project_flow.web --demo` | **nowa** sesja w `runtime\demo\session-*` przy każdym starcie | `admin`, `kierownik`, `elektryk`, `automatyk`, `zakupy`, `monter` | losowe, jednorazowe **dla tej sesji** (konsola, strona logowania, `demo-credentials.txt` tej sesji); `PROJECTFLOW_DEMO_PASSWORD` — jedno hasło dla wszystkich |
| Demonstracja dla kierownictwa (DEMO-F, pompownia P1) | launcher → sekcja **Demonstracja** → **Otwórz demonstrację** (także po instalacji z pakietu EXE) lub `python -m project_flow.web --demo-management` | osobny katalog `%LOCALAPPDATA%\ProjectFlowAI-Demo` ze znacznikiem `.pf-demo`; zachowany między uruchomieniami, „Przygotuj demonstrację od nowa” tworzy go od nowa | `admin`, `f-kierownik`, `f-elektryk`, `f-automatyk`, `f-akpia`, `f-zakupy`, `f-montaz`, `f-rozruch`, `f-operator` | syntetyczne hasła scenariusza, pokazane na stronie logowania |
| LOCAL / TEST (dane trwałe) | launcher → Uruchom, `start_local.ps1` | `%LOCALAPPDATA%\ProjectFlowAI` | konta tworzone przez administratora | **nigdy** nie są pokazywane; panel kont nie istnieje (konfiguracja z kontami demo poza demonstracją jest odrzucana przy starcie) |

Role AKPiA i rozruchu są w demonstracji dla kierownictwa (`f-akpia`, `f-rozruch`); demonstracja `start_demo` ma pięć ról projektowych i administratora.

## Strona logowania w demonstracji

- Sekcja **„Konta demonstracyjne”**: rola, login i aktualne hasło. Przycisk „Wypełnij” uzupełnia formularz; logowanie nadal przechodzi przez zwykły formularz (token CSRF, limit prób, sprawdzenie hasła). Nie ma hasła uniwersalnego, konta serwisowego ani obejścia uwierzytelniania.
- Lista pochodzi z **bieżącej** sesji: przy starcie serwera każde hasło jest sprawdzane w bazie kont. Konto, którego hasło się nie zgadza albo które jest nieaktywne, nie jest pokazywane. Jeżeli ktoś zmieni hasło w trakcie demonstracji, panel pokazuje „hasło zmienione w tej demonstracji” zamiast nieaktualnego hasła.
- Login jest dopasowywany bez spacji na początku i końcu i bez rozróżniania wielkości liter (loginy są zawsze małymi literami), więc login skopiowany z konsoli działa.

## Przyczyna zgłoszonego problemu (Sprint 10, P0)

1. **Drugie uruchomienie DEMO na zajętym porcie.** `start_demo.ps1` zawsze żądał portu 8765. Jeżeli działała już poprzednia demonstracja albo zainstalowany ProjectFlow AI (tryb LOCAL z launchera, domyślnie 8765), nowa sesja wypisywała **nowe** hasła i adres `http://127.0.0.1:8765/`, a dopiero potem nie mogła zająć portu i kończyła się. Przeglądarka rozmawiała z poprzednią sesją lub z instalacją LOCAL — z innymi kontami i hasłami — więc logowanie każdym kontem kończyło się „Nieprawidłowy login lub hasło”. Odtworzone na tym komputerze: drugi serwer kończył się kodem 3 po wypisaniu adresu.
   **Naprawa:** DEMO (i uruchomienie z własnymi danymi) wybiera wolny port tak jak LOCAL (8765, a gdy zajęty — kolejny wolny). Komunikat wprost mówi „Port 8765 jest zajęty … ta sesja używa portu 8766”, a adres wypisywany jest po wyborze portu.
2. **Login skopiowany z konsoli** z wiodącymi spacjami (konsola wypisuje `  kierownik  <hasło>`) albo wpisany wielką literą nie pasował do loginu.
   **Naprawa:** normalizacja loginu przy logowaniu.
3. **Stare pliki `demo-credentials.txt`.** Każde uruchomienie tworzy nową sesję z nowymi hasłami, a pliki poprzednich sesji zostają w `runtime\demo`. Hasła z innej sesji nie działają — zgodnie z założeniem.
   **Naprawa:** strona logowania pokazuje konta tej sesji, które obsługuje serwer.

Nie wykryto rozbieżności w mechanizmie sesji, w migracjach, w przypisaniu ról ani w trybach BOOTSTRAP/ENFORCED. Rozdział obowiązków dotyczy nadawania uprawnień, nie logowania. Konta demonstracyjne logują się w obu trybach.

## Jak to jest sprawdzane

| Test | Zakres |
|---|---|
| `tests/test_demo_login.py` | wszystkie konta `start_demo` przez formularz: sesja, przekierowanie, pulpit i rola w każdym przypisanym projekcie, brak administracji i projektów nieprzypisanych, wylogowanie i ponowne logowanie; błędne hasło; zmiana konta; login ze spacjami/wielką literą; tylko zweryfikowane konta w panelu; zmienione hasło nie jest pokazywane; restart; nowa sesja ma własne hasła; LOCAL bez panelu; zajęty port nie jest współdzielony |
| `tests/test_management_demo.py` | 9 kont DEMO-F przez formularz (role 7 działów + administratorzy), po resecie demonstracji i po aktualizacji programu (kopia PRE_UPGRADE) |
| `tests/test_browser_smoke.py` (`PF_BROWSER_TESTS=1`, krok CI) | prawdziwa przeglądarka: „Wypełnij” → „Zaloguj się” → pulpit → wyloguj → ponownie, dla każdego konta obu demonstracji; błędne hasło odrzucone; brak błędów JS/CSP |
| `tests/test_windows_installer.py` (`PF_INSTALLER_TESTS=1`, krok CI Windows) | demonstracja uruchomiona przez **zainstalowany** launcher: każde konto z panelu loguje się; ponownie po aktualizacji pakietu; strona logowania LOCAL nie pokazuje kont |

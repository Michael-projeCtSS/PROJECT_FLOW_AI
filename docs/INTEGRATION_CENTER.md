# Integration Center (Sprint 08 / ETAP G)

`/admin/integrations` (administrator) — jedno miejsce ze stanem wszystkich integracji i obszarów operacyjnych. Moduł `project_flow/integrations.py` niczego nie zgaduje: każdy stan pochodzi z modułu, który za niego odpowiada.

| Sekcja | Źródło stanu | Możliwe stany |
|---|---|---|
| Dostawcy AI | `ai.service.state` (test połączenia związany z konfiguracją i odciskiem klucza) | tryb lokalny, nieskonfigurowana, wyłączona, gotowa do testu, **połączona**, błąd, brak uprawnień |
| Źródła Excel | ostatni rzeczywisty odczyt każdego monitorowanego źródła (`source_status`, model projektu) | nieskonfigurowana, gotowa do testu (jeszcze nieodczytane), ostatni odczyt poprawny, odczyt odroczony, błąd, brak uprawnień |
| SharePoint (Graph) | `source_io.graph_state` + poziom dostępu każdego źródła | nieskonfigurowana, wyłączona, gotowa do testu, **poświadczenia poprawne** (sam token), **połączona** (dostęp do pliku zweryfikowany i ostatni odczyt poprawny dla wszystkich źródeł), odroczone, błąd, brak uprawnień |
| Foldery sieciowe | zatwierdzone foldery + odczyty źródeł sieciowych | nieskonfigurowana, gotowa do testu, ostatni odczyt poprawny, odroczone, błąd, brak uprawnień |
| Poczta | ustawienia i wynik ostatniej synchronizacji | wyłączona, **syntetyczna** (nigdy „połączona”), nieskonfigurowana, gotowa do testu, **połączona** (ostatnia synchronizacja Graph poprawna), błąd, brak uprawnień |
| Harmonogram | kill switch, zadania włączone/z błędem, pętla w tle | wstrzymany (kill switch), wyłączona, gotowa do testu (zadania włączone, pętla nieuruchomiona), aktywny, błąd |
| Automatyzacje | kill switch, reguły z zatwierdzoną aktywacją | wstrzymany, wyłączona, aktywny |
| Kopie zapasowe | `ops.backups` (tryb LOCAL/TEST) | w porządku, wymaga uwagi (brak kopii lub starsza niż 48 h), niedostępne w trybie DEMO |
| Bezpieczeństwo | nasłuch, tryb, administratorzy, uprawnienia AI_EXTERNAL/MAIL_TRIAGE, obecność sekretów (bez wartości), klasy danych | w porządku, wymaga uwagi |
| Diagnostyka | `ops.diagnostics` (LOCAL/TEST) albo wersje schematów (DEMO) | w porządku, wymaga uwagi, błąd |

Akcje są odnośnikami do stron, które je wykonują (konfiguracja, testy połączeń, kopie). Akcja niedostępna w bieżącym trybie lub dla bieżącego konta jest oznaczona (`aria-disabled`) z podanym powodem — np. Centrum korespondencji wymaga roli kierownika projektu lub uprawnienia MAIL_TRIAGE, kopie wymagają trybu LOCAL/TEST. Test sprawdza, że każdy oferowany odnośnik otwiera się administratorowi.

Zachowany system wizualny Workspace 03 (karty, odznaki, siatka dwukolumnowa, tryb jasny/ciemny), sprawdzony na 1366×900 i 375×812 bez przewijania poziomego.

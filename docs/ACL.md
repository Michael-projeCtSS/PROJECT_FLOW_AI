# Widoczność danych (ACL) — kontrakt projekcji

Jedno źródło reguł: `project_flow/acl.py`. Rola pochodzi zawsze z bazy (bieżące przypisanie do projektu), nigdy z parametrów żądania. Zmiana roli działa od następnego żądania istniejącej sesji.

## Rekordy

| Rola | Widzi |
|---|---|
| Kierownik projektu (`PROJECT_MANAGER`) | cały skonsolidowany model projektu, także diagnostykę i ustalenia (findings) |
| Rola działowa | własne zadania i zadania z nimi powiązane (zależności, przekazania przychodzące); dokumenty własne lub otrzymywane; przekazania wysyłane lub otrzymywane; materiały i zmiany własnego działu lub widocznych zadań; urządzenia, sygnały I/O i testy własnego działu |
| Brak roli (w tym sam `ADMIN`) | nic z treści projektu |

Rekord niewidoczny ma wyglądać dokładnie jak rekord nieistniejący.

## Pola (PF-001)

`acl.filter_state` zwraca autoryzowaną projekcję rekordów **i pól**: widoczny rekord nie zawiera powiązań z zadaniami, których rola nie widzi.

- Materiał powiązany z niewidocznym zadaniem ma puste `task_id`, więc wygląda jak materiał bez zadania.
- Zmiana pokazuje w `affected_task_ids` tylko widoczne zadania.

Wszystko, co jest wyliczane z rekordów (ryzyka materiałowe, liczniki, odpowiedzi asystenta), liczy się na tej projekcji, a nie na pełnym stanie. Dowód: test nieingerencji w `tests/test_purchasing_acl.py` — zmiana tytułu lub terminu niewidocznego zadania nie zmienia niczego, co widzi zakup.

## Jawny wyjątek: karty urządzeń (PF-006)

Karty łączą rekordy wyłącznie relacjami skonfigurowanymi przez administratora. Projekcja (`acl.project_cards`) działa rekord po rekordzie:

1. Karta jest widoczna, gdy co najmniej jeden jej rekord jest widoczny dla roli według reguł powyżej.
2. Rekord widoczny ma pełne pola, z redakcją powiązań z zadaniami.
3. Rekord innego działu połączony relacją pokazuje tylko pola współdzielone (`acl.RELATION_FIELDS`) oraz pole złączenia i jest oznaczony jako „pola współdzielone przez relację”:

| Rodzaj | Pola współdzielone |
|---|---|
| Urządzenie | oznaczenie, nazwa, opis, szafa |
| Sygnał I/O | tag, urządzenie, typ sygnału, szafa, kanał, schemat |
| Test FAT/SAT | nr testu, urządzenie, rodzaj, planowany termin, wynik |
| Zmiana | nr, opis, status, urządzenie |
| Dokument | nr, tytuł, rewizja, status |
| Materiał | indeks, opis, status |

Ukryte pozostają m.in. numery seryjne, ilości, terminy dostaw i powiązania z zadaniami.

**A06:** relacja może łączyć wyłącznie pola z listy współdzielonej swojego rodzaju rekordu (walidacja w `connect.add_relation`). Pole złączenia nie jest już dopuszczane automatycznie. Rekordy rodzajów bez listy (np. przekazania, zależności) innego działu nie są pokazywane, nawet ich identyfikator. Wyjątek relacji dotyczy wyłącznie kart. Asystent, wyszukiwanie i raporty działu stosują regułę rekordową (`tests/test_card_relation_fields.py`).

Każdy rekord karty ma proweniencję (źródło). Jeśli model skonsolidowany używa dla tego klucza rekordu z innego źródła o wyższym priorytecie, karta pokazuje to wprost („konflikt źródeł: w modelu obowiązuje rekord ze źródła …”).

**Decyzja PO (otwarta):** lista pól współdzielonych jest wartością domyślną pilotażu. Product Owner potwierdza ją per dział albo zmienia — zmiana jest jedną stałą w `acl.py` i testem w `tests/test_device_cards_acl.py`.

## Świadome wyjątki routingu

Powiadomienia trafiają do ról według reguł routingu projektu (`workflow.rules`). Reguła może jawnie wskazać rolę, np. `MATERIAL_SHORTAGE → PURCHASING`. Taka rola dostaje wtedy powiadomienie o braku materiału także z innego działu. Powiadomienie zawiera rodzaj i identyfikator rekordu oraz starą i nową wartość pola (status), bez opisu materiału i bez danych zadania. To decyzja konfiguracyjna kierownika projektu, a nie obejście ACL.

## Administrator techniczny

Sam `ADMIN` konfiguruje źródła, ale nie widzi treści arkuszy (PF-002). Treść w kreatorze importu i zatwierdzenie importu ma tylko operator danych projektu, wyznaczony przez innego administratora ([CONNECT.md](CONNECT.md)). Samonadanie roli w projekcie lub wyznaczenia operatora jest odrzucane i audytowane.

**Ryzyko rezydualne:** przy jednym administratorze, który zakłada konta i widzi hasła tymczasowe, rozdział obowiązków jest organizacyjny (przegląd dziennika audytu). Model dostępu awaryjnego i właściciel decyzji czekają na decyzję PO.

## Widoki Sprintu 09 (pulpity ról, FAT/SAT, zmiany, materiały, zadania dodatkowe)

- Wszystkie nowe widoki i panele pulpitu są liczone na `acl.filter_state` (reguła rekordu, PF-001: pola powiązań z niewidocznymi zadaniami są usuwane, ryzyka liczone na projekcji).
- Rekordy innych działów pojawiają się **wyłącznie przez rzutowanie kart urządzeń** (`acl.project_cards`, ta sama lista pól `RELATION_FIELDS`) i są oznaczone „udostępniony przez relację”: testy FAT/SAT i zmiany powiązane z urządzeniami z kart użytkownika. Nie ujawniają nic ponad to, co pokazuje strona „Urządzenia i I/O”. Test `tests/test_workspace.py::test_workspace_pages_show_nothing_outside_the_acl_projection` sprawdza każdą rolę UAT.
- **Asystent, wyszukiwarka i raporty działu stosują regułę rekordu** (A06): asystent nie korzysta z wyjątku kart — gdy odpowiedź wymagałaby listy innego działu (np. „urządzenia bez sygnałów” dla AKPiA bez listy I/O), mówi wprost, że nie da się tego stwierdzić w zakresie roli (`tests/test_copilot_practical.py`, `tests/test_copilot_consistency.py`).
- Zadania dodatkowe (`LocalTask`) mają własną, deterministyczną regułę widoczności ([EXTRA_TASKS.md](EXTRA_TASKS.md)).
- **Decyzja PO (otwarta, PF-006):** czy wyjątek kart ma obejmować także widoki FAT/SAT i Zmiany (stan Sprintu 09: tak, z polami współdzielonymi), czy tylko stronę kart.

## Widoki Sprintu 11 (Pulpit, Moje zadania, Informacje, Statystyki, Harmonogram, Powiązania, Analiza wpływu)

- Wszystkie liczone na projekcji `data.work` (ta sama co pozostałe widoki): `planning.schedule`, `planning.impact`, `planning.map_*`, `manager_stats`.
- `TaskPlan` (daty planu) — widoczny razem z zadaniem (`acl.visible_record`), brak osobnej reguły działu.
- Mapa działów: obciążenie (otwarte/zablokowane/po terminie) innego działu widzi tylko koordynator; dla roli działowej węzeł bez liczb („dział powiązany”).
- Ścieżka krytyczna: tylko koordynator (pełna sieć zależności); rola działowa dostaje wyjaśnienie zamiast częściowej, mylącej ścieżki.
- Statystyki: tylko projekty, w których użytkownik ma rolę PROJECT_MANAGER; lista rekordów za każdym wskaźnikiem z tymi samymi filtrami.
- Wyszukiwarka: projekty użytkownika, zadania (projekcja), urządzenia (`acl.filter_state`), dokumenty (polityka dokumentów).
- Szybkie zadanie: lista osób = osoby, którym użytkownik może przydzielić zadanie według reguły projektu (koordynator — wszyscy członkowie; rola działowa — własne działy); nie ujawnia szerszej listy nazwisk. Testy: `tests/test_sprint11_web.py`, `tests/test_planning.py`.

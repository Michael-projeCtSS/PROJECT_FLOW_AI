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

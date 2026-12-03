"""User-facing labels (Polish). Keys stay technical so other languages can be added as another dict."""
from __future__ import annotations

LABELS: dict[str, dict[str, str]] = {'pl': {
    # roles
    'PROJECT_MANAGER': 'Kierownik projektu', 'ELECTRICAL_ENGINEERING': 'Elektryka',
    'INSTRUMENTATION_ENGINEERING': 'AKPiA', 'AUTOMATION_ENGINEERING': 'Automatyka', 'PURCHASING': 'Zakupy',
    'WAREHOUSE': 'Magazyn', 'ASSEMBLY': 'Montaż', 'COMMISSIONING': 'Rozruch', 'ADMIN': 'Administrator',
    # task status / readiness / handoff status
    'TODO': 'Do zrobienia', 'IN_PROGRESS': 'W realizacji', 'BLOCKED': 'Zablokowane', 'DONE': 'Zakończone',
    'OPEN': 'Otwarte', 'CANCELLED': 'Anulowane',
    'READY': 'Gotowe', 'WAITING': 'Oczekuje', 'AT_RISK': 'Zagrożone', 'PENDING': 'Oczekuje na rezultat',
    'ACCEPTED': 'Potwierdzone', 'REJECTED': 'Odrzucone', 'DRAFT': 'Robocza', 'APPROVED': 'Zatwierdzona',
    'REQUESTED': 'Zgłoszone', 'ORDERED': 'Zamówione', 'DELIVERED': 'Dostarczone', 'SHORTAGE': 'Brak',
    'PROPOSED': 'Do decyzji', 'IMPLEMENTED': 'Wdrożona', 'PLANNED': 'Zaplanowane (bez wysyłki)',
    'OVERDUE': 'Po terminie', 'TODAY': 'Dzisiaj', 'FUTURE': 'Zaplanowane', 'UNKNOWN': 'Brak danych',
    'AVAILABLE': 'Dane aktualne', 'UNAVAILABLE': 'Źródło niedostępne', 'STALE': 'Dane nieaktualne',
    'NOT_INGESTED': 'Nie wczytano', 'NEW': 'Nowa wersja danych', 'UNCHANGED': 'Bez zmian', 'REACTIVATED': 'Przywrócona wersja',
    'FAILED': 'Błąd odczytu', 'LOW': 'Niski', 'NORMAL': 'Normalny', 'HIGH': 'Wysoki',
    # events
    'BASELINE_CREATED': 'Utworzono stan bazowy', 'SOURCE_UNAVAILABLE': 'Źródło danych niedostępne',
    'SOURCE_RECOVERED': 'Źródło danych przywrócone', 'TASK_ADDED': 'Nowe zadanie', 'TASK_REMOVED': 'Usunięto zadanie',
    'TASK_STATUS_CHANGED': 'Zmiana statusu zadania', 'TASK_DUE_DATE_CHANGED': 'Zmiana terminu',
    'TASK_OWNER_CHANGED': 'Zmiana odpowiedzialnego', 'TASK_DEPARTMENT_CHANGED': 'Zmiana działu',
    'TASK_READINESS_CHANGED': 'Zmiana gotowości zadania', 'DOCUMENT_ADDED': 'Nowy dokument',
    'DOCUMENT_REMOVED': 'Usunięto dokument', 'DOCUMENT_REVISION_APPROVED': 'Zatwierdzono rewizję dokumentacji',
    'DEPENDENCY_ADDED': 'Nowa zależność', 'DEPENDENCY_REMOVED': 'Usunięto zależność', 'HANDOFF_ADDED': 'Nowe przekazanie',
    'HANDOFF_REMOVED': 'Usunięto przekazanie', 'HANDOFF_READY': 'Przekazanie gotowe do potwierdzenia',
    'HANDOFF_ACCEPTED': 'Potwierdzono odbiór', 'HANDOFF_REJECTED': 'Odrzucono przekazanie',
    'HANDOFF_REACCEPTANCE_REQUIRED': 'Wymagane ponowne potwierdzenie', 'HANDOFF_WITHDRAWN': 'Wycofano przekazanie',
    'MATERIAL_ADDED': 'Nowy materiał', 'MATERIAL_REMOVED': 'Usunięto materiał', 'MATERIAL_STATUS_CHANGED': 'Zmiana statusu materiału',
    'MATERIAL_SHORTAGE': 'Brak materiału', 'MATERIAL_ETA_CHANGED': 'Zmiana terminu dostawy', 'CHANGE_PROPOSED': 'Nowa zmiana projektowa',
    'CHANGE_REMOVED': 'Usunięto zmianę', 'CHANGE_STATUS_CHANGED': 'Decyzja w zmianie projektowej',
    'FINDING_RAISED': 'Wykryto problem', 'FINDING_RESOLVED': 'Problem rozwiązany',
    'ROUTING_NO_RULE': 'Brak reguły routingu', 'ROUTING_UNMAPPED_DEPARTMENT': 'Nieprzypisany dział',
    'ROUTING_NO_RECIPIENT': 'Brak odbiorcy',
    'RECORD_ADDED': 'Nowy rekord w źródle', 'RECORD_REMOVED': 'Usunięto rekord ze źródła', 'RECORD_CHANGED': 'Zmiana w rekordzie źródła',
    # entity kinds
    'Task': 'Zadanie', 'Document': 'Dokument', 'HandoffState': 'Przekazanie', 'Handoff': 'Przekazanie',
    'Readiness': 'Gotowość', 'Material': 'Materiał', 'Change': 'Zmiana projektowa', 'Dependency': 'Zależność',
    'Finding': 'Problem', 'Source': 'Źródło danych', 'Snapshot': 'Stan bazowy',
    'Equipment': 'Urządzenie', 'IOPoint': 'Punkt I/O', 'Commissioning': 'Test FAT/SAT', 'TaskPlan': 'Daty planu zadania',
    'Schedule': 'Harmonogram (daty planu)',
}}


def t(key: object, lang: str = 'pl') -> str:
    text = str(key) if key is not None else ''
    return LABELS.get(lang, {}).get(text, text)


COLUMNS = {'task_id': 'Zadanie', 'title': 'Nazwa', 'department': 'Dział', 'status': 'Status', 'due_date': 'Termin',
           'date_class': 'Termin (klasa)', 'readiness': 'Gotowość', 'waiting_on': 'Czeka na', 'handoff_id': 'Przekazanie',
           'from_department': 'Od', 'to_department': 'Do', 'source_task_id': 'Zadanie źródłowe', 'doc_id': 'Dokument',
           'revision': 'Rewizja', 'document_locator': 'Lokalizator', 'handed_over_at': 'Przekazano', 'age_days': 'Wiek [dni]',
           'escalated': 'Eskalacja', 'reject_reason': 'Powód odrzucenia', 'material_id': 'Materiał', 'description': 'Opis',
           'eta': 'ETA', 'reasons': 'Powody', 'id': 'ID', 'kind': 'Rodzaj', 'affected_task_ids': 'Dotyczy zadań',
           'event_type': 'Zdarzenie', 'entity_kind': 'Obiekt', 'entity_key': 'Klucz', 'old': 'Było', 'new': 'Jest',
           'at_local': 'Czas', 'previous_revision': 'Poprzednia rewizja', 'recorded_at_local': 'Zarejestrowano',
           'completed_at_local': 'Zakończono', 'added_at_local': 'Dodano', 'change_id': 'Zmiana', 'detail': 'Szczegóły',
           'finding': 'Problem', 'depends_on': 'Zależy od', 'summary': 'Informacja', 'approved_due_date': 'Zatwierdzony termin',
           'hours': 'Godziny', 'days': 'Dni', 'count': 'Liczba', 'min': 'Min', 'max': 'Max', 'mean': 'Średnia',
           # Sprint 09: mapped fields of additional sources (Excel Connect, simple mode)
           'tag': 'Oznaczenie urządzenia', 'name': 'Nazwa urządzenia', 'serial': 'Nr seryjny', 'cabinet': 'Szafa', 'location': 'Lokalizacja',
           'io_tag': 'Tag sygnału', 'device': 'Urządzenie', 'signal': 'Typ sygnału', 'channel': 'Kanał', 'address': 'Adres',
           'test_id': 'Nr testu', 'test_type': 'Rodzaj testu (FAT/SAT)', 'planned_date': 'Planowany termin', 'test_result': 'Wynik testu',
           'performed_by': 'Wykonawca', 'executed_date': 'Data wykonania', 'remarks': 'Uwagi', 'protocol': 'Protokół',
           'nonconformity': 'Niezgodności', 'quantity': 'Ilość', 'owner': 'Osoba odpowiedzialna', 'updated_at': 'Data aktualizacji',
           'approved_at': 'Data zatwierdzenia', 'locator': 'Lokalizacja dokumentu',
           # Sprint 11: plan dates (Connect source type "Schedule")
           'planned_start': 'Planowany start', 'planned_finish': 'Planowany koniec', 'actual_start': 'Rzeczywisty start',
           'actual_finish': 'Rzeczywisty koniec', 'milestone': 'Kamień milowy'}
TONES = {'ok': ('DONE', 'ACCEPTED', 'APPROVED', 'AVAILABLE', 'DELIVERED', 'IMPLEMENTED', 'DATA', 'FUTURE'),
         'warn': ('WAITING', 'PENDING', 'TODAY', 'STALE', 'ORDERED', 'PROPOSED', 'REQUESTED', 'NORMAL', 'IN_PROGRESS'),
         'danger': ('BLOCKED', 'AT_RISK', 'REJECTED', 'OVERDUE', 'UNAVAILABLE', 'SHORTAGE', 'FAILED', 'HIGH'),
         'info': ('READY', 'PLANNED', 'DRAFT', 'NOT_INGESTED', 'TODO', 'LOW')}


def tone(value: object, context: str = '') -> str:
    text = str(value or '')
    if context == 'readiness' and text == 'READY':
        return 'ok'
    return next((name for name, values in TONES.items() if text in values), 'neutral')


def dept_tone(name: object) -> int:
    return sum(map(ord, str(name or ''))) % 8


def initials(name: object) -> str:
    words = [w for w in str(name or '').replace('-', ' ').split() if w[:1].isalnum()]
    return ''.join(w[0] for w in words[:2]).upper() or '—'


def plural(n: int, one: str, few: str, many: str) -> str:
    """Polish noun form after a number: 1 zadanie, 2–4 zadania, 5–21 zadań, 22 zadania."""
    if n == 1:
        return one
    return few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many


SOURCE_ERRORS = {
    'SCHEMA_MISMATCH': ('nagłówki arkusza nie zgadzają się z oczekiwanymi', 'sprawdź nazwy i kolejność kolumn w arkuszu zadań'),
    'MISSING_SHEET': ('brak wymaganego arkusza', 'sprawdź nazwę arkusza w skoroszycie'),
    'INVALID_ROW': ('wiersz z brakującymi wymaganymi danymi', 'uzupełnij puste pola w arkuszu'),
    'DUPLICATE_TASK': ('powtórzony identyfikator', 'każdy identyfikator może wystąpić tylko raz'),
    'INVALID_STATUS': ('nierozpoznany status', 'użyj statusu z listy albo uzupełnij słownik statusów'),
    'INVALID_DATE': ('nieprawidłowa data', 'wpisz datę jako datę Excela albo RRRR-MM-DD'),
    'MISSING_DATE': ('brak wymaganej daty', 'uzupełnij datę w arkuszu'),
    'STALE_OR_FUTURE_DATA': ('data aktualizacji z przyszłości albo zbyt stara', 'sprawdź kolumnę z datą aktualizacji'),
    'CROSS_PROJECT_ROW': ('wiersz należy do innego projektu', 'sprawdź kod projektu w arkuszu'),
    'EMPTY_SNAPSHOT': ('arkusz nie zawiera żadnych danych', 'sprawdź, czy wczytano właściwy plik'),
    'UNSUPPORTED_CELL': ('komórka z formułą, błędem lub nieobsługiwaną wartością', 'zapisz wartość zamiast formuły'),
    'ACTIVE_CONTENT': ('plik zawiera makra lub aktywną zawartość', 'zapisz skoroszyt jako .xlsx bez makr'),
    'EXTERNAL_DATA': ('plik zawiera połączenia z danymi zewnętrznymi', 'usuń połączenia i łącza zewnętrzne'),
    'INVALID_PACKAGE': ('plik nie jest poprawnym skoroszytem .xlsx', 'zapisz plik ponownie w Excelu jako .xlsx'),
    'SOURCE_TOO_LARGE': ('plik przekracza dopuszczalny rozmiar', 'podziel dane albo usuń zbędne arkusze'),
    'INVALID_SOURCE_PATH': ('nieprawidłowa ścieżka pliku', 'popraw lokalizację źródła'),
    'IMPORT_INVALID_ROWS': ('w pliku są nieprawidłowe wiersze', 'otwórz podgląd importu — lista błędów wskazuje wiersz i kolumnę'),
    'IMPORT_REJECTED': ('plik odrzucony (struktura albo zawartość)', 'otwórz podgląd importu, aby zobaczyć przyczynę'),
    'PUBLIC_DATA_CONFLICT': ('niespójne dane publiczne', 'sprawdź pola publiczne zadania'),
    'INVALID_PUBLIC_SUMMARY': ('nieprawidłowy opis publiczny', 'popraw opis publiczny zadania'),
    'MISSING_PUBLIC_STATUS': ('brak statusu publicznego', 'uzupełnij status publiczny zadania'),
    'DOCUMENTS_INVALID_APPROVAL': ('niespójne zatwierdzenie dokumentu', 'zatwierdzony dokument musi mieć datę zatwierdzenia'),
    'DOCUMENTS_INVALID_LOCATOR': ('niedozwolona lokalizacja dokumentu', 'wpisz zwykłą ścieżkę lub numer, bez odnośnika'),
    'HANDOFFS_INVALID_DECISION': ('niespójna decyzja przekazania', 'sprawdź datę i status decyzji'),
    'HANDOFFS_SAME_DEPARTMENT': ('przekazanie do tego samego działu', 'popraw dział odbierający'),
    'HANDOFFS_DEPARTMENT_MISMATCH': ('dział przekazania niezgodny z zadaniem', 'sprawdź działy w arkuszu przekazań'),
    'HANDOFFS_UNKNOWN_DOCUMENT': ('przekazanie nieznanego dokumentu', 'dodaj dokument do rejestru'),
    'HANDOFFS_UNKNOWN_TASK': ('przekazanie nieznanego zadania', 'sprawdź identyfikator zadania'),
    'MATERIALS_UNKNOWN_TASK': ('materiał przypisany do nieznanego zadania', 'sprawdź identyfikator zadania'),
    'CHANGES_UNKNOWN_TASK': ('zmiana wskazuje nieznane zadanie', 'sprawdź identyfikator zadania'),
}


def error_text(code: object) -> str:
    """Sprint 12 (J): a source error in words, with what to do; the technical code stays next to it for diagnostics."""
    text = str(code or '')
    if text in SOURCE_ERRORS:
        what, fix = SOURCE_ERRORS[text]
        return f'{what} — {fix}'
    from ..source_io import CODES
    return CODES.get(text, 'nie udało się odczytać danych').rstrip('.')


def column(key: object) -> str:
    return COLUMNS.get(str(key), str(key))


def change_text(event_type: object, old: object, new: object, limit: int = 3) -> str:
    """Sprint 11: an event's change in words. Record events of mapped sources carry {field: value} JSON — shown as
    "Pole: stara → nowa" with Polish column labels instead of raw JSON; other events: "stara → nowa" labels."""
    import json
    if str(event_type) == 'RECORD_CHANGED':
        try:
            before, after = json.loads(str(old or '{}')), json.loads(str(new or '{}'))
        except ValueError:
            before, after = {}, {}
        if isinstance(before, dict) and isinstance(after, dict) and (before or after):
            parts = [f"{column(f)}: {before.get(f) or '—'} → {after.get(f) or '—'}" for f in sorted(set(before) | set(after))]
            return '; '.join(parts[:limit]) + (f' (+{len(parts) - limit})' if len(parts) > limit else '')
    if old or new:
        return f'{t(old) or "—"} → {t(new) or "—"}'
    return ''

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
    'NOT_INGESTED': 'Nie wczytano', 'NEW': 'Nowy snapshot', 'UNCHANGED': 'Bez zmian', 'REACTIVATED': 'Przywrócona wersja',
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
    # entity kinds
    'Task': 'Zadanie', 'Document': 'Dokument', 'HandoffState': 'Przekazanie', 'Handoff': 'Przekazanie',
    'Readiness': 'Gotowość', 'Material': 'Materiał', 'Change': 'Zmiana projektowa', 'Dependency': 'Zależność',
    'Finding': 'Problem', 'Source': 'Źródło danych', 'Snapshot': 'Stan bazowy',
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
           'approved_at': 'Data zatwierdzenia', 'locator': 'Lokalizacja dokumentu'}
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


def column(key: object) -> str:
    return COLUMNS.get(str(key), str(key))

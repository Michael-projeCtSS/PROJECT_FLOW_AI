"""Sprint 11: built-in user guide (offline) — short topics instead of one long manual — and the texts of the contextual
"?" help. Plain data: no HTML (templates escape everything), links point to application routes only.

Screenshots are real screens of the management demo (DEMO-F), captured by tools/help_screenshots.py into
static/help/<shot>.jpg; a topic whose screenshot file is missing is shown without it."""
from __future__ import annotations

import re
import unicodedata

SECTIONS = (('start', 'Pierwsze kroki'), ('manager', 'Kierownik projektu'), ('engineer', 'Inżynier'), ('admin', 'Administrator'))

# (id, section, title, summary, steps, links, screenshot)
TOPICS = (
    ('start-work', 'start', 'Jak rozpocząć pracę',
     'Po zalogowaniu widzisz Pulpit: co masz zrobić, co Cię blokuje i co się zmieniło — we wszystkich Twoich projektach.',
     ('Zaloguj się kontem przydzielonym przez administratora.', 'Przeczytaj trzy kolumny Pulpitu od lewej: zadania, blokady, zmiany.',
      'Kliknij pozycję, aby przejść do rekordu źródłowego.', 'Gdy przejrzysz zmiany, użyj „Oznacz jako przejrzane”.'),
     (('Pulpit', '/home'),), 'home'),
    ('find-projects', 'start', 'Jak znaleźć swoje projekty',
     'Menu „Projekty” pokazuje projekty, w których masz rolę. Po wejściu w projekt u góry są zakładki: Przegląd, Harmonogram, Zadania, Dokumentacja i dalsze.',
     ('Wybierz „Projekty” w menu po lewej.', 'Kliknij kod projektu.', 'Przełączaj zakładki projektu u góry strony.',
      'Wyszukiwarka (klawisz /) znajduje projekt, zadanie, urządzenie lub dokument.'),
     (('Projekty', '/projects'),), 'project'),
    ('check-tasks', 'start', 'Jak sprawdzić zadania',
     '„Moje zadania” zbiera zadania Twojego działu ze wszystkich projektów oraz zadania dodatkowe przypisane do Ciebie.',
     ('Otwórz „Moje zadania”.', 'Lista jest pogrupowana: po terminie, na dzisiaj, najbliższe 7 dni, zablokowane i oczekujące, pozostałe.',
      'Kolumna „Czeka na” mówi, co blokuje start.', 'Zadanie dodatkowe dodasz formularzem u góry strony; przełączniki pokazują tylko jeden rodzaj zadań.'),
     (('Moje zadania', '/tasks'),), 'tasks'),
    ('read-schedule', 'start', 'Jak odczytać harmonogram',
     'Harmonogram (wykres Gantta) powstaje automatycznie z terminów, zależności i — jeśli projekt ma źródło typu Harmonogram — dat planu z Excela.',
     ('W projekcie wybierz zakładkę „Harmonogram”.', 'Pasek = zadanie z datą startu i końca; kropka = sam termin (bez wymyślania startu).',
      'Kolory: niebieski zaplanowane, zielony zakończone, czerwony po terminie, bursztynowy zagrożone, szary oczekujące.',
      'Pionowa linia to dzisiejsza data. Kliknij wiersz, aby zobaczyć szczegóły i wpływ.'),
     (), 'schedule'),
    ('warnings', 'start', 'Jak zrozumieć ostrzeżenia',
     'Ostrzeżenie zawsze mówi, skąd pochodzi: fakt ze źródła (np. ETA z listy materiałowej) albo wniosek systemu (np. „zależy od zadania po terminie”).',
     ('„Zablokowane” — zadanie nie może ruszyć: brakuje poprzednika, przekazania albo materiału.',
      '„Zagrożone” — poprzednik lub dostawa ma datę późniejszą niż Twój termin.', '„Dane sprzed N dni” — właściciel pliku dawno go nie aktualizował; potwierdź u niego.',
      'Analiza wpływu pokazuje, kogo dotknie opóźnienie.'),
     (('Informacje', '/info'),), 'impact'),
    ('create-project', 'manager', 'Tworzenie projektu',
     'Projekt tworzy administrator kreatorem w sześciu krokach (szablony: automatyka, elektryka, maszyna, modernizacja, własny).',
     ('Administracja → Projekty → „Nowy projekt”.', 'Wybierz szablon i uzupełnij kod, nazwę i daty.', 'Wskaż kierownika i uczestników.',
      'Podłącz pierwsze źródło Excel — resztę dodasz później.'),
     (), 'admin'),
    ('participants', 'manager', 'Przydzielanie uczestników',
     'Rola w projekcie decyduje, co osoba widzi. Zmianę ról zatwierdza drugi administrator (zasada czterech oczu).',
     ('Administracja → Projekty → projekt → Uczestnicy.', 'Dodaj osobę i wybierz rolę (dział).', 'Poczekaj na zatwierdzenie wniosku przez drugiego administratora.'),
     (), None),
    ('monitor', 'manager', 'Monitorowanie postępu',
     'Pulpit kierownika i „Statystyki” pokazują zadania po terminie, blokady, decyzje i materiały ze wszystkich kierowanych projektów.',
     ('Otwórz „Statystyki”.', 'Kliknij liczbę lub słupek, aby zobaczyć listę rekordów.', 'Filtruj po projekcie, dziale, osobie i okresie.',
      'Udział zakończonych zadań nie jest zaawansowaniem fizycznym projektu.'),
     (('Statystyki', '/stats'),), 'stats'),
    ('delay-analysis', 'manager', 'Analiza opóźnień',
     'Analiza wpływu zaczyna od problemu (np. opóźniona dostawa falownika) i pokazuje zadania bezpośrednio zależne oraz dalsze etapy z osobami i terminami.',
     ('W projekcie otwórz „Powiązania” → „Wpływ” albo kliknij „Wpływ” przy zadaniu.', 'Wybierz problem z listy.',
      'Część „Fakty ze źródeł” to dane z Excela; „Wnioski systemu” to reguły zależności.', 'System nie zmienia harmonogramu i nie prognozuje dni opóźnienia.'),
     (), 'impact'),
    ('use-stats', 'manager', 'Korzystanie ze statystyk',
     'Każdy wskaźnik prowadzi do danych, z których go policzono. Gdy brakuje historii, wykres zastępuje uczciwy komunikat.',
     ('„Liczba przypisanych zadań” to liczba, nie godziny pracy.', 'Terminowość liczy datę wykrycia zakończenia w imporcie.',
      'Zaległe w czasie liczone są z wcześniejszych odczytów arkusza zadań.'),
     (('Statystyki', '/stats'),), 'stats'),
    ('reporting', 'manager', 'Raportowanie',
     'Raport dzienny, tygodniowy i działowy generuje się z bieżących danych projektu — do pobrania jako Markdown lub JSON. Nic nie jest wysyłane automatycznie.',
     ('W projekcie: „Więcej” → „Raporty”.', 'Wybierz rodzaj raportu.', 'Pobierz plik albo skopiuj treść.'),
     (), None),
    ('my-tasks', 'engineer', 'Moje zadania',
     'Lista zadań Twojego działu ze wszystkich projektów i zadań dodatkowych przypisanych do Ciebie, posortowana od najpilniejszych.',
     ('Otwórz „Moje zadania”.', 'Filtruj po projekcie.', 'Kliknij zadanie, aby otworzyć szczegóły w projekcie.'),
     (('Moje zadania', '/tasks'),), 'tasks'),
    ('current-docs', 'engineer', 'Aktualna dokumentacja',
     'Zakładka „Dokumentacja” pokazuje dokumenty Twojego działu i te, które do Ciebie przekazano — z rewizją, statusem i odbiorem przez działy.',
     ('W projekcie otwórz „Dokumentacja”.', 'Sprawdź rewizję, status i kolumnę „Odbiór przez działy”.', 'Skopiuj lokalizację, aby otworzyć plik w swoim systemie dokumentów.'),
     (), 'documents'),
    ('devices', 'engineer', 'Urządzenia, sygnały i testy',
     'Zakładka „Urządzenia” to lista urządzeń z sygnałami I/O, testami FAT/SAT i zmianami. Zaliczenie testu nie jest odbiorem.',
     ('W projekcie otwórz „Urządzenia”.', 'Wpisz TAG, nazwę, sygnał albo szafę — lista zawęża się od razu.', 'Kliknij urządzenie, aby rozwinąć sygnały, testy i zmiany.',
      'Wyniki i niezgodności: zakładka „FAT/SAT”.'),
     (), 'devices'),
    ('extra-task', 'engineer', 'Dodawanie zadania dodatkowego',
     'Zadanie dodatkowe to praca spoza harmonogramu Excel (np. „sprawdzić adresy Profinet”). Wystarczy nazwa — reszta jest opcjonalna.',
     ('Na Pulpicie lub w „Moich zadaniach” wpisz nazwę.', 'Wybierz projekt albo „bez projektu”.', 'Wskaż osobę i opcjonalny termin, kliknij „Dodaj”.',
      'Zadanie jest oznaczone „zadanie w aplikacji” — nie trafia do pliku Excel.'),
     (('Moje zadania', '/tasks'),), 'tasks'),
    ('dependencies', 'engineer', 'Sprawdzanie zależności',
     '„Powiązania” pokazują, na kogo czekasz i kto czeka na Ciebie — najpierw działy, po wybraniu działu jego zadania.',
     ('W projekcie otwórz „Powiązania”.', 'Kliknij dział, aby zobaczyć zadania i połączenia.', 'Przybliżaj kółkiem myszy lub przyciskami, przesuwaj przeciągając.'),
     (), 'map'),
    ('handoffs', 'engineer', 'Potwierdzanie przekazań',
     'Gdy inny dział przekaże dokument (zatwierdzona rewizja), potwierdzasz odbiór albo odrzucasz z przyczyną.',
     ('Pulpit → „Przekazania do potwierdzenia”.', 'Otwórz sprawę i sprawdź rewizję.', 'Zatwierdź albo odrzuć z uzasadnieniem.'),
     (('Zatwierdzenia', '/approvals'),), None),
    ('accounts', 'admin', 'Zarządzanie kontami',
     'Konta zakłada administrator. Nowe konto administratora i zmiany ról wymagają zatwierdzenia przez drugiego administratora.',
     ('Administracja → Użytkownicy → „Nowy użytkownik”.', 'Przekaż hasło jednorazowe osobiście.', 'Przy pierwszym logowaniu użytkownik zmienia hasło.'),
     (('Administracja', '/admin'),), 'admin'),
    ('permissions', 'admin', 'Uprawnienia',
     'Widoczność danych wynika wyłącznie z roli w projekcie (dział). Administrator techniczny nie widzi treści projektów.',
     ('Administracja → Projekty → Uczestnicy.', 'Polityki dostępu: Administracja → Polityki dostępu.', 'Dostęp awaryjny wygasa automatycznie (domyślnie 8 h).'),
     (), None),
    ('connect-sources', 'admin', 'Podłączanie źródeł',
     'Tryb prosty rozpoznaje nagłówki i proponuje przypisanie kolumn. Plik źródłowy pozostaje tylko do odczytu.',
     ('Administracja → Źródła danych → „Dodaj źródło”.', 'Wybierz typ (np. Harmonogram, Lista materiałowa).', 'Sprawdź propozycję, podgląd i uwagi o budowie arkusza, zatwierdź import.',
      'Formuły zamień na wartości, a scalone komórki w danych rozdziel — aplikacja niczego nie przelicza i nie zgaduje.'),
     (('Źródła danych', '/admin/sources'),), 'sources'),
    ('backups', 'admin', 'Kopie zapasowe',
     'Kopie tworzy się w „Operacje i kopie”. Każda kopia jest weryfikowana przed publikacją; przywracanie ma wycofanie.',
     ('Administracja → Operacje i kopie.', '„Utwórz kopię” i sprawdź wynik weryfikacji.', 'Przywracanie: wybierz kopię i potwierdź.'),
     (('Operacje i kopie', '/admin/operations'),), None),
    ('updates', 'admin', 'Aktualizacje',
     'Nową wersję instaluje się instalatorem. Przed aktualizacją powstaje kopia PRE_UPGRADE. Aktualizację zatwierdza administrator — do tego czasu można ją wycofać.',
     ('Zamknij launcher i uruchom nowy instalator ProjectFlowAI-Setup-x64.exe.', 'Uruchom aplikację i sprawdź, czy działa poprawnie.',
      'Administracja → Centrum diagnostyki: „Zatwierdź aktualizację”, „Wycofaj aktualizację” albo „Zdecyduj później”.',
      'Wycofanie nie przenosi zmian wprowadzonych po aktualizacji — bieżące dane trafiają do kopii PRE_ROLLBACK.'),
     (('Centrum diagnostyki', '/admin/diagnostics'),), None),
    ('diagnostics', 'admin', 'Diagnostyka',
     'Centrum diagnostyki pokazuje stan baz, źródeł, harmonogramu zadań i integracji. Pakiet diagnostyczny jest zanonimizowany.',
     ('Administracja → Centrum diagnostyki.', 'Sprawdź pozycje oznaczone na czerwono.', 'Dla wsparcia IT utwórz pakiet diagnostyczny.'),
     (('Centrum diagnostyki', '/admin/diagnostics'),), None),
)

# contextual "?" help: id -> (question, answer, topic id)
TIPS = {
    'blocked': ('Co oznacza zadanie zablokowane?',
                'Zadanie nie może ruszyć: jego status w źródle to „zablokowane”, brakuje zadania poprzedzającego, jest w cyklu zależności albo czeka na przekazanie lub materiał.',
                'warnings'),
    'due': ('Skąd pochodzi termin?',
            'Termin to kolumna terminu z arkusza zadań projektu (Excel). Aplikacja go nie zmienia — popraw go w pliku źródłowym.', 'read-schedule'),
    'material': ('Dlaczego materiał jest zagrożony?',
                 'Status „brak”, termin dostawy (ETA) minął albo ETA jest późniejsza niż termin zadania, do którego materiał jest przypisany.', 'warnings'),
    'freshness': ('Co oznacza aktualność danych?',
                  'Techniczna: kiedy plik ostatnio odczytano poprawnie. Biznesowa: kiedy właściciel ostatnio zaktualizował dane w pliku. Stare dane potwierdź u właściciela.',
                  'warnings'),
    'dependency': ('Jak interpretować zależność?',
                   'Zależność „B zależy od A” oznacza: B może ruszyć, gdy A jest zakończone (koniec → start). Strzałka biegnie od A do B.', 'dependencies'),
    'gantt': ('Jak czytać harmonogram?',
              'Pasek ma datę startu i końca z planu; kropka to sam termin; romb to kamień milowy (test FAT/SAT, przekazanie, dostawa). Linia pionowa to dzisiaj.',
              'read-schedule'),
    'critical': ('Kiedy jest ścieżka krytyczna?',
                 'Tylko gdy każde zadanie w sieci zależności ma planowany start i koniec i nie ma cykli. Liczona w dniach kalendarzowych, z zależnościami koniec→start '
                 'i startem nie wcześniej niż data planu; zapas = o ile dni zadanie może się przesunąć bez opóźnienia końca sieci.',
                 'read-schedule'),
    'impact': ('Fakty czy wnioski?',
               'Fakty pochodzą z plików źródłowych (z nazwą źródła). Wnioski to wynik reguł zależności — mówią, co MOŻE zostać dotknięte, bez prognozy liczby dni.',
               'delay-analysis'),
    'stats': ('Jak liczone są statystyki?',
              'Z tych samych danych co widoki projektu. Liczba zadań to nie godziny pracy, a udział zakończonych zadań to nie zaawansowanie fizyczne.', 'use-stats'),
    'map': ('Jak korzystać z mapy?',
            'Najpierw widzisz działy. Kliknij dział, aby zobaczyć zadania. Kółko myszy przybliża, przeciąganie przesuwa, „Dopasuj” pokazuje całość.', 'dependencies'),
}


def _fold(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', text.casefold()) if not unicodedata.combining(c)).replace('ł', 'l')


def topics(section: str = '') -> list[dict]:
    return [_topic(t) for t in TOPICS if not section or t[1] == section]


def _topic(t: tuple) -> dict:
    return {'id': t[0], 'section': t[1], 'section_label': dict(SECTIONS)[t[1]], 'title': t[2], 'summary': t[3], 'steps': list(t[4]),
            'links': list(t[5]), 'shot': t[6]}


def topic(topic_id: str) -> dict | None:
    return next((_topic(t) for t in TOPICS if t[0] == topic_id), None)


def search(query: str) -> list[dict]:
    """Every word of the query must match a word of the topic — case, Polish diacritics and inflected endings ignored
    (a word matches by its stem: all but the last two letters, at least four)."""
    words = [w for w in re.split(r'\W+', _fold(query.strip()))[:8] if len(w) >= 2]
    if not words:
        return []
    out = []
    for t in TOPICS:
        tokens = re.split(r'\W+', _fold(' '.join([t[2], t[3], *t[4]])))
        if all(any(tok.startswith(w[:max(4, len(w) - 2)]) for tok in tokens) for w in words):
            out.append(_topic(t))
    return out

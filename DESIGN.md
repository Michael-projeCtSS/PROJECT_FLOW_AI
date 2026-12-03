# ProjectFlow — design system

**Engineering. Connected.** Profesjonalna aplikacja B2B dla biura automatyki i elektryki: spokojna, przestronna, czytelna na laptopie 1366×768, bez efektów „dashboardu SCADA”.

## Zasady
- Hierarchia przed dekoracją: jedno pytanie na kartę („Wymaga uwagi”, „Nadchodzące terminy”), maks. 5 KPI.
- Kolor statusu tylko tam, gdzie niesie znaczenie (odznaki, kropki KPI, linie diagramu). Brak gradientów, glow i ozdobnych zdjęć.
- Dane wyłącznie z backendu; brak danych = jawny stan pusty („Brak aktualnych danych”, „Brak wiarygodnych danych”), nigdy liczby zastępcze.
- Każdy element interaktywny działa albo jest oznaczony jako przyszły etap (Mail Center P06–P08, Approvals P05).
- Dostępność: kontrast WCAG AA dla tekstu, `:focus-visible`, nawigacja klawiaturą (sortowanie tabel Enter/Spacja, węzły diagramu, `/` = wyszukiwarka, `Esc` zamyka panele), `prefers-reduced-motion`.
- Bezpieczeństwo w warstwie UI: CSP bez `unsafe-inline` — żadnych atrybutów `style` i skryptów inline (test regresji), dane wstawiane jako tekst.

## Tokeny (`project_flow/web/static/app.css`, `:root` / `[data-theme="dark"]`)
| Grupa | Tokeny |
|---|---|
| Marka | `--navy #182B46`, `--indigo #4263EB`, `--teal #19A88A`, `--canvas #F5F7FA`, `--surface #FFFFFF` |
| Tekst / obramowania | `--text`, `--text-2`, `--text-3`, `--border`, `--border-strong` |
| Statusy (para kolor/tło) | `--ok`, `--warn`, `--danger`, `--info`, `--neutral` + `-bg` |
| Typografia | Inter (zmienny, lokalnie, SIL OFL — `static/fonts/Inter-LICENSE.txt`); `--fs-xs 12` … `--fs-2xl 24`, KPI 28 |
| Odstępy | siatka 4 px: `--sp-1 4` … `--sp-10 40` |
| Promienie / cienie | `--r-sm 6`, `--r-md 10`, `--r-lg 14`; `--shadow-xs/sm/md` |
| Ruch | `--ease cubic-bezier(.2,.8,.2,1)`, `--dur 160ms` |
| Układ | `--sidebar 252`, `--sidebar-collapsed 72`, `--topbar 60`, `--content-max 1320` |

Motyw jasny jest domyślny; ciemny (`data-theme="dark"`) redefiniuje te same tokeny. Wybór zapisywany lokalnie (`localStorage`), stosowany przed renderem (`theme.js`).

## Komponenty (`templates/_ui.html` + klasy CSS)
Odznaki statusów (`badge`, kontekst `readiness` / `handoff`), karty KPI (`kpi`), karty projektów, tabele z filtrowaniem i sortowaniem (`[data-table]`, `data-filter`, `th[data-sort]`), wyszukiwanie globalne, oś czasu (`.timeline`), awatary działów (8 tonów, inicjały), elementy powiadomień, panel szczegółów (`#drawer`, `data-detail`), podpowiedzi (`data-tip`), stany puste (`empty`), okno potwierdzenia (`<dialog id="confirm">`, `data-confirm`), banery błędów/ostrzeżeń (`source_banner`), szkielet ładowania (`.skeleton`), zakładki, chipy filtrów.

## Powłoka aplikacji
Zwijany lewy panel (zapamiętywany), logo, globalna wyszukiwarka, przełącznik projektu, stan źródła danych (pill z datą walidacji), centrum powiadomień, przełącznik motywu, menu profilu z wylogowaniem (potwierdzenie), okruszki, akcje kontekstowe w nagłówku strony. Mobile (< 720 px): panel wysuwany, KPI 2 kolumny; tablet (< 1024 px): panel ikon.

## Information Flow
Diagram SVG budowany w przeglądarce z `/api/p/{projekt}/flow` (te same dane osadzone w stronie): węzły = działy (otwarte / zablokowane zadania, „mój dział” obramowany), krawędzie = przekazania (linia ciągła) i zależności zadań (przerywana), kolor = status. Układ warstwowy góra → dół (dostawcy informacji wyżej). Kliknięcie działu lub połączenia: wyróżnienie powiązań, panel szczegółów (na kogo czeka / kto czeka), filtry statusu i rodzaju. Dostępna alternatywa tabelaryczna.

## Weryfikacja wizualna (2026-11-28, przeglądarka wbudowana)
Wykonano: logowanie, pulpit kierownika (1366×768, jasny i ciemny), Information Flow (przed i po zmianie układu, interakcja z węzłem), dokumentacja, raporty (tygodniowy, działowy), mobile 375×812 (pulpit, menu). Poprawki po przeglądzie: układ diagramu (z poziomego na warstwowy), kolory awatarów i strzałek zgodne z CSP, polskie etykiety (powody braków, statusy, typy obiektów), przełącznik motywu (ikona), zawijanie pigułki statusu, menu mobilne, zakładki raportów działowych → lista wyboru, etykieta „Do potwierdzenia” dla przekazań, domyślny projekt z konfiguracją workflow. Nie wykonano: zrzutów wszystkich 10 widoków w obu motywach i na tablecie, testów z czytnikiem ekranu, pomiaru kontrastu narzędziem.

## Workspace 03 (UI Refresh 01, Brand Identity 02) — obowiązująca identyfikacja
Przygotowane przez ChatGPT, zastosowane przez Product Ownera (autor produktu: Michał Gomółka), zabezpieczone bez zmian w commicie `93acac7`. Zawiera: nowy znak marki (`brand-mark.svg`) i podpis autora, odświeżony ekran logowania (`engineering-flow.svg`), pulpit z wykresami statusów i osią terminów, widok Kanban projektu, poziomy diagram przepływu z zoomem, filtrowanie dokumentacji, zmodyfikowany panel ustawień, arkusze `ui-refresh.css`, `brand-02.css`, `workspace-03.css` i skrypt `workspace-03.js`. Kolejne etapy rozwijają tę identyfikację — nie wracamy do pierwotnego wyglądu P04. Warstwy CSS ładowane w kolejności: `app.css` (tokeny i komponenty) → `ui-refresh.css` → `brand-02.css` → `workspace-03.css`.

Nazewnictwo (P04.1): „Przepływ informacji” (dawniej Information Flow), „Zatwierdzenia” (Approvals, P05), „Centrum korespondencji” (Mail Center, P06–P08). Zależności pokazują ID i nazwę zadania.

## Sprint 11 — Professional Simplicity (obowiązuje)

Nazwa widoczna: **ProjectFlow** · *Engineering. Connected.* Identyfikatory techniczne (instalator, `ProjectFlow AI.exe`, katalog danych `ProjectFlowAI`, `/healthz`) bez zmian.

- **Menu główne** (`app.MAIN_NAV`): Pulpit · Projekty · Moje zadania · Informacje · Statystyki (tylko kierownik) · Pomoc. Administracja jako osobny obszar (grupy rozwijane tylko na stronach administracji).
- **Zakładki projektu** (`_project_tabs.html`): Przegląd · Harmonogram · Zadania · Dokumentacja · Materiały · Urządzenia* · FAT/SAT* · Zmiany · Powiązania · Więcej (*tylko gdy projekt ma źródło tego typu). Asystent, raporty, historia, źródła — w „Więcej”.
- **Bez ozdobników**: brak gradientów, poświat, animacji dekoracyjnych (szkielet ładowania statyczny), ilustracji na ekranie logowania, ikon „AI”/iskier i haseł marketingowych. Informacja o rzeczywistym użyciu zewnętrznych modeli AI pozostaje w Asystencie i w konfiguracji dostawców.
- **Pomoc kontekstowa**: dyskretne „?” (`help_tip`, element `<details>`, bez JS); wprowadzenie „Pierwsze kroki” — 4 punkty, „Pomiń”, ponowne uruchomienie z Pomocy (`localStorage`), nigdy wymuszone.
- **Paleta statusów wykresów i Gantta** (`sprint-11.css`, sprawdzona walidatorem kontrastu/CVD; szary „oczekujące” jest wymaganiem specyfikacji — rekompensata: legenda, etykiety, tabela danych):

| Status | Jasny | Ciemny |
|---|---|---|
| zaplanowane (niebieski) | `#4C6EF5` | `#6F86F0` |
| zakończone (zielony) | `#2F9E77` | `#2BA67F` |
| po terminie (czerwony) | `#D63F4F` | `#E25C66` |
| zagrożone (bursztynowy) | `#D69A2D` | `#BD9032` |
| oczekujące (szary) | `#A3ACBA` | `#6B778A` |

- **Wykresy**: SVG z serwera (`web/charts.py`, `_charts.html`), cienkie znaczniki, przerwa 2 px między segmentami, jedna oś, legenda dla ≥ 2 serii, podpowiedź (`<title>`), każdy słupek = odnośnik do rekordów, tabela danych pod wykresem.
- **Gantt**: pasek = start i koniec planu; kropka = sam termin; romb = kamień milowy; cienka linia = daty rzeczywiste; czerwona linia pionowa = dzisiaj; przerywane linie = planowany start/koniec projektu. Wirtualizacja wierszy (rysowane tylko widoczne).
- Zrzuty: `docs/screenshots/sprint11/` (jasny/ciemny), pomoc: `project_flow/web/static/help/` — `tools/help_screenshots.py` (DEMO-F, dane syntetyczne).

## Sprint 12 — jeden system projektowy (obowiązuje)

Sześć nakładających się arkuszy (`app.css`, `ui-refresh.css`, `brand-02.css`, `workspace-03.css`, `workspace-09.css`, `sprint-11.css`) zastąpiło **siedem modułów** w `project_flow/web/static/css/`, ładowanych w tej kolejności:

| Moduł | Zawartość |
|---|---|
| `tokens.css` | jedyne miejsce z surowymi wartościami kolorów: jasny i ciemny, statusy, paleta wykresów, typografia, odstępy, wysokości kontrolek, promienie, cienie |
| `base.css` | elementy i typografia, fokus, „Przejdź do treści”, tekst dla czytników |
| `components.css` | przyciski, pola, karty, tabele (także wiersze grup), odznaki, banery, listy, okna dialogowe, stany puste, liczniki |
| `layout.css` | powłoka: menu boczne, górny pasek, zakładki projektu, nagłówek strony (jeden styl na każdej stronie), podzakładki, menu, stopka, stronicowanie |
| `views.css` | pojedyncze widoki: logowanie, Pulpit, zadania, dokumentacja, urządzenia, asystent, pomoc, administracja |
| `visuals.css` | wykresy, Gantt, mapa powiązań, analiza wpływu, kafle statystyk |
| `utilities.css` | drobne klasy pomocnicze (CSP nie pozwala na atrybut `style`) — ładowany ostatni |

Kaskada sześciu arkuszy została rozwiązana programowo: każdy selektor ma jedną regułę, a reguły nieużywane w szablonach, skryptach i kodzie zostały usunięte (843 → 810 reguł). Przed przełączeniem porównano style obliczone 116 812 elementów na 43 stronach w 4 rozdzielczościach i obu motywach. Nowy wygląd powstał już na uporządkowanych modułach; nie ma arkusza „nadpisującego wszystko”. Adres arkuszy zawiera wersję aplikacji (`?v=`), więc po aktualizacji przeglądarka nie łączy starego CSS z nowym HTML.

**Tokeny:**

| Grupa | Wartości |
|---|---|
| Czcionka | Inter (lokalnie); `--fs-2xs 11` · `--fs-xs 12` · `--fs-sm 13` · `--fs-md 14` (tekst) · `--fs-lg 15` · `--fs-xl 19` (tytuł strony) · `--fs-2xl 22` · `--fs-kpi 26` px |
| Odstępy | siatka 4 px: `--sp-1 4` … `--sp-10 40`; treść strony `16 / 24` px |
| Kontrolki | `--control 34` px (przyciski, pola, listy), `--control-sm 28` px (paski narzędzi, filtry) |
| Promienie | `--r-xs 4` · `--r-sm 6` (kontrolki) · `--r-md 8` (liczniki, menu) · `--r-lg 10` (karty) · `--r-full` (odznaki, przyciski wyboru) |
| Układ | menu boczne 232 px (zwinięte 64), górny pasek 54 px |
| Statusy | para kolor/tło: `--ok`, `--warn`, `--danger`, `--info`, `--neutral` + `-bg`; znaczniki `--mark-warn`, `--mark-danger`; wykresy `--ch-*` (tabela wyżej) |

**Zasady komponentów:** nagłówek strony to tytuł, jedno zdanie wyjaśnienia i akcje po prawej. Liczby z jednostką mają poprawną odmianę (`plural`). Daty i kody w tabelach nie są łamane. Stan danych mieści się w jednej zwiniętej linii (pełny opis aktualności technicznej i biznesowej po rozwinięciu). Szczegóły techniczne (skróty, kody, identyfikatory wersji danych) są zwinięte w „Szczegółach technicznych”, a nie usunięte. Kolory statusu pojawiają się tylko tam, gdzie niosą znaczenie. Kontrast tekstu spełnia WCAG AA (macierz przeglądarkowa w raporcie Sprintu 12).

**Oznaczenia AI:** brak ikon iskier, różdżek i haseł o „inteligentnej aplikacji”. Asystent jest zwykłą zakładką projektu. Gdy odpowiada zewnętrzny model, baner mówi o tym wprost: jakie dane są przekazywane, że odpowiedź może być błędna, oraz pokazuje zakres danych przed wysłaniem. Okno launchera nosi nazwę „ProjectFlow”; plik `ProjectFlow AI.exe`, skrót, katalogi i mechanizmy instalacji pozostają bez zmian.

Zrzuty przed/po (te same dane DEMO-F, 1366×768): `docs/screenshots/sprint12/`.

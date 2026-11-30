# ProjectFlow AI — design system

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

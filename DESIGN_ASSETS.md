# ProjectFlow AI — propozycje grafik (opcjonalne)

Grafiki wspierają estetykę; aplikacja działa bez nich. Nie zastępują ikon, wykresów, diagramów ani tekstu. Bez zdjęć stockowych i bez wizerunków osób. Pliki docelowo w `assets/` (źródła) i `project_flow/web/static/` (wersje użyte w UI), z informacją o pochodzeniu i licencji.

Obecnie w repozytorium: `assets/brand/logo.svg` — znak wykonany ręcznie w SVG (nie AI), używany jako logo i favicon.

| Grafika | Temat | Styl | Proporcje / rozmiar | Przeznaczenie |
|---|---|---|---|---|
| Logo produktu (wariant rozszerzony) | Dwa węzły połączone płynną linią (przepływ informacji), opcjonalnie sygnet + napis „ProjectFlow AI” | Płaski wektor, Deep Navy `#182B46`, Indigo `#4263EB`, Teal `#19A88A`; bez gradientów | 1:1 (sygnet, 512 px) i 4:1 (logo poziome) — SVG | Panel boczny, ekran logowania, favicon, dokumenty |
| Ekran logowania | Abstrakcyjna mapa połączeń między działami (węzły i linie na granatowym tle) | Linie 1–1,5 px, niski kontrast, dużo negatywnej przestrzeni | 4:5, ok. 1200×1500 px, WebP/SVG | Lewa kolumna ekranu logowania (obecnie: subtelne okręgi CSS) |
| Ilustracja onboardingu | Trzy kroki: arkusz projektu → zweryfikowane dane → właściwe działy | Izometryczne bloki lub płaskie karty, paleta marki, bez tekstu w grafice | 16:9, 1600×900 px | Przyszły ekran powitalny / pomoc |
| Puste stany (zestaw 4) | „Brak zadań”, „Brak powiadomień”, „Źródło niedostępne”, „Brak wyników wyszukiwania” | Monoliniowe, 2 kolory (Navy + akcent), spójne z ikonami 24 px | 1:1, 240×240 px, SVG | Zastąpienie ikon w komponencie `empty` (opcjonalnie) |
| Grafika powitalna pulpitu | Delikatny pas z motywem linii przepływu | Bardzo niski kontrast, nie konkuruje z danymi | 8:1, 2400×300 px | Tło sekcji powitalnej (opcjonalnie, wyłączalne) |

Wskazówki do generowania (AI): „flat vector illustration, minimal line network, nodes connected by smooth curves, deep navy #182B46 background, indigo #4263EB and teal #19A88A accents, no text, no people, generous negative space, professional B2B software style”. Każdy plik przed dodaniem: przegląd licencji/warunków narzędzia, brak elementów przypominających cudze marki.

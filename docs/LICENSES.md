# Licencje i zależności — v0.1.0-alpha.2

- **Kod ProjectFlow AI:** prywatne repozytorium, bez licencji publicznej; użycie wewnętrzne. Ewentualna licencja zewnętrzna to decyzja PO.
- **Zależności:** dokładne wersje i skróty w `requirements.lock.txt`, instalowane wyłącznie z `--require-hashes`. Licencje odczytane z metadanych zainstalowanych pakietów (`tools/licenses.py`, offline):

| Pakiet | Wersja w locku | Zainstalowana | Licencja (metadane pakietu) |
|---|---|---|---|
| annotated-doc | 0.0.7 | 0.0.7 | MIT |
| annotated-types | 0.8.0 | 0.8.0 | MIT |
| anthropic | 2.14.0 | 2.14.0 | Apache Software License |
| anyio | 4.16.0 | 4.16.0 | MIT |
| certifi | 2026.11.20 | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| click | 8.5.1 | 8.5.1 | BSD-3-Clause |
| colorama | 0.4.6 | 0.4.6 | BSD License |
| docstring-parser | 0.18.0 | 0.18.0 | MIT License |
| et-xmlfile | 2.0.0 | 2.0.0 | MIT License |
| fastapi | 0.165.0 | 0.165.0 | MIT |
| h11 | 0.16.0 | 0.16.0 | MIT License |
| httpcore | 1.0.9 | 1.0.9 | BSD-3-Clause |
| httpcore2 | 2.16.2 | 2.16.2 | BSD-3-Clause |
| httpx | 0.29.0 | 0.29.0 | BSD-3-Clause |
| httpx2 | 2.16.2 | 2.16.2 | BSD-3-Clause |
| idna | 3.20 | 3.20 | BSD-3-Clause |
| iniconfig | 2.3.1 | 2.3.1 | MIT |
| jinja2 | 3.1.6 | 3.1.6 | BSD License |
| jiter | 0.19.0 | 0.19.0 | MIT |
| markupsafe | 3.0.4 | 3.0.4 | BSD-3-Clause |
| ollama | 0.6.3 | 0.6.3 | MIT |
| openai | 3.60.0 | 3.60.0 | Apache-2.0 |
| openpyxl | 3.1.5 | 3.1.5 | MIT License |
| opentelemetry-api | 1.45.2 | 1.45.2 | Apache-2.0 |
| packaging | 26.4 | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pluggy | 1.7.0 | 1.7.0 | MIT License |
| pydantic | 2.14.4 | 2.14.4 | MIT |
| pydantic-core | 2.50.5 | 2.50.5 | MIT |
| pygments | 2.21.0 | 2.21.0 | BSD-2-Clause |
| pytest | 9.2.0 | 9.2.0 | MIT |
| sniffio | 1.3.1 | 1.3.1 | MIT License; Apache Software License |
| starlette | 1.10.0 | 1.10.0 | BSD-3-Clause |
| truststore | 0.10.5 | 0.10.5 | MIT |
| typing-extensions | 4.16.0 | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.5 | 0.4.5 | MIT |
| tzdata | 2026.6 | 2026.6 | Apache-2.0 |
| uvicorn | 0.55.0 | 0.55.0 | BSD-3-Clause |

**Ocena:** wszystkie licencje są permisywne (MIT, BSD, Apache-2.0, PSF). `certifi` ma MPL-2.0 (copyleft na poziomie pliku): używamy go bez modyfikacji, więc nie ma obowiązku udostępniania kodu aplikacji. Przy dystrybucji poza organizację dołącz teksty licencji pakietów.

**Zasoby:** style, skrypty i ikony są serwowane lokalnie z `project_flow/web/static/` (bez CDN); logo `assets/brand/logo.svg` wykonano ręcznie ([DESIGN_ASSETS.md](../DESIGN_ASSETS.md) — przed dodaniem nowych grafik przegląd licencji). Dane demonstracyjne są syntetyczne.

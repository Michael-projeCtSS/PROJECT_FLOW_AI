# Testy integracji rzeczywistych — bramki (Sprint 08, L10)

CI i zwykły przebieg `python -m pytest -q` **nigdy** nie łączą się z prawdziwymi usługami: wszystkie adaptery są testowane przez makiety transportu (`httpx.MockTransport`, `httpx2.MockTransport`) i lokalne foldery. Testy prawdziwych integracji (`tests/live/test_live_integrations.py`, znacznik `live`) są domyślnie **pomijane** i uruchamia się je wyłącznie świadomie, po odrębnej konfiguracji i autoryzacji.

## Warunki uruchomienia (wszystkie naraz)
1. `PROJECT_FLOW_AI_LIVE_TESTS` — lista włączonych integracji: `openai`, `anthropic`, `ollama`, `smb`, `sharepoint`.
2. `PROJECT_FLOW_AI_LIVE_APPROVED_BY` — imię i nazwisko osoby, która autoryzowała ten przebieg (wypisywane w wyniku testu).
3. Konfiguracja danej integracji (tabela niżej) i sekret w Menedżerze poświadczeń Windows lub w zmiennej `PROJECT_FLOW_AI_*` — ten sam magazyn, z którego korzysta aplikacja. Sekretów nie wpisuje się w wiersz poleceń ani do plików.
4. Płatne generowanie (OpenAI, Anthropic): dodatkowo `PROJECT_FLOW_AI_LIVE_ALLOW_PAID=1`. Bez tej zmiennej wykonywany jest tylko test połączenia bez tokenów (odczyt informacji o modelu).

| Integracja | Konfiguracja | Co sprawdza | Koszt |
|---|---|---|---|
| OpenAI | `PROJECT_FLOW_AI_LIVE_OPENAI_MODEL`, klucz `ProjectFlowAI/openai` | odczyt modelu; opcjonalnie jedna odpowiedź JSON (≤ 200 tokenów) | tylko z `ALLOW_PAID` |
| Anthropic | `PROJECT_FLOW_AI_LIVE_ANTHROPIC_MODEL` (np. `claude-opus-5-5`), klucz `ProjectFlowAI/anthropic` | j.w. | tylko z `ALLOW_PAID` |
| Ollama | `PROJECT_FLOW_AI_LIVE_OLLAMA_MODEL`, opcjonalnie `PROJECT_FLOW_AI_LIVE_OLLAMA_URL` (127.0.0.1) | lista modeli lokalnego serwera | brak |
| SMB | `PROJECT_FLOW_AI_LIVE_SMB_ROOT` (UNC testowego udziału), `PROJECT_FLOW_AI_LIVE_SMB_FILE` (plik względny) | polityka folderu, odczyt z kontrolami | brak |
| SharePoint (test tenant) | `PROJECT_FLOW_AI_LIVE_GRAPH_TENANT`, `..._CLIENT`, `..._DRIVE`, `..._ITEM_PATH`, sekret `ProjectFlowAI/graph` | token, pobranie z kontrolą rozmiaru/QuickXorHash/eTag | brak (tenant testowy) |

Przykład (PowerShell, test tenant SharePoint, sekret wcześniej zapisany przez `cmdkey`):

```powershell
$env:PROJECT_FLOW_AI_LIVE_TESTS = 'sharepoint'; $env:PROJECT_FLOW_AI_LIVE_APPROVED_BY = 'Michał Gomółka'
```

```powershell
.venv\Scripts\python.exe -m pytest -q tests/live -rs
```

Zasady: wyłącznie dzierżawa testowa, testowy udział i syntetyczne skoroszyty; nigdy dane firmowe ani skrzynki produkcyjne. Wynik (z nazwiskiem autoryzującego) dołącza się do `VERIFY.md`.

## Windows a Linux CI — różnice w wynikach
| Test | Windows (lokalnie) | Linux (GitHub Actions) | Powód |
|---|---|---|---|
| `test_windows_credential_manager_missing_target_reads_none` | wykonywany | **pominięty** | Menedżer poświadczeń istnieje tylko w Windows |
| dowiązanie symboliczne w `test_path_escape_disabled_root_and_symlink_are_rejected` | gałąź z dowiązaniem pomijana bez uprawnienia tworzenia dowiązań (test przechodzi, część sprawdza ucieczkę `..`) | wykonywana | Windows wymaga uprawnienia do dowiązań |
| `tests/live/*` (5) | pominięte | pominięte | bramki L10 — brak autoryzacji w środowisku |

Stąd np. ETAP A1: Windows **486 passed**, Linux CI **485 passed, 1 skipped**. Od ETAPU A2 doliczane jest 5 pominiętych testów `live` w obu środowiskach.

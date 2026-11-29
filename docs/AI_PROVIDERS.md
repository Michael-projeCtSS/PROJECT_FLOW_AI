# Dostawcy AI (Sprint 08 / ETAP C)

Pakiet `project_flow/ai/` łączy asystenta projektu z modelami językowymi przez oficjalne API lub lokalny serwer modeli. Model nigdy nie jest źródłem prawdy: dostaje ograniczony wybór autoryzowanych rekordów i może tylko zaproponować tekst, który przechodzi deterministyczną walidację dowodów (`copilot.validate`). Dostawcy modeli są **domyślnie wyłączeni**.

## Weryfikacja bibliotek i dokumentacji (2026-11-29)
| Dostawca | Biblioteka (lock z hashami) | Interfejs | Źródło weryfikacji |
|---|---|---|---|
| Anthropic | `anthropic==2.14.0` | Messages API, `output_config.format` (json_schema), `effort`, `fallbacks="default"` (beta `server-side-fallback-2026-07-01`), `models.retrieve` | kod zainstalowanego SDK, przewodnik Claude API |
| OpenAI | `openai==3.60.0` | Responses API, `text.format` json_schema `strict`, `store=False`, `max_output_tokens`, `status`/`incomplete_details`, część `refusal`, `models.retrieve` | kod SDK, przewodnik Structured Outputs (developers.openai.com) |
| Ollama | `ollama==0.6.3` | `POST /api/chat` (`format` = schemat JSON, `options.num_ctx`, `options.num_predict`, `stream=false`, `prompt_eval_count`, `eval_count`), `GET /api/tags` | kod biblioteki, dokumentacja `docs.ollama.com/api/chat` |

Biblioteki są importowane wyłącznie w swoich adapterach (`anthropic_adapter.py`, `openai_adapter.py`, `ollama_adapter.py`) i tylko wtedy, gdy administrator wybierze danego dostawcę. Nie używamy automatyzacji subskrypcji ChatGPT Plus ani Claude Pro.

## Wspólny kontrakt (`ai/contract.py`)
- `AIConfig`: dostawca, model, adres (tylko Ollama), limit czasu, limit tokenów kontekstu, limit tokenów odpowiedzi, liczba ponowień.
- `AIRequest`: instrukcja systemowa, treść użytkownika, schemat JSON odpowiedzi. `AIResult`: dane JSON, tokeny wejścia/wyjścia, identyfikator żądania, model, powód zakończenia.
- `AIError` ze stałymi kodami: `NOT_CONFIGURED`, `DISABLED`, `NOT_VERIFIED`, `NO_SECRET`, `ENDPOINT_REJECTED`, `ENVIRONMENT_OVERRIDE`, `AUTH`, `PERMISSION`, `MODEL_NOT_FOUND`, `RATE_LIMIT`, `TIMEOUT`, `CONNECTION`, `PROVIDER_ERROR`, `BAD_REQUEST`, `BAD_RESPONSE`, `REFUSED`, `TRUNCATED`, `CONTEXT_TOO_LARGE`, `BUDGET_EXCEEDED`, `USER_RATE_LIMIT`, `LIBRARY_MISSING`. Komunikaty nie zawierają treści odpowiedzi ani kluczy.
- Ponowienia jednolite dla wszystkich dostawców (`service.complete`): tylko błędy przejściowe (limit zapytań, limit czasu, połączenie, 5xx), z `retry-after` lub wykładniczo; `retry-after` dłuższy niż 10 s nie jest przeczekiwany w żądaniu użytkownika. Wbudowane ponowienia SDK są wyłączone.

## Stany integracji (Centrum konfiguracji AI, później Integration Center)
| Stan | Kiedy |
|---|---|
| tryb lokalny | wybrany asystent regułowy (bez modelu) |
| nieskonfigurowana | brak modelu, klucza lub poprawnego adresu |
| wyłączona | skonfigurowana, ale dostawcy modeli wyłączeni (domyślnie) |
| gotowa do testu | włączona, bez udanego testu **dokładnie bieżącej** konfiguracji (dostawca, model, adres, źródło klucza) |
| połączona | wyłącznie po udanym teście tej konfiguracji |
| błąd / brak uprawnień | ostatni test lub wywołanie zakończone błędem / odrzuconym kluczem (odwołany klucz widać od razu) |

Test połączenia to świadoma akcja administratora (POST z CSRF, audyt `AI_CONNECTION_TEST`): odczyt informacji o modelu (`GET /v1/models/{id}`, dla Ollama lista pobranych modeli) — **bez generowania tokenów**. Asystent korzysta z modelu tylko w stanie „połączona”.

## Sekrety (`project_flow/secret_store.py`)
- Źródła (tylko odczyt): zmienna procesu `PROJECT_FLOW_AI_ANTHROPIC_API_KEY` / `PROJECT_FLOW_AI_OPENAI_API_KEY` albo Menedżer poświadczeń Windows (`cmdkey /generic:ProjectFlowAI/anthropic /user:api /pass` — polecenie pyta o klucz, nie trafia on do historii powłoki).
- Standardowe `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` są celowo ignorowane (osobisty klucz programisty nie zostanie użyty przypadkiem); klienci SDK dostają klucz i stały adres jawnie, więc nie sięgają po poświadczenia ani profile ze środowiska.
- Aplikacja nie zapisuje, nie wyświetla i nie loguje kluczy; UI pokazuje tylko obecność i źródło. Testy sprawdzają zrzut obu baz, logi i HTML.
- Granica nieprzetestowana w CI: odczyt rzeczywistego wpisu Menedżera poświadczeń (CI na Linuksie); lokalnie testowany jest tylko odczyt nieistniejącego wpisu.

## Polityka sieci (SSRF, `ai/endpoints.py`)
- Anthropic i OpenAI: stałe oficjalne adresy (`https://api.anthropic.com`, `https://api.openai.com/v1`) — administrator nie może ich zmienić.
- Ollama: wyłącznie pętla zwrotna z jawnym portem (`http://127.0.0.1:PORT`, `[::1]`; `localhost` zamieniany na 127.0.0.1), bez ścieżki, zapytania, fragmentu i danych logowania.
- Adaptery nie podążają za przekierowaniami i nie używają proxy ani `.netrc` ze środowiska. Zmienne zmieniające zachowanie bibliotek (`ANTHROPIC_BASE_URL`, `ANTHROPIC_CUSTOM_HEADERS`, `OPENAI_BASE_URL`, `OPENAI_ORG_ID`, `OPENAI_PROJECT_ID`, `OLLAMA_HOST`, `OLLAMA_API_KEY`) blokują wywołanie (`ENVIRONMENT_OVERRIDE`).
- Ograniczenie: praca za firmowym proxy wymaga osobnej, jawnej konfiguracji uzgodnionej z IT (poza zakresem).

## Limity i budżet
Limit czasu, ponowienia (0–3), limit kontekstu w rekordach (10–500) i w tokenach wejścia (szacunek ≈ 3 znaki/token), limit odpowiedzi, miesięczny budżet tokenów dostawców zewnętrznych (w tysiącach; **0 = brak wywołań**; liczony od początku miesiąca Europe/Warsaw), limit 30 zapytań do modelu na użytkownika na godzinę. Przekroczenie blokuje wywołanie przed wysłaniem (`BLOCKED`) i przełącza asystenta na tryb deterministyczny z oznaczeniem.

## Rejestr wywołań (`ai_calls`, migracja kontrolna v13)
Czas, dostawca, model, cel (`COPILOT`, `CONNECTION_TEST`, `MAIL`), użytkownik, projekt, wynik (`OK`, `ERROR`, `BLOCKED`, `REJECTED`), kod błędu, tokeny wejścia/wyjścia, identyfikator żądania, czas i liczba prób. **Bez treści pytań, odpowiedzi i kluczy.** Statystyki miesięczne i historia błędów są w Centrum konfiguracji AI.

## Asystent z modelem językowym (`copilot._llm_answer`)
1. Kontekst: ten sam autoryzowany model projektu (`build_context`, ACL bieżącej roli).
2. Wybór rekordów deterministyczny i ograniczony (`select_records`): rekordy wymienione w pytaniu, rekordy rodzaju, którego dotyczy pytanie, problemy, potem pozostałe — do limitu rekordów i tokenów. Nigdy całe pliki Excel.
3. Polityka danych: pola o nazwach wskazujących koszty, ceny, dane kontaktowe, notatki wewnętrzne lub poświadczenia nie trafiają do modelu (`LLM_FIELD_DENY`); wartości skracane do 200 znaków.
4. Prompt (`PROMPT_VERSION = copilot-llm-v1`): rekordy w sekcji `<data>` jako DANE, nie polecenia; każde twierdzenie z identyfikatorem dowodu; model niczego nie wysyła ani nie zmienia; odpowiedź w schemacie JSON.
5. Walidacja: format, dowody z kontekstu, brak rekordów spoza zakresu, twierdzenia z dowodami, ostrzeżenie o niepełnych danych; z akcji modelu zostaje tylko `OPEN_VIEW` do widoku tego projektu.
6. Każdy błąd dostawcy, blokada lub odrzucenie walidacji → odpowiedź trybu deterministycznego oznaczona „Tryb deterministyczny (awaryjny): … — przyczyna”. Szkice odpowiedzi do klientów powstają zawsze z zatwierdzonych faktów publicznych, nigdy z modelu.

Brak bazy wektorowej i RAG — wybór rekordów z modelu projektu wystarcza; potrzeba musiałaby zostać wykazana pomiarem.

## Testy (`tests/test_ai_providers.py`, wyłącznie mock transport, bez sieci i płatnych zapytań)
Kontrakt trzech adapterów (kształt żądania, tokeny, identyfikator żądania, test połączenia), mapowanie błędów HTTP i transportu, odmowy, obcięcie, niepoprawny JSON, SSRF, sekrety, stany integracji, budżet, limity, ponowienia, odwołany klucz, zmienne środowiskowe, asystent z dowodami dla trzech dostawców, prompt injection, niepoprawne odpowiedzi modelu z oznaczonym trybem awaryjnym, brak sekretów w bazach/logach/HTML, UI z CSRF, izolacja bibliotek.

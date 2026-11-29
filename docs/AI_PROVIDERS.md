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

## Utwardzenie (kontynuacja Sprintu 08, L01–L04, L08)
**Rezerwacja budżetu (L01–L02).** Przed zapytaniem jedna transakcja `BEGIN IMMEDIATE` odzyskuje porzucone rezerwacje, sprawdza limit godzinowy użytkownika i globalny, miesięczny budżet tokenów i opcjonalny limit kosztów, po czym rezerwuje najgorszy przypadek: (szacunek wejścia + maksymalna odpowiedź) × liczba dozwolonych prób. Po wywołaniu rezerwacja jest rozliczana do rzeczywistego zużycia z odpowiedzi dostawcy. Próby z nieznanym wynikiem (przekroczony czas, zerwane połączenie po wysłaniu) liczą się zachowawczo jako zużyte i nie są zwalniane. Rezerwacja porzucona przez awarię procesu staje się po wygaśnięciu `UNKNOWN` i nadal się liczy. Równoczesne zapytania nie przekroczą budżetu (test z dwoma połączeniami). Okna (godzina, miesiąc Europe/Warsaw) liczy **zegar rozliczeniowy** (rzeczywisty czas UTC), niezależny od zamrożonego zegara demonstracji. Tabela `ai_reservations` (kontrola v15).

**Koszt.** Limit tokenów opiera się na liczbach tokenów zwracanych przez dostawcę — nie jest ścisłym limitem finansowym. Opcjonalny limit kosztów działa tylko z jawnie skonfigurowaną taryfą modelu (cena za 1 mln tokenów wejścia/wyjścia, waluta). Jest to **szacunek**, nie faktura dostawcy. Limit kosztów bez taryfy blokuje wywołania (`TARIFF_MISSING`).

**Polityka danych (L03, `ai/policy.py`).** Jawna lista dozwolonych pól z klasami PUBLIC < INTERNAL < CONFIDENTIAL < RESTRICTED. Pole spoza listy jest RESTRICTED i nigdy nie trafia do modelu. Osoby (`owner`), numery seryjne i lokalizacje plików są CONFIDENTIAL.
- Każdy projekt ma politykę: najwyższa klasa dla dostawców zewnętrznych (domyślnie **NONE** — dane firmowe nie opuszczają aplikacji) i dla lokalnego Ollama (domyślnie INTERNAL).
- Odczyt danych (rola i ACL) i przekazanie ich zewnętrznemu dostawcy to osobne prawa — to drugie wymaga uprawnienia `AI_EXTERNAL`.
- Pytanie użytkownika jest INTERNAL (tekst swobodny). Treść poczty: temat INTERNAL, treść CONFIDENTIAL.
- Teksty swobodne z adresem e-mail, numerem telefonu lub rachunku są wstrzymywane. To siatka bezpieczeństwa działająca w miarę możliwości, **nie gwarancja** usunięcia wszystkich informacji poufnych; właściwą kontrolą jest limit klasy.
- Rejestr wywołań zapisuje klasy przekazanych danych.
- „Pokaż zakres danych dla modelu” pokazuje pytającemu (tylko jemu) rodzaje rekordów i nazwy pól, które trafiłyby do modelu, oraz pola wstrzymane — bez wartości.

**Odpowiedzi ugruntowane (L04).** Schemat odpowiedzi: twierdzenia (tekst, typ FACT lub INFERENCE, identyfikatory dowodów, kontrole), niepewność i brakujące dane. Identyfikator dowodu nie czyni twierdzenia prawdziwym. Deterministycznie sprawdzane jest, że:
- każdy rekord wymieniony w twierdzeniu jest cytowany;
- daty, liczby (lub liczba cytowanych rekordów) i słowa statusu w tekście równają się wartościom cytowanych rekordów;
- FACT ma kontrole pól zgodne z wartościami rekordu.

FACT jest pokazywany jako „Fakt (zweryfikowany)”, INFERENCE jako „Wniosek modelu (niezweryfikowany)”. Każda niezgodność daje oznaczony tryb awaryjny („niezgodność z danymi”). Zestaw testowy zawiera 6 błędnych odpowiedzi z poprawnymi identyfikatorami dowodów.

**Rotacja poświadczeń (L08).** Test połączenia zapisuje odcisk klucza: HMAC-SHA256 z losową solą, skrócony, nieodwracalny; nigdy samą wartość. Zmiana klucza, nawet w tym samym magazynie, oraz zmiana dostawcy, modelu, adresu czy źródła klucza przywraca stan „gotowa do testu”. Odrzucony lub odwołany klucz daje od razu „brak uprawnień”. Po aktualizacji do v15 wcześniej zweryfikowana konfiguracja wymaga jednego ponownego testu.

## Limity i budżet
Limit czasu, ponowienia (0–3), limit kontekstu w rekordach (10–500) i w tokenach wejścia (szacunek ≈ 3 znaki/token), limit odpowiedzi, miesięczny budżet tokenów dostawców zewnętrznych (w tysiącach; **0 = brak wywołań**; liczony od początku miesiąca Europe/Warsaw), limit 30 zapytań do modelu na użytkownika na godzinę. Przekroczenie blokuje wywołanie przed wysłaniem (`BLOCKED`) i przełącza asystenta na tryb deterministyczny z oznaczeniem. Limity godzinowe (użytkownik, globalnie) są konfigurowalne i liczą rezerwacje, czyli rzeczywiste próby.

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

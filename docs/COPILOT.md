# ProjectFlow Copilot Foundation (Sprint 07 / P06)

## Architektura (`project_flow/copilot.py`)
| Warstwa | Odpowiedzialność |
|---|---|
| `build_context()` | wyłącznie autoryzowany kontekst: `model.project_state` (jeden model projektu) przefiltrowany przez `acl.py` dla BIEŻĄCEJ roli użytkownika (rola z bazy); bez roli w projekcie — brak kontekstu (także dla administratora technicznego); zdarzenia tylko dla widocznych rekordów |
| `Provider.answer()` | `DeterministicProvider` — lokalny asystent regułowy (NIE model LLM); `MockProvider` — oznaczony dostawca testowy; od Sprintu 08 modele językowe Anthropic/OpenAI/Ollama przez `project_flow/ai/` (`docs/AI_PROVIDERS.md`), z oznaczonym trybem awaryjnym |
| `Context.cite()` | każdy dowód: identyfikator `E<n>`, rekord, wartość, źródło i snapshot |
| `validate()` | cytowane identyfikatory muszą istnieć w kontekście; dozwolone akcje: `CREATE_CLIENT_REPLY_CASE`, `OPEN_VIEW` |
| `client_reply_draft()` | szkic dla klienta wyłącznie z zatwierdzonych, aktualnych faktów publicznych (ścieżka P00 `current_public_facts` + `compose`); propozycja trafia do Approval Engine jako `CLIENT_REPLY` (`send_enabled: false`) |

Treść komórek, e-maili i dokumentów jest niezaufanymi danymi: asystent ją cytuje, nigdy nie interpretuje; nie zmienia instrukcji, uprawnień ani konfiguracji. Asystent nic nie wysyła i nic nie wykonuje.

## Intencje trybu deterministycznego
Zadania do wykonania, opóźnienia, blokady i ryzyka (z rozwinięciem „czeka na”: materiały z ETA, przekazania, poprzedniki), materiały, urządzenia (z sygnałami I/O), lista I/O, dokumentacja/przekazania, kto czeka na mój dział, zmiany od ostatniej aktualizacji, aktualność źródeł, raport (w zakresie roli), szkic odpowiedzi do klienta (PL/EN, tylko kierownik). Nieznane pytanie — jawny komunikat o ograniczeniach. Przy niepełnych danych każda odpowiedź ma ostrzeżenie: brak pozycji nie oznacza braku problemu.

**Sprint 09 / ETAP J** — kolejne intencje na tym samym autoryzowanym kontekście: „Co blokuje rozpoczęcie programowania PLC?” (zadania programowania, oczekiwania, dokumentacja z listy I/O, otwarte zmiany), „Jakie urządzenia nie mają przypisanych sygnałów?” (wymaga obu list w zakresie roli — inaczej odpowiedź „nie da się stwierdzić”), „Co zmieniło się w dokumentacji od wczoraj?”, „Jakie materiały mogą opóźnić montaż?”, „Które testy FAT/SAT są jeszcze otwarte?” (klasyfikacja wyniku jak w widoku FAT/SAT), „Przygotuj podsumowanie tygodnia dla kierownika.” (szkic, bez wysyłki); „Co mam dzisiaj do zrobienia?” obejmuje zadania dodatkowe (dowód `LocalTask`, pochodzenie „aplikacja”). Asystent stosuje regułę rekordu — wyjątek pól współdzielonych dotyczy tylko kart urządzeń (A06). Akcje kontekstowe: Dokumentacja, Urządzenia i I/O („Zapytaj o urządzenie”), Moje zadania, Materiały, FAT/SAT, Zmiany; `/p/{pid}/assistant?q=` wypełnia pytanie. Testy: `tests/test_copilot_practical.py`.

## Interfejs i konfiguracja
Zakładka „Asystent projektu” (historia rozmowy, proponowane pytania, odpowiedzi ze źródłami, aktualność danych, proponowane działania), panel na pulpicie projektu, „Asystent AI — konfiguracja” (administrator: dostawca, model, tryb, limit czasu, limit kontekstu, budżet; status: brak połączenia z LLM; pole modelu odrzuca sekrety; klucze nigdy nie trafiają do bazy ani repozytorium). Historia rozmów: `copilot_messages` (migracja kontrolna v9).

## Sprint 08 / ETAP C — modele językowe
Asystent może odpowiadać przez model językowy (Anthropic, OpenAI, Ollama) z ograniczonego, deterministycznie wybranego zestawu autoryzowanych rekordów, z polityką pól, dowodami i walidacją; każdy problem kończy się odpowiedzią trybu deterministycznego z jawnym oznaczeniem. Szczegóły, stany integracji, sekrety, SSRF i budżet: `docs/AI_PROVIDERS.md`.

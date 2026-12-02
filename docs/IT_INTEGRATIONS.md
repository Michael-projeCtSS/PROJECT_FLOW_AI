# Integracje firmowe — przewodnik dla IT (Sprint 10 / ETAP K)

**Stan:** wszystkie integracje są **domyślnie wyłączone**. Nie podłączono żadnej prawdziwej usługi firmowej. Kod adapterów jest przetestowany na symulatorach i makietach (bez sieci i bez płatnych wywołań). Testy na tenancie testowym czekają na zgodę IT: `tests/live`, `docs/INTEGRATION_TESTS.md`. Szczegóły techniczne: [LIVE_SOURCES.md](LIVE_SOURCES.md), [MAIL_CENTER.md](MAIL_CENTER.md), [AI_PROVIDERS.md](AI_PROVIDERS.md).

Wspólne zasady dla wszystkich integracji:
- sekrety tylko w **Menedżerze poświadczeń Windows** (cel `ProjectFlowAI/<usługa>`) albo w zmiennej procesu `PROJECT_FLOW_AI_*`. Nigdy w `config.json`, bazach, logach, HTML, pakiecie diagnostycznym ani instalatorze (testy);
- stałe adresy usług, bez proxy i przekierowań ze środowiska; zmienne, które zmieniają działanie bibliotek, blokują wywołanie;
- stan „połączona” pojawia się dopiero po teście bieżącej konfiguracji (Integration Center, Centrum diagnostyki).

## 1. Microsoft 365 / SharePoint (odczyt plików Excel)

| Krok | Kto | Co |
|---|---|---|
| Rejestracja aplikacji Entra ID | IT | aplikacja jednodzierżawowa, **bez** uprawnień delegowanych; poświadczenie: sekret klienta (rotacja ≤ 12 mies.) albo certyfikat (zalecany przy wdrożeniu COMPANY) |
| Uprawnienia | IT | Microsoft Graph **Sites.Selected** (aplikacja) + zgoda administratora; **bez** `Sites.Read.All`, `Files.Read.All` i uprawnień zapisu |
| Nadanie witryn | IT | `POST /sites/{site-id}/permissions` z rolą `read` dla tej aplikacji — **tylko** witryny projektów pilotażowych |
| Sekret | IT / administrator stanowiska | `cmdkey /generic:ProjectFlowAI/graph /user:graph /pass` (polecenie pyta o wartość — nie trafia do historii) |
| Konfiguracja w aplikacji | administrator aplikacji | Administracja → Lokalizacje źródeł → SharePoint: identyfikator dzierżawy, aplikacji, biblioteka (`b!…`) i ścieżka pliku; „Testuj połączenie” pobiera wyłącznie token |
| Ograniczenie lokalizacji | aplikacja | źródło wskazuje konkretny plik w zatwierdzonej bibliotece. Odczyt pobiera plik strumieniowo z limitem rozmiaru i czasu, weryfikuje QuickXorHash i eTag. **Nic nie jest zapisywane** |
| Rotacja | IT | nowy sekret w Entra → `cmdkey` z nową wartością → „Testuj połączenie” (odcisk klucza widoczny w aplikacji); stary sekret usunąć w Entra |
| Cofnięcie | IT | usunąć nadanie witryny lub aplikację w Entra. Aplikacja pokaże stan „brak uprawnień” i przestanie odczytywać źródło (dane historyczne zostają, oznaczone jako nieaktualne) |
| Test połączenia | IT + PO | na tenancie testowym: `tests/live/test_live_integrations.py` z `PROJECT_FLOW_AI_LIVE_TESTS=sharepoint` i `PROJECT_FLOW_AI_LIVE_APPROVED_BY=<osoba>` (bramki opisane w INTEGRATION_TESTS.md), potem jeden plik pilotażowy |

## 2. Outlook / Microsoft Graph (poczta — tylko odczyt)

- **Uprawnienie:** `Mail.Read` (aplikacja) **ograniczone** do zatwierdzonych skrzynek przez RBAC for Applications w Exchange Online (zakres zarządzania obejmujący tylko skrzynki projektowe; dawniej Application Access Policy). **Bez `Mail.Send`, bez `Mail.ReadWrite`.**
- **Skrzynki:** wyłącznie skrzynki projektowe wskazane przez PO. Aplikacja synchronizuje je przez delta query, z trwałym kursorem i deduplikacją.
- **Weryfikacja nadawców:** wiadomość zostaje przypisana do projektu tylko wtedy, gdy nadawca jest na liście nadawców projektu, a nagłówek `Authentication-Results` od **zaufanego serwera odbiorczego** (`authserv-id` ustalony z IT — decyzja PF-003) potwierdza SPF/DKIM/DMARC z wyrównaniem domeny. Nagłówki niejednoznaczne są odrzucane, a nadawca dostaje stan „niezweryfikowany” do ręcznego potwierdzenia.
- **Atestacja przed włączeniem (IT):** potwierdzić, że Graph przekazuje nagłówek `Authentication-Results` dokładnie z serwera odbiorczego firmy (nie z sieci zewnętrznej) i podać jego `authserv-id`.
- **Szkice odpowiedzi:** asystent przygotowuje szkic wyłącznie z zatwierdzonych faktów publicznych. Szkic jest **sprawą do zatwierdzenia** przez kierownika. Wysyłki nie ma w aplikacji — kierownik wysyła ręcznie ze swojej skrzynki.
- **Sekret:** ten sam co dla SharePoint albo osobna aplikacja (zalecane: osobna aplikacja do poczty).

## 3. Foldery sieciowe (SMB)

- **Zatwierdzone lokalizacje:** administrator dodaje folder główny (allow-list). Ścieżki źródeł są względne wobec niego i sprawdzane po rozwinięciu (ścieżka rzeczywista, bez dowiązań wychodzących poza folder). Katalogi systemowe i całe profile są odrzucane.
- **Odczyt bez zapisu:** aplikacja otwiera pliki tylko do odczytu. Konto Windows, z którego działa aplikacja, powinno mieć na udziale **wyłącznie prawo odczytu** (zalecenie IT).
- **Niedostępność udziału:** stan „brak dostępu do sieci”, odczyt odroczony z ponowieniem. Starsze dane nie są pokazywane jako aktualne.
- **Blokady plików:** plik otwarty do edycji w Excelu lub w trakcie zapisu → odroczenie (do 3 prób / 30 min), potem eskalacja. Nie powstaje częściowy odczyt.
- **Bezpieczeństwo ścieżek:** brak `..`, ścieżek bezwzględnych spoza lokalizacji i dowiązań. Limit rozmiaru pliku. Makra, formuły i połączenia zewnętrzne są odrzucane. Wartości nie są przeliczane.

## 4. AI

| Tryb | Dane wysyłane | Koszt | Domyślnie |
|---|---|---|---|
| Lokalny deterministyczny | nic — działa w aplikacji | brak | **włączony** |
| Ollama (model lokalny) | wybrane rekordy projektu do serwera na **127.0.0.1** | brak opłat za tokeny (sprzęt stanowiska) | wyłączony |
| Anthropic / OpenAI | ograniczony kontekst rekordów dozwolonych przez politykę danych projektu, bez sekretów i treści oznaczonych jako poufne | według cennika dostawcy, limit miesięczny tokenów (0 = brak wywołań) | wyłączony |

- **Klasyfikacja i zgoda:** polityka danych projektu (Administracja → Projekty → polityka AI). Domyślnie **dane nie opuszczają aplikacji**. Wysłanie wymaga: (1) włączenia dostawcy przez administratora, (2) polityki projektu pozwalającej na zewnętrznego dostawcę dla danej klasy pól, (3) uprawnienia `AI_EXTERNAL` użytkownika (nadawanego z rozdziałem obowiązków). Podgląd zakresu danych pokazuje, które pola zostałyby wysłane.
- **Limity kosztów:** budżet tokenów (miesięczny), limity godzinowe użytkownika i globalne, opcjonalna taryfa i limit kosztu. Przekroczenie oznacza brak wywołania i przejście na tryb deterministyczny z oznaczeniem.
- **Klucze:** `cmdkey /generic:ProjectFlowAI/anthropic /user:api /pass` (analogicznie `openai`). Standardowe zmienne `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` są ignorowane.
- **Odpowiedzi:** walidacja dowodów (fakt musi mieć źródło w autoryzowanym kontekście). Model nie decyduje o dostępie, odbiorcach ani zatwierdzeniach.
- **Uzgodnienie z IT/prawnym przed włączeniem:** umowa z dostawcą (przetwarzanie danych, retencja, region), klasy informacji dopuszczone do wysyłki, budżet.

## Lista kontrolna przed włączeniem czegokolwiek (pilotaż)

1. Decyzja PO i IT na piśmie, z zakresem danych.
2. Tenant testowy: testy `tests/live` zielone, wynik zapisany w VERIFY.md.
3. Sekrety w Menedżerze poświadczeń stanowiska pilotażowego. Test połączenia w Integration Center ma stan „połączona”.
4. Kopia zapasowa przed włączeniem. Pakiet diagnostyczny po pierwszym dniu (zanonimizowany).
5. Plan wycofania: wyłączenie integracji w aplikacji i cofnięcie uprawnień w Entra.

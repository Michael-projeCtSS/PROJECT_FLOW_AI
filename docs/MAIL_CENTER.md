# Mail Center Preview (Sprint 07) — `project_flow/mailcenter.py`

- **Tylko wiadomości syntetyczne**: schemat (`mail_messages`, migracja kontrolna v10) przyjmuje wyłącznie klucze `SYN-*` i `synthetic = 1`; brak Outlooka, SMTP, IMAP i skrzynek firmowych (test statyczny modułu). Wiadomości demonstracyjne: `SYNTHETIC_INBOX` (domeny example.com/.org).
- **Przypisanie deterministyczne**: kod `[PROJEKT]` w temacie + nadawca autoryzowany dla tego projektu → AUTO; bez kodu: nadawca autoryzowany dla dokładnie jednego projektu → AUTO, dla kilku → AMBIGUOUS; kod projektu, dla którego nadawca nie jest autoryzowany → UNAUTHORIZED_SENDER; nieznany nadawca → UNKNOWN_SENDER. Treść wiadomości nigdy nie decyduje o projekcie. Ręczne przypisanie: tylko bieżący kierownik projektu docelowego i tylko dla nadawcy autoryzowanego w tym projekcie (odmowa zapisywana w historii).
- **Widoczność (ACL)**: wiadomość przypisana — kierownicy tego projektu; nieprzypisana — kierownicy projektów (triage). Administrator techniczny bez roli kierownika — brak dostępu.
- **Klasyfikacja deterministyczna**: zapytanie o status, prośba o dokumentację, pytanie o dostawę, inne (słowa kluczowe PL/EN).
- **Szkic PL/EN**: wyłącznie z zatwierdzonych, aktualnych faktów publicznych (ścieżka P00), odbiorca = autoryzowany nadawca, sprawa `CLIENT_REPLY` w Approval Engine (`send_enabled: false`); zatwierdzenie zależy od bieżącej listy autoryzowanych nadawców projektu — jej zmiana unieważnia akceptację. Treść wiadomości (także próby wstrzyknięcia poleceń) nie wpływa na szkic.
- **Widoki**: Odebrane, Do przypisania, Szkice odpowiedzi, Do zatwierdzenia, Zatwierdzone („gotowe — nie wysłano”), Historia (`mail_events`, tylko dopisywanie).

## Sprint 08 / ETAP E — poczta na żywo (tylko odczyt)

**Dostawcy (`project_flow/mail_providers.py`).** Są dwa:
- `SyntheticMailProvider` — wiadomości fikcyjne na zarezerwowanych domenach (demonstracja, testy, UAT);
- `GraphMailProvider` — jedna skrzynka projektu przez Microsoft Graph v1.0, zapytanie delta na folderze Odebrane.

Szczegóły Graph:
- `Prefer: IdType="ImmutableId"` (stałe identyfikatory), `outlook.body-content-type="text"` (bez renderowania HTML), strony przez `@odata.nextLink`;
- `@odata.deltaLink` jest trwałym kursorem;
- wyniki `Authentication-Results` są czytane osobno dla każdej nowej wiadomości;
- linki zwracane przez Graph muszą pozostać na `graph.microsoft.com/v1.0` (SSRF).

Uprawnienie aplikacji: wyłącznie **Mail.Read**, ograniczone przez administratora IT do skrzynki projektu (Exchange Online RBAC for Applications). **Nigdy Mail.Send ani Mail.ReadWrite.** Aplikacja nie ma żadnej ścieżki wysyłki, nie tworzy szkiców w skrzynce, nie pobiera ani nie otwiera załączników (zapisuje tylko informację, że istnieją), a linki pokazuje jako zwykły tekst.

**Synchronizacja (`mailcenter.sync`, zadanie harmonogramu `MAIL_SYNC`, domyślnie wyłączone).**
- Przyrostowa i **partiami (audyt PF-010)**. Każda strona delta jest zapisywana, a po niej trwały checkpoint (`nextLink` w `mail_cursors`, folder `inbox:checkpoint`) powiązany z dostawcą, skrzynką i kursorem bazowym cyklu. Jeden przebieg obsługuje do 20 stron; większa skrzynka kończy się wynikiem `PARTIAL`, a kolejny przebieg (także po restarcie) kontynuuje od checkpointu. Kursor delta jest przesuwany dopiero z końcowym `deltaLink`. Awaria lub powtórzona strona oznacza ponowne pobranie, które deduplikacja czyni nieszkodliwym.
- Odnośnik strony spoza Microsoft Graph odrzuca całą stronę przed zapisem. Wygasły checkpoint zaczyna cykl od kursora bazowego; checkpoint innej skrzynki lub konfiguracji jest odrzucany. Testy: `tests/test_mail_sync_batches.py` (makieta z 25 stronami).
- Deduplikacja po identyfikatorze dostawcy oraz po Internet-Message-ID (ponowne dostarczenie).
- Wygasły kursor delta wywołuje pełną resynchronizację bez duplikatów.
- Błąd (np. odmowa dostępu) zapisuje stan i kod błędu, a kursor zostaje bez zmian.
- Wątki: według `conversationId`, z widocznością zależną od uprawnień.

**Polityka zaufania nadawcy (audyt PF-003, fail-closed).** Sam adres From nigdy nie jest dowodem. Oceniany jest **wyłącznie** nagłówek `Authentication-Results` wystawiony przez skonfigurowany zaufany serwer odbiorczy, rozpoznawany po `authserv-id` (RFC 8601). Pozostałe nagłówki może dopisać nadawca, więc są pomijane. Każdy nagłówek jest analizowany osobno, nigdy nie są łączone.
- *uwierzytelniony* — dokładnie jeden wynik zaufanego serwera z `dmarc=pass`, `header.from` obecnym i równym domenie nadawcy oraz SPF `pass` z wyrównanym `smtp.mailfrom` lub DKIM `pass` z wyrównanym `header.d`;
- *uwierzytelnienie nieudane* — zaufany serwer podaje `dmarc=fail`, SPF i DKIM `fail` albo inną domenę w `header.from`;
- w pozostałych przypadkach *niezweryfikowany*: brak `header.from`, brak domen, brak wyniku zaufanego serwera, kilka jego wyników, powtórzony SPF/DMARC, wynik niewyrównany albo brak skonfigurowanego serwera.

Poczta syntetyczna (DEMO, testy, UAT) używa makiety zaufanego serwera `mx.example.com`. Dla Microsoft Graph pole „Zaufany serwer odbiorczy (authserv-id)” (`Administracja → Poczta`, migracja kontroli v19) jest domyślnie puste. Dopóki IT nie potwierdzi źródła wiarygodnych nagłówków w tenancie, każda wiadomość z Graph pozostaje *niezweryfikowana*.

**Parser (A04):** komentarze, także zagnieżdżone, są usuwane w całości. Niezbalansowane nawiasy, powtórzona właściwość w jednym wyniku, niepoprawna składniowo domena (`header.from`, `header.d`, `smtp.mailfrom`) oraz sprzeczne wyniki DKIM tej samej domeny dają *niezweryfikowany*. DKIM liczy się wyłącznie z `header.d` (samo `header.i` nie wystarcza). Wyrównanie to ta sama domena albo jej subdomena, nigdy domena nadrzędna (bez listy sufiksów publicznych, więc np. `header.d=com` nie jest wyrównane). Testy: `tests/test_sender_trust_parser.py`.

Podstawę decyzji zapisuje wiadomość (`trust_detail`) oraz sprawa CLIENT_REPLY (`operation.sender_trust`, `operation.sender_trust_basis`). Zapisywane jest podsumowanie wyników i domen, bez pełnych nagłówków. Testy: `tests/test_sender_trust.py`.

Odpowiedź zewnętrzna (szkic CLIENT_REPLY) wymaga nadawcy autoryzowanego dla projektu **i** uwierzytelnionego albo ręcznie potwierdzonego. Potwierdzenie robi kierownik projektu, innym kanałem, z opisem; jest zapisywane w audycie. Nadawcy z nieudanym uwierzytelnieniem nie da się potwierdzić. Wiadomości syntetyczne mają symulowane wyniki uwierzytelnienia.

**Segregacja i izolacja projektowa.**
- Przypisanie jest deterministyczne (kod projektu w temacie i lista autoryzowanych nadawców), nigdy na podstawie treści.
- Wiadomość przypisaną widzi kierownik danego projektu; nieprzypisaną — osoba z uprawnieniem MAIL_TRIAGE.

**AI.** Streszczenie, intencja i brakujące informacje:
- model tylko wtedy, gdy polityka danych projektu dopuszcza klasę CONFIDENTIAL (treść korespondencji) dla skonfigurowanego dostawcy, a użytkownik ma `AI_EXTERNAL` (dostawca zewnętrzny);
- dane kontaktowe są maskowane;
- wynik jest oznaczony jako niezweryfikowany, intencja walidowana względem zamkniętej listy;
- w pozostałych przypadkach — oznaczone streszczenie regułowe;
- przypisanie, odbiorcy i treść odpowiedzi nigdy nie pochodzą z modelu.

**Retencja treści.** Po `retention_days` (domyślnie 90) treść i streszczenie są usuwane; metadane, przypisanie, sprawy i historia zostają (zdarzenie `BODY_PURGED`).

**Polityka edycji przez człowieka (CLIENT_REPLY).** Poprawka treści nie może:
- zmienić odbiorców — to wymaga nowego szkicu i ponownej kontroli nadawcy;
- dodać nowych danych kontaktowych ani numerów rachunków;
- wprowadzić wartości poufnych, identyfikatorów rekordów ani tekstów wewnętrznych z modelu projektu, których nie było w szkicu opartym na faktach publicznych.

Kontrola jest deterministyczna i działa w trybie „najlepszej staranności”.

**Konfiguracja:** „Poczta — konfiguracja” (dostawca, skrzynka, włączenie, retencja, „Synchronizuj teraz” z CSRF i audytem). Poświadczenia Graph są współdzielone z „Lokalizacje źródeł”. Migracja kontrolna v17: `mail_messages` przyjmuje wiadomości Graph obok syntetycznych (jeden model danych, przebudowa z zachowaniem wierszy), `mail_settings`, `mail_cursors`, typ zadania `MAIL_SYNC`.

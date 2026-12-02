# Wymagania dla IT — pilotaż v0.1.0-alpha.2

## Stanowisko

- Windows 10/11 x64, Python 3.12, około 2 GB wolnego miejsca na kod i środowisko, osobno miejsce na dane i kopie. Odtwarzanie sprawdza, czy wolne miejsce wystarcza na rozpakowanie kopii i kopię PRE_RESTORE.
- Konto użytkownika Windows bez uprawnień administratora. Aplikacja nasłuchuje wyłącznie na `127.0.0.1:8765`; inny adres wymaga jawnej flagi `--allow-remote` i nie jest częścią pilotażu.
- Katalog danych (`PROJECTFLOW_HOME`) na dysku lokalnym z kopią zapasową stacji. Kopie aplikacji w `backups/` zawierają dane projektu i skróty haseł kont, dlatego wymagają nośnika z ograniczonym dostępem i szyfrowaniem (BitLocker lub równoważny).

## Sieć i integracje (domyślnie wyłączone)

| Integracja | Potrzebne od IT | Stan w kandydacie |
|---|---|---|
| Zatwierdzone foldery sieciowe | lista folderów (allow-list) z prawem odczytu | testy na folderach lokalnych; SMB/UNC niezweryfikowane |
| SharePoint (Graph) | rejestracja aplikacji, **Sites.Selected** tylko dla wskazanych witryn, sekret lub certyfikat w Menedżerze poświadczeń Windows | makieta transportu; tenant niezweryfikowany |
| Poczta (Graph) | **Mail.Read** ograniczone RBAC for Applications do skrzynki projektu; **nigdy Mail.Send ani Mail.ReadWrite** | makieta; tylko odczyt |
| Uwierzytelnienie nadawcy | wskazanie `authserv-id` serwera odbiorczego, którego nagłówek `Authentication-Results` jest wiarygodny, oraz potwierdzenie, jak Graph go przekazuje (PF-003) | bez wpisu każda wiadomość jest „niezweryfikowana” |
| Dostawcy AI | zgoda na przetwarzanie, klucz API w Menedżerze poświadczeń, polityka danych projektu | domyślnie tryb lokalny bez modelu |

Sekrety nigdy nie trafiają do repozytorium, baz, konfiguracji ani dzienników. Konfiguracja z kluczem wyglądającym na sekret blokuje kopię zapasową.

## Konta i role

- Co najmniej **dwa konta administratora**: administrator techniczny oraz operator danych projektu, wyznaczony przez pierwszego (PF-002). Samonadanie dostępu jest blokowane i audytowane.
- Procedura dostępu awaryjnego i jej właściciel — **decyzja PO/IT przed pilotażem**.
- Dziennik audytu (`Administracja → Audyt`) przegląda osoba spoza roli administratora, według ustalonej cykliczności.

## Kopie i odtwarzanie

Kopia automatyczna co 24 h (konfigurowalne) i przed migracją; retencja `backup_keep`. Kopia jest publikowana tylko po weryfikacji. Odtwarzanie wykonuje się przy zatrzymanej aplikacji ([BACKUP_RESTORE_ROLLBACK.md](BACKUP_RESTORE_ROLLBACK.md)).

## Czego IT nie musi zapewniać w pilotażu

Serwera aplikacyjnego, bazy danych, certyfikatu TLS (dostęp tylko lokalny), wysyłki poczty ani wyjątków w zaporze dla ruchu przychodzącego.

# ProjectFlow AI — v0.1.0-alpha.2 (kandydat)

**Engineering. Connected.** — autor: Michał Gomółka.

Wewnętrzny kandydat do pilotażu w trybie shadow na danych syntetycznych lub zatwierdzonych przez PO. Gałąź `release/v0.1.0-alpha.2` powstała z `fix/audit-hardening`, czyli `feature/uat` z usuniętymi 13 znaleziskami audytu. Historia jest zachowana, bez rebase i squash.

**Nie jest to wydanie opublikowane.** Scalenie do `main`, tag i wydanie GitHub wymagają osobnej decyzji PO ([docs/RELEASE.md](docs/RELEASE.md)).

## Co zawiera względem v0.1.0-alpha

- **Sprint 08:**
  - dostawcy AI (Anthropic, OpenAI, Ollama), domyślnie wyłączeni, z budżetem i polityką danych;
  - źródła Excel na żywo: zatwierdzone foldery i SharePoint przez Graph, tylko odczyt;
  - Centrum korespondencji z Graph (tylko odczyt, bez wysyłki);
  - ProjectFlow Operations: tryb LOCAL, kreator pierwszego uruchomienia, kopie i odtwarzanie;
  - Integration Center;
  - scenariusze DEMO-E i UAT (zakład ZK-L3, 7 ról).
- **Usunięcie znalezisk audytu** — szczegóły w [AUDIT_REMEDIATION.md](AUDIT_REMEDIATION.md):
  - izolacja danych działowych na polach i kartach;
  - operator danych oddzielony od administratora technicznego;
  - chronologia odczytów źródeł;
  - weryfikowane, strumieniowe kopie i blokada katalogu;
  - zaufany serwer odbiorczy poczty i synchronizacja partiami;
  - wydajność ścieżki odczytu;
  - dwie aktualności danych (techniczna i biznesowa);
  - kreator importu na wąskim ekranie;
  - CI na Windows i Linux.

## Migracje (automatyczne, przed migracją kopia PRE_MIGRATION)

| Baza | Wersja | Nowe w tym wydaniu |
|---|---|---|
| dane (`data.sqlite`) | **v11** | v11: `source_observations`, `source_checks.observation`, zdarzenie `SOURCE_READ_SUPERSEDED` (PF-004) |
| kontrola (`control.sqlite`) | **v21** | v18: `source_operators` (PF-002); v19: `mail_settings.trusted_authserv_id` (PF-003); v20: rozdział obowiązków — `credential_issuer`, `duty_separation`, `access_requests` (A01); v21: `observation` statusów źródeł (A02) |

Każda migracja jest testowana od każdej wersji historycznej (`tests/test_migrations.py`). Kopia z nowszej wersji jest odrzucana przy odtwarzaniu. Baza nowsza niż kod wstrzymuje start.

## Zmiany zachowania wymagające uwagi przy wdrożeniu

- **Rozdział obowiązków (A01, [FINAL_HARDENING.md](FINAL_HARDENING.md)):** po dodaniu z konsoli drugiego, niezależnego administratora (`python -m project_flow.web --add-user LOGIN --admin --home KATALOG`) instalacja przechodzi trwale w tryb ENFORCED. Od tego momentu role w projektach, operatorzy danych, MAIL_TRIAGE, AI_EXTERNAL, konta i rola ADMIN oraz resety haseł kont uprzywilejowanych są wnioskami zatwierdzanymi w `Administracja → Wnioski o dostęp`. Dostęp awaryjny: `python -m project_flow.ops emergency-access`.

- **Operator danych (PF-002):** administrator bez wyznaczenia nie widzi treści arkuszy w kreatorze importu. Operatora wyznacza **inny** administrator (`Administracja → Użytkownicy → Operator danych źródeł`). Pilotaż potrzebuje więc dwóch kont administratora.
- **Poczta Graph (PF-003):** do czasu wpisania przez IT zaufanego serwera odbiorczego (`authserv-id`) każda wiadomość jest „niezweryfikowana”. Kierownik może potwierdzić nadawcę innym kanałem; czynność jest audytowana.
- **Kopie:** publikowane są tylko kopie, które przeszły weryfikację. Odtwarzanie i start wymagają wyłącznego dostępu do katalogu danych (`home.lock`).
- **Karty urządzeń:** rekordy innych działów pokazują tylko pola współdzielone przez relację ([docs/ACL.md](docs/ACL.md)).

## Wymagania

Windows 10/11, Python 3.12 (kod zgodny z 3.11+), zależności z `requirements.lock.txt` (`--require-hashes`). Instalacja: [docs/INSTALL.md](docs/INSTALL.md); wymagania IT: [docs/IT_REQUIREMENTS.md](docs/IT_REQUIREMENTS.md); licencje: [docs/LICENSES.md](docs/LICENSES.md).

## Znane ograniczenia

- Integracje live (tenant Microsoft 365, SharePoint, skrzynka, SMB, płatne AI) nie były uruchamiane; testy używają makiet transportu. Wysyłka poczty nie istnieje.
- Otwarte decyzje PO/IT: dostęp awaryjny (PF-002), atestacja nagłówków poczty (PF-003), pola współdzielone kart (PF-006), SLA (PF-008), nośnik i podpis kopii (PF-012), progi aktualności biznesowej (PF-013).
- Limit czasu zadań harmonogramu jest kooperacyjny. Asystent bez skonfigurowanego dostawcy działa regułowo.

## Weryfikacja kandydata

[RELEASE_MANIFEST.md](RELEASE_MANIFEST.md) zawiera dokładny SHA, wyniki na Windows i Linux, migracje i scenariusze. [VERIFY.md](VERIFY.md) opisuje szczegóły. Raporty DEMO są odtwarzalne w CI.

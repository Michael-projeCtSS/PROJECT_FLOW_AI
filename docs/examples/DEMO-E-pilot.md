# DEMO-E — scenariusz pilotażowy (Sprint 08)

Dane syntetyczne, środowisko LOCAL (127.0.0.1). Model językowy i Microsoft Graph to symulatory w procesie podłączone do prawdziwych adapterów — bez sieci, płatnych zapytań i danych firmowych. Nic nie jest wysyłane.

## Pilotaż

### 1. Trwałe środowisko LOCAL (127.0.0.1) i pierwszy administrator z kreatora
- **tryb**: LOCAL
- **schemat**: {"dane": 13, "kontrola": 23}
- **kreator_zamknięty**: true

### 2. Projekt DEMO-D i zespół (działy, konta ról, cztery zmapowane skoroszyty)
- **kroki_bazowe**: 10
- **konta**: ["automatyk-d", "elektryk-d", "kierownik-d", "magazyn-d", "monter-d", "rozruch-d", "zakupy-d"]
- **źródła**: ["DEMO-D:documents", "DEMO-D:equipment", "DEMO-D:io-list", "DEMO-D:materials", "DEMO-D:tasks"]

### 3. Źródła na żywo: lista I/O z zatwierdzonego folderu sieciowego, dokumentacja z SharePoint (symulator Graph)
- **graph**: poświadczenia poprawne
- **dostęp_sharepoint**: dostęp do źródła zweryfikowany
- **odczyty**: {"DEMO-D:io-list": "UNCHANGED", "DEMO-D:documents": "UNCHANGED"}

### 4. Harmonogram odświeża wszystkie źródła projektu (kill switch wyłączony świadomie)
- **wynik**: OK
- **źródła**: ["DEMO-D: UNCHANGED", "DEMO-D:documents: UNCHANGED", "DEMO-D:equipment: UNCHANGED", "DEMO-D:io-list: UNCHANGED", "DEMO-D:materials: UNCHANGED"]

### 5. Zakupy przesuwają dostawę falownika 004712 na 11.12, kierownik publikuje fakty publiczne — system wykrywa zagrożenie montażu
- **wynik**: OK
- **gotowość_montażu**: AT_RISK

### 6. Kierownik pyta asystenta (model językowy, polityka danych INTERNAL, odpowiedź ugruntowana)
- **integracja_ai**: połączona
- **dostawca**: anthropic
- **odpowiedź**: ["Fakt (zweryfikowany): D-AS-01: readiness = AT_RISK (E1)", "Wniosek modelu (niezweryfikowany): D-AS-01 może przesunąć montaż, dopóki brakuje materiału (E1)"]
- **uwagi**: ["Niepewność (według modelu): Brak danych o dostępności ekipy montażowej.", "Brakujące dane (według modelu): obsada montażu"]

### 7. Wiadomość klienta z dostawcy poczty (Graph, tylko odczyt)
- **synchronizacja**: {"outcome": "OK", "new": 1, "duplicates": 0}
- **przypisanie**: ["DEMO-D", "AUTO"]
- **zaufanie_nadawcy**: VERIFIED

### 8. Szkic odpowiedzi z zatwierdzonych faktów publicznych (sprawa CLIENT_REPLY)
- **sprawa**: AC-000002
- **odbiorcy**: ["klient-l2@example.com"]

### 9. Kierownik zatwierdza szkic
- **stan**: APPROVED

### 10. Nic nie zostało wysłane
- **powiadomienia_wysłane**: 0
- **send_enabled**: false
- **metody_graph**: ["GET"]
- **zapytania_wysyłki**: 0

### 11. Kopia zapasowa obu baz, konfiguracji i plików źródłowych (bez sekretów)
- **kopia**: pf-backup-20261128T111000Z-manual.zip
- **pliki**: 12
- **schemat**: {"data": 13, "control": 23}
- **stan**: {"snapshoty": 7, "zdarzenia": 11, "wiadomości": 1, "sprawy": 2}

### 12. Restart i odtworzenie kopii bez duplikatów
- **po_restarcie**: {"odświeżenie": "OK", "nowe_wiadomości": 0}
- **stan_po_odtworzeniu**: {"snapshoty": 7, "zdarzenia": 11, "wiadomości": 1, "sprawy": 2}
- **zgodny_z_kopią**: true
- **konto_po_kopii_istnieje**: false
- **sesje_unieważnione**: 1


## Scenariusze negatywne

### 1. Cofnięcie dostępu do źródła SharePoint
- **odczyt**: FAILED (ACCESS_DENIED)
- **integration_center**: brak uprawnień
- **model_projektu**: PARTIAL

### 2. Wyłączenie dostawcy AI
- **dostawca**: deterministic-fallback
- **oznaczenie**: Tryb deterministyczny (awaryjny): Anthropic (Claude) — oficjalne API — Zewnętrzni dostawcy AI są wyłączeni.

### 3. Przekroczenie budżetu tokenów
- **dostawca**: deterministic-fallback
- **oznaczenie**: Tryb deterministyczny (awaryjny): Anthropic (Claude) — oficjalne API — Wyczerpany miesięczny budżet tokenów.

### 4. Nieautoryzowany nadawca
- **przypisanie**: UNAUTHORIZED_SENDER
- **szkic**: odmowa: wiadomość nieprzypisana do projektu (widzi ją tylko osoba z MAIL_TRIAGE) — szkic odpowiedzi niemożliwy

### 5. Zmiana rewizji dokumentacji (E-001 → C) w SharePoint
- **odczyt**: NEW
- **zdarzenia**: ["SOURCE_RECOVERED DEMO-D:documents", "DOCUMENT_REVISION_APPROVED E-001"]

### 6. Awaria harmonogramu (przebieg porzucony przez proces)
- **odzyskane**: 1
- **przebieg**: ABANDONED
- **kolejny_przebieg**: OK

### 7. Restart aplikacji
- **nieaktualna_blokada**: zignorowana (proces nie żyje)
- **druga_instancja**: Aplikacja w tym katalogu już działa (app.lock).

### 8. Odtworzenie kopii przerwane w trakcie zamiany
- **dziennik_po_awarii**: true
- **dokończone_przy_starcie**: true
- **stan_zgodny_z_kopią**: true

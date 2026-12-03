# Pakiet Windows — budowa i weryfikacja (Sprint 10, ETAP B/M)

## Budowa

Na stanowisku programisty z Windows x64 i środowiskiem z [INSTALL.md](INSTALL.md) §5 (Python 3.12 + zależności z `requirements.lock.txt`):

```powershell
.\.venv\Scripts\python.exe tools\build_windows.py
```

Wynik w `dist\` (katalog ignorowany przez git): `ProjectFlowAI-Setup-x64.exe`, `SHA256SUMS.txt`, `build-manifest.json` (wersja, commit, schematy, liczba plików, kompilator, sumy instalatora i ładunku, `signed: false`).

Opcje: `--version X` (wersja w pakiecie, np. pakiet testowy aktualizacji), `--out`, `--work`, `--compiler auto|roslyn|csc`.

## Co jest w pakiecie

| Część | Źródło |
|---|---|
| `runtime\` | kopia CPython 3.12 x64 (`sys.base_prefix`) bez testów, tkinter, pip i narzędzi programisty; `runtime\sp` — zależności wykonawcze z zablokowanego środowiska (bez pytest); `python312._pth` izoluje środowisko od innych instalacji Pythona |
| `runtime\sp\project_flow` | kod aplikacji, prekompilowany (`.pyc` UNCHECKED_HASH) |
| `ProjectFlow AI.exe` | launcher (WinForms, C# z `packaging/windows/Launcher.cs`) |
| `Maintenance.exe` | odinstalowanie, wycofanie aktualizacji, sprzątanie (C# z `Setup.cs`, `/define:MAINTENANCE`) — okno z potwierdzeniem, etapami i wynikiem |

Wszystkie trzy programy korzystają ze wspólnego wyglądu `packaging/windows/Ui.cs` (kolory, czcionki, nagłówek, stopka z przyciskami, pasek kroków, lista etapów; świadomość DPI i piksele logiczne; `PROJECTFLOW_UI_SCALE=125|150|200` emuluje powiększenie na komputerze ze skalowaniem 100% — do zrzutów i testów).
| `Dokumentacja\` | instrukcje: użytkownika, administratora, instalacji, aktualizacji, demonstracji, licencje |
| `files.sha256`, `release.json` | suma każdego pliku; wersja, schematy, commit |

Instalator (`Setup.cs`, `/define:SETUP`) zawiera powyższe jako zasób `payload.zip`. Nie korzysta z Inno Setup/NSIS (wymagałyby pobierania narzędzi). Kompilator C#: Roslyn z .NET SDK (`/deterministic`) albo kompilator .NET Framework dostarczany z Windows.

## Zabezpieczenia budowy

- Ładunek powstaje z listy dozwolonej. Budowę przerywają pliki o nazwach typowych dla sekretów: wszędzie `.env*`, `*.pfx`, `*.p12`, `id_rsa*`, `credentials*.json`, `*.kdbx`; w kodzie aplikacji i poza bibliotekami także `*.pem`, `*.key`, `secrets.*` (wyjątek: publiczny magazyn CA `certifi/cacert.pem`).
- Brak danych użytkownika, baz, `runtime/`, `private/`. Brak dostępu do sieci w trakcie budowy.
- Kontrola limitu ścieżek Windows: najdłuższa ścieżka w pakiecie (~159 znaków) wyznacza maksymalną długość katalogu programu (~94 znaki). Instalator odmawia dłuższej (kod 8).

## Powtarzalność

`.pyc` z UNCHECKED_HASH i stałym prefiksem źródła, wpisy ZIP posortowane ze stałym znacznikiem czasu (2026-01-01), C# z `/deterministic`. Te same wejścia (commit, interpreter, zablokowane zależności, kompilator) dają ten sam `payload.zip`. Pliki `.exe` są identyczne tylko przy kompilatorze Roslyn. `build-manifest.json` zapisuje, którego kompilatora użyto.

## Podpis cyfrowy

**Pakiet nie jest podpisany** — Beta 1 nie ma certyfikatu firmy, a certyfikat fikcyjny jest zakazany.

Skutki:
- SmartScreen ostrzega przy pierwszym uruchomieniu ([INSTALL.md](INSTALL.md)).
- Na komputerze testowym z oprogramowaniem ochronnym innej firmy (Norton 360, Malwarebytes) niepodpisany program uruchomiony z `%TEMP%` albo `%LOCALAPPDATA%\Programs` startował **dwa razy**. Drugi proces miał ten sam wiersz poleceń i nie zostawiał wpisów w dziennikach ani w pliku wyniku, ale jego połączenia z 127.0.0.1 były prawdziwe.
- Launcher, instalator i `Maintenance.exe` są na to odporne: jedna operacja naraz, idempotentne `--stop`, a duplikat przejmuje wynik zakończonej operacji. Testy pakietu przechodzą w tym środowisku.
- Podpis firmowy prawdopodobnie usunie to zachowanie (ocena reputacji). Nie zostało to jednak sprawdzone. Autentyczność potwierdza wyłącznie suma SHA-256 z `RELEASE_MANIFEST.md`, przekazana innym kanałem niż sam pakiet. Podpisanie (signtool + certyfikat Authenticode firmy, znacznik czasu) wykonuje IT po decyzji z raportu Sprintu 10.

## Testy zbudowanego pakietu

`tests/test_windows_installer.py` instaluje **zbudowany** pakiet (nie kod źródłowy) w katalogu ze spacjami i polskimi znakami, w środowisku bez Pythona w `PATH`:

```powershell
.\.venv\Scripts\python.exe tools\build_windows.py --out dist-next --work build\windows-next --version 9.9.9-upgrade-test
```
```powershell
$env:PF_INSTALLER_TESTS='1'; $env:PF_INSTALLER_NEXT="$PWD\dist-next\ProjectFlowAI-Setup-x64.exe"; .\.venv\Scripts\python.exe -m pytest -v tests\test_windows_installer.py
```

Bez `PF_INSTALLER_TESTS=1` testy są pomijane (z podanym powodem). Test nie dotyka istniejącej, rzeczywistej instalacji (pomija się, gdy ją wykryje).

**Rzeczywiste okna** (Product Experience Rebuild, bramka 1): `tests/test_windows_wizard_gui.py` przechodzi kreator instalacji, okno launchera (start i kod pierwszego uruchomienia), konfigurację i logowanie przez strony aplikacji, zatrzymanie i okno odinstalowania. Okna są sterowane przez `tools/windows_ui.ps1` (domyślne akcje ułatwień dostępu, bez ruchu myszy i klawiatury; zrzuty `PrintWindow`, `PF_UI_SHOTS=<katalog>` je zachowuje). Wymaga pulpitu:

```powershell
$env:PF_INSTALLER_TESTS='1'; $env:PF_INSTALLER_GUI='1'; .\.venv\Scripts\python.exe -m pytest -v tests\test_windows_wizard_gui.py
```

Na komputerze testowym z Norton 360 nowy niepodpisany program był uruchamiany dwukrotnie: kopia w piaskownicy pokazywała własne okno i była kończona po ok. 25 s, właściwy program czekał bez okna. Sterownik rozpoznaje takie procesy (ten sam rodzic, start w odstępie < 2 s) i czeka na właściwy.

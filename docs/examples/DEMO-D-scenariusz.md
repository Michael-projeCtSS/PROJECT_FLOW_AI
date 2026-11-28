# DEMO-D — scenariusz wieloźródłowy (Sprint 05)

Projekt syntetyczny, bez danych firmowych i prawdziwych osób. Powiadomienia mają status PLANNED — nic nie jest wysyłane.

## 1. Administrator zakłada projekt DEMO-D
- **departments**: 7

## 2. Administrator dodaje użytkowników
- **users**: ["automatyk-d", "elektryk-d", "kierownik-d", "magazyn-d", "monter-d", "rozruch-d", "zakupy-d"]

## 3. Administrator przypisuje role w projekcie
- **roles**: ["ASSEMBLY", "AUTOMATION_ENGINEERING", "COMMISSIONING", "ELECTRICAL_ENGINEERING", "PROJECT_MANAGER", "PURCHASING", "WAREHOUSE"]

## 4. Import harmonogramu (źródło główne, kontrakt Tasks)
- **events**: ["BASELINE_CREATED 1"]
- **notifications**: ["PROJECT_MANAGER: BASELINE_CREATED"]
- **outcome**: "NEW"

## 5. Import i mapowanie listy I/O (nagłówki EN, tytuł i pusty wiersz nad nagłówkiem)
- **events**: ["BASELINE_CREATED 2"]
- **notifications**: ["PROJECT_MANAGER: BASELINE_CREATED"]
- **outcome**: "NEW"
- **records**: 4
- **sheet**: "IO list"
- **header_row**: 3

## 6. Import i mapowanie rejestru dokumentacji (nagłówki PL, normalizacja statusów)
- **events**: ["BASELINE_CREATED 3"]
- **notifications**: ["PROJECT_MANAGER: BASELINE_CREATED"]
- **outcome**: "NEW"
- **records**: 3
- **sheet**: "Rejestr"
- **header_row**: 1

## 7. Import i mapowanie listy materiałowej (indeksy z zerami wiodącymi, daty DD.MM.RRRR)
- **events**: ["BASELINE_CREATED 4"]
- **notifications**: ["PROJECT_MANAGER: BASELINE_CREATED"]
- **outcome**: "NEW"
- **records**: 3
- **sheet**: "BOM"
- **header_row**: 2

## 8. Łączenie źródeł po identyfikatorach (lista urządzeń + jawne relacje 1:N)
- **events**: ["BASELINE_CREATED 5"]
- **notifications**: ["PROJECT_MANAGER: BASELINE_CREATED"]
- **devices**: 3
- **relations**: ["Urządzenie → sygnały I/O", "Schemat → sygnały I/O"]
- **cards**: 6
- **diagnostics**: 0
- **m101_io**: ["DI-101", "DI-102"]

## 9. Wspólny widok projektu (konsolidacja według priorytetów źródeł)
- **records**: {"Task": 7, "Document": 3, "Material": 3, "IOPoint": 4, "Equipment": 3}
- **sources_available**: 4
- **conflicts**: 0
- **readiness_assembly**: "WAITING"

## 10. Kierownik otwiera pulpit projektu
- **available**: true
- **tasks**: 7

## 11. Zmiana rewizji dokumentacji E-001: A → B
- **events**: ["DOCUMENT_REVISION_APPROVED E-001"]
- **notifications**: ["PROJECT_MANAGER: DOCUMENT_REVISION_APPROVED"]
- **outcomes**: {"Harmonogram": "UNCHANGED", "Lista I/O": "UNCHANGED", "Rejestr dokumentacji": "NEW", "Lista materiałowa": "UNCHANGED", "Lista urządzeń": "UNCHANGED"}

## 12. Zmiana terminu dostawy falownika 004712: 05.12 → 11.12 (po terminie montażu)
- **events**: ["MATERIAL_ETA_CHANGED 004712", "TASK_READINESS_CHANGED D-AS-01"]
- **notifications**: ["ASSEMBLY: MATERIAL_ETA_CHANGED", "ASSEMBLY: TASK_READINESS_CHANGED", "PURCHASING: MATERIAL_ETA_CHANGED"]
- **outcomes**: {"Harmonogram": "UNCHANGED", "Lista I/O": "UNCHANGED", "Rejestr dokumentacji": "UNCHANGED", "Lista materiałowa": "NEW", "Lista urządzeń": "UNCHANGED"}
- **readiness_assembly**: "AT_RISK"

## 13. Wewnętrzne powiadomienia (status PLANNED, bez wysyłki)
- **planned**: ["PROJECT_MANAGER: DOCUMENT_REVISION_APPROVED", "ASSEMBLY: MATERIAL_ETA_CHANGED", "PURCHASING: MATERIAL_ETA_CHANGED"]
- **sent**: 0

## 14. Lista I/O niedostępna — pozostałe źródła działają
- **events**: ["SOURCE_UNAVAILABLE DEMO-D:io-list"]
- **notifications**: ["PROJECT_MANAGER: SOURCE_UNAVAILABLE"]
- **outcomes**: {"Harmonogram": "UNCHANGED", "Lista I/O": "FAILED (SOURCE_UNAVAILABLE)", "Rejestr dokumentacji": "UNCHANGED", "Lista materiałowa": "UNCHANGED", "Lista urządzeń": "UNCHANGED"}
- **sources_available**: 3
- **io_points**: 0
- **documents**: 3
- **unavailable_diagnostics**: 2

## 15. Przywrócenie listy I/O
- **events**: ["SOURCE_RECOVERED DEMO-D:io-list"]
- **notifications**: ["PROJECT_MANAGER: SOURCE_RECOVERED"]
- **outcomes**: {"Harmonogram": "UNCHANGED", "Lista I/O": "UNCHANGED", "Rejestr dokumentacji": "UNCHANGED", "Lista materiałowa": "UNCHANGED", "Lista urządzeń": "UNCHANGED"}

## 16. Ponowny import wszystkich źródeł — bez duplikatów zdarzeń
- **outcomes**: {"Harmonogram": "UNCHANGED", "Lista I/O": "UNCHANGED", "Rejestr dokumentacji": "UNCHANGED", "Lista materiałowa": "UNCHANGED", "Lista urządzeń": "UNCHANGED"}
- **new_events**: 0


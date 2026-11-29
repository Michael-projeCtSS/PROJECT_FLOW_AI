# DEMO-D — lokalny harmonogram (Sprint 07)

Projekt syntetyczny, bez danych firmowych i prawdziwych osób. Powiadomienia mają status PLANNED — nic nie jest wysyłane.

## 1. Administrator włącza odświeżanie źródeł DEMO-D, przetwarzanie reguł, utrzymanie spraw i raport kierownika (07:00)
- **enabled**: ["APPROVAL_MAINTENANCE", "AUTOMATION_PROCESSING", "DAILY_BRIEFING:DEMO-D:manager", "SOURCE_REFRESH:DEMO-D"]
- **disabled**: 4

## 2. Zmienia się Excel: projekt elektryczny ukończony, przekazanie H-D1 do Automatyki

## 3. Scheduler wykrywa zmianę (odświeżanie co 5 min)
- **ran**: ["OK", "OK"]
- **refresh**: "{\"units\": 5, \"failed\": 0, \"outcomes\": [\"DEMO-D: NEW\", \"DEMO-D:documents: UNCHANGED\", \"DEMO-D:equipment: UNCHANGED\", \"DEMO-D:io-list: UNCHANGED\", \"DEMO-D:materials: UNCHANGED\"]}"

## 4. Powstaje zdarzenie
- **events**: ["TASK_STATUS_CHANGED D-EL-01", "HANDOFF_READY H-D1"]

## 5. Automate i utrzymanie tworzą sprawy
- **cases**: ["DOCUMENT_HANDOFF: system:handoff", "PROJECT_DECISION: rule:R-0001 v1"]

## 6. Automatyk zatwierdza przekazanie
- **case**: "AC-000002"
- **state**: "APPROVED"

## 7. Zmienia się gotowość zadania automatyki
- **task**: "D-AU-01"
- **readiness**: "READY"

## 8. Copilot przedstawia aktualną sytuację
- **intent**: "changes"
- **lines**: 12
- **evidence**: 11

## 9. Scheduler przygotowuje raport kierownika o 07:00 (Europe/Warsaw)
- **at_utc**: "2026-11-29T06:00:00Z"
- **ran**: ["OK", "OK", "OK", "OK"]
- **reports**: ["daily 2026-11-29T06:00:00Z"]

## 10. Restart aplikacji nie duplikuje wykonanych operacji
- **before**: {"job_runs": 6, "cases": 3, "events": 11, "notifications": 15}
- **after**: {"job_runs": 6, "cases": 3, "events": 11, "notifications": 15}


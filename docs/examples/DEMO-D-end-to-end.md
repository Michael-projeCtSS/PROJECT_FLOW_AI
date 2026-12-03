# DEMO-D — scenariusz end-to-end (Sprint 06/07)

Projekt syntetyczny, bez danych firmowych i prawdziwych osób. Powiadomienia mają status PLANNED — nic nie jest wysyłane.

## 1. Administrator tworzy projekt z czterema Excelami (DEMO-D kroki 1–10), adres klienta i regułę zatwierdzoną przez kierownika
- **base_steps**: 10
- **rule**: "R-0001 v1"
- **activation**: "AC-000001"

## 2. Elektryk publikuje nową rewizję E-001 B i kończy projekt elektryczny
- **events**: ["FINDING_RAISED [\"DONE_WITHOUT_ACCEPTED_HANDOFF\",\"H-D1\"]", "HANDOFF_ADDED H-D1", "TASK_STATUS_CHANGED D-EL-01", "DOCUMENT_REVISION_APPROVED E-001", "HANDOFF_READY H-D1"]
- **notifications**: ["ASSEMBLY: TASK_STATUS_CHANGED", "AUTOMATION_ENGINEERING: HANDOFF_ADDED", "AUTOMATION_ENGINEERING: HANDOFF_READY", "AUTOMATION_ENGINEERING: TASK_STATUS_CHANGED", "ELECTRICAL_ENGINEERING: HANDOFF_ADDED", "ELECTRICAL_ENGINEERING: TASK_STATUS_CHANGED", "PROJECT_MANAGER: DOCUMENT_REVISION_APPROVED", "PROJECT_MANAGER: FINDING_RAISED"]
- **handoff**: "READY"

## 3. Reguła tworzy wewnętrzne powiadomienie
- **notifications**: ["AUTOMATION_ENGINEERING: HANDOFF_READY"]
- **created**: 1

## 4. Automatyk otrzymuje sprawę do potwierdzenia
- **case**: "AC-000002"
- **approvers**: ["AUTOMATION_ENGINEERING"]

## 5. Automatyk potwierdza odbiór (Centrum zatwierdzania, /approvals/AC-000002)
- **events**: ["HANDOFF_ACCEPTED H-D1", "TASK_READINESS_CHANGED D-AU-01"]
- **notifications**: ["AUTOMATION_ENGINEERING: TASK_READINESS_CHANGED", "ELECTRICAL_ENGINEERING: HANDOFF_ACCEPTED", "PROJECT_MANAGER: HANDOFF_ACCEPTED"]
- **handoff**: "ACCEPTED"

## 6. Zadanie automatyki zmienia gotowość
- **task**: "D-AU-01"
- **before**: "WAITING"
- **after**: "READY"

## 7. Zakupy zmieniają termin dostawy falownika 004712 na 11.12
- **events**: ["MATERIAL_ETA_CHANGED 004712", "TASK_READINESS_CHANGED D-AS-01"]
- **notifications**: ["ASSEMBLY: MATERIAL_ETA_CHANGED", "ASSEMBLY: TASK_READINESS_CHANGED", "PURCHASING: MATERIAL_ETA_CHANGED"]

## 8. System wykrywa zagrożenie dla montażu
- **readiness**: "AT_RISK"

## 9. Kierownik pyta asystenta: „Co blokuje montaż?”
- **intent**: "blocks"
- **provider**: "deterministic"

## 10. Asystent odpowiada z dowodami
- **answer**: ["D-AS-01 Montaż szaf S1/S2 — do zrobienia, termin 2026-12-08, gotowość: zagrożone [E1, E2]", "  — czeka na: materiał 004712 Falownik 7,5 kW: zamówione, ETA 2026-12-11 [E4]"]
- **evidence**: ["E1 Task D-AS-01 ← projects/DEMO-D/harmonogram.xlsx", "E2 Readiness D-AS-01 ← projects/DEMO-D/harmonogram.xlsx", "E3 Material 004711 ← DEMO-D:materials", "E4 Material 004712 ← DEMO-D:materials", "E5 Task D-WH-01 ← projects/DEMO-D/harmonogram.xlsx"]

## 11. Syntetyczny klient pyta o status projektu
- **assignment**: ["DEMO-D", "AUTO"]

## 12. System przygotowuje szkic odpowiedzi z zatwierdzonych faktów publicznych
- **case**: "AC-000003"
- **recipients**: ["klient-l2@example.com"]

## 13. Kierownik poprawia i zatwierdza szkic
- **state**: "APPROVED"
- **version**: 2

## 14. Zmiana istotnych danych (status montażu, także publiczny) unieważnia zatwierdzenie
- **events**: ["TASK_STATUS_CHANGED D-AS-01"]
- **notifications**: ["ASSEMBLY: TASK_STATUS_CHANGED", "COMMISSIONING: TASK_STATUS_CHANGED"]
- **state**: "INVALIDATED"
- **reason**: "Zmieniły się dane: zmienione dowody: Task D-AS-01.public_status: 'TODO' → 'IN_PROGRESS'"

## 15. Ponowna akceptacja nowej wersji na aktualnych danych
- **state**: "APPROVED"
- **version**: 3
- **evidence**: ["D-AS-01.public_status=IN_PROGRESS", "D-CO-01.public_status=TODO"]

## 16. Żadna wiadomość nie została wysłana
- **notifications_planned**: 22
- **notifications_sent**: 0
- **reply_operation**: "{\"type\": \"SEND_EMAIL_DRAFT_ONLY\", \"send_enabled\": false, \"mail\": \"SYN-L2-001\", \"assignment_version\": 1, \"sender_trust\": \"VERIFIED\", \"sender_trust_basis\": \"serwer mx.example.com: dmarc=pass (header.from=example.com), spf=pass wyrównane, dkim=pass wyrównane\"}"


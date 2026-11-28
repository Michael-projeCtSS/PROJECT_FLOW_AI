# Raport dzienny kierownika projektu — DEMO-C
Data raportu: 2026-11-28 (Europe/Warsaw); wygenerowano 2026-11-28 17:00 (2026-11-28T16:00:00Z); odbiorcy: wewnętrzni  
Źródło projects/DEMO-C.xlsx: AVAILABLE; ostatnia poprawna walidacja: 2026-11-28  

## Zadania opóźnione
- task_id: C-WH-01 | title: Przyjęcie dostaw | department: Magazyn | status: TODO | due_date: 2026-11-27 | date_class: OVERDUE | readiness: AT_RISK | waiting_on: task:C-PU-01

## Termin dzisiaj
- task_id: C-PU-01 | title: Zakup aparatury | department: Zaopatrzenie | status: IN_PROGRESS | due_date: 2026-11-28 | date_class: TODAY | readiness: READY

## Bez określonego terminu
- task_id: C-PM-01 | title: Koordynacja projektu | department: Kierownictwo projektu | status: IN_PROGRESS | date_class: UNKNOWN | readiness: READY

## Zadania zablokowane
- brak

## Zagrożone zależności
- task_id: C-WH-01 | title: Przyjęcie dostaw | department: Magazyn | status: TODO | due_date: 2026-11-27 | date_class: OVERDUE | readiness: AT_RISK | waiting_on: task:C-PU-01
- task_id: C-AS-01 | title: Montaż szafy sterowniczej | department: Montaż | status: TODO | due_date: 2026-12-08 | date_class: FUTURE | readiness: AT_RISK | waiting_on: handoff:H-02,material:M-01,task:C-WH-01

## Niepotwierdzone przekazania
- handoff_id: H-01 | status: READY | from_department: Elektryka | to_department: Automatyka | source_task_id: C-EL-01 | doc_id: D-EL-01 | revision: C | document_locator: DMS/EL/D-EL-01 | handed_over_at: 2026-11-28 | due_date: 2026-12-02 | age_days: 0
- handoff_id: H-02 | status: READY | from_department: Elektryka | to_department: Montaż | source_task_id: C-EL-01 | doc_id: D-EL-01 | revision: C | document_locator: DMS/EL/D-EL-01 | handed_over_at: 2026-11-28 | due_date: 2026-12-02 | age_days: 0

## Nowe rewizje dokumentacji
- doc_id: D-EL-01 | revision: B | previous_revision: A | title: Schematy szafy sterowniczej | department: Elektryka | document_locator: DMS/EL/D-EL-01 | recorded_at_local: 2026-11-28 09:20
- doc_id: D-EL-01 | revision: C | previous_revision: B | title: Schematy szafy sterowniczej | department: Elektryka | document_locator: DMS/EL/D-EL-01 | recorded_at_local: 2026-11-28 09:50

## Braki i ryzyka materiałowe
- material_id: M-01 | task_id: C-AS-01 | description: Obudowa szafy 2000x800 | department: Zaopatrzenie | status: SHORTAGE | eta: 2026-12-04 | reasons: SHORTAGE

## Decyzje do podjęcia
- id: CH-01 | kind: CHANGE_PROPOSED | title: Dodatkowy czujnik ciśnienia | department: Kierownictwo projektu | affected_task_ids: C-AU-01

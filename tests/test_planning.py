"""Sprint 11: schedule (Gantt), critical path, delay impact and relation map over the ACL projection (project_flow/planning.py).

Synthetic project: electrical drawings -> PLC programming -> FAT; purchasing of a VFD -> assembly -> SAT. Department roles see
only their projection; nothing is invented (no start date for a task with only a due date, no critical path from incomplete
data, a dependency cycle is a data error)."""
import time
from datetime import date

from project_flow import acl, planning, workspace
from project_flow.workflow import derive

TODAY = date(2026, 12, 2)
DEPTS = {'Kierownictwo': 'PROJECT_MANAGER', 'Elektryka': 'ELECTRICAL_ENGINEERING', 'Automatyka': 'AUTOMATION_ENGINEERING',
         'Zaopatrzenie': 'PURCHASING', 'Montaż': 'ASSEMBLY', 'Rozruch': 'COMMISSIONING'}
ENTRY = {'project_id': 'PL-1', 'workbook': 'wb', 'workflow': {'departments': DEPTS}}


def task(tid, dept, status='TODO', due='', owner=''):
    return ('Task', tid), {'task_id': tid, 'title': f'Zadanie {tid}', 'department': dept, 'status': status, 'owner': owner or f'Lider {dept}',
                           **({'due_date': due} if due else {})}


def dep(succ, pred):
    return ('Dependency', f'["{succ}","{pred}"]'), {'task_id': succ, 'depends_on_task_id': pred}


def plan(tid, start='', finish='', **extra):
    return ('TaskPlan', tid), {'task_id': tid, **({'planned_start': start} if start else {}), **({'planned_finish': finish} if finish else {}), **extra}


def raw_state(*items):
    return dict(items)


def ws_for(raw, role='PROJECT_MANAGER', extra=None):
    state = derive(raw)
    ps = {'state': state, 'primary': {'source_id': 'wb'}, 'sources': [{'source_id': 'plan', 'name': 'Harmonogram Excel'}],
          'origin': {k: ('plan' if k[0] == 'TaskPlan' else 'wb') for k in raw}}
    w = workspace.build('PL-1', role, acl.scope_for(ENTRY, role), TODAY, ps)
    w.extra = extra or []
    return w


def base():
    return raw_state(
        task('EL-1', 'Elektryka', 'DONE', '2026-11-20'), task('AU-1', 'Automatyka', 'IN_PROGRESS', '2026-12-10'),
        task('PU-1', 'Zaopatrzenie', 'IN_PROGRESS', '2026-12-01'), task('AS-1', 'Montaż', 'TODO', '2026-12-12'),
        task('CO-1', 'Rozruch', 'TODO', '2026-12-20'), task('PM-1', 'Kierownictwo', 'IN_PROGRESS'),
        dep('AU-1', 'EL-1'), dep('AS-1', 'PU-1'), dep('CO-1', 'AU-1'), dep('CO-1', 'AS-1'),
        (('Material', 'M-1'), {'material_id': 'M-1', 'task_id': 'AS-1', 'description': 'Falownik 30 kW', 'department': 'Zaopatrzenie',
                               'status': 'ORDERED', 'eta': '2026-12-15'}),
        (('Commissioning', 'T-1'), {'test_id': 'T-1', 'device': 'FC-1', 'test_type': 'FAT', 'planned_date': '2026-12-14',
                                    'test_result': 'oczekuje', 'department': 'Rozruch'}))


def rows_by_id(model):
    return {r['id']: r for r in model['rows']}


def test_dates_are_never_invented():
    raw = base()
    raw.update([plan('AU-1', '2026-12-03', '2026-12-09'), plan('AS-1', '2026-12-08')])
    model = planning.schedule(ws_for(raw))
    rows = rows_by_id(model)
    assert (rows['AU-1']['k'], rows['AU-1']['a'], rows['AU-1']['b']) == ('bar', '2026-12-03', '2026-12-09')  # planned dates
    assert (rows['AS-1']['k'], rows['AS-1']['a'], rows['AS-1']['b']) == ('bar', '2026-12-08', '2026-12-12')  # start + due date as the end
    assert (rows['CO-1']['k'], rows['CO-1']['a'], rows['CO-1']['b']) == ('point', '', '2026-12-20')  # only a due date: a point
    assert rows['PM-1']['k'] == 'none' and model['undated'] == 1  # no dates at all: listed, not drawn
    assert rows['AU-1']['psrc'] == 'Harmonogram Excel' and rows['CO-1']['psrc'] == ''


def test_end_before_start_is_a_data_error_not_a_bar():
    raw = base()
    raw.update([plan('CO-1', '2026-12-28')])  # due date 2026-12-20 is before the planned start
    model = planning.schedule(ws_for(raw))
    row = rows_by_id(model)['CO-1']
    assert row['k'] == 'point' and row['a'] == '' and row['e'] and model['errors'] == [{'id': 'CO-1', 'text': row['e']}]


def test_colours_follow_status_deadline_and_readiness():
    rows = rows_by_id(planning.schedule(ws_for(base())))
    assert rows['EL-1']['c'] == 'done'      # green: finished (even though its due date has passed)
    assert rows['PU-1']['c'] == 'late'      # red: due 2026-12-01 < today
    assert rows['AU-1']['c'] == 'planned'   # blue: predecessor done, nothing missing
    assert rows['AS-1']['c'] == 'risk'      # amber: material ETA after the task's due date (AT_RISK)
    assert rows['CO-1']['c'] == 'waiting'   # grey: waits for open predecessors


def test_milestones_tests_handoffs_deliveries_and_extra_tasks():
    extra = [{'task_key': 'LT-7', 'title': 'Sprawdzić adresy Profinet', 'assignee': 'f-automatyk', 'status': 'OPEN', 'due_date': '2026-12-04'}]
    model = planning.schedule(ws_for(base(), extra=extra))
    marks = {m['id']: m for m in model['milestones']}
    assert marks['T-1']['group'] == planning.GROUP_TESTS and marks['T-1']['date'] == '2026-12-14' and marks['T-1']['tone'] == 'planned'
    assert marks['M-1']['group'] == planning.GROUP_DELIVERIES and marks['M-1']['tone'] == 'risk'  # ETA after the task's due date
    lt = rows_by_id(model)['LT-7']
    assert lt['x'] == 1 and lt['g'] == planning.GROUP_EXTRA and lt['src'] == 'zadanie w aplikacji' and lt['k'] == 'point'
    assert model['range']['min'] <= '2026-11-20' and model['range']['max'] >= '2026-12-20'
    assert ['EL-1', 'AU-1'] in model['links'] and ['AU-1', 'CO-1'] in model['links']


def test_cycle_is_a_data_error_and_blocks_the_critical_path():
    raw = base()
    raw.update([dep('EL-1', 'CO-1')])  # CO-1 -> EL-1 -> AU-1 -> CO-1
    model = planning.schedule(ws_for(raw))
    assert set(model['cycles']) >= {'EL-1', 'AU-1', 'CO-1'}
    assert not model['critical']['available'] and 'Cykl zależności' in model['critical']['reason']


def test_critical_path_only_from_complete_data_and_only_for_the_coordinator():
    raw = base()
    model = planning.schedule(ws_for(raw))
    assert not model['critical']['available'] and 'nie ma planowanego startu i końca' in model['critical']['reason']
    raw.update([plan('EL-1', '2026-11-10', '2026-11-20'), plan('AU-1', '2026-11-21', '2026-12-10'), plan('PU-1', '2026-11-15', '2026-12-01'),
                plan('AS-1', '2026-12-02', '2026-12-12'), plan('CO-1', '2026-12-13', '2026-12-20')])
    model = planning.schedule(ws_for(raw))
    crit = model['critical']
    # planned dates are honoured: PU-1 (15.11–1.12) -> AS-1 (2–12.12) -> CO-1 (13–20.12) leave no slack; EL-1 -> AU-1 has 2 days
    assert crit['available'] and crit['tasks'] == ['PU-1', 'AS-1', 'CO-1'] and crit['days'] == 41 and crit['finish'] == '2026-12-20'
    assert crit['float'] == {'EL-1': 2, 'AU-1': 2, 'PU-1': 0, 'AS-1': 0, 'CO-1': 0} and crit['conflicts'] == []
    assert {r['id']: r.get('fl') for r in model['rows'] if 'fl' in r}['AU-1'] == 2  # slack shown on the Gantt
    assert 'start nie wcześniej niż' in crit['variant'] and any('dni roboczych' in x for x in crit['limits'])
    dept = planning.schedule(ws_for(raw, 'AUTOMATION_ENGINEERING'))
    assert not dept['critical']['available'] and 'koordynatora' in dept['critical']['reason']


def test_department_role_sees_only_its_projection():
    raw = base()
    raw.update([plan('AU-1', '2026-12-03', '2026-12-09'), plan('PU-1', '2026-11-15', '2026-12-01')])
    model = planning.schedule(ws_for(raw, 'AUTOMATION_ENGINEERING'))
    ids = set(rows_by_id(model))
    assert ids == {'AU-1', 'EL-1', 'CO-1'}  # own task + tasks linked by dependencies
    assert all(r['ps'] != '2026-11-15' for r in model['rows'])  # the plan of an invisible task is not leaked
    assert all({a, b} <= ids for a, b in model['links'])
    assert not any(m['id'] == 'M-1' for m in model['milestones'])  # purchasing material of another department


def test_impact_of_a_delayed_delivery_separates_facts_and_inferences():
    raw = base()
    raw.update([plan('CO-1', '2026-12-13', '2026-12-20')])
    result = planning.impact(ws_for(raw), 'material', 'M-1')
    assert result['found'] and result['origin']['kind'] == 'Materiał' and ('Termin dostawy (ETA)', '2026-12-15') in result['origin']['facts']
    assert [e['task_id'] for e in result['levels'][0]] == ['AS-1'] and [e['task_id'] for e in result['levels'][1]] == ['CO-1']
    assert 'przypisany do zadania AS-1' in result['levels'][0][0]['reason']
    assert result['stages'] == ['Montaż', 'Rozruch'] and ('Lider Montaż', 'Montaż') in result['people']
    assert result['comparisons'] == ['ETA 2026-12-15 jest 3 dni po terminie zadania AS-1 (2026-12-12).']  # two source dates, no forecast
    task = planning.impact(ws_for(raw), 'task', 'PU-1')
    assert [e['task_id'] for e in task['levels'][0]] == ['AS-1'] and task['levels'][1][0]['task_id'] == 'CO-1'
    assert not planning.impact(ws_for(raw), 'task', 'NOPE')['found']


def test_impact_respects_acl():
    raw = base()
    for role in ('ELECTRICAL_ENGINEERING', 'ASSEMBLY'):
        result = planning.impact(ws_for(raw, role), 'task', 'EL-1')
        shown = {e['task_id'] for lvl in result.get('levels', []) for e in lvl}
        visible = set(ws_for(raw, role).of('Task'))
        assert shown <= visible, role
    assert not planning.impact(ws_for(raw, 'ELECTRICAL_ENGINEERING'), 'material', 'M-1')['found']  # material of another department


def test_candidates_list_current_problems():
    found = {(c['kind'], c['key']) for c in planning.candidates(ws_for(base()))}
    assert ('task', 'PU-1') in found and ('material', 'M-1') in found and ('task', 'EL-1') not in found


def test_department_map_hides_other_departments_workload():
    pm = planning.map_departments(ws_for(base()))
    assert {n['id'] for n in pm['nodes']} >= {'Elektryka', 'Automatyka', 'Montaż'} and all(n['detail'] for n in pm['nodes'])
    au = planning.map_departments(ws_for(base(), 'AUTOMATION_ENGINEERING'))
    other = next(n for n in au['nodes'] if n['id'] == 'Elektryka')
    assert other['detail'] == {} and other['sub'] == 'dział powiązany'
    tasks = planning.map_tasks(ws_for(base()), 'Montaż')
    assert {n['id'] for n in tasks['nodes']} == {'AS-1', 'PU-1', 'CO-1'} and len(tasks['edges']) == 2
    impact = planning.map_impact(ws_for(base()), 'material', 'M-1')
    assert impact['nodes'][0]['kind'] == 'origin' and {e['t'] for e in impact['edges']} == {'AS-1', 'CO-1'}


def test_schedule_of_5000_tasks_is_fast():
    items = []
    for i in range(5000):
        tid = f'T-{i:04d}'
        items.append(task(tid, list(DEPTS)[i % 6], 'DONE' if i % 4 == 0 else 'TODO', f'2027-{1 + i % 12:02d}-{1 + i % 27:02d}'))
        items.append(plan(tid, f'2026-{1 + i % 12:02d}-01', f'2027-{1 + i % 12:02d}-{1 + i % 27:02d}'))
        if i:
            items.append(dep(tid, f'T-{i - 1:04d}'))
    w = ws_for(raw_state(*items))
    started = time.perf_counter()
    model = planning.schedule(w)
    elapsed = time.perf_counter() - started
    assert len(model['rows']) == 5000 and model['critical']['available'] and elapsed < 3, elapsed


# --- CPM review (PO, 2026-12-01): the named variant, case by case ---------------------------------------------------

def cpm(*items):
    return planning.schedule(ws_for(raw_state(*items)))['critical']


def test_cpm_parallel_paths_are_both_critical():
    c = cpm(task('A', 'Elektryka', due='2026-12-05'), task('B', 'Automatyka', due='2026-12-05'), task('C', 'Rozruch', due='2026-12-10'),
            dep('C', 'A'), dep('C', 'B'), plan('A', '2026-12-01', '2026-12-05'), plan('B', '2026-12-01', '2026-12-05'),
            plan('C', '2026-12-06', '2026-12-10'))
    assert c['tasks'] == ['A', 'B', 'C'] and c['float'] == {'A': 0, 'B': 0, 'C': 0}


def test_cpm_gap_between_tasks_is_slack_not_a_critical_link():
    c = cpm(task('A', 'Elektryka', due='2026-12-03'), task('B', 'Automatyka', due='2026-12-12'), dep('B', 'A'),
            plan('A', '2026-12-01', '2026-12-03'), plan('B', '2026-12-08', '2026-12-12'))
    assert c['tasks'] == ['B'] and c['float']['A'] == 4  # A may slip 4 days before it moves B (planned start 8.12 is binding)


def test_cpm_forced_start_and_date_conflict():
    c = cpm(task('A', 'Elektryka', due='2026-12-05'), task('B', 'Automatyka', due='2026-12-08'), dep('B', 'A'),
            plan('A', '2026-12-01', '2026-12-05'), plan('B', '2026-12-04', '2026-12-08'))
    assert c['conflicts'] == [{'task': 'B', 'after': 'A', 'planned_start': '2026-12-04', 'ready': '2026-12-06'}]
    assert c['tasks'] == ['A', 'B'] and c['finish'] == '2026-12-10'  # computed with B moved after A; the plan itself is not changed


def test_cpm_milestone_has_zero_duration():
    items = (task('A', 'Elektryka', due='2026-12-05'), task('M', 'Kierownictwo', due='2026-12-05'), task('B', 'Rozruch', due='2026-12-08'),
             dep('M', 'A'), dep('B', 'M'), plan('A', '2026-12-01', '2026-12-05'), plan('M', '', '2026-12-05', milestone='true'),
             plan('B', '2026-12-06', '2026-12-08'))
    c = cpm(*items)
    assert c['available'] and c['tasks'] == ['A', 'B', 'M']  # M (end of 5.12) and B (from 6.12) share the same day number
    assert c['conflicts'] == [] and c['days'] == 8  # 1.12 .. 8.12: the milestone adds no day


def test_cpm_independent_task_does_not_join_the_path_but_is_reported():
    c = cpm(task('A', 'Elektryka', due='2026-12-05'), task('B', 'Automatyka', due='2026-12-08'), task('PM', 'Kierownictwo', due='2027-01-29'),
            dep('B', 'A'), plan('A', '2026-12-01', '2026-12-05'), plan('B', '2026-12-06', '2026-12-08'), plan('PM', '2026-11-16', '2027-01-29'))
    assert c['tasks'] == ['A', 'B'] and c['outside'] == ['PM'] and 'PM' not in c['float']


def test_cpm_incomplete_network_and_department_role():
    items = (task('A', 'Elektryka', due='2026-12-05'), task('B', 'Automatyka', due='2026-12-08'), dep('B', 'A'), plan('A', '2026-12-01', '2026-12-05'))
    c = cpm(*items)
    assert not c['available'] and c['missing'] == ['B'] and 'nie ma planowanego startu i końca' in c['reason']
    dept = planning.schedule(ws_for(raw_state(*items, plan('B', '2026-12-06', '2026-12-08')), 'AUTOMATION_ENGINEERING'))['critical']
    assert not dept['available'] and dept['float'] == {}

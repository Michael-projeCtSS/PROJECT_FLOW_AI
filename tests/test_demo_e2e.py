"""Sprint 06 / ETAP F: DEMO-D end to end — 16 steps from project setup to a re-approved client reply; nothing sent."""
import pytest

from project_flow import demo_e2e


@pytest.fixture(scope='module')
def steps(tmp_path_factory):
    return demo_e2e.run(tmp_path_factory.mktemp('e2e'))


def by(steps, n):
    return steps[n - 1]


def test_sixteen_steps(steps):
    assert [s['step'] for s in steps] == list(range(1, 17)) and by(steps, 1)['base_steps'] == 10


def test_rule_case_confirmation_and_readiness(steps):
    assert by(steps, 2)['handoff'] == 'READY' and 'HANDOFF_READY H-D1' in by(steps, 2)['events']
    assert by(steps, 3)['created'] == 1 and by(steps, 3)['notifications'] == ['AUTOMATION_ENGINEERING: HANDOFF_READY']
    assert by(steps, 4)['approvers'] == ['AUTOMATION_ENGINEERING']
    assert by(steps, 5)['handoff'] == 'ACCEPTED' and 'HANDOFF_ACCEPTED H-D1' in by(steps, 5)['events']
    assert (by(steps, 6)['before'], by(steps, 6)['after']) == ('WAITING', 'READY')


def test_delivery_risk_and_assistant_evidence(steps):
    assert 'TASK_READINESS_CHANGED D-AS-01' in by(steps, 7)['events'] and by(steps, 8)['readiness'] == 'AT_RISK'
    assert by(steps, 9)['intent'] == 'blocks' and by(steps, 9)['provider'] == 'deterministic'
    assert any('004712' in line for line in by(steps, 10)['answer'])
    assert any('DEMO-D:materials' in e for e in by(steps, 10)['evidence'])


def test_client_reply_approval_invalidation_and_reapproval_without_sending(steps):
    assert by(steps, 11)['assignment'] == ('DEMO-D', 'AUTO') and by(steps, 12)['recipients'] == [demo_e2e.CLIENT]
    assert (by(steps, 13)['state'], by(steps, 13)['version']) == ('APPROVED', 2)
    assert by(steps, 14)['state'] == 'INVALIDATED' and 'public_status' in by(steps, 14)['reason']
    assert (by(steps, 15)['state'], by(steps, 15)['version']) == ('APPROVED', 3)
    assert by(steps, 16)['notifications_sent'] == 0 and '"send_enabled": false' in by(steps, 16)['reply_operation']

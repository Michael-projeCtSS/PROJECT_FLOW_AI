"""Sprint 08 continuation / L10: DELIBERATE tests against real services. Never run in CI and skipped by default.

A test runs only when ALL of these are set for the process (see docs/INTEGRATION_TESTS.md):
  PROJECT_FLOW_AI_LIVE_TESTS        comma list: openai, anthropic, ollama, smb, sharepoint
  PROJECT_FLOW_AI_LIVE_APPROVED_BY  name of the person who authorised this run (recorded in the test output)
  the integration's own configuration (model, folder, tenant/app ids, item) and its secret in the OS credential store or
  the application's PROJECT_FLOW_AI_* variable — the same secret store the application uses.
Paid generation (OpenAI/Anthropic) additionally needs PROJECT_FLOW_AI_LIVE_ALLOW_PAID=1; without it only the no-token
connection test (model lookup) runs. Nothing here writes to a source, sends mail or uses company data unless the
authorised configuration points at it — use a test tenant, a test share and synthetic workbooks.
"""
import os
from pathlib import Path

import pytest

from project_flow import secret_store, source_io
from project_flow.ai import service
from project_flow.ai.contract import AIRequest

pytestmark = pytest.mark.live
ENABLED = {x.strip() for x in os.environ.get('PROJECT_FLOW_AI_LIVE_TESTS', '').split(',') if x.strip()}
APPROVER = os.environ.get('PROJECT_FLOW_AI_LIVE_APPROVED_BY', '').strip()


def gate(name: str, *required: str):
    missing = [v for v in required if not os.environ.get(v)]
    if name not in ENABLED or not APPROVER or missing:
        pytest.skip(f'live test {name} not authorised/configured (PROJECT_FLOW_AI_LIVE_TESTS, PROJECT_FLOW_AI_LIVE_APPROVED_BY'
                    + (', ' + ', '.join(missing) if missing else '') + ')')
    print(f'LIVE {name} authorised by {APPROVER}')


@pytest.fixture
def ctl(tmp_path):
    from project_flow.web import auth
    from project_flow.web.demo_setup import prepare_demo
    ws = prepare_demo(tmp_path, password='Live-Test-Only-2026!')
    conn = auth.connect(Path(ws['auth_db']))
    yield conn
    conn.close()


def configure(conn, provider: str, model: str, endpoint: str = ''):
    from project_flow import copilot
    admin = dict(zip(('id', 'username', 'system_role'), conn.execute("SELECT id, username, system_role FROM users WHERE system_role = 'ADMIN'").fetchone()))
    copilot.save_settings(conn, admin, {'provider': provider, 'model': model, 'endpoint': endpoint, 'external_enabled': '1', 'monthly_budget': '50',
                                        'max_output_tokens': '200', 'max_retries': '0'}, service.billing_clock())
    return admin


@pytest.mark.parametrize('provider, secret', [('openai', 'openai'), ('anthropic', 'anthropic')])
def test_cloud_provider(ctl, provider, secret):
    gate(provider, f'PROJECT_FLOW_AI_LIVE_{provider.upper()}_MODEL')
    if secret_store.get(secret)[0] is None:
        pytest.skip(f'no {provider} key in the credential store or {secret_store.env_name(secret)}')
    admin = configure(ctl, provider, os.environ[f'PROJECT_FLOW_AI_LIVE_{provider.upper()}_MODEL'])
    state = service.test_connection(ctl, admin, service.billing_clock())  # model lookup only, no tokens
    assert state['code'] == 'CONNECTED', state
    if os.environ.get('PROJECT_FLOW_AI_LIVE_ALLOW_PAID') != '1':
        pytest.skip('paid generation not authorised (PROJECT_FLOW_AI_LIVE_ALLOW_PAID=1)')
    result = service.complete(ctl, AIRequest('Odpowiadaj JSON.', 'Zwróć {"ok": true}.', {'type': 'object', 'additionalProperties': False,
                                                                                           'required': ['ok'], 'properties': {'ok': {'type': 'boolean'}}}),
                              purpose='COPILOT', user=admin, project_id=None, now=service.billing_clock())
    assert result.data == {'ok': True} and result.input_tokens > 0


def test_ollama(ctl):
    gate('ollama', 'PROJECT_FLOW_AI_LIVE_OLLAMA_MODEL')
    admin = configure(ctl, 'ollama', os.environ['PROJECT_FLOW_AI_LIVE_OLLAMA_MODEL'], os.environ.get('PROJECT_FLOW_AI_LIVE_OLLAMA_URL', ''))
    assert service.test_connection(ctl, admin, service.billing_clock())['code'] == 'CONNECTED'


def test_smb_share(ctl, tmp_path):
    gate('smb', 'PROJECT_FLOW_AI_LIVE_SMB_ROOT', 'PROJECT_FLOW_AI_LIVE_SMB_FILE')
    root = os.environ['PROJECT_FLOW_AI_LIVE_SMB_ROOT']
    source_io.validate_root(tmp_path, root)
    fetched = source_io.read_file(Path(root), os.environ['PROJECT_FLOW_AI_LIVE_SMB_FILE'], network=True)
    assert fetched.size > 0 and fetched.raw[:2] == b'PK'


def test_sharepoint_test_tenant(ctl):
    gate('sharepoint', 'PROJECT_FLOW_AI_LIVE_GRAPH_TENANT', 'PROJECT_FLOW_AI_LIVE_GRAPH_CLIENT', 'PROJECT_FLOW_AI_LIVE_GRAPH_DRIVE',
         'PROJECT_FLOW_AI_LIVE_GRAPH_ITEM_PATH')
    if secret_store.get('graph')[0] is None:
        pytest.skip('no Graph client secret in the credential store or PROJECT_FLOW_AI_GRAPH_CLIENT_SECRET')
    admin = dict(zip(('id', 'username', 'system_role'), ctl.execute("SELECT id, username, system_role FROM users WHERE system_role = 'ADMIN'").fetchone()))
    source_io.save_graph(ctl, admin, {'tenant_id': os.environ['PROJECT_FLOW_AI_LIVE_GRAPH_TENANT'],
                                      'client_id': os.environ['PROJECT_FLOW_AI_LIVE_GRAPH_CLIENT'], 'enabled': '1'}, source_io.real_clock())
    assert source_io.test_graph(ctl, admin, source_io.real_clock())['code'] == 'CREDENTIALS_OK'
    location = {'drive_id': os.environ['PROJECT_FLOW_AI_LIVE_GRAPH_DRIVE'], 'item_path': os.environ['PROJECT_FLOW_AI_LIVE_GRAPH_ITEM_PATH']}
    fetched = source_io.read_sharepoint(ctl, location)
    assert fetched.size > 0 and fetched.version

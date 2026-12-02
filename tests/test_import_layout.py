"""PF-009 (CT-10): step 3 of the import wizard fits narrow screens.

The monitored file's path used to live inside the button (white-space: nowrap) and widened the page to 505 px in a
390 px viewport. Now the button keeps its short label and the path is a separate, wrapping element linked by
aria-describedby. Browser check (built-in Chromium, DEMO-D:materials, steps 3-10 at 320 / 390 / 535 px): the document
never scrolled horizontally (scrollWidth == clientWidth) — recorded in AUDIT_REMEDIATION.md. This test guards the markup
and the CSS rules in CI, where no browser runs.
"""
import re
from pathlib import Path

from test_web import PASSWORD, login, make_client
from project_flow.web.demo_setup import prepare_demo

CSS = ''.join(p.read_text(encoding='utf-8') for p in sorted((Path(__file__).resolve().parents[1] / 'project_flow/web/static/css').glob('*.css')))
LONG = 'projects/DEMO-C/' + 'bardzo-dluga-nazwa-katalogu-zrodla-' * 4 + 'lista.xlsx'


def test_monitored_path_is_outside_the_button_and_wraps(tmp_path):
    ws = prepare_demo(tmp_path, password=PASSWORD)
    admin = make_client(ws)
    assert login(admin, 'admin').status_code == 303
    token = re.search(r'name="csrf" value="([^"]+)"', admin.get('/admin/sources?project=DEMO-C').text).group(1)
    r = admin.post('/admin/sources', data={'csrf': token, 'project_id': 'DEMO-C', 'type': 'Materials', 'name': 'Lista z długą ścieżką',
                                           'owner': 'Zaopatrzenie', 'path': LONG, 'priority': '100'})
    assert r.status_code == 303, r.text[:300]
    sid = r.headers['location'].rsplit('/', 1)[1]
    page = admin.get(f'/admin/sources/{sid}/import').text
    button = re.search(r'<button[^>]*value="monitored"[^>]*>(.*?)</button>', page, re.S)
    assert button and '<code' not in button.group(1) and LONG not in button.group(1)
    assert 'aria-describedby="monitored-path"' in button.group(0)
    assert re.search(r'id="monitored-path">[^<]*<code class="path">' + re.escape(LONG) + '</code>', page)
    assert re.search(r'main code \{[^}]*overflow-wrap: anywhere', CSS)  # long paths and hashes wrap inside the page
    assert re.search(r'\.btn \{[^}]*white-space: nowrap', CSS)  # which is why no long text may sit inside a button
    assert ':focus-visible {' in CSS  # keyboard focus stays visible

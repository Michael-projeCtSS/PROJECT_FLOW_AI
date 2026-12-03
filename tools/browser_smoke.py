"""Sprint 09 / ETAP L: real-browser smoke test of a RUNNING ProjectFlow AI instance, without new dependencies.

Drives the system Chrome or Edge in headless mode over the DevTools protocol (CDP, a minimal stdlib WebSocket client),
logs in as each configured user and visits the pages of their workspace at several viewports and in both themes. Per
page it records: HTTP-level load, page title, JavaScript exceptions and console errors (CSP violations included),
horizontal overflow, the number of links/cards/words (UX audit metrics), keyboard focus order (Tab), and optionally a
PNG screenshot. Synthetic data only; the browser runs with a fresh temporary profile and is closed at the end.

    python tools/browser_smoke.py --base http://127.0.0.1:8766 --users users.json --out report.json [--shots DIR]

users.json: {"uat-kierownik": {"password": "...", "pages": ["/p/ZK-L3/dashboard", ...]}, ...} — test accounts only.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

VIEWPORTS = {'desktop': (1920, 1080, False), 'laptop': (1366, 768, False), 'hd': (1280, 720, False), 'tablet': (768, 1024, True), 'phone': (390, 844, True),
             'laptop125': (1093, 614, False), 'laptop150': (911, 512, False)}  # 1366 x 768 scaled to 125% and 150%
CANDIDATES = (r'C:\Program Files\Google\Chrome\Application\chrome.exe', r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
              r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe', r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
              '/usr/bin/google-chrome', '/usr/bin/google-chrome-stable', '/usr/bin/chromium', '/usr/bin/chromium-browser',
              '/usr/bin/microsoft-edge', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')


def find_browser() -> str | None:
    explicit = os.environ.get('PF_BROWSER')
    if explicit:
        return explicit if Path(explicit).exists() else None
    for name in ('google-chrome', 'chromium', 'chromium-browser', 'microsoft-edge'):
        found = shutil.which(name)
        if found:
            return found
    return next((c for c in CANDIDATES if Path(c).exists()), None)


class WebSocket:
    """Just enough RFC 6455 for CDP on 127.0.0.1: text frames, client masking, fragmented and long frames."""

    def __init__(self, url: str, timeout: float = 30):
        u = urlparse(url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f'GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                           f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
        head = b''
        while b'\r\n\r\n' not in head:
            chunk = self.sock.recv(1)
            if not chunk:
                raise ConnectionError('handshake closed')
            head += chunk
        if b' 101 ' not in head.split(b'\r\n', 1)[0]:
            raise ConnectionError(head.decode(errors='replace'))

    def _exact(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError('socket closed')
            buf += chunk
        return bytes(buf)

    def send(self, text: str) -> None:
        payload, mask = text.encode(), os.urandom(4)
        n = len(payload)
        head = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack('>H', n) if n < 65536
                                else bytes([0x80 | 127]) + struct.pack('>Q', n))
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def recv(self) -> str:
        parts = []
        while True:
            b1, b2 = self._exact(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack('>H', self._exact(2))[0]
            elif n == 127:
                n = struct.unpack('>Q', self._exact(8))[0]
            data = self._exact(n)
            opcode = b1 & 0x0F
            if opcode == 0x8:
                raise ConnectionError('closed by browser')
            if opcode in (0x9, 0xA):
                continue
            parts.append(data)
            if b1 & 0x80:
                return b''.join(parts).decode()


class Page:
    """One tab over the DevTools protocol."""

    def __init__(self, ws_url: str):
        self.ws = WebSocket(ws_url)
        self.next_id, self.events = 0, []
        for method in ('Page.enable', 'Runtime.enable', 'Log.enable', 'Network.enable'):
            self.call(method)

    def call(self, method: str, **params):
        self.next_id += 1
        mid = self.next_id
        self.ws.send(json.dumps({'id': mid, 'method': method, 'params': params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get('id') == mid:
                if 'error' in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get('result', {})
            self.events.append(msg)

    def wait_for(self, method: str, timeout: float = 20) -> dict:
        end = time.time() + timeout
        for i, ev in enumerate(self.events):
            if ev.get('method') == method:
                return self.events.pop(i)
        while time.time() < end:
            msg = json.loads(self.ws.recv())
            if msg.get('method') == method:
                return msg
            self.events.append(msg)
        raise TimeoutError(method)

    def goto(self, url: str) -> int:
        self.events = [e for e in self.events if e.get('method') not in ('Page.loadEventFired', 'Network.responseReceived')]
        self.call('Page.navigate', url=url)
        self.wait_for('Page.loadEventFired')
        statuses = [e['params']['response']['status'] for e in self.events
                    if e.get('method') == 'Network.responseReceived' and e['params'].get('type') == 'Document']
        return statuses[-1] if statuses else 0

    def js(self, expression: str):
        out = self.call('Runtime.evaluate', expression=expression, returnByValue=True, awaitPromise=True)
        if 'exceptionDetails' in out:
            raise RuntimeError(out['exceptionDetails'].get('text'))
        return out.get('result', {}).get('value')

    def viewport(self, width: int, height: int, mobile: bool) -> None:
        self.call('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=mobile)

    def theme(self, name: str) -> None:
        self.js(f"localStorage.setItem('pf-theme', '{name}')")

    def errors(self) -> list[str]:
        out = []
        for e in self.events:
            m = e.get('method')
            if m == 'Runtime.exceptionThrown':
                out.append('exception: ' + e['params']['exceptionDetails'].get('text', ''))
            elif m == 'Log.entryAdded' and e['params']['entry']['level'] == 'error':
                out.append('console: ' + e['params']['entry'].get('text', '')[:200])
            elif m == 'Runtime.consoleAPICalled' and e['params']['type'] == 'error':
                out.append('console: ' + ' '.join(str(a.get('value', '')) for a in e['params']['args'])[:200])
        self.events = [e for e in self.events if e.get('method') not in ('Runtime.exceptionThrown', 'Log.entryAdded', 'Runtime.consoleAPICalled')]
        return out

    def screenshot(self, path: Path) -> None:
        data = self.call('Page.captureScreenshot', format='png', captureBeyondViewport=False)['data']
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(data))

    def tab_order(self, presses: int = 12) -> list[str]:
        self.js('document.activeElement && document.activeElement.blur(); window.scrollTo(0, 0)')
        seen = []
        for _ in range(presses):
            for kind in ('keyDown', 'keyUp'):
                self.call('Input.dispatchKeyEvent', type=kind, key='Tab', code='Tab', windowsVirtualKeyCode=9)
            seen.append(self.js("(() => { const e = document.activeElement; if (!e || e === document.body) return '';"
                                " const s = getComputedStyle(e); const visible = s.outlineStyle !== 'none' || s.boxShadow !== 'none';"
                                " return e.tagName.toLowerCase() + ':' + (e.getAttribute('aria-label') || e.textContent || e.name || '').trim().slice(0, 40)"
                                " + (visible ? '' : ' [focus niewidoczny]'); })()"))
        return seen

    def close_tab(self) -> None:
        self.call('Page.close')


class Browser(Page):
    """A headless Chrome/Edge with a fresh profile; its first tab is this object, further tabs come from tab()."""
    STARTUP_SECONDS, ATTEMPTS = 45, 2  # Sprint 10: a cold Chrome on a CI runner needed more than the former 10 s

    def __init__(self, executable: str):
        port, last_error = None, ''
        for _ in range(self.ATTEMPTS):
            port, last_error = self._start(executable)
            if port:
                break
            self._stop_process()
        if not port:
            raise RuntimeError(f'przeglądarka nie udostępniła portu DevTools w {self.STARTUP_SECONDS} s ({last_error})')
        self.devtools_port = port
        targets = json.loads(urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list', timeout=10).read())
        Page.__init__(self, next(t for t in targets if t['type'] == 'page')['webSocketDebuggerUrl'])

    def _start(self, executable: str) -> tuple[int | None, str]:
        """Launch with a fresh profile; wait for DevToolsActivePort or an early exit (reported with stderr)."""
        self.profile = tempfile.mkdtemp(prefix='pf-browser-')
        log = Path(self.profile).parent / (Path(self.profile).name + '.stderr')
        self._log = log
        with log.open('wb') as err:
            self.proc = subprocess.Popen([executable, '--headless=new', '--remote-debugging-port=0', f'--user-data-dir={self.profile}',
                                          '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-gpu',
                                          '--disable-features=Translate', '--hide-scrollbars', '--disable-dev-shm-usage',
                                          # containers (root) and Linux CI runners without user namespaces: headless Chrome visits only
                                          # the local test server with synthetic data there
                                          *(['--no-sandbox'] if (hasattr(os, 'geteuid') and os.geteuid() == 0)
                                            or (os.environ.get('CI') == 'true' and sys.platform.startswith('linux')) else []), 'about:blank'],
                                         stdout=subprocess.DEVNULL, stderr=err)
        port_file = Path(self.profile) / 'DevToolsActivePort'
        end = time.time() + self.STARTUP_SECONDS
        while time.time() < end:
            try:
                text = port_file.read_text(encoding='ascii', errors='replace').strip() if port_file.exists() else ''
            except OSError:
                text = ''
            if text:
                return int(text.split()[0]), ''
            if self.proc.poll() is not None:
                break
            time.sleep(0.1)
        tail = log.read_bytes()[-400:].decode('utf-8', 'replace') if log.exists() else ''
        return None, f'kod wyjścia {self.proc.poll()}, stderr: {tail.strip() or "brak"}'

    def _stop_process(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                pass
        shutil.rmtree(self.profile, ignore_errors=True)

    def tab(self) -> Page:
        """Another tab of this browser: the same profile and the same cookies (several login forms, several instances)."""
        request = urllib.request.Request(f'http://127.0.0.1:{self.devtools_port}/json/new?about:blank', method='PUT')
        return Page(json.loads(urllib.request.urlopen(request, timeout=10).read())['webSocketDebuggerUrl'])

    def close(self) -> None:
        try:
            self.call('Browser.close')
        except Exception:  # noqa: BLE001 - closing anyway
            pass
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        shutil.rmtree(self.profile, ignore_errors=True)
        Path(self._log).unlink(missing_ok=True)


METRICS = """(() => {
  const main = document.querySelector('main') || document.body;
  const text = (main.innerText || '').trim();
  return {title: document.title, overflow: document.documentElement.scrollWidth - window.innerWidth,
          height_screens: Math.round(document.documentElement.scrollHeight / window.innerHeight * 10) / 10,
          links: main.querySelectorAll('a[href]').length, nav_links: document.querySelectorAll('aside a[href]').length,
          cards: main.querySelectorAll('.card').length, forms: main.querySelectorAll('form').length,
          words: text ? text.split(/\\s+/).length : 0, h1: (document.querySelector('h1') || {}).innerText || '',
          dead_links: [...document.querySelectorAll('a[href="#"], a:not([href])')].length};
})()"""


def login(b: Browser, base: str, username: str, password: str) -> bool:
    b.goto(base + '/login')
    b.js(f"document.querySelector('input[name=username]').value = {json.dumps(username)};"
         f"document.querySelector('input[name=password]').value = {json.dumps(password)};"
         "document.querySelector('form[action=\"/login\"]').submit()")
    b.wait_for('Page.loadEventFired')
    return '/login' not in b.js('location.pathname')


def _load(b: Browser, script: str) -> None:
    """Run a script that starts a navigation (a real click / form submission) and wait for the next page."""
    b.events = [e for e in b.events if e.get('method') != 'Page.loadEventFired']
    b.js(script)
    b.wait_for('Page.loadEventFired')


def demo_logins(base: str, wrong_password_for: str | None = None) -> dict:
    """Sprint 10 (P0 login): every account listed in the "Konta demonstracyjne" panel of an isolated demo, in a real
    browser: click "Wypełnij" (app.js fills the form), click "Zaloguj się" (normal form, CSRF, authentication), check the
    page after login, log out, log in again; optionally a wrong password first. Nothing is injected into the session."""
    executable = find_browser()
    if not executable:
        return {'skipped': 'brak przeglądarki Chrome/Edge w systemie'}
    b = Browser(executable)
    rows = []
    try:
        b.goto(base + '/login')
        accounts = b.js("[...document.querySelectorAll('[data-demo-fill]')].map(x => x.dataset.username)") or []
        if wrong_password_for:
            b.js(f"document.querySelector('#username').value = {json.dumps(wrong_password_for)};"
                 "document.querySelector('#password').value = 'zle-haslo-demo-123';")
            _load(b, "document.querySelector('form[action=\"/login\"] button[type=submit]').click()")
            rows.append({'user': wrong_password_for, 'wrong_password_rejected': b.js('location.pathname') == '/login' and
                         'Nieprawidłowy login lub hasło' in (b.js('document.body.innerText') or '')})
        for username in accounts:
            row = {'user': username}
            for attempt in ('first', 'again'):
                b.goto(base + '/login')
                b.errors()
                b.js(f"document.querySelector('[data-demo-fill][data-username={json.dumps(username)}]').click()")
                row[f'{attempt}_filled'] = b.js("document.querySelector('#username').value") == username and bool(b.js(
                    "document.querySelector('#password').value"))
                _load(b, "document.querySelector('form[action=\"/login\"] button[type=submit]').click()")
                row[f'{attempt}_path'] = b.js('location.pathname')
                row[f'{attempt}_logged_in'] = row[f'{attempt}_path'] != '/login' and bool(b.js("!!document.querySelector('form[action=\"/logout\"]')"))
                row[f'{attempt}_text'] = (b.js('document.body.innerText') or '')[:4000]
                row[f'{attempt}_errors'] = b.errors()
                if row[f'{attempt}_logged_in']:  # the confirmation dialog is a convenience of app.js; the POST is the real one
                    _load(b, "document.querySelector('form[action=\"/logout\"]').submit()")
                    row[f'{attempt}_logged_out'] = b.js('location.pathname') == '/login'
            rows.append(row)
    finally:
        b.close()
    return {'browser': Path(executable).name, 'base': base, 'accounts': rows}


def run(base: str, users: dict, viewports: list[str], themes: list[str], shots: Path | None, keyboard: bool, shot_filter: str = '') -> dict:
    executable = find_browser()
    if not executable:
        return {'skipped': 'brak przeglądarki Chrome/Edge w systemie'}
    report = {'browser': Path(executable).name, 'base': base, 'results': []}
    for username, spec in users.items():
        b = Browser(executable)
        try:
            logged = login(b, base, username, spec['password'])
            b.errors()
            for page in spec['pages']:
                for vp in viewports:
                    w, h, mobile = VIEWPORTS[vp]
                    b.viewport(w, h, mobile)
                    for theme in themes:
                        b.theme(theme)
                        status = b.goto(base + page) if logged else 0
                        metrics = b.js(METRICS) if logged else {}
                        row = {'user': username, 'page': page, 'viewport': vp, 'theme': theme, 'status': status,
                               'logged_in': logged, 'theme_applied': b.js("document.documentElement.dataset.theme") if logged else None,
                               **metrics, 'errors': b.errors()}
                        if keyboard and vp == 'laptop' and theme == themes[0]:
                            row['tab_order'] = b.tab_order()
                        if shots is not None and (not shot_filter or re.search(shot_filter, f'{username}{page}_{vp}_{theme}')):
                            name = re.sub(r'[^A-Za-z0-9_.-]+', '_', f"{username}{page}_{vp}_{theme}") + '.png'  # safe on Windows too
                            b.screenshot(shots / name)
                            row['screenshot'] = name
                        report['results'].append(row)
        finally:
            b.close()
    return report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('--base', required=True)
    p.add_argument('--users', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--shots', type=Path)
    p.add_argument('--viewports', default='desktop,laptop,tablet,phone')
    p.add_argument('--themes', default='light,dark')
    p.add_argument('--keyboard', action='store_true')
    p.add_argument('--shot-filter', default='', help='regex on user+page_viewport_theme: screenshots only for matching views')
    a = p.parse_args(argv)
    if urlparse(a.base).hostname not in ('127.0.0.1', 'localhost'):
        print('Tylko lokalna instancja (127.0.0.1/localhost).', file=sys.stderr)
        return 2
    report = run(a.base, json.loads(a.users.read_text(encoding='utf-8')), a.viewports.split(','), a.themes.split(','), a.shots, a.keyboard,
                 a.shot_filter)
    a.out.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding='utf-8')
    bad = [r for r in report.get('results', []) if r['status'] != 200 or r['errors'] or r.get('overflow', 0) > 1]
    print(f"{len(report.get('results', []))} widoków, problemów: {len(bad)}" if 'results' in report else report['skipped'])
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())

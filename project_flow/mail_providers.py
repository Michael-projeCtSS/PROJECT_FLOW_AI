"""Mail providers for the Mail Center (Sprint 08 / ETAP E) — READ-ONLY. No sending, no drafts in the mailbox, no
attachment download, no link opening.

SyntheticMailProvider  fictional messages on reserved example domains (demo, tests, UAT).
GraphMailProvider      Microsoft Graph v1.0 delta query on one mailbox folder (Inbox):
                       GET /users/{mailbox}/mailFolders/inbox/messages/delta with Prefer: IdType="ImmutableId"
                       (stable ids), outlook.body-content-type="text" (no HTML rendering), odata.maxpagesize; pages via
                       @odata.nextLink, the final @odata.deltaLink is the persistent cursor. Authentication-Results are
                       read per new message (internetMessageHeaders). Application permission: Mail.Read only, scoped by
                       the IT administrator to the project mailbox (Exchange Online RBAC for Applications) — never
                       Mail.Send, never Mail.ReadWrite. Links returned by Graph must stay on graph.microsoft.com.

Sender trust (`trust`, audit PF-003): the From address alone is never proof. Only the Authentication-Results header of
the configured receiving server (its authserv-id) is evaluated; VERIFIED needs DMARC pass with header.from equal to the
sender's domain and an aligned SPF or DKIM pass in that one header; FAILED when it shows failure or another domain;
otherwise (incl. no configured receiving server) UNVERIFIED. A project manager may CONFIRM an unverified sender after an
out-of-band check (audited); a FAILED sender cannot be confirmed.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from . import graph

MAILBOX = re.compile(r'[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}|[0-9a-fA-F-]{36}')
SELECT = 'subject,from,toRecipients,ccRecipients,receivedDateTime,conversationId,internetMessageId,body,hasAttachments'
PREFER = 'IdType="ImmutableId", outlook.body-content-type="text", odata.maxpagesize=50'
MAX_PAGES = 20


class MailProviderError(Exception):
    def __init__(self, code: str, detail: str = ''):
        super().__init__(code)
        self.code, self.detail = code, detail[:200]


@dataclass
class MailItem:
    provider: str
    mailbox: str
    provider_id: str
    internet_message_id: str | None
    conversation_id: str
    sender: str
    recipients: list
    subject: str
    body: str
    received_at: str
    has_attachments: bool
    auth_results: str | list = ''  # one header (synthetic) or every Authentication-Results header separately (Graph)
    language: str = 'pl'

    @property
    def message_key(self) -> str:
        if self.provider == 'synthetic':
            return self.provider_id
        return 'GRA-' + hashlib.sha256(f'{self.mailbox}|{self.provider_id}'.encode()).hexdigest()[:20].upper()


def language_of(text: str) -> str:
    return 'pl' if re.search(r'[ąćęłńóśźż]|\b(dzień|proszę|projekt|termin|pozdrawiam)\b', text.casefold()) else 'en'


METHODS = frozenset({'spf', 'dkim', 'dmarc', 'arc', 'compauth', 'iprev', 'auth', 'bimi', 'dkim-atps', 'sender-id', 'smime', 'vbr', 'rrvs'})
SYNTHETIC_INGRESS = 'mx.example.com'  # authserv-id of the synthetic provider's mock receiving server (demo, tests, UAT)
AUTHSERV_ID = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?)+')


COMMENT = re.compile(r'\([^()]*\)')
DOMAIN_FIELDS = ('header.from', 'header.d', 'smtp.mailfrom')


def parse_auth_results(value: str) -> tuple[str, list[tuple[str, str, dict]] | None]:
    """One Authentication-Results header (RFC 8601, deliberately simplified): (authserv-id, [(method, result, {property:
    value})]). An authserv-id that is not a host name (e.g. a header starting directly with 'spf=...') is returned as ''.
    A04 — anything ambiguous makes the results None (never VERIFIED): unbalanced or unterminated comments, a property
    repeated within one result, a malformed domain in header.from / header.d / smtp.mailfrom."""
    text = (value or '').casefold()
    while True:  # nested comments "(a (b) c)": strip innermost first until nothing is left
        stripped = COMMENT.sub(' ', text)
        if stripped == text:
            break
        text = stripped
    malformed = '(' in text or ')' in text
    parts = [p.strip() for p in text.split(';')]
    head = parts[0].split() if parts else []
    authserv = head[0] if head and AUTHSERV_ID.fullmatch(head[0]) else ''
    results: list[tuple[str, str, dict]] = []
    for part in parts[1:] if authserv else parts:
        current = None
        for token in part.split():
            if '=' not in token:
                continue
            name, val = token.split('=', 1)
            if name in METHODS or current is None:  # a known method starts a new result even without ';'
                current = (name, val, {})
                results.append(current)
            else:
                val = val.strip('"')
                malformed |= name in current[2]  # repeated property: which one would count is ambiguous
                if name in DOMAIN_FIELDS:
                    malformed |= not AUTHSERV_ID.fullmatch(val.rsplit('@', 1)[-1].rstrip('.'))
                current[2][name] = val
    return authserv, None if malformed else results


def _aligned(found: str, domain: str) -> bool:
    """A04 — conservative alignment without a public-suffix list: the same domain, or a SUBDOMAIN of the sender's domain
    (whose owner controls it). Never a parent domain (header.d=com would otherwise align with example.com)."""
    found = found.rsplit('@', 1)[-1].rstrip('.')
    return bool(found and domain) and (found == domain or found.endswith('.' + domain))


def trust(sender: str, auth_results, trusted_ingress: str = '') -> tuple[str, str]:
    """(VERIFIED | FAILED | UNVERIFIED, detail) for the sender's domain — PF-003, fail-closed.

    Only Authentication-Results written by the configured receiving server (`trusted_ingress`, its authserv-id) count;
    headers from anywhere else are attacker-controllable data and are ignored. VERIFIED needs exactly one trusted
    header, at most one SPF and one DMARC result in it, dmarc=pass with header.from PRESENT and equal to the sender's
    domain, and SPF pass with an aligned smtp.mailfrom or DKIM pass with an aligned header.d. FAILED when the trusted
    header shows dmarc=fail, both SPF and DKIM failing, or another header.from domain. Everything else is UNVERIFIED
    (a project manager may confirm it out of band). The detail summarises the basis — never the full headers."""
    domain = sender.rsplit('@', 1)[-1].casefold().strip() if '@' in sender else ''
    headers = [h for h in ([auth_results] if isinstance(auth_results, str) else list(auth_results or ())) if h and h.strip()]
    if not headers:
        return 'UNVERIFIED', 'brak wyników uwierzytelnienia (SPF/DKIM/DMARC) — adres From nie jest dowodem tożsamości'
    ingress = (trusted_ingress or '').casefold().strip()
    if not ingress:
        return 'UNVERIFIED', ('nie wskazano zaufanego serwera odbiorczego (authserv-id) — wyniki SPF/DKIM/DMARC nie są oceniane '
                              'do czasu potwierdzenia ich źródła przez IT')
    parsed = [parse_auth_results(h) for h in headers]
    own = [results for authserv, results in parsed if authserv == ingress]
    ignored = len(parsed) - len(own)
    note = f'; pominięto nagłówki spoza zaufanego serwera: {ignored}' if ignored else ''
    if not own:
        return 'UNVERIFIED', f'brak wyniku zaufanego serwera odbiorczego {ingress}{note}'
    if len(own) > 1:
        return 'UNVERIFIED', f'kilka wyników zaufanego serwera {ingress} — niejednoznaczne{note}'
    if own[0] is None:
        return 'UNVERIFIED', (f'wynik serwera {ingress} niepoprawny lub niejednoznaczny (komentarze, powtórzone właściwości '
                              f'albo niepoprawna domena){note}')
    by: dict[str, list[tuple[str, dict]]] = {}
    for method, result, props in own[0]:
        by.setdefault(method, []).append((result, props))
    if len(by.get('spf', [])) > 1 or len(by.get('dmarc', [])) > 1:
        return 'UNVERIFIED', f'powtórzone wyniki SPF lub DMARC w wyniku serwera {ingress} — niejednoznaczne{note}'
    dmarc, dmarc_props = (by.get('dmarc') or [('', {})])[0]
    spf, spf_props = (by.get('spf') or [('', {})])[0]
    dkims = by.get('dkim', [])
    header_from = dmarc_props.get('header.from', '')
    spf_ok = spf == 'pass' and _aligned(spf_props.get('smtp.mailfrom', ''), domain)
    signers: dict[str, set[str]] = {}
    for r, p in dkims:
        signers.setdefault(p.get('header.d', ''), set()).add(r)
    if any(len(results) > 1 for results in signers.values()):  # A04: pass and fail for the same signing domain
        return 'UNVERIFIED', f'sprzeczne wyniki DKIM dla tej samej domeny w wyniku serwera {ingress} — niejednoznaczne{note}'
    # A04: DKIM alignment uses the signing domain header.d only (header.i alone is not enough)
    dkim_ok = any(r == 'pass' and p.get('header.d') and _aligned(p['header.d'], domain) for r, p in dkims)
    dkim = 'pass' if dkim_ok else ('fail' if dkims and all(r == 'fail' for r, _ in dkims) else (dkims[0][0] if dkims else ''))
    basis = (f'serwer {ingress}: dmarc={dmarc or "?"} (header.from={header_from or "brak"}), spf={spf or "?"}'
             f'{" wyrównane" if spf_ok else ""}, dkim={dkim or "?"}{" wyrównane" if dkim_ok else ""}{note}')
    if dmarc == 'fail' or (spf == 'fail' and dkim == 'fail') or (header_from and header_from != domain):
        return 'FAILED', 'uwierzytelnienie nieudane — ' + basis + ('' if not header_from or header_from == domain else ', inna domena nadawcy')
    if dmarc == 'pass' and domain and header_from == domain and (spf_ok or dkim_ok):
        return 'VERIFIED', basis
    return 'UNVERIFIED', 'niepełne lub niewyrównane uwierzytelnienie — ' + basis


class SyntheticMailProvider:
    name = 'synthetic'

    def __init__(self, messages):
        self.messages = list(messages)

    def fetch(self, cursor: str | None) -> tuple[list[MailItem], str]:
        start = int(cursor or 0)
        items = [MailItem('synthetic', '', m['message_key'], None, m.get('thread', m['message_key']), m['sender'], [], m['subject'], m['body'],
                          m.get('received_at', ''), bool(m.get('attachments')), m.get('auth', ''), m['language'])
                 for m in self.messages[start:]]
        return items, str(len(self.messages))

    def page(self, url: str | None) -> tuple[list[MailItem], str | None, str | None]:
        items, cursor = self.fetch(url)
        return items, None, cursor  # one page, always final


class GraphMailProvider:
    name = 'graph'

    def __init__(self, client: graph.GraphClient, mailbox: str):
        if not MAILBOX.fullmatch(mailbox or ''):
            raise MailProviderError('CONFIG_INVALID', 'adres skrzynki (UPN) lub identyfikator GUID')
        self.client, self.mailbox = client, mailbox

    def initial(self) -> str:
        return f'{graph.GRAPH}/users/{self.mailbox}/mailFolders/inbox/messages/delta?$select={SELECT}'

    def page(self, url: str | None) -> tuple[list[MailItem], str | None, str | None]:
        """One delta page: (items, nextLink, deltaLink) — exactly one of the links. PF-010: the caller stores each page and
        a checkpoint, so a large mailbox completes over several runs. A link outside Microsoft Graph rejects the WHOLE
        page before anything of it is returned; an expired token (410/400 on a saved link) is CURSOR_EXPIRED."""
        start = url or self.initial()
        try:
            page = self.client.get_url(start, prefer=PREFER)
        except graph.GraphError as exc:
            if url and exc.detail in ('HTTP 410', 'HTTP 400'):  # expired delta/skip token: start again (dedup)
                raise MailProviderError('CURSOR_EXPIRED', exc.detail) from exc
            raise MailProviderError(exc.code, exc.detail) from exc
        next_link, delta_link = page.get('@odata.nextLink'), page.get('@odata.deltaLink')
        if bool(next_link) == bool(delta_link):
            raise MailProviderError('GRAPH_ERROR', 'odpowiedź delta bez nextLink/deltaLink')
        if not str(next_link or delta_link).startswith(graph.GRAPH + '/'):
            raise MailProviderError('DOWNLOAD_REJECTED', 'odnośnik strony spoza Microsoft Graph')
        items = [self._item(m) for m in page.get('value', []) if '@removed' not in m and m.get('id')]
        return items, next_link, delta_link

    def fetch(self, cursor: str | None) -> tuple[list[MailItem], str]:
        """All pages at once (at most MAX_PAGES) — kept for callers that need a single result; sync uses page()."""
        url, items = cursor, []
        for _ in range(MAX_PAGES):
            got, next_link, delta_link = self.page(url)
            items += got
            if delta_link:
                return items, delta_link
            url = next_link
        raise MailProviderError('GRAPH_ERROR', 'zbyt wiele stron w jednej synchronizacji')  # the cursor is not advanced

    def _item(self, m: dict) -> MailItem:
        sender = str(((m.get('from') or {}).get('emailAddress') or {}).get('address') or '').strip()
        recipients = [str((r.get('emailAddress') or {}).get('address') or '') for r in (m.get('toRecipients') or []) + (m.get('ccRecipients') or [])]
        body = str((m.get('body') or {}).get('content') or '')
        headers: list[str] = []
        try:
            detail = self.client.get_json(f"/users/{self.mailbox}/messages/{m['id']}?$select=internetMessageHeaders")
            # PF-003: every Authentication-Results header separately (never merged): only the trusted server's one counts
            headers = [str(h.get('value', '')) for h in detail.get('internetMessageHeaders') or []
                       if str(h.get('name', '')).casefold() == 'authentication-results']
        except graph.GraphError:
            headers = []  # unverifiable -> UNVERIFIED, never trusted by default
        subject = str(m.get('subject') or '')
        return MailItem('graph', self.mailbox, str(m['id']), m.get('internetMessageId') or None, str(m.get('conversationId') or ''), sender,
                        [r for r in recipients if r], subject, body, str(m.get('receivedDateTime') or ''), bool(m.get('hasAttachments')),
                        headers, language_of(subject + ' ' + body))

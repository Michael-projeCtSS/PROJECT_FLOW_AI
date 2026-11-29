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

Sender trust (`trust`): the From address alone is never proof. VERIFIED needs DMARC pass with SPF or DKIM pass for the
sender's domain; FAILED when DMARC/SPF/DKIM fail; otherwise UNVERIFIED. A project manager may CONFIRM an unverified
sender after an out-of-band check (audited); a FAILED sender cannot be confirmed.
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
    auth_results: str = ''
    language: str = 'pl'

    @property
    def message_key(self) -> str:
        if self.provider == 'synthetic':
            return self.provider_id
        return 'GRA-' + hashlib.sha256(f'{self.mailbox}|{self.provider_id}'.encode()).hexdigest()[:20].upper()


def language_of(text: str) -> str:
    return 'pl' if re.search(r'[ąćęłńóśźż]|\b(dzień|proszę|projekt|termin|pozdrawiam)\b', text.casefold()) else 'en'


def trust(sender: str, auth_results: str) -> tuple[str, str]:
    """(VERIFIED | FAILED | UNVERIFIED, detail) from Authentication-Results for the sender's domain."""
    domain = sender.rsplit('@', 1)[-1].casefold() if '@' in sender else ''
    text = (auth_results or '').casefold()
    if not text:
        return 'UNVERIFIED', 'brak wyników uwierzytelnienia (SPF/DKIM/DMARC) — adres From nie jest dowodem tożsamości'

    def result(method):
        m = re.search(rf'\b{method}=(\w+)', text)
        return m.group(1) if m else ''
    dmarc, spf, dkim = result('dmarc'), result('spf'), result('dkim')
    header_from = re.search(r'header\.from=([\w.-]+)', text)
    aligned = header_from is None or header_from.group(1) == domain
    if dmarc == 'fail' or (spf == 'fail' and dkim == 'fail') or not aligned:
        return 'FAILED', f'uwierzytelnienie nieudane (dmarc={dmarc or "?"}, spf={spf or "?"}, dkim={dkim or "?"}{"" if aligned else ", inna domena"})'
    if dmarc == 'pass' and 'pass' in (spf, dkim):
        return 'VERIFIED', f'dmarc=pass, spf={spf or "?"}, dkim={dkim or "?"}'
    return 'UNVERIFIED', f'niepełne uwierzytelnienie (dmarc={dmarc or "?"}, spf={spf or "?"}, dkim={dkim or "?"})'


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


class GraphMailProvider:
    name = 'graph'

    def __init__(self, client: graph.GraphClient, mailbox: str):
        if not MAILBOX.fullmatch(mailbox or ''):
            raise MailProviderError('CONFIG_INVALID', 'adres skrzynki (UPN) lub identyfikator GUID')
        self.client, self.mailbox = client, mailbox

    def initial(self) -> str:
        return f'{graph.GRAPH}/users/{self.mailbox}/mailFolders/inbox/messages/delta?$select={SELECT}'

    def fetch(self, cursor: str | None) -> tuple[list[MailItem], str]:
        url, items = cursor or self.initial(), []
        for _ in range(MAX_PAGES):
            try:
                page = self.client.get_url(url, prefer=PREFER)
            except graph.GraphError as exc:
                if cursor and exc.detail in ('HTTP 410', 'HTTP 400') and url == cursor:  # expired delta token: full resync
                    raise MailProviderError('CURSOR_EXPIRED', exc.detail) from exc
                raise MailProviderError(exc.code, exc.detail) from exc
            for m in page.get('value', []):
                if '@removed' in m or not m.get('id'):
                    continue
                items.append(self._item(m))
            if page.get('@odata.nextLink'):
                url = page['@odata.nextLink']
                continue
            if page.get('@odata.deltaLink'):
                return items, page['@odata.deltaLink']
            raise MailProviderError('GRAPH_ERROR', 'odpowiedź delta bez nextLink/deltaLink')
        raise MailProviderError('GRAPH_ERROR', 'zbyt wiele stron w jednej synchronizacji')  # the cursor is not advanced

    def _item(self, m: dict) -> MailItem:
        sender = str(((m.get('from') or {}).get('emailAddress') or {}).get('address') or '').strip()
        recipients = [str((r.get('emailAddress') or {}).get('address') or '') for r in (m.get('toRecipients') or []) + (m.get('ccRecipients') or [])]
        body = str((m.get('body') or {}).get('content') or '')
        headers = ''
        try:
            detail = self.client.get_json(f"/users/{self.mailbox}/messages/{m['id']}?$select=internetMessageHeaders")
            headers = ' '.join(str(h.get('value', '')) for h in detail.get('internetMessageHeaders') or []
                               if str(h.get('name', '')).casefold() == 'authentication-results')
        except graph.GraphError:
            headers = ''  # unverifiable -> UNVERIFIED, never trusted by default
        subject = str(m.get('subject') or '')
        return MailItem('graph', self.mailbox, str(m['id']), m.get('internetMessageId') or None, str(m.get('conversationId') or ''), sender,
                        [r for r in recipients if r], subject, body, str(m.get('receivedDateTime') or ''), bool(m.get('hasAttachments')),
                        headers, language_of(subject + ' ' + body))

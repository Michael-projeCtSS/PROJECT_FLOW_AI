"""A04 (Alpha 2 final hardening): the Authentication-Results parser rejects ambiguous data (never VERIFIED).

Deliberately not a full implementation of the mail standards: anything incomplete, repeated, contradictory or malformed
in the trusted receiving server's result is UNVERIFIED (a project manager may still confirm the sender out of band).
Real mail stays disabled until IT attests the header source (PF-003).
"""
import pytest

from project_flow.mail_providers import parse_auth_results, trust

SENDER, INGRESS = 'customer-a@example.com', 'mx.example.com'
GOOD = 'mx.example.com; spf=pass smtp.mailfrom=example.com; dkim=pass header.d=example.com; dmarc=pass header.from=example.com'

REJECTED = [
    ('DKIM with header.i but no header.d', 'mx.example.com; dkim=pass header.i=@example.com; dmarc=pass header.from=example.com'),
    ('repeated header.from (legitimate one last)',
     'mx.example.com; dkim=pass header.d=example.com; dmarc=pass header.from=attacker.example header.from=example.com'),
    ('repeated header.d', 'mx.example.com; dkim=pass header.d=attacker.example header.d=example.com; dmarc=pass header.from=example.com'),
    ('pass and fail for the same DKIM signer',
     'mx.example.com; dkim=pass header.d=example.com; dkim=fail header.d=example.com; dmarc=pass header.from=example.com'),
    ('unterminated comment', 'mx.example.com; dkim=pass (oops header.d=example.com; dmarc=pass header.from=example.com'),
    ('stray closing parenthesis', 'mx.example.com; dkim=pass header.d=example.com); dmarc=pass header.from=example.com'),
    ('parent signing domain (public suffix)', 'mx.example.com; dkim=pass header.d=com; dmarc=pass header.from=example.com'),
    ('SPF from a parent domain', 'mx.example.com; spf=pass smtp.mailfrom=bounce@com; dmarc=pass header.from=example.com'),
    ('malformed header.from', 'mx.example.com; dkim=pass header.d=example.com; dmarc=pass header.from=exa*mple.com'),
    ('malformed header.d', 'mx.example.com; dkim=pass header.d=-example-.com; dmarc=pass header.from=example.com'),
    ('empty smtp.mailfrom domain', 'mx.example.com; spf=pass smtp.mailfrom=user@; dmarc=pass header.from=example.com'),
]


@pytest.mark.parametrize('case, header', REJECTED, ids=[c for c, _ in REJECTED])
def test_ambiguous_or_malformed_results_are_never_verified(case, header):
    level, detail = trust(SENDER, header, INGRESS)
    assert level == 'UNVERIFIED', (case, level, detail)


def test_nested_comments_are_removed_completely_and_cannot_carry_properties():
    _, results = parse_auth_results('mx.example.com; dmarc=pass (note (inner) header.from=attacker.example) header.from=example.com')
    assert results == [('dmarc', 'pass', {'header.from': 'example.com'})]
    assert trust(SENDER, GOOD.replace('dkim=pass', 'dkim=pass (signature (rsa-sha256) ok)'), INGRESS)[0] == 'VERIFIED'


def test_complete_unambiguous_results_still_verify_and_subdomain_signers_align():
    assert trust(SENDER, GOOD, INGRESS)[0] == 'VERIFIED'
    assert trust(SENDER, GOOD.replace('header.d=example.com', 'header.d=mail.example.com'), INGRESS)[0] == 'VERIFIED'
    assert trust(SENDER, GOOD.replace('header.from=example.com', 'header.from=Example.COM'), INGRESS)[0] == 'VERIFIED'  # case-insensitive
    two = 'mx.example.com; dkim=pass header.d=example.com; dkim=fail header.d=other.example; dmarc=pass header.from=example.com'
    assert trust(SENDER, two, INGRESS)[0] == 'VERIFIED'  # two signatures by different domains: the aligned one counts


def test_only_the_trusted_server_and_no_configuration_still_fail_closed():
    assert trust(SENDER, GOOD, '')[0] == 'UNVERIFIED'
    assert trust(SENDER, GOOD.replace(INGRESS, 'mx.example.com.attacker.example'), INGRESS)[0] == 'UNVERIFIED'
    assert trust(SENDER, [GOOD, GOOD], INGRESS)[0] == 'UNVERIFIED'  # a forged copy with the trusted authserv-id

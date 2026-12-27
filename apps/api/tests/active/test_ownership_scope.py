"""§14 Sahiplik ve kapsam: DNS TXT doğrulaması, yeniden doğrulama, kapsam kilidi."""

from datetime import timedelta

import pytest

from launchcheck.active.consent import hash_ip
from launchcheck.active.errors import AbortReason, OutOfScopeError
from launchcheck.active.ownership.challenge import (
    ChallengeError,
    dns_record,
    network_hash,
    new_token,
    new_verification,
    normalized_origin,
)
from launchcheck.active.ownership.scope import Scope, parse_origin
from launchcheck.active.ownership.verify import (
    DNS_TIMEOUT,
    EXPIRED,
    TOKEN_MISMATCH,
    TXT_NOT_FOUND,
    is_ownership_valid,
    reverify,
    verify,
)
from launchcheck.db.models import OwnershipStatus, utcnow
from launchcheck.security.ssrf import UrlGuard
from tests.active.helpers import SITE, FakeDns, make_client
from tests.conftest import FakeResolver

RECORD = "_launchcheck.siten.com"
TTL_H = 168


def verified(origin: str = SITE, age_h: float = 1) -> object:
    v = new_verification(origin, "siten.com", 24)
    v.status = OwnershipStatus.VERIFIED
    v.verified_at = utcnow() - timedelta(hours=age_h)
    return v


# --- meydan okuma


@pytest.mark.parametrize(
    ("raw", "origin", "registrable"),
    [
        ("Siten.com/fiyat?x=1", "https://siten.com", "siten.com"),
        ("https://api.siten.com", "https://api.siten.com", "siten.com"),
        ("http://shop.siten.com.tr", "http://shop.siten.com.tr", "siten.com.tr"),
        # Ortak barındırma: DNS platformun, "alan adı" host'un kendisi (dosya/meta ile kanıt)
        ("https://benim-app.vercel.app", "https://benim-app.vercel.app", "benim-app.vercel.app"),
        ("x.lovable.app/giris", "https://x.lovable.app", "x.lovable.app"),
    ],
)
async def test_challenge_normalizes_origin(raw: str, origin: str, registrable: str) -> None:
    assert await normalized_origin(raw, UrlGuard(resolver=FakeResolver())) == (
        origin,
        registrable,
    )


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("https://93.184.216.34", "ownership_ip_not_supported"),
        ("ftp://siten.com", "url_scheme_not_allowed"),
        ("https://siten.com:8443", "url_port_not_allowed"),
        ("https://ic.siten.com", "url_not_public"),  # iç IP'ye çözülüyor (SSRF)
    ],
)
async def test_challenge_rejects(raw: str, code: str) -> None:
    guard = UrlGuard(resolver=FakeResolver({"ic.siten.com": ["10.0.0.7"]}))
    with pytest.raises(ChallengeError) as exc:
        await normalized_origin(raw, guard)
    assert exc.value.code == code


def test_token_is_unpredictable_and_record_uses_subname() -> None:
    tokens = {new_token() for _ in range(200)}
    assert len(tokens) == 200
    assert all(t.startswith("lc_verify_") and len(t) >= len("lc_verify_") + 32 for t in tokens)
    v = new_verification(SITE, "siten.com", 24)
    record = dns_record(v)
    assert record.host == RECORD and record.type == "TXT"
    assert record.value == f"launchcheck-verify={v.token}"
    # Doğrulama için 24 saat (sahiplik süresi 168 saat ayrı bir ayar)
    assert timedelta(hours=23) < v.expires_at - v.created_at <= timedelta(hours=24)


# --- doğrulama


async def test_correct_txt_verifies() -> None:
    v = new_verification(SITE, "siten.com", 24)
    dns = FakeDns({RECORD: ["v=spf1 -all", f'"launchcheck-verify={v.token}"']})
    assert await verify(v, dns) is None
    assert v.status == OwnershipStatus.VERIFIED and v.verified_at is not None
    assert dns.queries == [(RECORD, "TXT")]


@pytest.mark.parametrize(
    ("records", "error"),
    [
        (["launchcheck-verify=lc_verify_baskasinin"], TOKEN_MISMATCH),
        (["v=spf1 -all"], TXT_NOT_FOUND),
        ([], TXT_NOT_FOUND),
        (None, TXT_NOT_FOUND),  # NXDOMAIN
        ("error", DNS_TIMEOUT),
    ],
)
async def test_wrong_or_missing_token_rejected(records: object, error: str) -> None:
    v = new_verification(SITE, "siten.com", 24)
    assert await verify(v, FakeDns({RECORD: records})) == error  # type: ignore[dict-item]
    assert v.status == OwnershipStatus.PENDING and v.verified_at is None


async def test_expired_verification_rejected_even_with_correct_txt() -> None:
    v = new_verification(SITE, "siten.com", 24)
    v.expires_at = utcnow() - timedelta(minutes=1)
    dns = FakeDns({RECORD: [f"launchcheck-verify={v.token}"]})
    assert await verify(v, dns) == EXPIRED
    assert v.status == OwnershipStatus.EXPIRED
    assert dns.queries == []  # süresi dolmuşsa DNS'e bile gidilmez


# --- tarama başında yeniden doğrulama


async def test_reverify_ok_is_audited_as_dns() -> None:
    v = verified()
    calls: list[tuple[str, int]] = []

    async def audit(name: str, status: int, duration_ms: int) -> None:
        calls.append((name, status))

    dns = FakeDns({RECORD: [f"launchcheck-verify={v.token}"]})  # type: ignore[attr-defined]
    assert await reverify(v, dns, TTL_H, audit) is None  # type: ignore[arg-type]
    assert calls == [(RECORD, 200)]


@pytest.mark.parametrize(
    ("records", "reason"),
    [
        (None, AbortReason.OWNERSHIP_REVOKED),  # TXT kaldırıldı / alan adı el değiştirdi
        (["launchcheck-verify=lc_verify_yeni_sahip"], AbortReason.OWNERSHIP_REVOKED),
        ("error", AbortReason.OWNERSHIP_UNCONFIRMED),
    ],
)
async def test_reverify_stops_when_txt_removed_or_changed(records: object, reason: str) -> None:
    v = verified()
    assert await reverify(v, FakeDns({RECORD: records}), TTL_H) == reason  # type: ignore[arg-type, dict-item]


async def test_reverify_stops_after_ownership_ttl() -> None:
    v = verified(age_h=TTL_H + 1)
    dns = FakeDns({RECORD: [f"launchcheck-verify={v.token}"]})  # type: ignore[attr-defined]
    assert not is_ownership_valid(v, TTL_H)  # type: ignore[arg-type]
    assert await reverify(v, dns, TTL_H) == AbortReason.OWNERSHIP_EXPIRED  # type: ignore[arg-type]
    assert await reverify(None, dns, TTL_H) == AbortReason.OWNERSHIP_REVOKED


# --- kapsam kilidi


@pytest.mark.parametrize(
    "url",
    [
        "https://siten.com/",
        "https://SITEN.com/a?b=1",
        "https://siten.com.:443/x",  # sondaki nokta, varsayılan port açıkça
    ],
)
def test_in_scope(url: str) -> None:
    assert Scope([SITE]).is_in_scope(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://evil-siten.com/",  # sonek benzerliği
        "https://siten.com.evil.io/",
        "https://notsiten.com/",
        "https://api.siten.com/",  # doğrulanmamış alt alan adı
        "http://siten.com/",  # farklı şema
        "https://siten.com:8443/",  # farklı port
        "https://siten.com@evil.io/",  # kullanıcı bilgisi hilesi
        "https://evil.io/siten.com",
        "https://evil.io?siten.com",
        "//siten.com/",  # şemasız
        "javascript:alert(1)",
        "",
    ],
)
def test_out_of_scope(url: str) -> None:
    assert not Scope([SITE]).is_in_scope(url)


def test_explicitly_verified_subdomain_is_in_scope() -> None:
    scope = Scope([SITE, "https://api.siten.com"])
    assert scope.is_in_scope("https://api.siten.com/v1")
    assert not scope.is_in_scope("https://admin.siten.com/")


def test_idn_host_compared_in_punycode() -> None:
    scope = Scope(["https://xn--cfa.com"])  # ı.com
    assert scope.is_in_scope("https://ı.com/")
    assert parse_origin("https://ı.com") == parse_origin("https://xn--cfa.com")


def test_proxy_layer_compares_host_and_port() -> None:
    scope = Scope([SITE])
    assert scope.allows_host_port("siten.com", 443)
    assert scope.allows_host_port("SITEN.com.", 443)
    assert not scope.allows_host_port("siten.com", 80)
    assert not scope.allows_host_port("evil-siten.com", 443)


@pytest.mark.parametrize(
    "url",
    [
        "https://evil-siten.com/",
        "https://api.siten.com/",
        "https://siten.com@evil.io/",
        "https://evil.io\\@siten.com/",  # ayrıştırıcı farkı denemesi
        "http://169.254.169.254/latest/meta-data/",
    ],
)
async def test_out_of_scope_request_is_never_sent(url: str) -> None:
    client, recorder, audit = make_client()
    with pytest.raises(OutOfScopeError):
        await client.get(url)
    assert recorder.requests == []  # ağ isteği yok
    assert audit.entries == []
    assert client.budget.requests == 0


async def test_redirect_to_out_of_scope_is_not_followed() -> None:
    def handler(request: object) -> object:
        import httpx

        return httpx.Response(302, headers={"Location": "https://evil.io/"})

    client, recorder, _ = make_client(handler)  # type: ignore[arg-type]
    response = await client.get(f"{SITE}/login")
    assert response.status == 302
    assert [str(r.url) for r in recorder.requests] == [f"{SITE}/login"]
    with pytest.raises(OutOfScopeError):
        await client.get(response.headers["location"])
    assert len(recorder.requests) == 1


def test_network_hash_groups_a_connection() -> None:
    salt = "tuz"
    assert network_hash("203.0.113.9", salt) == network_hash("203.0.113.9", salt)
    assert network_hash("203.0.113.9", salt) != network_hash("203.0.113.10", salt)
    # IPv6: aynı /64 içinde adres değişse de aynı ağ
    assert network_hash("2001:db8:1:2::1", salt) == network_hash("2001:db8:1:2:abcd::9", salt)
    assert network_hash("2001:db8:1:2::1", salt) != network_hash("2001:db8:1:3::1", salt)
    assert network_hash("::ffff:203.0.113.9", salt) == network_hash("203.0.113.9", salt)
    # Ham IP değil, tuzlu özet; onay kaydındaki IP özetiyle eşleşmez
    value = network_hash("203.0.113.9", salt)
    assert value is not None and "203.0.113.9" not in value
    assert value != hash_ip("203.0.113.9", salt)
    assert network_hash("203.0.113.9", "") is None
    assert network_hash("unknown", salt) is None

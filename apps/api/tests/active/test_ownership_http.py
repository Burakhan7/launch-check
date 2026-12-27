"""Sahiplik kanıtı: dosya ve meta etiketi (karar 2026-12-27), DNS ile birlikte doğrulama."""

from datetime import timedelta

import pytest

from launchcheck.active.errors import AbortReason
from launchcheck.active.ownership.challenge import (
    dns_available,
    http_file,
    meta_tag,
    new_verification,
)
from launchcheck.active.ownership.http_proof import (
    FILE_MISMATCH,
    FILE_NOT_FOUND,
    FILE_PATH,
    META_MISMATCH,
    META_NOT_FOUND,
    METHOD_DNS,
    METHOD_FILE,
    METHOD_META,
    REDIRECTED_OFFSITE,
    UNREACHABLE,
    ProofGet,
    check_file,
    check_http,
    check_meta,
    head_meta_values,
)
from launchcheck.active.ownership.verify import TXT_NOT_FOUND, reverify, verify
from launchcheck.db.models import OwnershipStatus, utcnow
from tests.active.helpers import SITE, FakeDns

TOKEN = "lc_verify_ornek_token"
SHARED = "https://benim-app.lovable.app"
RECORD = "_launchcheck.siten.com"

Route = tuple[int, str, str | None] | Exception


def fake_get(routes: dict[str, Route]) -> tuple[ProofGet, list[str]]:
    calls: list[str] = []

    async def get(url: str) -> tuple[int, str, str | None]:
        calls.append(url)
        value = routes.get(url, (404, "Not Found", None))
        if isinstance(value, Exception):
            raise value
        return value

    return get, calls


def head(token: str = TOKEN) -> str:
    return (
        "<!doctype html><html><head><title>Uygulama</title>"
        f'<meta name="launchcheck-verification" content="{token}"></head><body></body></html>'
    )


# --- dosya


@pytest.mark.parametrize(
    ("route", "expected"),
    [
        ((200, TOKEN + "\n", None), None),
        ((200, "  " + TOKEN + "  ", None), None),
        ((200, "lc_verify_baska", None), FILE_MISMATCH),
        ((404, "Not Found", None), FILE_NOT_FOUND),
        ((200, "<!doctype html><html><body>SPA</body></html>", None), FILE_NOT_FOUND),
        ((200, "x" * 600, None), FILE_NOT_FOUND),
        ((302, "", "https://baska-site.com/launchcheck.txt"), REDIRECTED_OFFSITE),
        ((302, "", "http://siten.com" + FILE_PATH), REDIRECTED_OFFSITE),  # şema değişti
        (ConnectionError("yok"), UNREACHABLE),
    ],
)
async def test_check_file(route: Route, expected: str | None) -> None:
    get, _ = fake_get({SITE + FILE_PATH: route})
    assert await check_file(get, SITE, TOKEN) == expected


async def test_file_follows_same_origin_redirects_up_to_three() -> None:
    target = SITE + FILE_PATH + "?v=2"
    get, calls = fake_get(
        {SITE + FILE_PATH: (301, "", FILE_PATH + "?v=2"), target: (200, TOKEN, None)}
    )
    assert await check_file(get, SITE, TOKEN) is None
    assert calls == [SITE + FILE_PATH, target]
    loop, calls = fake_get({SITE + FILE_PATH: (302, "", FILE_PATH)})
    assert await check_file(loop, SITE, TOKEN) == UNREACHABLE
    assert len(calls) == 4


# --- meta etiketi


def test_head_meta_values_reads_only_head() -> None:
    assert head_meta_values(head()) == [TOKEN]
    # <head> etiketi yazılmamış olabilir (HTML'de isteğe bağlı); büyük/küçük harf önemsiz
    implicit = f'<meta charset="utf-8"><META NAME="LaunchCheck-Verification" CONTENT=" {TOKEN} "/>'
    assert head_meta_values(implicit) == [TOKEN]
    in_body = f'<html><head></head><body><meta name="launchcheck-verification" content="{TOKEN}">'
    assert head_meta_values(in_body) == []
    # JavaScript'in sonradan ekleyeceği etiket ham HTML'de etiket değildir
    in_script = (
        "<html><head><script>document.head.innerHTML += "
        f'\'<meta name="launchcheck-verification" content="{TOKEN}">\'</script></head>'
    )
    assert head_meta_values(in_script) == []


@pytest.mark.parametrize(
    ("route", "expected"),
    [
        ((200, head(), None), None),
        ((200, head("lc_verify_baska"), None), META_MISMATCH),
        ((200, "<html><head></head><body></body></html>", None), META_NOT_FOUND),
        ((500, head(), None), META_NOT_FOUND),
        ((301, "", "https://www.baska.com/"), REDIRECTED_OFFSITE),
    ],
)
async def test_check_meta(route: Route, expected: str | None) -> None:
    get, _ = fake_get({SITE + "/": route})
    assert await check_meta(get, SITE, TOKEN) == expected


async def test_mismatch_reports_what_the_site_shows() -> None:
    found: dict[str, str] = {}
    get, _ = fake_get(
        {SITE + FILE_PATH: (200, "lc_verify_eski\n", None), SITE + "/": (200, head("x"), None)}
    )
    assert await check_http(get, SITE, TOKEN, found) == (
        None,
        {METHOD_FILE: FILE_MISMATCH, METHOD_META: META_MISMATCH},
    )
    assert found == {METHOD_FILE: "lc_verify_eski", METHOD_META: "x"}


async def test_check_http_tries_file_then_meta() -> None:
    get, calls = fake_get({SITE + "/": (200, head(), None)})
    assert await check_http(get, SITE, TOKEN) == (METHOD_META, {METHOD_FILE: FILE_NOT_FOUND})
    assert calls == [SITE + FILE_PATH, SITE + "/"]


# --- talimatlar


def test_instructions_use_the_same_token() -> None:
    v = new_verification(SHARED, "benim-app.lovable.app", 24)
    assert http_file(v).url == SHARED + FILE_PATH and http_file(v).content == v.token
    tag = meta_tag(v)
    assert tag.html == f'<meta name="launchcheck-verification" content="{v.token}">'
    assert not dns_available(SHARED) and dns_available(SITE)


# --- doğrulama


async def test_verify_by_file_records_method_and_skips_dns() -> None:
    v = new_verification(SITE, "siten.com", 24)
    get, _ = fake_get({SITE + FILE_PATH: (200, v.token, None)})
    dns = FakeDns()
    assert await verify(v, dns, get) is None
    assert v.status == OwnershipStatus.VERIFIED and v.method == METHOD_FILE
    assert dns.queries == []
    # Dosyayla kanıtlanan sahiplik alt alan adlarını kapsamaz
    assert v.subdomain_root == ""


async def test_verify_by_meta() -> None:
    v = new_verification(SITE, "siten.com", 24)
    get, _ = fake_get({SITE + "/": (200, head(v.token), None)})
    assert await verify(v, FakeDns(), get) is None
    assert v.method == METHOD_META and v.subdomain_root == ""


async def test_verify_falls_back_to_dns_and_reports_every_method() -> None:
    v = new_verification(SITE, "siten.com", 24)
    get, _ = fake_get({})
    details: dict[str, str] = {}
    assert await verify(v, FakeDns(), get, details) == TXT_NOT_FOUND
    assert details == {
        METHOD_FILE: FILE_NOT_FOUND,
        METHOD_META: META_NOT_FOUND,
        METHOD_DNS: TXT_NOT_FOUND,
    }
    assert v.status == OwnershipStatus.PENDING
    dns = FakeDns({RECORD: [f"launchcheck-verify={v.token}"]})
    assert await verify(v, dns, get) is None
    assert v.method == METHOD_DNS and v.subdomain_root == "siten.com"


async def test_verify_prefers_specific_error() -> None:
    v = new_verification(SITE, "siten.com", 24)
    get, _ = fake_get({SITE + FILE_PATH: (200, "lc_verify_eski", None)})
    assert await verify(v, FakeDns(), get) == FILE_MISMATCH


async def test_shared_hosting_never_asks_dns() -> None:
    v = new_verification(SHARED, "benim-app.lovable.app", 24)
    dns = FakeDns({"_launchcheck.benim-app.lovable.app": [f"launchcheck-verify={v.token}"]})
    get, _ = fake_get({})
    details: dict[str, str] = {}
    assert await verify(v, dns, get, details) == FILE_NOT_FOUND
    assert dns.queries == [] and METHOD_DNS not in details
    get, _ = fake_get({SHARED + FILE_PATH: (200, v.token, None)})
    assert await verify(v, dns, get) is None and v.method == METHOD_FILE


# --- yeniden doğrulama


def verified_http(method: str) -> object:
    v = new_verification(SITE, "siten.com", 24)
    v.status = OwnershipStatus.VERIFIED
    v.verified_at = utcnow() - timedelta(hours=1)
    v.method = method
    return v


@pytest.mark.parametrize(
    ("route", "reason"),
    [
        ("token", None),
        ((404, "Not Found", None), AbortReason.OWNERSHIP_REVOKED),
        ((200, "lc_verify_yeni_sahip", None), AbortReason.OWNERSHIP_REVOKED),
        (ConnectionError("yok"), AbortReason.OWNERSHIP_UNCONFIRMED),
    ],
)
async def test_reverify_uses_the_method_that_verified(route: object, reason: object) -> None:
    v = verified_http(METHOD_FILE)
    value = (200, v.token, None) if route == "token" else route  # type: ignore[attr-defined]
    get, _ = fake_get({SITE + FILE_PATH: value})  # type: ignore[dict-item]
    dns = FakeDns({RECORD: [f"launchcheck-verify={v.token}"]})  # type: ignore[attr-defined]
    assert await reverify(v, dns, 168, http_get=get) == reason  # type: ignore[arg-type]
    assert dns.queries == []


async def test_reverify_http_method_without_getter_is_unconfirmed() -> None:
    v = verified_http(METHOD_META)
    assert await reverify(v, FakeDns(), 168) == AbortReason.OWNERSHIP_UNCONFIRMED  # type: ignore[arg-type]

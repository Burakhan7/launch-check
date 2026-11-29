"""A1.5 rate-limit (§8, düzeltme 6): sahte kimlik, deneme tavanları, SMS hiç denenmez."""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from launchcheck.active.context import ActiveContext
from launchcheck.active.discovery import Discovery
from launchcheck.active.errors import MutationError
from launchcheck.active.model import ActiveCheck
from launchcheck.active.mutation.guard import MemoryMutationLog, MutationGuard
from launchcheck.active.mutation.probe import ProbeRequest, ProbeSpec
from launchcheck.active.packs.generic.ratelimit import RatelimitLogin, RatelimitOtpReset
from launchcheck.active.results import NotApplicable, Skipped
from launchcheck.checks.base import Finding
from launchcheck.config import get_settings
from launchcheck.deep.events import MemoryEventSink
from tests.active.helpers import SCAN_ID, SITE, make_client

Handler = Callable[[httpx.Request], httpx.Response]
SPA = "<!doctype html><html><body><div id=root></div></body></html>"


def build(
    handler: Handler, endpoints: tuple[str, ...] = (), dry_run: bool = False
) -> tuple[ActiveContext, Any]:
    client, recorder, _ = make_client(handler)
    ctx = ActiveContext(
        scan_id=SCAN_ID,
        scope=client.scope,
        level="A",
        fingerprint={},
        client=client,
        mutations=MutationGuard(
            client, MemoryMutationLog(), SCAN_ID, allowed_kinds=frozenset(), dry_run=dry_run
        ),
        events=MemoryEventSink(),
        discovery=Discovery(endpoints=[SITE + e for e in endpoints]),
    )
    return ctx, recorder


async def run(
    check: type[ActiveCheck], handler: Handler, endpoints: tuple[str, ...] = ()
) -> tuple[list[Finding], ActiveContext, list[httpx.Request]]:
    ctx, recorder = build(handler, endpoints)
    ctx.current_check = check.id
    findings = await check().run(ctx)
    for request in recorder.requests:
        body = request.content.decode()
        if request.method == "POST":
            emails = [v for v in json.loads(body).values() if "@" in str(v)]
            assert emails and all(e.endswith("@test.invalid") for e in emails)
            assert "phone" not in body
    return findings, ctx, recorder.requests


def posts(requests: list[httpx.Request], path: str) -> int:
    return sum(r.method == "POST" and r.url.path == path for r in requests)


# --- guard prob kuralları


def spec(url: str, body: Callable[[Any], Any], purpose: str = "auth_attempt") -> ProbeSpec:
    return ProbeSpec("t", purpose, lambda who: ProbeRequest(url, json=body(who)))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "body",
    [
        lambda who: {"email": "gercek.kisi@gmail.com", "password": "x"},  # sahte kimlik yok
        lambda who: {"email": who.email, "cc": "patron@sirket.com"},  # ek gerçek e-posta
        lambda who: {"email": who.email, "phone": "+90 532 111 22 33"},  # telefon → SMS riski
    ],
)
async def test_probe_rejects_unsafe_bodies(body: Callable[[Any], Any]) -> None:
    ctx, recorder = build(lambda r: httpx.Response(401))
    with pytest.raises(MutationError):
        await ctx.mutations.probe(spec(f"{SITE}/api/login", body))
    assert recorder.requests == []


@pytest.mark.parametrize(("purpose", "limit"), [("otp_request", 5), ("auth_attempt", 20)])
async def test_probe_caps_per_purpose(purpose: str, limit: int) -> None:
    ctx, recorder = build(lambda r: httpx.Response(200, json={"ok": True}))
    probe = spec(f"{SITE}/api/x", lambda who: {"email": who.email}, purpose)
    for _ in range(limit):
        await ctx.mutations.probe(probe)
    with pytest.raises(MutationError):
        await ctx.mutations.probe(probe)
    assert len(recorder.requests) == limit


async def test_probe_dry_run_and_scope() -> None:
    ctx, recorder = build(lambda r: httpx.Response(401), dry_run=True)
    response, who = await ctx.mutations.probe(
        spec(f"{SITE}/api/login", lambda w: {"email": w.email})
    )
    assert response is None and who.email.endswith("@test.invalid") and recorder.requests == []
    with pytest.raises(MutationError):
        await ctx.mutations.probe(spec("https://evil.io/login", lambda w: {"email": w.email}))


# --- login


def login_api(
    status: int = 401, limit_after: int | None = None, path: str = "/api/auth/login", **headers: str
) -> Handler:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method != "POST" or request.url.path != path:
            return httpx.Response(404)
        calls["n"] += 1
        if limit_after is not None and calls["n"] > limit_after:
            return httpx.Response(429, json={"error": "too many"})
        return httpx.Response(status, json={"error": "invalid credentials"}, headers=headers)

    return handler


@pytest.mark.parametrize(
    ("handler", "endpoints", "path"),
    [
        (login_api(401), (), "/api/auth/login"),  # Express/NextAuth benzeri
        (login_api(422, path="/login"), (), "/login"),  # Laravel: doğrulama hatası JSON
        (
            login_api(400, path="/api/v1/auth/token"),
            ("/api/v1/auth/token",),
            "/api/v1/auth/token",
        ),  # Django REST token
    ],
)
async def test_login_without_limit(handler: Handler, endpoints: tuple[str, ...], path: str) -> None:
    findings, _, requests = await run(RatelimitLogin, handler, endpoints)
    (finding,) = findings
    assert finding.evidence["path"] == path and finding.evidence["attempts"] == 20
    assert posts(requests, path) == 20


@pytest.mark.parametrize(
    "handler",
    [
        login_api(401, limit_after=5),  # 429 ile sınır
        login_api(401, **{"RateLimit-Remaining": "4"}),  # RateLimit başlığı
        lambda r: (
            httpx.Response(400, json={"error": "Too many attempts, account temporarily locked"})
            if r.url.path == "/api/auth/login"
            else httpx.Response(404)
        ),
    ],
)
async def test_login_with_limit_is_safe(handler: Handler) -> None:
    findings, _, requests = await run(RatelimitLogin, handler)
    assert findings == []
    assert posts(requests, "/api/auth/login") <= 7  # sınır görülünce hemen durdu


async def test_login_spa_only_is_not_applicable() -> None:
    def spa(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=SPA, headers={"content-type": "text/html"})

    with pytest.raises(NotApplicable):
        await run(RatelimitLogin, spa)


# --- e-posta OTP / sıfırlama


def otp_api(path: str, status: int = 200, limit_after: int | None = None) -> Handler:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method != "POST" or request.url.path != path:
            return httpx.Response(404)
        calls["n"] += 1
        if limit_after is not None and calls["n"] > limit_after:
            return httpx.Response(429)
        return httpx.Response(status, json={"message": "Eğer kayıtlıysa e-posta gönderildi"})

    return handler


@pytest.mark.parametrize(
    ("path", "status", "endpoints"),
    [
        ("/api/auth/forgot-password", 200, ()),
        ("/api/password/reset", 202, ()),
        ("/api/auth/magic-link", 200, ("/api/auth/magic-link",)),
    ],
)
async def test_otp_without_limit_uses_cost_cap(
    path: str, status: int, endpoints: tuple[str, ...]
) -> None:
    findings, _, requests = await run(RatelimitOtpReset, otp_api(path, status), endpoints)
    (finding,) = findings
    assert finding.evidence["attempts"] == get_settings().phase3_ratelimit_cost_attempts == 5
    assert posts(requests, path) == 5  # para-duyarlı tavan aşılmadı


@pytest.mark.parametrize("limit_after", [1, 3])
async def test_otp_with_limit_is_safe(limit_after: int) -> None:
    findings, _, _ = await run(
        RatelimitOtpReset, otp_api("/api/auth/forgot-password", limit_after=limit_after)
    )
    assert findings == []


async def test_sms_endpoints_are_never_called() -> None:
    sms_path = "/api/auth/sms-otp"
    findings_ctx = None
    with pytest.raises(Skipped) as exc:
        findings_ctx = await run(RatelimitOtpReset, otp_api(sms_path), (sms_path,))
    assert exc.value.reason == "safety" and findings_ctx is None


async def test_sms_skipped_but_email_endpoint_tested() -> None:
    findings, ctx, requests = await run(
        RatelimitOtpReset,
        otp_api("/api/auth/forgot-password"),
        ("/api/auth/phone-verify",),
    )
    assert len(findings) == 1
    assert ctx.untested_parts[RatelimitOtpReset.id] == ["sms_otp"]
    assert posts(requests, "/api/auth/phone-verify") == 0

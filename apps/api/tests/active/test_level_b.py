"""B2.1: oturum kasası, oturumlu istemci ve orkestratörde Seviye B akışı (PHASE3-ASAMA2 §2-§5, §10).

Sahte oturumlar, sahte hedef; dış ağ yok. Kasa için gerçek AES-GCM (cryptography) kullanılır.
"""

import base64
import json
import os
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.auth.client import AuthedClient
from launchcheck.active.auth.vault import (
    REDACTED,
    AuthSession,
    Credential,
    SessionVault,
    VaultError,
    make_vault,
    parse_vault_key,
    redact,
    redaction_terms,
)
from launchcheck.active.context import ActiveContext
from launchcheck.active.engine.client import no_cookie_jar
from launchcheck.active.errors import OutOfScopeError
from launchcheck.active.results import SkipReason
from launchcheck.checks.shared.masking import mask_secret
from launchcheck.db.models import FindingRow, Scan
from tests.active.helpers import SITE, make_client
from tests.active.test_orchestrator import Harness, fake_check, get_one, seed
from tests.conftest import FakeRedis

SM = async_sessionmaker[AsyncSession]
SUPA = "https://abcdefghijklmnopqrst.supabase.co"
JWT_A = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyLWEtMTIzNDUifQ.c2lnbmF0dXJlLWEtZGVnZXJpLTEyMzQ1Njc4"
JWT_B = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyLWItNjc4OTAifQ.c2lnbmF0dXJlLWItZGVnZXJpLTk4NzY1NDMy"
COOKIE_A = "sess_9f8e7d6c5b4a39281706f5e4d3c2b1a0"
KEY = os.urandom(32)


def session(account: str, token: str = JWT_A, origin: str = SITE) -> AuthSession:
    return AuthSession(
        account,  # type: ignore[arg-type]
        (Credential("header", "Authorization", f"Bearer {token}", origin),),
    )


def vault(redis: FakeRedis | None = None, key: bytes = KEY) -> SessionVault:
    return SessionVault(redis or FakeRedis(), key, 1800)


# --- kasa


async def test_vault_roundtrip_is_encrypted_and_ttl_bound() -> None:
    redis = FakeRedis()
    v = vault(redis)
    sessions = {"a": session("a"), "b": session("b", JWT_B)}
    await v.put("scan-1", sessions)  # type: ignore[arg-type]
    stored = redis.values[SessionVault.key("scan-1")]
    for secret in (JWT_A, JWT_B, mask_secret(JWT_A), "Bearer", "Authorization"):
        assert secret not in stored  # Redis dökümü tek başına hiçbir şey vermez
    assert redis.ttls[SessionVault.key("scan-1")] == 1800
    assert await v.get("scan-1") == sessions


async def test_vault_is_bound_to_scan_and_master_key() -> None:
    redis = FakeRedis()
    await vault(redis).put("scan-1", {"a": session("a")})
    redis.values[SessionVault.key("scan-2")] = redis.values[SessionVault.key("scan-1")]
    with pytest.raises(VaultError):  # başka taramanın kasası açılamaz (AAD)
        await vault(redis).get("scan-2")
    with pytest.raises(VaultError):  # başka ana anahtarla açılamaz
        await vault(redis, os.urandom(32)).get("scan-1")


async def test_tampered_vault_fails_without_leaking() -> None:
    redis = FakeRedis()
    await vault(redis).put("scan-1", {"a": session("a")})
    envelope = json.loads(redis.values[SessionVault.key("scan-1")])
    envelope["ct"] = base64.b64encode(b"x" * 40).decode()
    redis.values[SessionVault.key("scan-1")] = json.dumps(envelope)
    with pytest.raises(VaultError) as info:
        await vault(redis).get("scan-1")
    assert JWT_A not in str(info.value) and info.value.__cause__ is None


async def test_vault_destroy_verifies_deletion() -> None:
    redis = FakeRedis()
    v = vault(redis)
    await v.put("scan-1", {"a": session("a")})
    assert await v.destroy("scan-1") is True
    assert redis.values == {} and await v.get("scan-1") == {}
    assert await vault(FakeRedis(fail=True)).destroy("scan-1") is False


def test_secrets_never_in_repr() -> None:
    text = repr(session("a")) + repr(Credential("cookie", "sb", COOKIE_A, SITE))
    assert JWT_A not in text and COOKIE_A not in text


@pytest.mark.parametrize("raw", ["", "kisa", base64.b64encode(b"x" * 16).decode(), "%%%"])
def test_vault_key_must_be_32_bytes_base64(raw: str) -> None:
    with pytest.raises(VaultError):
        parse_vault_key(raw)
    assert make_vault(FakeRedis(), raw, 1800) is None


def test_redact_removes_raw_and_masked_forms() -> None:
    sessions = {
        "a": session("a"),
        "b": AuthSession("b", (Credential("cookie", "sid", COOKIE_A, SITE),)),
    }
    terms = redaction_terms(sessions)  # type: ignore[arg-type]
    evidence = {
        "curl": f"curl -H 'Authorization: {mask_secret('Bearer ' + JWT_A)}'",
        "response": {"excerpt": f'{{"access_token":"{JWT_A}","masked":"{mask_secret(JWT_A)}"}}'},
        "list": [f"Cookie: sid={COOKIE_A}"],
        "count": 3,
    }
    cleaned = json.dumps(redact(evidence, terms))
    for leaked in (JWT_A, mask_secret(JWT_A), mask_secret("Bearer " + JWT_A), COOKIE_A):
        assert leaked not in cleaned
    assert REDACTED in cleaned and '"count": 3' in cleaned


def test_redact_ignores_short_values() -> None:
    short = {"a": AuthSession("a", (Credential("cookie", "x", "1", SITE),))}
    assert redact({"v": "a1b1"}, redaction_terms(short)) == {"v": "a1b1"}  # type: ignore[arg-type]


# --- oturumlu istemci: kapsam kilidi token'a da uygulanır


async def test_authed_client_sends_session_only_to_bound_origin() -> None:
    client, recorder, audit = make_client(origins=(SITE, SUPA))
    authed = AuthedClient(client, session("a"))
    await authed.get(f"{SITE}/api/me", headers={"Authorization": "Bearer sahte", "X-A": "1"})
    (request,) = recorder.requests
    assert request.headers["authorization"] == f"Bearer {JWT_A}"  # test oturumu ezemez
    assert request.headers["x-a"] == "1"
    with pytest.raises(OutOfScopeError):  # kapsam içi ama oturum oraya bağlı değil
        await authed.get(f"{SUPA}/rest/v1/notes")
    with pytest.raises(OutOfScopeError):  # kapsam dışı
        await authed.get("https://kurban.com/api/me")
    assert len(recorder.requests) == 1  # engellenenler hiç gönderilmedi (oturumsuz da değil)
    assert all(JWT_A not in e.url_template for e in audit.entries)


async def test_authed_client_cookie_session() -> None:
    client, recorder, _ = make_client()
    creds = (
        Credential("cookie", "sid", COOKIE_A, SITE),
        Credential("cookie", "csrf", "csrf-degeri-1234", SITE),
    )
    await AuthedClient(client, AuthSession("a", creds)).get(f"{SITE}/dashboard")
    assert recorder.requests[0].headers["cookie"] == f"sid={COOKIE_A}; csrf=csrf-degeri-1234"


async def test_set_cookie_never_leaks_into_later_requests() -> None:
    """Hedefin verdiği çerez (ör. yenilenmiş oturum) sonraki oturumsuz isteğe eklenmemeli."""
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("cookie"))
        return httpx.Response(200, headers={"set-cookie": "sid=yenilenmis-oturum; Path=/"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), cookies=no_cookie_jar()
    ) as http:
        await http.get(f"{SITE}/login")
        await http.get(f"{SITE}/public")
    assert seen == [None, None]


# --- orkestratör


def b_check(check_id: str, *, accounts: int = 1, body: Any = None) -> Any:
    async def default(ctx: ActiveContext) -> int:
        response = await ctx.authed("a").get(f"{SITE}/api/me")
        return response.status

    return fake_check(check_id, body or default, level="B", accounts=accounts)


async def seeded_vault(
    scan_id: Any, sessions: dict[str, AuthSession]
) -> tuple[SessionVault, FakeRedis]:
    redis = FakeRedis()
    v = vault(redis)
    await v.put(str(scan_id), sessions)  # type: ignore[arg-type]
    return v, redis


async def test_a_scan_has_no_b_tests_and_never_opens_vault(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker, level="A")
    v, redis = await seeded_vault(scan_id, {"a": session("a")})
    h = Harness(sessionmaker, token, vault=v)
    h.registry.register(fake_check("active.fake.public", get_one))
    h.registry.register(b_check("active.fake.private"))
    scan = await h.run(scan_id)
    results = scan.meta["phase3"]["results"]
    assert set(results) == {"active.fake.public"}
    assert all("authorization" not in r.headers for r in h.recorder.requests)
    assert redis.values == {}  # A taramasında da kasa her yolda imha edilir


async def test_b_scan_uses_session_redacts_and_destroys(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker, level="A+B")

    async def leaky(ctx: ActiveContext) -> str:
        response = await ctx.authed("a").get(f"{SITE}/api/me")
        return f"{response.status} token={JWT_A} masked={mask_secret(JWT_A)}"

    v, redis = await seeded_vault(scan_id, {"a": session("a"), "b": session("b", JWT_B)})
    h = Harness(sessionmaker, token, vault=v)
    h.registry.register(b_check("active.fake.leaky", body=leaky))
    scan = await h.run(scan_id)
    assert scan.meta["phase3"]["results"]["active.fake.leaky"]["status"] == "vulnerable"
    assert scan.meta["phase3"]["vault"] == "destroyed" and redis.values == {}
    authed = [r for r in h.recorder.requests if r.url.path == "/api/me"]
    assert authed[0].headers["authorization"] == f"Bearer {JWT_A}"
    async with sessionmaker() as s:
        (row,) = (await s.scalars(select(FindingRow))).all()
    stored = json.dumps(row.evidence) + json.dumps(scan.meta)
    for leaked in (JWT_A, mask_secret(JWT_A), JWT_B):
        assert leaked not in stored  # maskeli bile yok
    assert REDACTED in stored
    assert all(JWT_A not in e.url_template for e in h.audit.entries)


@pytest.mark.parametrize("failure", ["errors", "abort"])
async def test_vault_destroyed_on_error_and_abort(sessionmaker: SM, failure: str) -> None:
    scan_id, token = await seed(sessionmaker, level="A+B")
    v, redis = await seeded_vault(scan_id, {"a": session("a")})
    h = Harness(sessionmaker, token, vault=v, phase3_max_check_errors=1)

    async def boom(ctx: ActiveContext) -> None:
        if failure == "abort":
            from launchcheck.active.engine.killswitch import request_abort

            await request_abort(h.redis, str(scan_id))
            await ctx.authed("a").get(f"{SITE}/x")
        raise RuntimeError("test hatası")

    h.registry.register(b_check("active.fake.boom", body=boom))
    scan = await h.run(scan_id)
    assert scan.meta["phase3"]["vault"] == "destroyed"
    assert redis.values == {}


async def test_user_skipped_b_completes_a(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker, level="A+B", options={"b_skipped": True})
    v, redis = await seeded_vault(scan_id, {"a": session("a")})
    h = Harness(sessionmaker, token, vault=v)
    h.registry.register(fake_check("active.fake.public", get_one))
    h.registry.register(b_check("active.fake.private"))
    results = (await h.run(scan_id)).meta["phase3"]["results"]
    assert results["active.fake.public"]["status"] == "vulnerable"
    assert results["active.fake.private"]["reason"] == SkipReason.B_SKIPPED_BY_USER
    assert all(r.url.path != "/api/me" for r in h.recorder.requests)
    assert redis.values == {}


@pytest.mark.parametrize(
    ("sessions", "states", "one", "two"),
    [
        ({}, {}, SkipReason.SESSION_NOT_VERIFIED, SkipReason.SESSION_NOT_VERIFIED),
        (
            {"a": session("a"), "b": session("b", JWT_B)},
            {"a": "valid", "b": "invalid"},
            None,
            SkipReason.TWO_SESSIONS_REQUIRED,
        ),
        (  # kapsam dışı origin'e bağlı oturum hiç kullanılmaz
            {"a": session("a", origin="https://kurban.com")},
            {},
            SkipReason.SESSION_NOT_VERIFIED,
            SkipReason.SESSION_NOT_VERIFIED,
        ),
    ],
)
async def test_session_requirements(
    sessionmaker: SM,
    sessions: dict[str, AuthSession],
    states: dict[str, str],
    one: SkipReason | None,
    two: SkipReason,
) -> None:
    scan_id, token = await seed(sessionmaker, level="A+B", options={"sessions": states})
    v, _ = await seeded_vault(scan_id, sessions)
    h = Harness(sessionmaker, token, vault=v)
    h.registry.register(b_check("active.fake.single"))
    h.registry.register(b_check("active.fake.cross", accounts=2))
    results = (await h.run(scan_id)).meta["phase3"]["results"]
    assert results["active.fake.single"].get("reason") == (one.value if one else None)
    assert results["active.fake.cross"]["reason"] == two
    assert all(r.url.host != "kurban.com" for r in h.recorder.requests)


async def test_session_expiry_mid_scan_skips_rest_without_asking(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker, level="A+B")
    v, _ = await seeded_vault(scan_id, {"a": session("a")})
    h = Harness(sessionmaker, token, vault=v)

    async def dies(ctx: ActiveContext) -> None:
        await ctx.authed("a").get(f"{SITE}/api/me")
        ctx.session_expired("a")

    h.registry.register(b_check("active.fake.b1_dies", body=dies))
    h.registry.register(b_check("active.fake.b2_after"))
    h.registry.register(fake_check("active.fake.public", get_one))
    scan = await h.run(scan_id)
    results = scan.meta["phase3"]["results"]
    assert results["active.fake.b1_dies"]["reason"] == SkipReason.SESSION_EXPIRED
    assert results["active.fake.b2_after"]["reason"] == SkipReason.SESSION_EXPIRED
    assert results["active.fake.public"]["status"] == "vulnerable"  # A testleri sürer
    assert scan.status == "done"
    assert sum(r.url.path == "/api/me" for r in h.recorder.requests) == 1


async def test_without_vault_b_tests_are_not_verified(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker, level="A+B")
    h = Harness(sessionmaker, token)
    h.registry.register(b_check("active.fake.private"))
    scan: Scan = await h.run(scan_id)
    result = scan.meta["phase3"]["results"]["active.fake.private"]
    assert result["reason"] == SkipReason.SESSION_NOT_VERIFIED
    assert scan.meta["phase3"]["vault"] == "none"


# --- B2.3: tarama başında kimlik doğrulamalı keşif


async def test_auth_discovery_in_scan_detects_expired_session(sessionmaker: SM) -> None:
    scan_id, token = await seed(
        sessionmaker,
        level="A+B",
        options={"check_url": f"{SITE}/api/me", "sessions": {"a": "valid", "b": "valid"}},
    )

    def app(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("authorization", "")
        if request.url.path == "/":
            return httpx.Response(200, html='<script>fetch("/api/notes")</script>')
        if auth == f"Bearer {JWT_B}":
            return httpx.Response(401, json={"error": "jwt expired"})  # B kurulumdan sonra düştü
        if auth != f"Bearer {JWT_A}":
            return httpx.Response(401, json={})
        if request.url.path == "/api/me":
            return httpx.Response(200, json={"id": "user-a"})
        if request.url.path == "/api/notes":
            return httpx.Response(200, json=[{"id": 1, "user_id": "user-a-12345"}])
        if request.url.path == "/api/notes/1":
            return httpx.Response(200, json={"id": 1, "user_id": "user-a-12345"})
        return httpx.Response(404)

    v, _ = await seeded_vault(scan_id, {"a": session("a"), "b": session("b", JWT_B)})
    h = Harness(sessionmaker, token, handler=app, vault=v)
    seen: list[int] = []

    async def single(ctx: ActiveContext) -> None:
        seen.append(len(ctx.account_views["a"].resources))

    h.registry.register(b_check("active.fake.single", body=single))
    h.registry.register(b_check("active.fake.cross", accounts=2))
    scan = await h.run(scan_id)
    phase3 = scan.meta["phase3"]
    assert phase3["results"]["active.fake.cross"]["reason"] == SkipReason.SESSION_EXPIRED
    assert phase3["results"]["active.fake.single"]["status"] == "vulnerable"  # fake her zaman bulgu
    assert seen == [1]  # A'nın kendi kaydı bulundu
    accounts = phase3["discovery"]["accounts"]
    assert accounts["a"] == {
        "user_id_known": True,
        "plan_known": False,
        "endpoints": 1,
        "resources": 1,
    }
    assert accounts["b"] == {"state": "expired"}
    assert "user-a" not in json.dumps(phase3)  # kimlik/kayıt değerleri rapora girmez


# --- B2.6: A testlerinin giriş yapmış hâlde tekrarı


def rerun_check(check_id: str, rerun: bool = True) -> Any:
    """Uç listesindeki her adrese gider; 'SQL hatası' görürse bulgu (yol başına)."""

    async def body(ctx: ActiveContext) -> None:
        return None

    cls = fake_check(check_id, body)

    async def run(self: Any, ctx: ActiveContext) -> list[Any]:
        found = []
        for url in ctx.discovery.endpoints:
            response = await ctx.client.get(url)
            if "SQL hatası" in response.text():
                found.append(self.finding({"path": url.removeprefix(SITE), "param": "q"}))
        return found

    cls.run = run
    cls.authed_rerun = rerun
    return cls


def rerun_app(request: httpx.Request) -> httpx.Response:
    authed = request.headers.get("authorization") == f"Bearer {JWT_A}"
    path = request.url.path
    if path == "/":
        script = '<script>fetch("/api/public");fetch("/api/private")</script>'
        return httpx.Response(
            200, html=script if authed else '<script>fetch("/api/public")</script>'
        )
    if path == "/api/me":
        return httpx.Response(200, json={"id": "user-a"}) if authed else httpx.Response(401)
    if path == "/api/public":
        return httpx.Response(200, text="SQL hatası: syntax error")  # iki turda da görülür
    if path == "/api/private":
        return httpx.Response(200, text="SQL hatası" if authed else "giriş gerekli")
    return httpx.Response(404)


async def test_a_checks_rerun_with_session_add_only_new_findings(sessionmaker: SM) -> None:
    scan_id, token = await seed(
        sessionmaker,
        level="A+B",
        options={"check_url": f"{SITE}/api/me", "sessions": {"a": "valid"}},
    )
    v, _ = await seeded_vault(scan_id, {"a": session("a")})
    h = Harness(sessionmaker, token, handler=rerun_app, vault=v)
    h.registry.register(rerun_check("active.fake.sqlish"))
    h.registry.register(rerun_check("active.fake.not_rerun", rerun=False))
    scan = await h.run(scan_id)
    results = scan.meta["phase3"]["results"]
    assert results["active.fake.sqlish"]["findings"] == 2  # public (iki turda bir kez) + private
    assert results["active.fake.sqlish"]["authed_findings"] == 1
    assert results["active.fake.not_rerun"]["findings"] == 1  # tekrar koşmadı
    async with sessionmaker() as s:
        rows = (await s.scalars(select(FindingRow))).all()
    private = [r for r in rows if r.evidence.get("path") == "/api/private"]
    assert len(private) == 1 and private[0].evidence["as_account"] == "a"
    assert sum(r.evidence.get("path") == "/api/public" for r in rows) == 2  # her test bir kez
    authed_requests = [r for r in h.recorder.requests if "authorization" in r.headers]
    assert authed_requests and all(r.url.host == "siten.com" for r in authed_requests)


async def test_session_injecting_client_only_for_bound_origin() -> None:
    from launchcheck.active.auth.client import SessionInjectingClient

    client, recorder, _ = make_client(origins=(SITE, SUPA))
    wrapped = SessionInjectingClient(client, session("a"))
    await wrapped.get(f"{SITE}/x")
    await wrapped.get(f"{SUPA}/rest/v1/t")
    assert recorder.requests[0].headers["authorization"] == f"Bearer {JWT_A}"
    assert "authorization" not in recorder.requests[1].headers
    assert wrapped.scope is client.scope


def test_rerun_flag_only_on_non_writing_a_checks() -> None:
    from launchcheck.active.model import ActiveRegistry

    registry = ActiveRegistry()
    writer = fake_check("active.fake.writer", get_one, write_kind="api")
    writer.authed_rerun = True
    b_level = fake_check("active.fake.blevel", get_one, level="B")
    b_level.authed_rerun = True
    for cls in (writer, b_level):
        with pytest.raises(ValueError):
            registry.register(cls)

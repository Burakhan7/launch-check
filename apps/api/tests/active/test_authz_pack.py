"""B2.4: Seviye B okuma testleri — idor_read, paywall_bypass, session_not_invalidated,
jwt.tampered_identity (PHASE3-ASAMA2 §6). Her test: 3 farklı yapı + en az 2 yanlış pozitif.
Sahte hedef, sahte oturumlar; dış ağ yok. Testler yalnızca iki test hesabının kendi kayıtlarında."""

import base64
import json
import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from launchcheck.active.auth.discovery import AccountView, OwnedResource
from launchcheck.active.auth.vault import AuthSession, Credential
from launchcheck.active.context import ActiveContext, SessionState
from launchcheck.active.discovery import Discovery, SupabaseProject
from launchcheck.active.model import ActiveCheck
from launchcheck.active.mutation.guard import MemoryMutationLog, MutationGuard
from launchcheck.active.packs.authz import IdorRead, PaywallBypass, SessionNotInvalidated
from launchcheck.active.packs.jwt import TamperedIdentity, tampered_tokens
from launchcheck.active.results import CheckOutcomeSignal, NotApplicable
from launchcheck.checks.base import Finding, Severity
from launchcheck.deep.events import MemoryEventSink
from tests.active.helpers import SCAN_ID, SITE, Recorder, make_client

SUPA = "https://abcdefghijklmnopqrst.supabase.co"
ANON = "sb_publishable_herkese_acik_anahtar"


def b64(data: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")


def jwt(sub: str, exp: float | None = None, alg: str = "HS256") -> str:
    payload: dict[str, Any] = {"sub": sub}
    if exp is not None:
        payload["exp"] = int(exp)
    return f"{b64({'alg': alg})}.{b64(payload)}.gercek-imza"


TOKENS = {"a": jwt("user-a"), "b": jwt("user-b")}


def token_sub(request: httpx.Request) -> str | None:
    """Sunucunun gözünden: token'ı İMZA DOĞRULAMADAN okuyan (açık) davranış."""
    auth = request.headers.get("authorization", "")
    parts = auth.removeprefix("Bearer ").split(".")
    if len(parts) != 3:
        return None
    try:
        return str(json.loads(base64.urlsafe_b64decode(parts[1] + "==="))["sub"])
    except (ValueError, KeyError):
        return None


def verified_sub(request: httpx.Request) -> str | None:
    """İmzayı doğrulayan (güvenli) davranış: yalnızca bizim verdiğimiz token'lar."""
    auth = request.headers.get("authorization", "")
    return next((f"user-{a}" for a, t in TOKENS.items() if auth == f"Bearer {t}"), None)


def session(account: str, origin: str = SITE, token: str | None = None) -> AuthSession:
    value = f"Bearer {token or TOKENS[account]}"
    return AuthSession(account, (Credential("header", "Authorization", value, origin),))  # type: ignore[arg-type]


def make_ctx(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    sessions: dict[str, AuthSession] | None = None,
    views: dict[str, AccountView] | None = None,
    check_url: str | None = f"{SITE}/api/me",
    discovery: Discovery | None = None,
    supabase: list[SupabaseProject] | None = None,
    kinds: frozenset[str] = frozenset(),
    dry_run: bool = False,
) -> tuple[ActiveContext, Recorder]:
    client, recorder, _ = make_client(handler, origins=(SITE, SUPA), max_requests=200)
    guard = MutationGuard(
        client, MemoryMutationLog(), SCAN_ID, allowed_kinds=kinds, dry_run=dry_run
    )
    ctx = ActiveContext(
        scan_id=SCAN_ID,
        scope=client.scope,
        level="A+B",
        fingerprint={},
        client=client,
        mutations=guard,
        events=MemoryEventSink(),
        site_origin=SITE,
    )
    sessions = sessions if sessions is not None else {"a": session("a"), "b": session("b")}
    ctx.sessions = sessions  # type: ignore[assignment]
    ctx.session_state = {a: SessionState.VALID for a in sessions}  # type: ignore[misc]
    ctx.account_views = views or {}  # type: ignore[assignment]
    ctx.check_url = check_url
    ctx.discovery = discovery or Discovery()
    ctx.supabase = supabase or []
    ctx.write_kinds = kinds
    return ctx, recorder


async def run(check: type[ActiveCheck], ctx: ActiveContext) -> list[Finding] | str:
    try:
        return await check().run(ctx)
    except CheckOutcomeSignal as signal:
        return signal.status.value


# --- idor_read


def rest_resource(account: str, rid: str, base: str = f"{SITE}/api/notes") -> OwnedResource:
    return OwnedResource(
        "rest", base, f"{base}/{rid}", rid, "id", "user_id", ("body", "id", "user_id")
    )


def views_with(resources: dict[str, list[OwnedResource]]) -> dict[str, AccountView]:
    return {
        a: AccountView(a, user_id=f"user-{a}", resources=r)  # type: ignore[arg-type]
        for a, r in resources.items()
    }


def records_app(*, owner_check: bool, wrap: bool = False, ignore_id: bool = False) -> Any:
    rows = {"n-a": "user-a", "n-b": "user-b"}

    def app(request: httpx.Request) -> httpx.Response:
        who = verified_sub(request)
        rid = request.url.path.rsplit("/", 1)[1]
        if who is None:
            return httpx.Response(401)
        if ignore_id:  # API adresteki kimliği yok sayıp hep kendi kaydını döndürüyor
            rid = next(r for r, o in rows.items() if o == who)
        if rid not in rows or (owner_check and rows[rid] != who):
            return httpx.Response(404, json={"error": "yok"})
        row = {"id": rid, "user_id": rows[rid], "body": "gizli not"}
        return httpx.Response(200, json={"data": row} if wrap else row)

    return app


IDOR_VIEWS = {"a": [rest_resource("a", "n-a")], "b": [rest_resource("b", "n-b")]}


@pytest.mark.parametrize("wrap", [False, True])  # Express düz nesne, Next.js {data: {...}}
async def test_idor_read_rest(wrap: bool) -> None:
    ctx, _ = make_ctx(records_app(owner_check=False, wrap=wrap), views=views_with(IDOR_VIEWS))
    findings = await run(IdorRead, ctx)
    assert isinstance(findings, list) and len(findings) == 2  # A→B ve B→A
    evidence = findings[0].evidence
    assert evidence["reader"] == "a" and evidence["owner"] == "b"
    assert evidence["collection"] == "/api/notes"
    assert "gizli not" not in json.dumps(evidence)  # değer kanıta girmez


async def test_idor_read_supabase_rls_off() -> None:
    seen: list[str | None] = []

    def app(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("apikey"))
        rid = str(request.url).split("id=eq.", 1)[1].split("&", 1)[0]
        return httpx.Response(200, json=[{"id": rid, "user_id": "?"}])  # RLS kapalı: herkes görür

    base = f"{SUPA}/rest/v1/notes"
    resource = OwnedResource(
        "supabase",
        base,
        f"{base}?id=eq.s-b&select=*",
        "s-b",
        "id",
        "user_id",
        ("id",),
        (("apikey", ANON),),
    )
    ctx, _ = make_ctx(
        app,
        sessions={"a": session("a", SUPA), "b": session("b", SUPA)},
        views=views_with({"a": [], "b": [resource]}),
    )
    findings = await run(IdorRead, ctx)
    assert isinstance(findings, list) and len(findings) == 1
    assert seen == [ANON]


@pytest.mark.parametrize(
    "app",
    [
        records_app(owner_check=True),  # sahip kontrolü var: 404
        records_app(owner_check=False, ignore_id=True),  # kimliği yok sayıp kendi kaydını döndürür
        lambda r: httpx.Response(200, json=[]),  # Supabase RLS açık: boş liste
    ],
)
async def test_idor_read_false_positives(app: Any) -> None:
    ctx, _ = make_ctx(app, views=views_with(IDOR_VIEWS))
    assert await run(IdorRead, ctx) == []


async def test_idor_read_without_own_records_is_na() -> None:
    ctx, recorder = make_ctx(records_app(owner_check=False), views=views_with({"a": [], "b": []}))
    ctx.current_check = IdorRead.id
    assert await run(IdorRead, ctx) == "not_applicable"
    assert ctx.untested_parts[IdorRead.id] == ["no_owned_resources"]
    assert recorder.requests == []  # hiçbir kimlik tahmin edilmedi


# --- paywall_bypass


def paywall_app(response: httpx.Response) -> Any:
    return lambda request: response if verified_sub(request) else httpx.Response(401)


def free_view(endpoints: list[str], free: bool | None = True) -> dict[str, AccountView]:
    return {"a": AccountView("a", user_id="user-a", free_plan=free, endpoints=endpoints)}


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/premium/reports", [{"id": 1, "title": "Aylık rapor"}]),
        ("/api/export", {"data": {"csv": "a,b"}}),
        ("/api/pro/analytics", {"visits": 1200}),
    ],
)
async def test_paywall_bypass(path: str, body: Any) -> None:
    ctx, _ = make_ctx(
        paywall_app(httpx.Response(200, json=body)),
        sessions={"a": session("a")},
        views=free_view([f"{SITE}{path}", f"{SITE}/api/notes"]),
    )
    findings = await run(PaywallBypass, ctx)
    assert isinstance(findings, list) and len(findings) == 1
    assert findings[0].evidence["path"] == path


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(402, json={"error": "payment required"}),
        httpx.Response(200, json={"error": "Upgrade to Pro to use exports"}),
        httpx.Response(200, json={"hata": "Bu özellik için planını yükselt"}),
    ],
)
async def test_paywall_false_positives(response: httpx.Response) -> None:
    ctx, _ = make_ctx(
        paywall_app(response), sessions={"a": session("a")}, views=free_view([f"{SITE}/api/export"])
    )
    assert await run(PaywallBypass, ctx) == []


@pytest.mark.parametrize("free", [None, False])  # plan anlaşılamadı / hesap zaten ücretli
async def test_paywall_needs_clearly_free_account(free: bool | None) -> None:
    ctx, recorder = make_ctx(
        paywall_app(httpx.Response(200, json={"x": 1})),
        sessions={"a": session("a")},
        views=free_view([f"{SITE}/api/export"], free=free),
    )
    assert await run(PaywallBypass, ctx) == "not_applicable"
    assert recorder.requests == []


# --- session_not_invalidated


class LogoutApp:
    def __init__(self, *, invalidates: bool, logout_status: int = 200) -> None:
        self.invalidates = invalidates
        self.logout_status = logout_status
        self.revoked: set[str] = set()
        self.calls: list[tuple[str, str, bytes]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.method, request.url.path, request.content))
        auth = request.headers.get("authorization", "")
        if "logout" in request.url.path:
            if self.invalidates:
                self.revoked.add(auth)
            return httpx.Response(self.logout_status)
        if not verified_sub(request) or auth in self.revoked:
            return httpx.Response(401)
        return httpx.Response(200, json={"id": verified_sub(request)})


@pytest.mark.parametrize(
    ("discovery", "supabase", "origin"),
    [
        (Discovery(post_endpoints=[f"{SITE}/api/auth/logout"]), None, SITE),  # Express/Next
        (Discovery(endpoints=[f"{SITE}/logout"]), None, SITE),  # GET ile çıkış
        (Discovery(), [SupabaseProject("abcdefghijklmnopqrst", SUPA, anon_key=ANON)], SUPA),
    ],
)
async def test_session_still_valid_after_logout(
    discovery: Discovery, supabase: list[SupabaseProject] | None, origin: str
) -> None:
    app = LogoutApp(invalidates=False)
    check_url = f"{origin}/api/me" if origin == SITE else f"{SUPA}/auth/v1/user"
    ctx, _ = make_ctx(
        app,
        sessions={"a": session("a", origin), "b": session("b", origin)},
        check_url=check_url,
        discovery=discovery,
        supabase=supabase,
    )
    findings = await run(SessionNotInvalidated, ctx)
    assert isinstance(findings, list) and len(findings) == 1
    assert findings[0].severity == Severity.MEDIUM  # süresiz JWT
    logout = [c for c in app.calls if "logout" in c[1]]
    assert len(logout) == 1 and logout[0][2] == b""  # bir kez, gövdesiz
    assert ctx.session_state["b"] == SessionState.EXPIRED  # B kullanıldı, artık kapalı
    assert ctx.session_state["a"] == SessionState.VALID


async def test_short_lived_jwt_is_low() -> None:
    token = jwt("user-a", exp=time.time() + 600)
    TOKENS_SAVE = dict(TOKENS)
    TOKENS["a"] = token
    try:
        ctx, _ = make_ctx(
            LogoutApp(invalidates=False),
            sessions={"a": session("a")},
            discovery=Discovery(post_endpoints=[f"{SITE}/api/logout"]),
        )
        findings = await run(SessionNotInvalidated, ctx)
    finally:
        TOKENS.update(TOKENS_SAVE)
    assert isinstance(findings, list) and findings[0].severity == Severity.LOW
    assert 0 < findings[0].evidence["jwt_expires_in_s"] <= 600


@pytest.mark.parametrize(
    ("app", "discovery", "expected"),
    [
        (LogoutApp(invalidates=True), Discovery(post_endpoints=[f"{SITE}/api/logout"]), []),
        (
            LogoutApp(invalidates=False),
            Discovery(endpoints=[f"{SITE}/api/notes"]),
            "not_applicable",
        ),
        (
            LogoutApp(invalidates=False, logout_status=404),
            Discovery(post_endpoints=[f"{SITE}/api/logout"]),
            "not_applicable",
        ),
    ],
)
async def test_session_false_positives(app: LogoutApp, discovery: Discovery, expected: Any) -> None:
    ctx, _ = make_ctx(app, sessions={"a": session("a")}, discovery=discovery)
    assert await run(SessionNotInvalidated, ctx) == expected
    assert not any(c[0] == "POST" and "logout" not in c[1] for c in app.calls)


async def test_end_session_refuses_non_logout_paths() -> None:
    ctx, _ = make_ctx(LogoutApp(invalidates=False))
    from launchcheck.active.errors import MutationError

    with pytest.raises(MutationError):
        await ctx.mutations.end_session("POST", f"{SITE}/api/notes", {})
    with pytest.raises(MutationError):
        await ctx.mutations.end_session("DELETE", f"{SITE}/api/logout", {})


# --- jwt.tampered_identity


def identity_app(read: Callable[[httpx.Request], str | None]) -> Any:
    def app(request: httpx.Request) -> httpx.Response:
        who = read(request)
        return httpx.Response(200, json={"user": {"id": who}}) if who else httpx.Response(401)

    return app


def alg_none_only(request: httpx.Request) -> str | None:
    """Yalnızca alg=none'ı imzasız kabul eden sunucu (imzalıları doğrular)."""
    auth = request.headers.get("authorization", "").removeprefix("Bearer ")
    header = auth.split(".")[0]
    if json.loads(base64.urlsafe_b64decode(header + "===")).get("alg") == "none":
        return token_sub(request)
    return verified_sub(request)


ID_VIEWS = {
    "a": AccountView("a", user_id="user-a"),
    "b": AccountView("b", user_id="user-b"),
}


@pytest.mark.parametrize(
    ("read", "variant"),
    [(token_sub, "kept_signature"), (alg_none_only, "alg_none")],
)
async def test_tampered_identity_accepted(read: Any, variant: str) -> None:
    ctx, recorder = make_ctx(identity_app(read), views=ID_VIEWS)
    findings = await run(TamperedIdentity, ctx)
    assert isinstance(findings, list) and findings[0].evidence["variant"] == variant
    assert TOKENS["b"] not in json.dumps(findings[0].evidence)
    assert all(r.url.path == "/api/me" for r in recorder.requests)  # yalnızca doğrulama adresi


async def test_tampered_identity_claim_variants() -> None:
    """Kimlik `user_id` alanında olan token (Firebase/özel JWT benzeri) da değiştirilir."""
    token = f"{b64({'alg': 'RS256'})}.{b64({'user_id': 'user-a', 'sub': 'user-a'})}.imza"
    forged = dict(tampered_tokens(token, "user-b"))
    payload = json.loads(base64.urlsafe_b64decode(forged["kept_signature"].split(".")[1] + "==="))
    assert payload == {"user_id": "user-b", "sub": "user-b"}
    assert forged["alg_none"].endswith(".")


@pytest.mark.parametrize(
    "app",
    [
        identity_app(verified_sub),  # imzayı doğrulayan sunucu: 401
        lambda r: httpx.Response(200, json={"id": "user-a"}),  # Authorization'ı yok sayan (çerez)
    ],
)
async def test_tampered_identity_false_positives(app: Any) -> None:
    ctx, _ = make_ctx(app, views=ID_VIEWS)
    assert await run(TamperedIdentity, ctx) == []


async def test_tampered_identity_needs_jwt_and_identities() -> None:
    opaque = AuthSession("a", (Credential("cookie", "sid", "opak-oturum-1234", SITE),))
    ctx, _ = make_ctx(
        identity_app(token_sub), sessions={"a": opaque, "b": session("b")}, views=ID_VIEWS
    )
    assert await run(TamperedIdentity, ctx) == "not_applicable"
    ctx, _ = make_ctx(identity_app(token_sub), views={"a": AccountView("a"), "b": AccountView("b")})
    assert await run(TamperedIdentity, ctx) == "not_applicable"


def test_na_signal_type() -> None:
    assert issubclass(NotApplicable, CheckOutcomeSignal)

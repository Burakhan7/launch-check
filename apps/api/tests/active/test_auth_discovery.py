"""B2.3: kimlik doğrulamalı keşif ve iki hesap (PHASE3-ASAMA2 §4, §6.1).

Üç yapı: sahip alanı olmayan REST (Express), herkesin verisini dönen + sahip alanlı sarılı liste
(Next.js `{data: [...]}`), Supabase PostgREST. Yanlış pozitifler: iki hesabın da gördüğü kayıt,
gerçek müşteri kaydı, HTML uç, çıkış adresi (hiç çağrılmaz), tek hesapta sahipsiz liste.
"""

import base64
import json
from typing import Any

import httpx
import pytest

from launchcheck.active.auth.client import AuthedClient
from launchcheck.active.auth.discovery import (
    AccountDiscovery,
    AccountView,
    json_user_id,
    jwt_user_id,
    rows_of,
)
from launchcheck.active.auth.vault import AuthSession, Credential
from launchcheck.active.discovery import SupabaseProject
from launchcheck.config import get_settings
from tests.active.helpers import SITE, make_client

SUPA = "https://abcdefghijklmnopqrst.supabase.co"


def jwt(sub: str) -> str:
    def part(data: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")

    return f"{part({'alg': 'HS256'})}.{part({'sub': sub, 'role': 'authenticated'})}.imza-degeri"


TOKENS = {"a": jwt("user-a"), "b": jwt("user-b")}


def session(account: str, origin: str = SITE) -> AuthSession:
    return AuthSession(
        account,  # type: ignore[arg-type]
        (Credential("header", "Authorization", f"Bearer {TOKENS[account]}", origin),),
    )


def caller(request: httpx.Request) -> str | None:
    auth = request.headers.get("authorization", "")
    return next((a for a, t in TOKENS.items() if auth == f"Bearer {t}"), None)


def respond(data: Any, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=data)


class FakeApp:
    """Hesaba göre yanıt veren sahte uygulama. `seen` her isteği (yöntem, yol) kaydeder."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, str]] = []
        # Express: her hesap kendi notunu + herkesin gördüğü duyuruyu görür (sahip alanı yok)
        self.notes = {"a": [{"id": 11, "body": "A notu"}], "b": [{"id": 22, "body": "B notu"}]}
        self.public = {"id": 99, "body": "duyuru"}
        # Next.js: liste HERKESİN verisini döndürür (sahip alanı var); u-real gerçek müşteri
        self.orders = [
            {"id": "o-a", "userId": "user-a", "total": 5},
            {"id": "o-b", "userId": "user-b", "total": 7},
            {"id": "o-real", "userId": "u-real", "total": 9},
        ]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(
            (
                request.method,
                request.url.path + ("?" + request.url.query.decode() if request.url.query else ""),
            )
        )
        who = caller(request)
        path = request.url.path
        if request.url.host.endswith("supabase.co"):
            return self._supabase(request, who)
        if path == "/":
            return httpx.Response(
                200,
                html='<script>fetch("/api/notes");fetch("/api/orders");fetch("/api/me");fetch("/logout");fetch("/panel")</script>',
            )
        if who is None:
            return respond({"error": "unauthorized"}, 401)
        if path == "/api/me":
            return respond({"user": {"id": f"user-{who}", "email": f"{who}@siten.com"}})
        if path == "/api/notes":
            return respond([*self.notes[who], self.public])
        if path.startswith("/api/notes/"):
            nid = path.rsplit("/", 1)[1]
            row = next((n for n in [*self.notes[who], self.public] if str(n["id"]) == nid), None)
            return respond(row) if row else respond({"error": "yok"}, 404)
        if path == "/api/orders":
            return respond({"data": self.orders})
        if path.startswith("/api/orders/"):
            oid = path.rsplit("/", 1)[1]
            row = next((o for o in self.orders if o["id"] == oid), None)
            return respond({"data": row}) if row else respond({}, 404)
        if path == "/panel":
            return httpx.Response(200, html="<h1>Panel</h1>")
        if path == "/logout":
            raise AssertionError("çıkış adresi çağrılmamalı")
        return respond({}, 404)

    def _supabase(self, request: httpx.Request, who: str | None) -> httpx.Response:
        rows = [
            {"id": "s-a", "user_id": "user-a", "title": "A"},
            {"id": "s-b", "user_id": "user-b", "title": "B"},
        ]
        mine = [r for r in rows if r["user_id"] == f"user-{who}"]
        if "id=eq." in str(request.url):
            rid = str(request.url).split("id=eq.", 1)[1].split("&", 1)[0]
            return respond([r for r in mine if r["id"] == rid])
        return respond(mine)


def finder(
    app: FakeApp,
    accounts: tuple[str, ...] = ("a", "b"),
    *,
    origin: str = SITE,
    supabase: list[SupabaseProject] | None = None,
    endpoints: list[str] | None = None,
) -> AccountDiscovery:
    client, _, _ = make_client(app, origins=(SITE, SUPA), max_requests=500)
    sessions = {a: session(a, origin) for a in accounts}
    settings = get_settings()
    return AccountDiscovery(
        {a: AuthedClient(client, s) for a, s in sessions.items()},  # type: ignore[misc]
        sessions,  # type: ignore[arg-type]
        site_origin=SITE,
        check_url=f"{SITE}/api/me" if origin == SITE else f"{SUPA}/auth/v1/user",
        endpoints=endpoints or [],
        supabase=supabase or [],
        owner_fields=settings.phase3_owner_fields,
        unsafe_words=settings.phase3_auth_unsafe_path_words,
        max_endpoints=15,
        max_items=5,
        max_scripts=5,
    )


async def run(f: AccountDiscovery) -> dict[str, AccountView]:
    views = await f.run()
    await f.verify_items(views)
    return views  # type: ignore[return-value]


def owned(view: AccountView) -> list[tuple[str, str]]:
    return sorted((urlpath(r.collection), r.resource_id) for r in view.resources)


def urlpath(url: str) -> str:
    return httpx.URL(url).path


async def test_rest_and_wrapped_lists_pick_only_own_records() -> None:
    app = FakeApp()
    views = await run(finder(app))
    assert views["a"].user_id == "user-a" and views["b"].user_id == "user-b"
    assert owned(views["a"]) == [("/api/notes", "11"), ("/api/orders", "o-a")]
    assert owned(views["b"]) == [("/api/notes", "22"), ("/api/orders", "o-b")]
    every = [r.resource_id for v in views.values() for r in v.resources]
    assert "99" not in every  # iki hesabın da gördüğü duyuru: ortak, kullanılmaz
    assert "o-real" not in every  # gerçek müşteri kaydı asla
    assert ("GET", "/logout") not in app.seen  # oturumu öldürecek adres çağrılmadı
    notes = next(r for r in views["a"].resources if r.resource_id == "11")
    assert notes.item_url == f"{SITE}/api/notes/11" and notes.fields == ("body", "id")
    orders = next(r for r in views["a"].resources if r.resource_id == "o-a")
    assert orders.owner_field == "userId"


async def test_supabase_rows_by_owner_column() -> None:
    project = SupabaseProject(
        "abcdefghijklmnopqrst", SUPA, anon_key="sb_publishable_x", tables=["notes"]
    )
    views = await run(finder(FakeApp(), origin=SUPA, supabase=[project]))
    (resource,) = views["a"].resources
    assert resource.kind == "supabase" and resource.resource_id == "s-a"
    assert resource.item_url == f"{SUPA}/rest/v1/notes?id=eq.s-a&select=*"
    assert [r.resource_id for r in views["b"].resources] == ["s-b"]


async def test_single_account_uses_only_owner_matches_and_profile() -> None:
    """Tek hesapta sahipsiz liste karşılaştırılamaz: notlar seçilmez; sahip alanlı siparişler ve
    profil kaydı seçilir."""

    class Profiles(FakeApp):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/users" and caller(request):
                return respond([{"id": "user-a", "name": "A"}, {"id": "u-real", "name": "Gerçek"}])
            if request.url.path.startswith("/api/users/") and caller(request):
                uid = request.url.path.rsplit("/", 1)[1]
                return respond({"id": uid}) if uid == "user-a" else respond({}, 404)
            return super().__call__(request)

    app = Profiles()
    views = await run(finder(app, ("a",), endpoints=[f"{SITE}/api/users"]))
    assert owned(views["a"]) == [("/api/orders", "o-a"), ("/api/users", "user-a")]


async def test_html_and_unverifiable_items_are_dropped() -> None:
    class NoItems(FakeApp):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.url.path.startswith("/api/notes/"):
                return respond({}, 404)  # tekil adres yok: test edilemez
            return super().__call__(request)

    views = await run(finder(NoItems()))
    assert all(urlpath(r.collection) != "/api/notes" for r in views["a"].resources)
    assert f"{SITE}/panel" in views["a"].endpoints  # HTML uç: kayıt yok


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"user": {"id": 7}}, "7"),
        ({"id": "u-1", "email": "x"}, "u-1"),
        ({"data": {"uid": "u-2"}}, "u-2"),
        ({"ok": True}, None),
    ],
)
def test_json_user_id(data: Any, expected: str | None) -> None:
    assert json_user_id(data) == expected


def test_jwt_user_id_reads_without_verifying() -> None:
    assert jwt_user_id(session("a")) == "user-a"
    opaque = AuthSession("a", (Credential("cookie", "sid", "opak-oturum-degeri", SITE),))
    assert jwt_user_id(opaque) is None


@pytest.mark.parametrize(
    ("data", "count"),
    [
        ([{"id": 1}, {"id": 2}], 2),
        ({"items": [{"uuid": "x"}]}, 1),
        ([{"name": "kimliksiz"}], 0),
        ({"id": 1}, 0),  # tekil nesne liste değil
        ("metin", 0),
    ],
)
def test_rows_of(data: Any, count: int) -> None:
    assert len(rows_of(data)) == count


async def test_expired_session_detected_at_scan_start() -> None:
    class Expired(FakeApp):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/me" and caller(request) == "b":
                return respond({"error": "jwt expired"}, 401)
            return super().__call__(request)

    f = finder(Expired())
    assert await f.alive("a") is True
    assert await f.alive("b") is False

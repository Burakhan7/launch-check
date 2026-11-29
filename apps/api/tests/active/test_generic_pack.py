"""A1.2 jenerik paket (yazmayan testler): her test için en az 3 farklı yapıda pozitif + en az 2
yanlış-pozitif senaryosu (AGENTS.md §17a). Hepsi sahte site (MockTransport), dış ağ yok."""

import base64
import json
import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from launchcheck.active.context import ActiveContext
from launchcheck.active.discovery import Discovery
from launchcheck.active.model import ActiveCheck
from launchcheck.active.mutation.guard import MemoryMutationLog, MutationGuard
from launchcheck.active.packs.generic.errors_jwt import JwtWeaknesses, VerboseErrors
from launchcheck.active.packs.generic.exposure import (
    ApiUnauthData,
    DirListing,
    GraphqlIntrospection,
    IdorUnauthObjectRead,
    SensitivePaths,
)
from launchcheck.active.packs.generic.headers import (
    CorsReflectCredentials,
    HostHeaderInjection,
    RedirectOpen,
)
from launchcheck.active.results import NotApplicable
from launchcheck.checks.base import Finding, Severity
from launchcheck.deep.events import MemoryEventSink
from tests.active.helpers import SCAN_ID, SITE, make_client

Route = Callable[[httpx.Request], httpx.Response]
SPA_HTML = (
    "<!doctype html><html><body><div id=root></div><script src=/app.js></script></body></html>"
)


def site(routes: dict[str, Route | httpx.Response], fallback: Route | None = None) -> Route:
    def handler(request: httpx.Request) -> httpx.Response:
        route = routes.get(request.url.path)
        if route is None:
            return fallback(request) if fallback else httpx.Response(404, text="Not found")
        return route(request) if callable(route) else route

    return handler


def spa(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text=SPA_HTML, headers={"content-type": "text/html"})


def jresp(data: Any, status: int = 200, **headers: str) -> httpx.Response:
    return httpx.Response(status, json=data, headers=headers)


async def run(
    check: type[ActiveCheck],
    handler: Route,
    endpoints: tuple[str, ...] = (),
    graphql: tuple[str, ...] = (),
) -> tuple[list[Finding], ActiveContext, Any]:
    client, recorder, _ = make_client(handler)
    ctx = ActiveContext(
        scan_id=SCAN_ID,
        scope=client.scope,
        level="A",
        fingerprint={},
        client=client,
        mutations=MutationGuard(
            client, MemoryMutationLog(), SCAN_ID, allowed_kinds=frozenset(), dry_run=False
        ),
        events=MemoryEventSink(),
        discovery=Discovery(
            endpoints=[SITE + e for e in endpoints], graphql=[SITE + g for g in graphql]
        ),
    )
    ctx.current_check = check.id
    findings = await check().run(ctx)
    assert all(r.method in ("GET", "HEAD", "OPTIONS") for r in recorder.requests)  # yazma yok
    return findings, ctx, recorder


def values_absent(findings: list[Finding], *values: str) -> bool:
    dumped = json.dumps([f.evidence for f in findings], ensure_ascii=False)
    return not any(v in dumped for v in values)


# --- api_unauth_data


@pytest.mark.parametrize(
    ("path", "body", "fields"),
    [
        # Express: düz liste, e-posta + telefon (iki zayıf alan birlikte)
        (
            "/api/users",
            [{"id": 1, "email": "a@b.co", "phone": "+905321112233"}],
            ["email", "phone"],
        ),
        # Next.js API route: camelCase, güçlü alan (passwordHash)
        ("/api/members", {"data": [{"userEmail": "x@y.co", "passwordHash": "$2b$10$abc"}]}, None),
        # Laravel paginate: Türkçe alan adları (tc_kimlik güçlü)
        ("/api/v1/musteriler", {"current_page": 1, "data": [{"ad": "A", "tc_kimlik": "1"}]}, None),
    ],
)
async def test_api_unauth_data_positive(path: str, body: Any, fields: list[str] | None) -> None:
    findings, _, _ = await run(ApiUnauthData, site({path: jresp(body)}), (path,))
    (finding,) = findings
    (item,) = finding.evidence["endpoints"]
    assert item["path"] == path and item["records"] >= 1
    if fields:
        assert item["fields"] == fields
    assert values_absent(findings, "a@b.co", "+905321112233", "$2b$10$abc", "x@y.co")


@pytest.mark.parametrize(
    "handler",
    [
        # Herkese açık blog API'si: yazarın e-postası tek başına (tek zayıf alan) bulgu değil
        site(
            {
                "/api/posts": jresp(
                    [{"title": "Merhaba", "author": {"name": "A", "email": "a@b.co"}}]
                )
            }
        ),
        # SPA: her yola 200 + index.html
        site({}, fallback=spa),
        # Korumalı API: 401
        site({"/api/posts": jresp({"error": "unauthorized"}, 401)}),
        # Sağlık ucu
        site({"/api/posts": jresp({"status": "ok", "version": "1.2.0"})}),
    ],
)
async def test_api_unauth_data_false_positives(handler: Route) -> None:
    findings, _, _ = await run(ApiUnauthData, handler, ("/api/posts",))
    assert findings == []


async def test_api_unauth_data_not_applicable_without_endpoints() -> None:
    with pytest.raises(NotApplicable):
        await run(ApiUnauthData, site({}))


# --- idor_unauth_object_read

PERSON = {"email": "kisi@ornek.co", "address": "Sok. 1", "name": "K"}


@pytest.mark.parametrize(
    ("routes", "endpoint", "neighbor"),
    [
        # Express: sipariş numarası sıralı, komşusu da açık
        (
            {
                "/api/orders/7": jresp({"id": 7, **PERSON}),
                "/api/orders/6": jresp({"id": 6, **PERSON}),
            },
            "/api/orders/7",
            "/api/orders/6",
        ),
        # Django REST: liste korumalı (401) ama tekil kayıtlar açık
        (
            {
                "/api/users": jresp({"detail": "auth"}, 401),
                "/api/users/1": jresp({"id": 1, **PERSON}),
                "/api/users/2": jresp({"id": 2, **PERSON}),
            },
            "/api/users",
            "/api/users/2",
        ),
        # PHP fatura: id 1 → komşu 2, Türkçe alanlar
        (
            {
                "/fatura/1": jresp({"no": 1, "tckn": "1", "adres": "x"}),
                "/fatura/2": jresp({"no": 2, "tckn": "2", "adres": "y"}),
            },
            "/fatura/1",
            "/fatura/2",
        ),
    ],
)
async def test_idor_positive(routes: dict[str, Any], endpoint: str, neighbor: str) -> None:
    findings, _, recorder = await run(IdorUnauthObjectRead, site(routes), (endpoint,))
    (finding,) = findings
    assert finding.evidence["neighbor"] == neighbor
    assert values_absent(findings, "kisi@ornek.co", "Sok. 1")
    assert len(recorder.requests) <= 3  # tek komşu


@pytest.mark.parametrize(
    "routes",
    [
        # Herkese açık ürünler: hassas alan yok
        {
            "/api/products/3": jresp({"id": 3, "name": "Kalem", "price": 5}),
            "/api/products/2": jresp({"id": 2, "name": "Silgi", "price": 3}),
        },
        # Komşu ID her zaman aynı (kendi profilini döndüren /me benzeri uç)
        {
            "/api/products/3": jresp({"id": 0, **PERSON}),
            "/api/products/2": jresp({"id": 0, **PERSON}),
        },
        # Komşu korumalı
        {"/api/products/3": jresp({"id": 3, **PERSON}), "/api/products/2": jresp({}, 403)},
    ],
)
async def test_idor_false_positives(routes: dict[str, Any]) -> None:
    findings, _, _ = await run(IdorUnauthObjectRead, site(routes), ("/api/products/3",))
    assert findings == []


# --- paths_sensitive


@pytest.mark.parametrize(
    ("routes", "path", "severity"),
    [
        (
            {"/actuator/env": jresp({"activeProfiles": ["prod"], "propertySources": []})},
            "/actuator/env",
            Severity.HIGH,
        ),  # Spring Boot
        (
            {
                "/server-status": httpx.Response(
                    200, text="<h1>Apache Server Status for x</h1>Server uptime"
                )
            },
            "/server-status",
            Severity.MEDIUM,
        ),  # Apache
        (
            {"/telescope/requests": httpx.Response(200, text="<title>Laravel Telescope</title>")},
            "/telescope/requests",
            Severity.HIGH,
        ),  # Laravel
        (
            {
                "/actuator/heapdump": httpx.Response(
                    200, headers={"content-type": "application/octet-stream"}
                )
            },
            "/actuator/heapdump",
            Severity.HIGH,
        ),  # ikili döküm: HEAD ile, gövde indirilmez
    ],
)
async def test_sensitive_paths_positive(
    routes: dict[str, Any], path: str, severity: Severity
) -> None:
    findings, _, recorder = await run(SensitivePaths, site(routes))
    (finding,) = findings
    assert [p["path"] for p in finding.evidence["paths"]] == [path]
    assert finding.severity == severity
    if path.endswith("heapdump"):
        assert [r.method for r in recorder.requests if r.url.path == path] == ["HEAD"]


@pytest.mark.parametrize(
    "handler",
    [
        # SPA: her yola aynı sayfa (içinde "Horizon" kelimesi geçse bile taban çizgisiyle aynı)
        site({}, fallback=lambda r: httpx.Response(200, text=SPA_HTML + "<!-- Horizon -->")),
        # Yönetim paneli giriş ekranına yönlendiriyor (kimliksiz erişim yok)
        site(
            {
                p: httpx.Response(302, headers={"location": "/login"})
                for p in ("/console", "/phpmyadmin/")
            }
        ),
        # Hepsi 404/403
        site({"/actuator": jresp({}, 403)}),
    ],
)
async def test_sensitive_paths_false_positives(handler: Route) -> None:
    findings, _, _ = await run(SensitivePaths, handler)
    assert findings == []


# --- dir_listing


@pytest.mark.parametrize(
    ("folder", "body"),
    [
        ("/uploads/", '<html><head><title>Index of /uploads/</title></head><a href="../">../</a>'),
        ("/files/", '<?xml version="1.0"?><ListBucketResult xmlns="x"><Contents>'),
        ("/backup/", "<pre>[To Parent Directory]<br></pre>"),
    ],
)
async def test_dir_listing_positive(folder: str, body: str) -> None:
    findings, _, _ = await run(DirListing, site({folder: httpx.Response(200, text=body)}))
    (finding,) = findings
    assert folder in finding.evidence["dirs"]


@pytest.mark.parametrize(
    "handler",
    [
        site({}, fallback=spa),
        site(
            {"/static/": httpx.Response(200, text="<h2>Index of articles</h2><p>Blog dizini</p>")}
        ),
        site({"/uploads/": httpx.Response(403, text="<title>Index of /uploads/</title>")}),
    ],
)
async def test_dir_listing_false_positives(handler: Route) -> None:
    findings, _, _ = await run(DirListing, handler)
    assert findings == []


# --- graphql_introspection

SCHEMA = {"data": {"__schema": {"queryType": {"name": "Query"}, "types": [{"name": "User"}] * 7}}}


def gql(response: httpx.Response) -> Route:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "__schema" in request.url.params.get("query", "")
        return response

    return handler


@pytest.mark.parametrize(
    ("path", "discovered"),
    [("/graphql", ()), ("/v1/graphql", ()), ("/gql", ("/gql",))],  # Apollo, Hasura, özel yol
)
async def test_graphql_introspection_positive(path: str, discovered: tuple[str, ...]) -> None:
    findings, _, _ = await run(
        GraphqlIntrospection, site({path: gql(jresp(SCHEMA))}), graphql=discovered
    )
    (finding,) = findings
    assert finding.evidence["path"] == path and finding.evidence["type_count"] == 7
    assert values_absent(findings, '"User"')


async def test_graphql_introspection_disabled_is_safe() -> None:
    disabled = jresp({"errors": [{"message": "GraphQL introspection is not allowed"}]}, 400)
    findings, _, _ = await run(GraphqlIntrospection, site({"/graphql": disabled}))
    assert findings == []


async def test_graphql_absent_is_not_applicable() -> None:
    with pytest.raises(NotApplicable):
        await run(GraphqlIntrospection, site({}, fallback=spa))


async def test_graphql_post_only_is_noted_untested() -> None:
    findings, ctx, _ = await run(GraphqlIntrospection, site({"/graphql": httpx.Response(405)}))
    assert findings == [] and ctx.untested_parts[GraphqlIntrospection.id] == ["graphql_post"]


# --- cors_reflect_credentials


def reflect(creds: bool, only_preflight: bool = False) -> Route:
    def handler(request: httpx.Request) -> httpx.Response:
        origin = request.headers.get("origin", "")
        if only_preflight and request.method != "OPTIONS":
            return httpx.Response(200, text="ok")
        headers = {"access-control-allow-origin": origin}
        if creds:
            headers["access-control-allow-credentials"] = "true"
        return httpx.Response(204 if request.method == "OPTIONS" else 200, headers=headers)

    return handler


@pytest.mark.parametrize(
    "handler",
    [
        reflect(True),  # Express cors({origin: true, credentials: true})
        reflect(True, only_preflight=True),  # yalnızca preflight'ta yansıtan çerçeve
        # Sadece "null" origin'e izin veren yanlış yapılandırma
        lambda r: httpx.Response(
            200,
            headers={
                "access-control-allow-origin": "null",
                "access-control-allow-credentials": "true",
            }
            if r.headers.get("origin") == "null"
            else {},
        ),
    ],
)
async def test_cors_positive(handler: Route) -> None:
    findings, _, _ = await run(CorsReflectCredentials, handler)
    (finding,) = findings
    assert finding.evidence["path"] == "/"
    assert "Origin: " in finding.evidence["curl"]  # tekrar üretilebilir kanıt


@pytest.mark.parametrize(
    "handler",
    [
        reflect(False),  # yansıtıyor ama çerez yok: herkese açık veri
        lambda r: httpx.Response(200, headers={"access-control-allow-origin": "*"}),
        lambda r: httpx.Response(
            200,
            headers={
                "access-control-allow-origin": SITE,
                "access-control-allow-credentials": "true",
            },
        ),  # sabit izin listesi
    ],
)
async def test_cors_false_positives(handler: Route) -> None:
    findings, _, _ = await run(CorsReflectCredentials, handler)
    assert findings == []


# --- redirect_open


def redirector(path: str, param: str, status: int = 302) -> Route:
    def handler(request: httpx.Request) -> httpx.Response:
        target = request.url.params.get(param)
        if request.url.path == path and target:
            return httpx.Response(status, headers={"location": target})
        return httpx.Response(200, text="ok")

    return handler


@pytest.mark.parametrize(
    ("path", "param", "status"),
    [("/", "next", 302), ("/login", "redirect_uri", 301), ("/logout", "returnTo", 303)],
)
async def test_redirect_positive(path: str, param: str, status: int) -> None:
    findings, _, recorder = await run(RedirectOpen, redirector(path, param, status))
    (finding,) = findings
    assert (finding.evidence["path"], finding.evidence["param"]) == (path, param)
    assert len(recorder.requests) <= 40


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(302, headers={"location": "/dashboard"}),  # parametreyi yok sayar
        lambda r: httpx.Response(302, headers={"location": f"{SITE}/home"}),  # aynı site
        # Parametreyi sayfaya yazar ama yönlendirmez
        lambda r: httpx.Response(200, text=f"next={r.url.params.get('next', '')}"),
    ],
)
async def test_redirect_false_positives(handler: Route) -> None:
    findings, _, recorder = await run(RedirectOpen, handler)
    assert findings == []
    assert len(recorder.requests) == 12  # temiz sitede yol × 2 istek


# --- host_header_injection


@pytest.mark.parametrize(
    ("handler", "header", "where"),
    [
        (
            lambda r: httpx.Response(
                302,
                headers={
                    "location": f"https://{r.headers.get('x-forwarded-host', 'siten.com')}/tr"
                },
            ),
            "X-Forwarded-Host",
            "location",
        ),  # Next.js/Express arkasında proxy
        (
            lambda r: (
                httpx.Response(
                    200, text=f'<a href="https://{r.headers["host"]}/reset?t=1">Sıfırla</a>'
                )
                if r.url.path == "/forgot-password"
                else httpx.Response(404)
            ),
            "Host",
            "body_link",
        ),  # PHP: $_SERVER['HTTP_HOST'] ile link
        (
            lambda r: httpx.Response(
                200,
                text=f"<link rel='canonical' href='//{r.headers.get('x-forwarded-host', 'siten.com')}/'>",
            ),
            "X-Forwarded-Host",
            "body_link",
        ),  # Django USE_X_FORWARDED_HOST
    ],
)
async def test_host_header_positive(handler: Route, header: str, where: str) -> None:
    findings, _, _ = await run(HostHeaderInjection, handler)
    (finding,) = findings
    assert (finding.evidence["header"], finding.evidence["reflected_in"]) == (header, where)


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(200, text='<link rel="canonical" href="https://siten.com/">'),
        lambda r: httpx.Response(421, text="Misdirected Request"),  # CDN sahte host'u reddeder
        # Host'u metin olarak yazar ama link üretmez
        lambda r: httpx.Response(200, text=f"İstenen sunucu: {r.headers['host']}"),
    ],
)
async def test_host_header_false_positives(handler: Route) -> None:
    findings, _, _ = await run(HostHeaderInjection, handler)
    assert findings == []


# --- verbose_errors


@pytest.mark.parametrize(
    ("body", "kind"),
    [
        ('Traceback (most recent call last):\n  File "/app/views.py", line 3', "python_traceback"),
        ("TypeError: x\n    at handler (/usr/src/app/server.js:12:5)", "node_stack"),
        (
            "<b>Fatal error</b>: Uncaught PDOException: SQLSTATE[42000] in <b>/var/www/db.php",
            "sql_error",
        ),
    ],
)
async def test_verbose_errors_positive(body: str, kind: str) -> None:
    handler = site({"/api/items": httpx.Response(500, text=body)})
    findings, _, _ = await run(VerboseErrors, handler, ("/api/items",))
    (finding,) = findings
    assert kind in finding.evidence["kinds"]


@pytest.mark.parametrize(
    "handler",
    [
        site({"/api/items": jresp({"error": "Invalid id"}, 400)}),
        site(
            {},
            fallback=lambda r: httpx.Response(404, text="<p>Exception handling tips for devs</p>"),
        ),
        site({"/api/items": httpx.Response(200, text="Traceback (most recent call last)")}),  # 200
    ],
)
async def test_verbose_errors_false_positives(handler: Route) -> None:
    findings, _, _ = await run(VerboseErrors, handler, ("/api/items",))
    assert findings == []


# --- jwt_weaknesses


def jwt(header: dict[str, Any], claims: dict[str, Any], sig: str = "c2lnbmF0dXJl") -> str:
    def b64(d: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")

    return f"{b64(header)}.{b64(claims)}.{sig}"


NOW = int(time.time())
SHORT = jwt({"alg": "HS256"}, {"sub": "guest", "iat": NOW, "exp": NOW + 3600})
LONG = jwt({"alg": "HS256"}, {"sub": "guest", "iat": NOW, "exp": NOW + 400 * 86400})
NONE = jwt({"alg": "none"}, {"sub": "guest", "iat": NOW, "exp": NOW + 3600}, sig="")


def jwt_site(token: str, accepts_unsigned: bool = False, in_cookie: bool = True) -> Route:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            if in_cookie:
                return httpx.Response(
                    200, text="ok", headers={"set-cookie": f"session={token}; Path=/"}
                )
            return httpx.Response(200, text=f"<script>window.__T='{token}'</script>")
        if request.url.path == "/api/me":
            auth = request.headers.get("authorization", "")
            if accepts_unsigned and auth.startswith("Bearer ") and auth.endswith("."):
                return jresp({"sub": "guest"})
            return jresp({"error": "auth"}, 401)
        return httpx.Response(404)

    return handler


@pytest.mark.parametrize(
    ("handler", "issue", "severity"),
    [
        (jwt_site(SHORT, accepts_unsigned=True), "unsigned_accepted", Severity.HIGH),  # Express
        (jwt_site(NONE, in_cookie=False), "alg_none_issued", Severity.HIGH),  # SPA, global değişken
        (jwt_site(LONG), "long_lived", Severity.MEDIUM),  # PHP, 400 gün
    ],
)
async def test_jwt_positive(handler: Route, issue: str, severity: Severity) -> None:
    findings, _, _ = await run(JwtWeaknesses, handler, ("/api/me",))
    (finding,) = findings
    assert finding.evidence["issue"] == issue and finding.severity == severity
    assert values_absent(findings, SHORT, NONE, LONG)


async def test_jwt_strong_token_is_safe() -> None:
    findings, _, _ = await run(JwtWeaknesses, jwt_site(SHORT), ("/api/me",))
    assert findings == []


@pytest.mark.parametrize(
    "page",
    [
        # Supabase anon anahtarı: herkese açık olması tasarım gereği
        "<script>const k='"
        + jwt({"alg": "HS256"}, {"iss": "supabase", "role": "anon", "ref": "a"})
        + "'</script>",
        "<html>token yok</html>",
    ],
)
async def test_jwt_not_applicable(page: str) -> None:
    with pytest.raises(NotApplicable):
        await run(JwtWeaknesses, site({"/": httpx.Response(200, text=page)}), ("/api/me",))

"""A1.3 SSRF kanaryası: depo, dinleyici (ASGI) ve `active.generic.ssrf` testi. Dış ağ yok: hedef
sunucu sahte; "adresi çekme" davranışı doğrudan kanarya deposuna isabet yazarak taklit edilir."""

import ast
import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest

import launchcheck.canary.app as canary_module
from launchcheck.active.context import ActiveContext
from launchcheck.active.discovery import Discovery
from launchcheck.active.engine.canary import KEY_PREFIX, MAX_HITS_PER_LABEL, TTL_S, CanaryStore
from launchcheck.active.engine.killswitch import request_abort
from launchcheck.active.errors import ScanAborted
from launchcheck.active.mutation.guard import MemoryMutationLog, MutationGuard
from launchcheck.active.packs.generic.ssrf import Ssrf
from launchcheck.active.results import Skipped
from launchcheck.canary.app import CanaryApp
from launchcheck.config import get_settings
from launchcheck.deep.events import MemoryEventSink
from tests.active.helpers import SCAN_ID, SITE, make_client
from tests.conftest import FakeRedis

DOMAIN = "oob.sonoyun.space"
TARGET_IP = "203.0.113.9"


@pytest.fixture(autouse=True)
def fast_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "phase3_canary_wait_s", 0.2)


# --- depo


def test_label_validation() -> None:
    store = CanaryStore(FakeRedis(), DOMAIN)
    canary = store.new(SCAN_ID)
    assert canary.host.endswith("." + DOMAIN) and canary.url == f"http://{canary.host}/"
    assert store.label_of(canary.host) == canary.label
    assert store.label_of(canary.host.upper() + ":80") == canary.label
    for host in (
        f"{canary.label}.oob.baska.space",  # başka alan adı
        f"x-{canary.label}.{DOMAIN}",  # bozuk etiket
        f"{SCAN_ID}.{DOMAIN}",  # nonce yok
        DOMAIN,
        f"a.b.{DOMAIN}",
    ):
        assert store.label_of(host) is None


async def test_record_caps_hits_and_sets_ttl() -> None:
    redis = FakeRedis()
    store = CanaryStore(redis, DOMAIN)
    canary = store.new(SCAN_ID)
    for i in range(MAX_HITS_PER_LABEL + 5):
        assert await store.record(canary.host, TARGET_IP, "GET", f"/p{i}" + "x" * 500)
    hits = await store.hits(canary.label)
    assert len(hits) == MAX_HITS_PER_LABEL
    assert hits[0]["ip"] == TARGET_IP and len(hits[0]["path"]) <= 120
    assert redis.ttls[KEY_PREFIX + canary.label] == TTL_S
    assert not await store.record("evil.example", TARGET_IP, "GET", "/")


# --- dinleyici (ASGI)


async def call_app(
    app: CanaryApp, host: str, path: str = "/p0", ip: str = TARGET_IP
) -> tuple[int, bytes]:
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "headers": [(b"host", host.encode()), (b"user-agent", b"fetcher")],
        "client": (ip, 5555),
    }
    await app(scope, receive, send)
    return sent[0]["status"], sent[1]["body"]


async def test_listener_records_only_valid_canary_hosts() -> None:
    redis = FakeRedis()
    app = CanaryApp(redis=redis, domain=DOMAIN)
    store = CanaryStore(redis, DOMAIN)
    canary = store.new(SCAN_ID)
    assert await call_app(app, canary.host) == (200, b"ok")
    assert await call_app(app, "sonoyun.space") == (200, b"ok")  # aynı yanıt, kayıt yok
    hits = await store.hits(canary.label)
    assert [(h["ip"], h["path"]) for h in hits] == [(TARGET_IP, "/p0")]
    assert sum(k.startswith(KEY_PREFIX) for k in redis.values) == 1


async def test_listener_rate_limit_and_redis_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "phase3_canary_rate_per_min", 3)
    redis = FakeRedis()
    app = CanaryApp(redis=redis, domain=DOMAIN)
    store = CanaryStore(redis, DOMAIN)
    canary = store.new(SCAN_ID)
    for _ in range(6):
        await call_app(app, canary.host)
    assert len(await store.hits(canary.label)) == 3
    broken = CanaryApp(redis=FakeRedis(fail=True), domain=DOMAIN)
    assert await call_app(broken, canary.host) == (200, b"ok")  # yine aynı yanıt


async def test_listener_without_domain_records_nothing() -> None:
    redis = FakeRedis()
    app = CanaryApp(redis=redis, domain="")
    assert await call_app(app, f"x.{DOMAIN}") == (200, b"ok")
    assert redis.values == {}


def test_listener_never_makes_outbound_requests() -> None:
    """Dinleyici HTTP istemcisi import etmez (kendisi SSRF/kötüye kullanım vektörü olmasın)."""
    tree = ast.parse(Path(canary_module.__file__).read_text("utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    forbidden = ("httpx", "requests", "aiohttp", "urllib.request", "http.client", "socket")
    assert not {n for n in names if n.startswith(forbidden)}


# --- SSRF testi

Fetcher = Callable[[httpx.Request], Awaitable[httpx.Response]]


def target(store: CanaryStore, fetch_params: dict[str, set[str]], echo: bool = False) -> Fetcher:
    """Sahte hedef: `fetch_params[path]` içindeki parametrelerin değerini "çeker" (kanaryaya isabet
    yazar). `echo=True`: değeri sayfaya yazar ama çekmez."""

    async def handler(request: httpx.Request) -> httpx.Response:
        fetched = []
        for name in fetch_params.get(request.url.path, set()):
            value = request.url.params.get(name)
            if value:
                parts = urlsplit(value)
                await store.record(parts.netloc, TARGET_IP, "GET", parts.path)
                fetched.append(name)
        if echo:
            return httpx.Response(200, text=f"<img src='{request.url.params.get('url', '')}'>")
        return httpx.Response(200 if fetched else 404, text="ok")

    return handler


async def run_ssrf(
    handler: Any, store: CanaryStore | None, endpoints: tuple[str, ...] = (), redis: Any = None
) -> tuple[list[Any], Any]:
    client, recorder, _ = make_client(handler, redis=redis)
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
        discovery=Discovery(endpoints=[SITE + e for e in endpoints]),
        canary=store,
    )
    findings = await Ssrf().run(ctx)
    assert all(r.method == "GET" for r in recorder.requests)
    assert not any(
        DOMAIN in (r.url.host or "") for r in recorder.requests
    )  # kanaryaya biz gitmeyiz
    return findings, recorder


@pytest.mark.parametrize(
    ("fetch", "endpoints", "path", "param"),
    [
        (
            {"/_next/image": {"url"}},
            (),
            "/_next/image",
            "url",
        ),  # Next.js images.remotePatterns "**"
        ({"/api/preview": {"link"}}, (), "/api/preview", "link"),  # Express link önizleme
        (
            {"/api/import": {"feed"}},
            ("/api/import",),
            "/api/import",
            "feed",
        ),  # keşfedilen PHP RSS içe aktarma
    ],
)
async def test_ssrf_positive(
    fetch: dict[str, set[str]], endpoints: tuple[str, ...], path: str, param: str
) -> None:
    store = CanaryStore(FakeRedis(), DOMAIN)
    findings, recorder = await run_ssrf(target(store, fetch), store, endpoints)
    (finding,) = findings
    (hit,) = finding.evidence["hits"]
    assert (hit["path"], hit["param"], hit["source_ip"]) == (path, param, TARGET_IP)
    assert len(recorder.requests) <= 12  # yol başına tek istek


@pytest.mark.parametrize(
    "handler_factory",
    [
        lambda store: target(store, {}, echo=True),  # adresi sayfaya yazar ama çekmez
        lambda store: target(store, {}),  # hiçbir şeyi çekmez
    ],
)
async def test_ssrf_false_positives(handler_factory: Any) -> None:
    store = CanaryStore(FakeRedis(), DOMAIN)
    findings, _ = await run_ssrf(handler_factory(store), store)
    assert findings == []


async def test_hit_for_another_scan_is_not_counted() -> None:
    redis = FakeRedis()
    store = CanaryStore(redis, DOMAIN)
    other = store.new("00000000-0000-4000-8000-000000000000")
    await store.record(other.host, TARGET_IP, "GET", "/p0")  # başka taramanın isabeti
    findings, _ = await run_ssrf(target(store, {}), store)
    assert findings == []


async def test_ssrf_skipped_without_canary() -> None:
    with pytest.raises(Skipped) as exc:
        await run_ssrf(target(CanaryStore(FakeRedis(), DOMAIN), {}), None)
    assert exc.value.reason == "canary_not_configured"


async def test_ssrf_wait_is_abortable(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kullanıcı, isabet beklenirken durdurursa test beklemeyi bitirmeden durur."""
    monkeypatch.setattr(get_settings(), "phase3_canary_wait_s", 30.0)
    redis = FakeRedis()
    store = CanaryStore(redis, DOMAIN)
    last_path = get_settings().phase3_ssrf_paths[-1]
    sent: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.url.path)
        if request.url.path == last_path:  # son prob gönderildi; kullanıcı "durdur"a basıyor
            await request_abort(redis, SCAN_ID)
        return httpx.Response(404)

    client, _, _ = make_client(handler, redis=redis)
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
        canary=store,
    )
    with pytest.raises(ScanAborted):
        await asyncio.wait_for(Ssrf().run(ctx), timeout=5)
    assert sent[-1] == last_path  # tüm problar gitti, iptal beklemede yakalandı

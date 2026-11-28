"""§14 Güvenli istek motoru: kimlik, denetim, yazma yasağı, bütçe, hız, sağlık, kill-switch, proxy."""

import httpx
import pytest

from launchcheck.active.audit import url_template
from launchcheck.active.engine.client import WritePermit, open_http
from launchcheck.active.engine.health import HealthAction, TargetHealth
from launchcheck.active.engine.killswitch import abort_key, request_abort
from launchcheck.active.errors import (
    AbortReason,
    ActiveRequestError,
    MutationError,
    ScanAborted,
    UnsafeMethodError,
)
from launchcheck.active.orchestrator import proxied_http
from launchcheck.active.ownership.scope import Scope
from launchcheck.config import get_settings
from launchcheck.deep.browser.egress_proxy import EgressProxy, Reason
from launchcheck.security.ssrf import UrlGuard
from tests.active.helpers import SCAN_ID, SITE, UA, FakeClock, NoSleep, make_client
from tests.conftest import FakeRedis, FakeResolver
from tests.deep.browser.servers import Canary, LocalHttpServer, Route

MB = 1024 * 1024


# --- kendini tanıtma ve denetim


async def test_every_request_identifies_itself_and_is_audited() -> None:
    client, recorder, audit = make_client()
    await client.get(f"{SITE}/a", headers={"User-Agent": "sahte", "x-launchcheck-scan": "baska"})
    await client.head(f"{SITE}/b")
    await client.options(f"{SITE}/c", headers={"Origin": "https://evil.io"})
    for request in recorder.requests:
        assert request.headers["user-agent"] == UA  # çağıran ezemez
        assert request.headers["x-launchcheck-scan"] == SCAN_ID
    assert [(e.method, e.url_template, e.status) for e in audit.entries] == [
        ("GET", f"{SITE}/a", 200),
        ("HEAD", f"{SITE}/b", 200),
        ("OPTIONS", f"{SITE}/c", 200),
    ]


def test_audit_template_masks_ids_and_query_values() -> None:
    url = (
        f"{SITE}/rest/v1/users/42/files/3f1c2d4e-5a6b-4c7d-8e9f-0a1b2c3d4e5f"
        "?apikey=eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoiYW5vbiJ9.c2ln&select=*#frag"
    )
    assert (
        url_template(url) == f"{SITE}/rest/v1/users/{{id}}/files/{{id}}?apikey={{v}}&select={{v}}"
    )
    assert url_template("https://u:p@siten.com/a@b.com") == "https://siten.com/{id}"


# --- yazma yalnızca mutation guard üzerinden


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "post", "TRACE", "CONNECT"])
async def test_non_get_methods_cannot_be_sent_directly(method: str) -> None:
    client, recorder, audit = make_client()
    with pytest.raises(UnsafeMethodError):
        await client.request(method, f"{SITE}/items/1")
    assert recorder.requests == [] and audit.entries == []


async def test_write_requires_the_single_issued_permit() -> None:
    client, recorder, _ = make_client()
    with pytest.raises(MutationError):
        await client.write(WritePermit(), "DELETE", f"{SITE}/items/1")  # sahte izin
    permit = client.issue_write_permit()
    with pytest.raises(MutationError):
        client.issue_write_permit()  # ikinci izin verilmez (guard'dan başkası alamaz)
    with pytest.raises(MutationError):
        await client.write(WritePermit(), "DELETE", f"{SITE}/items/1")
    assert recorder.requests == []
    response = await client.write(permit, "POST", f"{SITE}/items", json={"a": 1})
    assert response.status == 200 and len(recorder.requests) == 1


# --- bütçe


async def test_request_budget_stops_scan_before_sending() -> None:
    client, recorder, _ = make_client(max_requests=3)
    for _ in range(3):
        await client.get(f"{SITE}/")
    with pytest.raises(ScanAborted) as exc:
        await client.get(f"{SITE}/")
    assert exc.value.reason == AbortReason.BUDGET_EXCEEDED
    assert len(recorder.requests) == 3


async def test_byte_budget_truncates_and_then_stops() -> None:
    def big(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 5000)

    client, _, _ = make_client(big, max_bytes=8000, max_response_bytes=4096)
    first = await client.get(f"{SITE}/a")
    assert first.truncated and len(first.body) == 4096
    second = await client.get(f"{SITE}/b")
    assert len(second.body) == 8000 - 4096
    with pytest.raises(ScanAborted) as exc:
        await client.get(f"{SITE}/c")
    assert exc.value.reason == AbortReason.BUDGET_EXCEEDED


# --- hız sınırı


class AdvancingSleep(NoSleep):
    def __init__(self, clock: FakeClock) -> None:
        super().__init__()
        self.clock = clock

    async def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)
        self.clock.now += seconds


async def test_rate_limit_spaces_requests() -> None:
    clock = FakeClock()
    sleep = AdvancingSleep(clock)
    client, _, _ = make_client(rps=2.0, sleep=sleep, clock=clock)
    for _ in range(3):
        await client.get(f"{SITE}/")
    assert sleep.calls == [pytest.approx(0.5), pytest.approx(0.5)]
    client.pacer.slow_down()  # geri çekilme: 2 → 1 istek/sn
    await client.get(f"{SITE}/")
    assert sleep.calls[-1] == pytest.approx(1.0)


# --- hedef sağlığı


async def test_5xx_stream_backs_off_then_stops() -> None:
    client, recorder, _ = make_client(lambda r: httpx.Response(503), streak=4)
    start_rps = client.pacer.rps
    for _ in range(3):
        await client.get(f"{SITE}/")
    assert client.pacer.rps < start_rps  # geri çekildi
    with pytest.raises(ScanAborted) as exc:
        await client.get(f"{SITE}/")
    assert exc.value.reason == AbortReason.TARGET_UNHEALTHY
    assert client.killswitch.reason == AbortReason.TARGET_UNHEALTHY
    with pytest.raises(ScanAborted):
        await client.get(f"{SITE}/")  # artık hiç istek gitmez
    assert len(recorder.requests) == 4


async def test_connection_errors_count_as_unhealthy() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client, _, audit = make_client(down, streak=2)
    with pytest.raises(ActiveRequestError):
        await client.get(f"{SITE}/")
    with pytest.raises(ScanAborted):
        await client.get(f"{SITE}/")
    assert [e.status for e in audit.entries] == [0, 0]


def test_latency_increase_triggers_backoff() -> None:
    health = TargetHealth(streak_limit=5, latency_factor=3.0, window=1)
    actions = [health.record(200, 0.1) for _ in range(5)]
    actions += [health.record(200, 1.0) for _ in range(5)]
    assert actions[:5] == [HealthAction.OK] * 5
    assert HealthAction.BACKOFF in actions[5:]
    assert HealthAction.STOP not in actions


def test_429_is_treated_as_distress() -> None:
    health = TargetHealth(streak_limit=2, latency_factor=3.0)
    assert health.record(429, 0.1) != HealthAction.STOP
    assert health.record(429, 0.1) == HealthAction.STOP


# --- kill-switch


async def test_user_abort_stops_next_request() -> None:
    redis = FakeRedis()
    client, recorder, _ = make_client(redis=redis)
    await client.get(f"{SITE}/")
    await request_abort(redis, SCAN_ID)
    assert redis.values[abort_key(SCAN_ID)] == "1"
    with pytest.raises(ScanAborted) as exc:
        await client.get(f"{SITE}/")
    assert exc.value.reason == AbortReason.USER_ABORT
    assert len(recorder.requests) == 1


async def test_cleanup_writes_pass_through_tripped_killswitch() -> None:
    client, recorder, audit = make_client()
    permit = client.issue_write_permit()
    client.killswitch.trip(AbortReason.USER_ABORT)
    with pytest.raises(ScanAborted):
        await client.get(f"{SITE}/")
    await client.write(permit, "DELETE", f"{SITE}/items/9", cleanup=True)
    assert [r.method for r in recorder.requests] == ["DELETE"]
    assert audit.entries[-1].method == "DELETE"


# --- egress proxy (gerçek yerel proxy + yerel sunucu, dış ağ yok)


async def test_requests_go_through_egress_proxy() -> None:
    resolver = FakeResolver({"site.test": ["127.0.0.1"]})
    async with LocalHttpServer({"/": Route(b"ok")}) as server:
        scope = Scope([f"http://site.test:{server.port}"])
        proxy = EgressProxy(
            UrlGuard(resolver=resolver),
            MB,
            allow=frozenset({("127.0.0.1", server.port)}),
            host_filter=scope.allows_host_port,
        )
        async with proxy, open_http(proxy.port, 5, 15, 2) as http:
            client, _, audit = make_client(origins=(f"http://site.test:{server.port}",))
            client._http = http  # aynı istemci kuralları, gerçek proxy'li taşıma
            response = await client.get(f"http://site.test:{server.port}/")
    assert response.status == 200 and response.body == b"ok"
    assert proxy.stats.allowed == 1  # istek proxy'den geçti
    head = server.requests[0].lower()
    assert b"x-launchcheck-scan: " + SCAN_ID.encode() in head
    assert audit.entries[0].status == 200


@pytest.mark.parametrize(
    ("host", "ip"),
    [("ic.siten.com", "10.0.0.5"), ("meta.siten.com", "169.254.169.254"), ("lo.siten.com", "::1")],
)
async def test_in_scope_host_resolving_to_private_ip_is_blocked_by_proxy(
    host: str, ip: str
) -> None:
    """Sahipliği doğrulanmış alan adı sonradan iç IP'ye dönse bile (rebinding) istek gitmez."""
    resolver = FakeResolver({host: [ip]})
    settings = get_settings()
    async with Canary() as canary:
        factory = proxied_http(settings, UrlGuard(resolver=resolver))
        scope = Scope([f"http://{host}"])
        async with factory(scope) as http:
            client, _, _ = make_client(origins=(f"http://{host}",))
            client._http = http
            with pytest.raises(ActiveRequestError) as exc:
                await client.get(f"http://{host}/")
    assert exc.value.blocked == Reason.PRIVATE_ADDRESS
    assert canary.hits == 0
    assert client.health.streak == 0  # proxy reddi hedefin sağlığına sayılmaz


async def test_proxy_scope_filter_is_an_independent_layer() -> None:
    """İstemci katmanı atlansa bile (doğrudan proxy'ye istek) kapsam dışı host reddedilir."""
    resolver = FakeResolver({"evil.test": ["127.0.0.1"]})
    async with LocalHttpServer({"/": Route(b"gizli")}) as server:
        scope = Scope(["https://siten.com"])
        proxy = EgressProxy(
            UrlGuard(resolver=resolver),
            MB,
            allow=frozenset({("127.0.0.1", server.port)}),
            host_filter=scope.allows_host_port,
        )
        async with proxy, open_http(proxy.port, 5, 15, 2) as http:
            response = await http.get(f"http://evil.test:{server.port}/")
    assert response.headers["x-launchcheck-blocked"] == Reason.OUT_OF_SCOPE
    assert server.requests == [] and resolver.calls == []  # DNS'e bile gidilmedi


async def test_proxy_blocked_response_is_audited_without_body() -> None:
    def blocked(_: httpx.Request) -> httpx.Response:
        return httpx.Response(403, headers={"X-LaunchCheck-Blocked": "private_address"})

    client, _, audit = make_client(blocked)
    with pytest.raises(ActiveRequestError) as exc:
        await client.get(f"{SITE}/")
    assert exc.value.blocked == "private_address"
    assert audit.entries[0].status == 403


async def test_httpx_does_not_log_full_urls(caplog: pytest.LogCaptureFixture) -> None:
    client, _, _ = make_client()
    with caplog.at_level("INFO"):
        await client.get(f"{SITE}/rest?apikey=gizli-anahtar-degeri")
    assert "gizli-anahtar-degeri" not in caplog.text

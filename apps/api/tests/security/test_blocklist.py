"""PRE_PHASE3 R3: taranmak istemeyen siteler (LC_BLOCKED_ORIGINS) her bağlantıda reddedilir."""

import httpx
import pytest
import respx
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.collectors.fetcher import FetchError, SafeFetcher
from launchcheck.config import Settings
from launchcheck.db.models import Scan
from launchcheck.main import app
from launchcheck.security.blocklist import blocked_hosts, is_blocked
from launchcheck.security.ssrf import BlockedOriginError, UrlGuard
from tests.conftest import FakeQueue, FakeResolver
from tests.deep.helpers import add_parent

BLOCKED = ["example.org"]


def test_entries_are_normalized_to_hosts() -> None:
    hosts = blocked_hosts(
        [
            "Example.ORG",
            "https://shop.example.net/path?q=1",
            "example.io:443",
            "*.wild.example",
            "  ",
            "bücher.example",
        ]
    )
    assert hosts == frozenset(
        {"example.org", "shop.example.net", "example.io", "wild.example", "xn--bcher-kva.example"}
    )


@pytest.mark.parametrize(
    ("host", "blocked"),
    [
        ("example.org", True),
        ("www.example.org", True),  # alt alan adları da
        ("a.b.example.org", True),
        ("EXAMPLE.ORG.", True),  # büyük harf ve sondaki nokta
        ("notexample.org", False),  # sadece ek benzerliği yetmez
        ("example.org.evil.com", False),
        ("example.com", False),
    ],
)
def test_matching_covers_subdomains_only_on_label_boundary(host: str, blocked: bool) -> None:
    assert is_blocked(host, blocked_hosts(BLOCKED)) is blocked


def test_env_value_is_comma_separated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LC_BLOCKED_ORIGINS", "example.org, https://foo.example.net/x ,")
    assert Settings().blocked_origins == ["example.org", "https://foo.example.net/x"]
    monkeypatch.delenv("LC_BLOCKED_ORIGINS")
    assert Settings().blocked_origins == []


async def test_guard_rejects_without_dns_lookup() -> None:
    resolver = FakeResolver()
    guard = UrlGuard(resolver=resolver, blocked=BLOCKED)
    with pytest.raises(BlockedOriginError) as exc:
        await guard.resolve_public("www.example.org", 443)
    assert exc.value.code == "origin_blocked"
    assert resolver.calls == []  # DNS'e bile gidilmez
    assert await guard.resolve_public("example.com", 443)  # diğer siteler etkilenmez


@respx.mock
async def test_redirect_to_blocked_site_is_stopped() -> None:
    """Başka bir alan adından engelli siteye yönlendirme de reddedilir."""
    respx.get("https://redirector.example.com/").mock(
        return_value=httpx.Response(302, headers={"location": "https://www.example.org/"})
    )
    page = respx.get("https://www.example.org/").respond(200, text="ok")
    fetcher = SafeFetcher(Settings(), UrlGuard(FakeResolver(), blocked=BLOCKED))
    with pytest.raises(FetchError) as exc:
        await fetcher.fetch("https://redirector.example.com/", 1000)
    assert exc.value.code == "origin_blocked"
    assert not page.called
    await fetcher.aclose()


@pytest.fixture
def blocking_guard(client: AsyncClient, resolver: FakeResolver) -> UrlGuard:
    guard = UrlGuard(resolver=resolver, blocked=BLOCKED)
    app.state.url_guard = guard
    return guard


@pytest.mark.usefixtures("blocking_guard")
async def test_web_scan_request_rejected(client: AsyncClient, queue: FakeQueue) -> None:
    for url in ("https://example.org", "www.example.org/fiyatlar"):
        resp = await client.post("/api/scans/web?lang=tr", json={"url": url})
        assert resp.status_code == 403, url
        assert resp.json()["error"]["code"] == "origin_blocked"
        assert "taranmamasını istedi" in resp.json()["error"]["message"]
    assert queue.jobs == []
    ok = await client.post("/api/scans/web", json={"url": "https://example.com"})
    assert ok.status_code == 202


@pytest.mark.usefixtures("blocking_guard")
async def test_deep_scan_rejected_when_site_blocked_after_phase1(
    client: AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    parent = await add_parent(sessionmaker)
    async with sessionmaker() as s:  # Faz 1'den sonra site sahibi engelleme istedi
        scan = await s.get(Scan, parent)
        assert scan is not None
        scan.target_label = "https://www.example.org"
        await s.commit()
    resp = await client.post(f"/api/scans/{parent}/deep?lang=en", json={})
    assert (resp.status_code, resp.json()["error"]["code"]) == (403, "origin_blocked")


@pytest.mark.usefixtures("blocking_guard")
async def test_blocked_competitor_rejected(
    client: AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    parent = await add_parent(sessionmaker)
    resp = await client.post(
        f"/api/scans/{parent}/deep", json={"competitors": ["https://shop.example.org"]}
    )
    assert (resp.status_code, resp.json()["error"]["code"]) == (403, "origin_blocked")

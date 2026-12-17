import uuid

import httpx
import respx

from launchcheck.checks.base import Category
from launchcheck.checks.registry import load_builtin_checks
from launchcheck.collectors.web_collector import WebCollector, WebContext
from launchcheck.config import Settings
from launchcheck.research.profile import (
    EXCLUDED_PREFIXES,
    PUBLIC_PROBE_PATHS,
    guard_context,
    research_checks,
)
from launchcheck.research.runner import research_scan
from launchcheck.security.ssrf import UrlGuard
from tests.conftest import FakeResolver

SITE = "https://shop.example.com"
HOME = """<html><head><title>Shop</title><meta name="description" content="d"></head>
<body><h1>Shop</h1><a href="/pricing">Pricing</a></body></html>"""
HTML = {"content-type": "text/html; charset=utf-8"}


def guard() -> UrlGuard:
    return UrlGuard(FakeResolver())  # type: ignore[arg-type]


def collector() -> WebCollector:
    return WebCollector(Settings(), guard())


def mock_home(router: respx.MockRouter) -> None:
    router.get(f"{SITE}/").mock(return_value=httpx.Response(200, text=HOME, headers=HTML))


def test_research_checks_leave_out_security_family() -> None:
    checks = research_checks(load_builtin_checks())
    ids = [c.id for c in checks]
    assert checks, "araştırma profili boş olmamalı"
    assert all(c.category != Category.SECURITY for c in checks)
    assert not [i for i in ids if i.startswith(EXCLUDED_PREFIXES)]
    assert all(c.phase == 1 and i.startswith("web.") for c, i in zip(checks, ids, strict=True))
    assert "web.meta.title_description_missing" in ids


async def test_guarded_context_never_requests_hidden_paths() -> None:
    with respx.mock(assert_all_called=False) as router:
        mock_home(router)
        env = router.get(f"{SITE}/.env").mock(return_value=httpx.Response(200, text="A=1"))
        robots = router.get(f"{SITE}/robots.txt").mock(return_value=httpx.Response(404))
        ctx = await collector().collect(uuid.uuid4(), {"url": f"{SITE}/"})
        assert isinstance(ctx, WebContext)
        try:
            guard_context(ctx)
            assert await ctx.probe("/.env") is None
            assert await ctx.real_file("/.git/config") is None
            assert not env.called
            assert "/robots.txt" in PUBLIC_PROBE_PATHS
            res = await ctx.probe("/robots.txt")
            assert res is not None and res.status == 404
            assert robots.called
        finally:
            await ctx.aclose()


async def test_research_scan_respects_robots_disallow() -> None:
    with respx.mock(assert_all_called=False) as router:
        router.get(f"{SITE}/robots.txt").mock(
            return_value=httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        )
        home = router.get(f"{SITE}/").mock(
            return_value=httpx.Response(200, text=HOME, headers=HTML)
        )
        result = await research_scan(f"{SITE}/", collector=collector(), guard=guard())
        assert result.status == "skipped_robots"
        assert not home.called


async def test_research_scan_runs_safe_checks_without_probing() -> None:
    with respx.mock(assert_all_called=False) as router:
        router.get(f"{SITE}/robots.txt").mock(return_value=httpx.Response(404))
        mock_home(router)
        router.get(url__regex=rf"^{SITE}/.*").mock(return_value=httpx.Response(404))
        result = await research_scan(f"{SITE}/", collector=collector(), guard=guard())
        assert result.status == "done"
        assert result.checks_run > 0
        requested = {call.request.url.path for call in router.calls}
        assert requested <= {"/", "/pricing", *PUBLIC_PROBE_PATHS} | {
            p
            for p in requested
            if p.endswith(".txt") and len(p) > 30  # rastgele baseline yolu
        }
        assert all(f["category"] != "security" for f in result.findings)

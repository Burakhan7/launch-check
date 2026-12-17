"""Araştırma profilinin Faz 2 kısmı: modül seçimi, kapalı yoklamalar, güvenlik süzgeci."""

import httpx
import respx

from launchcheck.checks.base import Category, Finding, Severity, TargetType
from launchcheck.checks.registry import load_builtin_checks
from launchcheck.collectors.web_collector import WebContext
from launchcheck.config import Settings
from launchcheck.deep.context import DeepContext
from launchcheck.deep.funnel_module import FunnelModule
from launchcheck.deep.modules import DeepModule, Lane, ModuleOutput
from launchcheck.deep.render_data import RenderData, RenderedPage, ViewportMetrics
from launchcheck.deep.render_module import RenderModule
from launchcheck.research.deep import deep_research, research_modules, research_settings
from launchcheck.research.profile import DEEP_PHASE, is_research_safe
from launchcheck.research.runner import research_scan
from tests.research.test_research_profile import SITE, collector, guard, mock_home

SAFE = "web.funnel.price_hidden"
UNSAFE = "web.security.token_in_web_storage"


class FakeModule(DeepModule):
    lane = Lane.BROWSER

    def __init__(self, name: str, ids: list[str], error: Exception | None = None) -> None:
        self.name = name  # type: ignore[misc]
        self._ids = ids
        self._error = error

    async def run(self, ctx: DeepContext, out: ModuleOutput) -> None:
        for check_id in self._ids:
            out.findings.append(Finding(check_id, Severity.MEDIUM, Category.CONVERSION, {}))
        if self._error is not None:
            raise self._error


def base() -> WebContext:
    return WebContext(target_type=TargetType.WEB, target_label=SITE)


def test_research_settings_turn_off_admin_route_probes() -> None:
    settings = Settings()
    assert settings.deep_admin_route_probes > 0
    assert research_settings(settings).deep_admin_route_probes == 0


async def test_research_modules_are_render_and_funnel_without_file_fetch() -> None:
    ctx = base()
    modules = research_modules(Settings(), guard(), ctx)
    assert [m.name for m in modules] == ["render", "funnel"]
    render, funnel = modules
    assert isinstance(render, RenderModule) and isinstance(funnel, FunnelModule)
    assert render._fetch_files is False
    # Faz 1 bağlamı yeniden toplanmaz: aynı nesne verilir
    assert render._collect_base is not None
    assert await render._collect_base(SITE) is ctx


def test_deep_safe_set_has_conversion_checks_and_no_security() -> None:
    checks = [c for c in load_builtin_checks().all() if c.phase == DEEP_PHASE]
    safe = [c for c in checks if is_research_safe(c, DEEP_PHASE)]
    ids = {c.id for c in safe}
    assert SAFE in ids and "web.mobile.cta_below_fold" in ids
    assert UNSAFE not in ids
    assert all(c.category != Category.SECURITY for c in safe)


async def test_deep_research_drops_security_findings_and_survives_module_errors() -> None:
    modules = [
        FakeModule("render", [UNSAFE, "web.render.broken_images"], RuntimeError("boom")),
        FakeModule("funnel", [SAFE]),
    ]
    result = await deep_research(
        base(), SITE, Settings(), guard(), load_builtin_checks(), modules=modules
    )
    ids = [f.check_id for f in result.findings]
    assert ids == ["web.render.broken_images", SAFE]
    assert result.failed_modules == ["render:RuntimeError"]
    assert result.checks_run > 0


async def test_research_scan_deep_merges_phase2_findings() -> None:
    with respx.mock(assert_all_called=False) as router:
        router.get(f"{SITE}/robots.txt").mock(return_value=httpx.Response(404))
        mock_home(router)
        router.get(url__regex=rf"^{SITE}/.*").mock(return_value=httpx.Response(404))
        result = await research_scan(
            f"{SITE}/",
            collector=collector(),
            guard=guard(),
            deep=True,
            deep_modules=[FakeRender(), FakeModule("funnel", [SAFE, UNSAFE])],
        )
    assert result.status == "done" and result.phase == 2
    ids = [f["check_id"] for f in result.findings]
    assert SAFE in ids and UNSAFE not in ids
    assert result.meta["deep"]["failed_modules"] == []
    # og etiketi Faz 1'de yok (HOME'da og yok); render ana sayfayı gördüğü için kural doğrular
    og = [f for f in result.findings if f["check_id"] == "web.meta.og_missing"]
    assert og and og[0]["verification"] == "confirmed"


class FakeRender(DeepModule):
    """Mobilde sayfa cihaz genişliğinde çiziliyor: viewport etiketi JS ile ekleniyor."""

    name = "render"
    lane = Lane.BROWSER

    async def run(self, ctx: DeepContext, out: ModuleOutput) -> None:
        page = RenderedPage(
            url=SITE + "/",
            final_url=SITE + "/",
            status=200,
            mobile=ViewportMetrics(375, 812, 375, 375),
        )
        ctx.render = RenderData(pages=[page])


async def test_deep_research_marks_phase1_findings_refuted_by_render() -> None:
    phase1 = [
        Finding(
            "web.meta.viewport_missing",
            Severity.MEDIUM,
            Category.CONVERSION,
            {"issues": ["missing"]},
        ),
        Finding("web.meta.sitemap_missing", Severity.LOW, Category.CONVERSION, {}),
    ]
    result = await deep_research(
        base(), SITE, Settings(), guard(), load_builtin_checks(), [FakeRender()], phase1
    )
    assert result.verification == {"web.meta.viewport_missing": "refuted"}

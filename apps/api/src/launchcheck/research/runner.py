"""Tek bir siteye araştırma taraması: robots.txt'e uy, topla, güvenli check'leri çalıştır.

Veritabanına yazmaz, rapor linki üretmez. Sonuç düz bir sözlüktür; saklama ve silme işini
çağıran taraf yapar (scripts/research_nightly.sh, 15 gün).
"""

import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

from launchcheck.checks.registry import Registry, load_builtin_checks, run_checks
from launchcheck.collectors.base import CollectorError
from launchcheck.collectors.fetcher import SafeFetcher
from launchcheck.collectors.web_collector import WebCollector, WebContext
from launchcheck.config import Settings, get_settings
from launchcheck.deep.benchmark.robots import fetch_policy
from launchcheck.research.profile import guard_context, research_checks
from launchcheck.security.ssrf import UrlGuard
from launchcheck.security.url import normalize_target_url

# Toplanan bağlamdan rapora geçen meta alanları (içerik değil, sadece özet sinyaller)
META_KEYS = ("platform", "pages_scanned", "js_files_scanned")


@dataclass
class ResearchResult:
    url: str
    status: str  # done | skipped_robots | failed
    error_code: str | None = None
    checks_run: int = 0
    checks_failed: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    findings: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


async def robots_allows(settings: Settings, guard: UrlGuard, url: str) -> bool:
    fetcher = SafeFetcher(settings, guard)
    try:
        policy = await fetch_policy(fetcher, normalize_target_url(url).origin)
    finally:
        await fetcher.aclose()
    return policy.allowed(url)


async def research_scan(
    url: str,
    settings: Settings | None = None,
    collector: WebCollector | None = None,
    registry: Registry | None = None,
    guard: UrlGuard | None = None,
    check_robots: bool = True,
) -> ResearchResult:
    settings = settings or get_settings()
    guard = guard or UrlGuard(timeout_s=settings.dns_timeout_s)
    collector = collector or WebCollector(settings, guard)
    registry = registry or load_builtin_checks()
    if check_robots and not await robots_allows(settings, guard, url):
        return ResearchResult(url=url, status="skipped_robots")
    try:
        ctx = await collector.collect(uuid.uuid4(), {"url": url})
    except CollectorError as exc:
        return ResearchResult(url=url, status="failed", error_code=exc.code)
    assert isinstance(ctx, WebContext)
    try:
        checks = research_checks(registry)
        result = await run_checks(guard_context(ctx), checks)
    finally:
        await ctx.aclose()
    return ResearchResult(
        url=url,
        status="done",
        checks_run=len(checks),
        checks_failed=result.failed,
        meta={k: ctx.meta[k] for k in META_KEYS if k in ctx.meta},
        findings=[
            {
                "check_id": f.check_id,
                "severity": str(f.severity),
                "category": str(f.category),
                "evidence": f.evidence,
            }
            for f in result.findings
        ],
    )

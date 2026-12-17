"""Araştırma profilinin Faz 2 kısmı: siteyi gerçek tarayıcıda bir ziyaretçi gibi gezer.

Sadece iki modül çalışır: render (sayfaları açar, ekran ölçer) ve huni (kayıt/fiyat sayfasına
linklerden yürür, form göndermez). Kapalı olanlar: yönetim rotası yoklaması
(`deep_admin_route_probes = 0`), kaynak haritası ve rota manifestosu çekme (`fetch_files`),
ekran görüntüsü kaydı (asset deposu yok), hız/dış görünürlük/link/kıyas/gizlilik modülleri.
Güvenlik bulguları çıktıya girmez (`is_research_safe`, en fazla Faz 2).

Faz 1'de toplanan bağlam yeniden toplanmaz: aynı `WebContext` render modülüne verilir, yoklama
engeli (`allowed_probe_paths`) onda zaten açıktır. Modüller bitince Faz 1 bulguları normal derin
taramadaki render kurallarıyla doğrulanır (`verification`): ör. viewport JS ile ekleniyorsa
`web.meta.viewport_missing` `refuted` olur.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from launchcheck.checks.base import Finding, TargetType
from launchcheck.checks.registry import Registry
from launchcheck.collectors.web_collector import WebContext
from launchcheck.config import Settings
from launchcheck.deep.context import DeepContext, ParentFinding
from launchcheck.deep.funnel_module import FunnelModule
from launchcheck.deep.modules import DeepModule, ModuleOutput
from launchcheck.deep.render_module import RenderModule
from launchcheck.deep.verification import RENDER_RULES
from launchcheck.research.profile import DEEP_PHASE, is_research_safe
from launchcheck.security.ssrf import UrlGuard

# Rapora geçen Faz 2 özetleri (içerik değil, sayılar)
META_KEYS = ("render", "deep_blocked")


def research_settings(settings: Settings) -> Settings:
    """Tarayıcının açacağı yönetim rotası adayı sayısı sıfır: sadece linklerden gidilir."""
    return settings.model_copy(update={"deep_admin_route_probes": 0})


def research_modules(settings: Settings, guard: UrlGuard, base: WebContext) -> list[DeepModule]:
    async def reuse(_url: str) -> WebContext:
        return base

    return [
        RenderModule(settings=settings, guard=guard, collect_base=reuse, fetch_files=False),
        FunnelModule(settings=settings, guard=guard),
    ]


@dataclass
class DeepResult:
    findings: list[Finding] = field(default_factory=list)
    checks_run: int = 0
    checks_failed: list[str] = field(default_factory=list)
    failed_modules: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    # Faz 1 check_id → confirmed | refuted | escalated (kural karar veremediyse yok)
    verification: dict[str, str] = field(default_factory=dict)


async def deep_research(
    base: WebContext,
    target_url: str,
    settings: Settings,
    guard: UrlGuard,
    registry: Registry,
    modules: Sequence[DeepModule] | None = None,
    phase1: Sequence[Finding] = (),
) -> DeepResult:
    """Modülleri sırayla (tek tarayıcı şeridi) çalıştırır. Bir modülün hatası veya süresinin
    dolması diğerini durdurmaz; render başarısız olursa huni ana sayfadan dener ya da atlar."""
    rs = research_settings(settings)
    modules = list(modules) if modules is not None else research_modules(rs, guard, base)
    parents = [ParentFinding(f.check_id, f.severity, f.category, dict(f.evidence)) for f in phase1]
    ctx = DeepContext(
        target_type=TargetType.WEB,
        target_label=target_url,
        target_url=target_url,
        parent_findings=parents,
    )
    result = DeepResult()
    for module in modules:
        out = ModuleOutput()
        try:
            async with asyncio.timeout(module.budget_s(rs)):
                await module.run(ctx, out)
        except Exception as exc:  # zaman aşımı dahil: elindekiyle devam
            result.failed_modules.append(f"{module.name}:{type(exc).__name__}")
        result.findings.extend(out.findings)
    # DeepContext.aclose() çağrılmaz: `base`'i Faz 1 tarafı (research_scan) kapatır.
    deep_checks = [c for c in registry.all() if c.phase == DEEP_PHASE]
    safe = {c.id for c in deep_checks if is_research_safe(c, DEEP_PHASE)}
    names = {m.name for m in modules}
    result.checks_run = len([c for c in deep_checks if c.id in safe and c.module in names])
    result.findings = [f for f in result.findings if f.check_id in safe]
    result.checks_failed = [c for c in ctx.meta.get("checks_failed", []) if c in safe]
    result.meta = {k: ctx.meta[k] for k in META_KEYS if k in ctx.meta}
    result.verification = verify(ctx)
    return result


def verify(ctx: DeepContext) -> dict[str, str]:
    out: dict[str, str] = {}
    for parent in ctx.parent_findings:
        rule = RENDER_RULES.get(parent.check_id)
        decision = rule(ctx, parent) if rule is not None else None
        if decision is not None:
            out[parent.check_id] = str(decision)
    return out

"""SSRF (docs/PHASE3-ASAMA1.md §7.2): sunucu, dışarıdan verilen bir adresi kendisi çekiyor mu.

Her yol için TEK bir GET: URL kabul eden yaygın parametrelerin hepsine aynı tahmin edilemez kanarya
adının farklı alt yolları verilir (`/p0`, `/p1`...). Kanaryaya o ad için gelen isabetin yolu, hangi
parametrenin sorunlu olduğunu söyler. Biz kanaryaya istek atmayız; isabet yalnızca hedef sunucudan
gelebilir. İç adreslere (metadata vb.) asla yönlendirmeyiz: dışarıyı çekebilen sunucu içeriyi de
çekebilir; bu çeviri `escalation` metnindedir.
"""

import asyncio
import time
from typing import Any, ClassVar
from urllib.parse import urlencode

from launchcheck.active.context import ActiveContext
from launchcheck.active.engine.canary import Canary
from launchcheck.active.model import register_active
from launchcheck.active.packs.generic._common import endpoints, root, safe_get
from launchcheck.active.packs.generic.exposure import GenericCheck
from launchcheck.active.results import Skipped, SkipReason
from launchcheck.checks.base import Finding, Severity
from launchcheck.config import get_settings

POLL_S = 1.0
NEXT_IMAGE = "/_next/image"  # Next.js görsel optimizasyonu: url + w + q zorunlu


@register_active
class Ssrf(GenericCheck):
    id: ClassVar[str] = "active.generic.ssrf"
    default_severity: ClassVar[Severity] = Severity.CRITICAL

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        if ctx.canary is None:
            raise Skipped(SkipReason.CANARY_NOT_CONFIGURED)
        settings = get_settings()
        base = root(ctx)
        params = list(dict.fromkeys(settings.phase3_ssrf_params))
        paths = [u.removeprefix(base) or "/" for u in endpoints(ctx, 10)]
        paths += [p for p in settings.phase3_ssrf_paths if p not in paths]
        probes: dict[str, tuple[str, Canary, list[str]]] = {}
        for path in paths:
            canary = ctx.canary.new(ctx.scan_id)
            names = ["url"] if path == NEXT_IMAGE else params
            query = {name: f"{canary.url}p{i}" for i, name in enumerate(names)}
            if path == NEXT_IMAGE:
                query |= {"w": "64", "q": "75"}
            await safe_get(ctx, f"{base}{path}?{urlencode(query)}")
            probes[canary.label] = (path, canary, names)
        hits = await self._wait_for_hits(ctx, probes, settings.phase3_canary_wait_s)
        if not hits:
            return []
        evidence: list[dict[str, Any]] = []
        for label, records in hits.items():
            path, _, names = probes[label]
            for hit in records[:3]:
                index = hit.get("path", "").lstrip("/").removeprefix("p")
                param = names[int(index)] if index.isdigit() and int(index) < len(names) else None
                evidence.append(
                    {
                        "path": path,
                        "param": param,
                        "source_ip": hit.get("ip"),
                        "method": hit.get("method"),
                        "at": hit.get("at"),
                    }
                )
        return [self.finding({"hits": evidence[:10], "proof": "kanarya isabeti"})]

    @staticmethod
    async def _wait_for_hits(
        ctx: ActiveContext, probes: dict[str, Any], wait_s: float
    ) -> dict[str, list[dict[str, Any]]]:
        """Sunucuların çoğu adresi hemen çeker; kuyrukla çekenler için `wait_s` boyunca bakılır."""
        assert ctx.canary is not None
        deadline = time.monotonic() + wait_s
        while True:
            found = {}
            for label in probes:
                records = await ctx.canary.hits(label)
                if records:
                    found[label] = records
            if found or time.monotonic() >= deadline:
                return found
            await ctx.client.killswitch.check()  # beklerken de iptal edilebilir
            await asyncio.sleep(POLL_S)

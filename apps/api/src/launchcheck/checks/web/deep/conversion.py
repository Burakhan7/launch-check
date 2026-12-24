"""Çizilen sayfada satış engelleri: web.conversion.header_cta_offsite ve
web.trust.social_proof_missing.

İkisi de render'ın zaten açtığı sayfaya bakar; yeni istek, tıklama veya gezinti yok.
Header düğmesinin vurgusu hesaplanmış stilden, sosyal kanıt görünür metinden gelir; Faz 1
sunucu HTML'i ikisini de vermez.
Spec: docs/specs/web.conversion.header_cta_offsite.md, docs/specs/web.trust.social_proof_missing.md
"""

import re
from typing import Any
from urllib.parse import unquote, urlsplit

from launchcheck.checks.base import Category, Finding, FragmentFn, Severity
from launchcheck.checks.registry import register
from launchcheck.checks.shared import keywords
from launchcheck.checks.shared.domains import same_site
from launchcheck.checks.shared.text import fold, tokens
from launchcheck.checks.web.deep._common import RenderCheck, path_of
from launchcheck.config import get_settings
from launchcheck.deep.context import DeepContext
from launchcheck.deep.render_data import HeaderAction, RenderData, RenderedPage

DISCORD_INSTALL_PATHS = ("/oauth2/authorize", "/api/oauth2/authorize")


def _split(url: str) -> tuple[str, str]:
    try:
        parts = urlsplit(url)
    except ValueError:
        return "", ""
    return (parts.hostname or "").lower(), parts.path or "/"


def _host_in(host: str, domains: list[str] | tuple[str, ...]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def _bare(host: str) -> str:
    return host[4:] if host.startswith("www.") else host


# --- web.conversion.header_cta_offsite


def is_install(href: str, site_host: str) -> bool:
    """Ürünün kendisi: Discord OAuth kurulumu veya aynı sitenin /install yolu."""
    host, path = _split(href)
    if _host_in(host, ("discord.com",)) and path.rstrip("/") in DISCORD_INSTALL_PATHS:
        return True
    return bool(host) and same_site(host, site_host) and path.rstrip("/") == "/install"


def community_host(href: str, site_host: str) -> str:
    """Topluluk/sosyal hedefin host'u ("www." atılmış); değilse boş. discord.com yalnızca
    /invite yolunda topluluktur."""
    host, path = _split(href)
    if not host or same_site(host, site_host) or is_install(href, site_host):
        return ""
    if not _host_in(host, get_settings().web_community_hosts):
        return ""
    if _host_in(host, ("discord.com",)) and not path.startswith("/invite"):
        return ""
    return _bare(host)


def is_start(action: HeaderAction, site_host: str) -> bool:
    if action.href and is_install(action.href, site_host):
        return True
    if action.text and keywords.has("header_start.texts", fold(action.text)):
        return True
    host, path = _split(action.href)
    if not host or not same_site(host, site_host):
        return False
    return keywords.has("header_start.paths", fold(unquote(path)))


@register
class HeaderCtaOffsite(RenderCheck):
    id = "web.conversion.header_cta_offsite"
    category = Category.CONVERSION
    default_severity = Severity.MEDIUM

    async def check(self, ctx: DeepContext, data: RenderData) -> list[Finding]:
        home = data.home
        if home is None or home.bot_challenge:
            return []
        site_host, _ = _split(home.final_url or home.url)
        # Adresi olmayan JS düğmesi (tema, arama, menü) hedef taşımaz; vurgu kuralına girmez
        prominent = [a for a in home.header_actions if a.prominent and a.href]
        if not prominent:
            return []
        hosts = [community_host(a.href, site_host) for a in prominent]
        if not all(hosts):
            return []
        if any(is_start(a, site_host) for a in home.header_actions):
            return []
        evidence = {
            "page": path_of(home.url),
            "button": prominent[0].text[:80],
            "host": hosts[0],
            "start_in_header": False,
        }
        return [self.finding(evidence)]

    def text_params(self, evidence: dict[str, Any], fragment: FragmentFn) -> dict[str, str]:
        return {
            "button": str(evidence.get("button") or ""),
            "host": str(evidence.get("host") or ""),
        }


# --- web.trust.social_proof_missing

# Puan yıldızı: en az üç yıldız yan yana ("★★★★★") ya da yanında puan ("4.8 ★", "★ 4,9").
# Tek yıldız ikon/logo/bildirim simgesidir, kanıt değildir (harkstar.com gece taraması,
# 22 Ara 2026: bildirim ekranı taklidindeki "★ My Shop").
STAR_RATING_RE = re.compile(
    r"[★⭐]{3,}|[★⭐]\s*[0-5][.,]\d(?!\d)|(?<![\d.,])[0-5](?:[.,]\d)?\s*[★⭐]"
)
# "10k", "10,000", "1.200", "500+"
NUMBER = r"\d{1,3}(?:[.,]\d{3})*(?:[.,]\d+)?\s?[km]?\+?"
NUMBER_BEFORE = re.compile(NUMBER + r"\s*$")
NUMBER_AFTER = re.compile(r"^\s*" + NUMBER + r"(?![a-z0-9])")
SCHEMA_RE = re.compile(r'"(?:AggregateRating|Review)"|"aggregateRating"')
SCHEMA_TYPES = ("aggregaterating", "review")
CHECKED = ["words", "headings", "stars", "schema", "count", "quote", "badge"]


def has_count(folded: str) -> bool:
    """Önek bir sayının yanında: "used by 10,000", "1.200 kullanici", "trusted by 2k"."""
    pattern = keywords.pattern("social_proof.count_prefix")
    if pattern is None:
        return False
    for m in pattern.finditer(folded):
        if NUMBER_BEFORE.search(folded[max(0, m.start() - 20) : m.start()]):
            return True
        if NUMBER_AFTER.match(folded[m.end() : m.end() + 20]):
            return True
    return False


def has_social_proof(page: RenderedPage) -> bool:
    folded = fold(page.text)
    if keywords.has("social_proof.words", folded) or keywords.has("social_proof.badges", folded):
        return True
    for heading in page.sd.headings:
        h = fold(heading)
        if keywords.has("social_proof.heading_words", h) or keywords.has(
            "social_proof.logo_headings", h
        ):
            return True
    if STAR_RATING_RE.search(page.text):
        return True
    if any(keywords.has("social_proof.stars", fold(label)) for label in page.star_labels):
        return True
    if any(SCHEMA_RE.search(block) for block in page.jsonld):
        return True
    if any(t.lower().rstrip("/").rsplit("/", 1)[-1] in SCHEMA_TYPES for t in page.microdata):
        return True
    if has_count(folded) or page.named_quotes > 0:
        return True
    hosts = [_split(u)[0] for u in page.external_links] + [h.lower() for h in page.loaded_hosts]
    return any(_host_in(h, get_settings().web_social_proof_hosts) for h in hosts if h)


COMPARISON_SEGMENT_RE = re.compile(
    r"^(?:compare|comparison|comparisons|vs|versus|alternatives?)$|(?:^|-)(?:vs|versus)(?:-|$)"
)


def is_comparison_page(url: str) -> bool:
    """Rakiplerin fiyatlarını listeleyen karşılaştırma sayfası: oradaki fiyatlar ürünün değil
    (mailclean.app gece taraması, 21 Ara 2026: /compare tablosunda Clean Email, SaneBox...)."""
    _, path = _split(url)
    segments = [unquote(s).lower() for s in path.split("/") if s]
    return any(COMPARISON_SEGMENT_RE.search(s) for s in segments)


def is_sales_page(url: str) -> bool:
    """Ana sayfa ya da yolu fiyat/ürün/mağaza diyen sayfa (`pricing_pages` kelimeleri)."""
    _, path = _split(url)
    if path in ("", "/"):
        return True
    return keywords.has("pricing_pages", " ".join(tokens(unquote(path))))


@register
class SocialProofMissing(RenderCheck):
    id = "web.trust.social_proof_missing"
    category = Category.CONVERSION
    default_severity = Severity.MEDIUM

    async def check(self, ctx: DeepContext, data: RenderData) -> list[Finding]:
        pages = [p for p in data.pages if not p.bot_challenge]
        if not pages:
            return []
        # Ana sayfa ve fiyat/ürün yolu dışındaki sayfaların fiyatı, sitede başka bir ücretli
        # sinyal (fiyat sayfası, "pricing/buy" sözü) varsa sayılır: tek sinyal sayfadaki
        # sayılarsa bunlar demo/örnek tutarlardır (forkscript.com gece taraması, 23 Ara 2026:
        # /forkrace/ "çift ödeme" demosundaki $98.00).
        paid = ctx.funnel is None or any(s != "prices_on_site" for s in ctx.funnel.paid_signals)
        home = data.home
        own = [
            p
            for p in pages
            if not is_comparison_page(p.url) and (paid or p is home or is_sales_page(p.url))
        ]
        rendered = sum(p.sd.prices for p in own)
        pricing = ctx.funnel.pricing if ctx.funnel else []
        funnel = sum(p.prices for p in pricing if not is_comparison_page(p.page))
        prices = max(rendered, funnel)
        if prices <= 0 or any(has_social_proof(p) for p in pages):
            return []
        priced = next((p for p in own if p.sd.prices > 0), own[0] if own else pages[0])
        evidence = {"page": path_of(priced.url), "prices": prices, "checked": list(CHECKED)}
        return [self.finding(evidence, Severity.MEDIUM if prices >= 2 else Severity.LOW)]

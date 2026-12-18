"""Çizilen sayfada yasal linkler: web.render.privacy_missing ve web.render.terms_missing.

Faz 1 `web.legal.*` sunucu HTML'ine ve JS paketindeki rota dizesine bakar; JS ile çizilen
sitede ikisi de susar. Bunlar tarayıcının çizdiği DOM'daki link adreslerine, link metinlerine
(`link_labels`) ve görünür düğme etiketlerine (`sd.actions`) bakar. Yeni gezinti yok.
Spec: docs/specs/web.render.privacy_missing.md, docs/specs/web.render.terms_missing.md
"""

from collections.abc import Iterator
from urllib.parse import unquote, urlsplit

from launchcheck.checks.base import Category, Finding, Severity
from launchcheck.checks.registry import register
from launchcheck.checks.shared import keywords
from launchcheck.checks.shared.text import fold
from launchcheck.checks.web.deep._common import RenderCheck, page_list
from launchcheck.config import get_settings
from launchcheck.deep.context import DeepContext
from launchcheck.deep.render_data import RenderData, RenderedPage

COMMERCE_HOSTS = ("stripe.com", "paddle.com", "lemonsqueezy.com")


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _host_in(host: str, domains: list[str] | tuple[str, ...]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def _path(url: str) -> str:
    try:
        return fold(unquote(urlsplit(url).path))
    except ValueError:
        return ""


def _last_segment(path: str) -> str:
    return path.rstrip("/").rsplit("/", 1)[-1]


def is_privacy(url: str, text: str) -> bool:
    if url and _host_in(_host(url), get_settings().web_privacy_policy_hosts):
        return True
    return keywords.has("legal.privacy", fold(text)) or keywords.has("legal.privacy", _path(url))


def is_terms(url: str, text: str, *, empty_text_rule: bool) -> bool:
    """`/legal` + "Privacy" terms değildir. "Legal"/"Yasal" metni terms'tir; metni boş `/legal`
    de (`empty_text_rule`: adresin metni link_labels'ta yoksa ya da metin gerçekten boşsa)."""
    folded = fold(text).strip()
    path = _path(url)
    if keywords.has("legal.terms", folded) or keywords.has("legal.terms", path):
        return True
    if keywords.has("legal.legal_words", folded):
        return True
    if not empty_text_rule or folded or not url:
        return False
    return keywords.has("legal.legal_words", _last_segment(path))


def _pages(data: RenderData) -> list[RenderedPage]:
    return [p for p in data.pages if not p.bot_challenge]


def _link_sources(page: RenderedPage) -> Iterator[tuple[str, str, bool]]:
    """(adres, metin, boş metin kuralı). Metni link_labels'ta olan adres, adres listelerinde
    ikinci kez "metni boş" sayılmaz."""
    labelled = {label.url for label in page.link_labels}
    for label in page.link_labels:
        yield label.url, label.text, True
    for url in [*page.internal_links, *page.priority_links, *page.external_links]:
        yield url, "", url not in labelled
    for action in page.sd.actions:
        yield "", action, False


def found_privacy(pages: list[RenderedPage]) -> bool:
    return any(is_privacy(url, text) for p in pages for url, text, _ in _link_sources(p))


def found_terms(pages: list[RenderedPage]) -> bool:
    return any(
        is_terms(url, text, empty_text_rule=rule)
        for p in pages
        for url, text, rule in _link_sources(p)
    )


def has_commerce(pages: list[RenderedPage]) -> bool:
    """Fiyat, kayıt/hesap açma veya ödeme sağlayıcısı. Gövde metnindeki "ücretli" sayılmaz."""
    for page in pages:
        if page.sd.prices > 0:
            return True
        texts = [*page.sd.actions, *(label.text for label in page.link_labels)]
        if any(keywords.has("login.texts", fold(t)) for t in texts if t):
            return True
        urls = [*page.internal_links, *page.priority_links, *(lb.url for lb in page.link_labels)]
        if any(keywords.has("login.paths", _path(u)) for u in urls):
            return True
        hosts = [*(_host(u) for u in page.external_links), *page.loaded_hosts]
        if any(_host_in(h.lower(), COMMERCE_HOSTS) for h in hosts if h):
            return True
    return False


class _RenderedLegalCheck(RenderCheck):
    category = Category.PROD_READINESS
    default_severity = Severity.LOW
    parent_id: str
    commerce_raises: bool = False

    def present(self, pages: list[RenderedPage]) -> bool:
        raise NotImplementedError

    async def check(self, ctx: DeepContext, data: RenderData) -> list[Finding]:
        if any(f.check_id == self.parent_id for f in ctx.parent_findings):
            return []
        pages = _pages(data)
        if not pages or self.present(pages):
            return []
        commerce = has_commerce(pages)
        evidence = {
            "pages": page_list(pages),
            "severity_reason": "commerce" if commerce else "no_commerce",
        }
        severity = Severity.MEDIUM if commerce and self.commerce_raises else Severity.LOW
        return [self.finding(evidence, severity)]


@register
class RenderedPrivacyMissing(_RenderedLegalCheck):
    id = "web.render.privacy_missing"
    parent_id = "web.legal.privacy_missing"
    commerce_raises = True

    def present(self, pages: list[RenderedPage]) -> bool:
        return found_privacy(pages)


@register
class RenderedTermsMissing(_RenderedLegalCheck):
    id = "web.render.terms_missing"
    parent_id = "web.legal.terms_missing"

    def present(self, pages: list[RenderedPage]) -> bool:
        return found_terms(pages)

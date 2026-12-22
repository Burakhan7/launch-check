"""web.funnel.manual_payment: ücretli ürünün satın alma yolu e-posta ve elle ödeme.

Faz 1, ağ yok: toplanmış sayfaların HTML'i. E-posta adresine yazılmaz, bağlantı açılmaz.
Spec: docs/specs/web.funnel.manual_payment.md
"""

from typing import Any
from urllib.parse import urlsplit

from selectolax.lexbor import LexborHTMLParser

from launchcheck.checks.base import Category, Finding, FragmentFn, Severity
from launchcheck.checks.registry import register
from launchcheck.checks.shared import keywords
from launchcheck.checks.shared.text import fold, squash
from launchcheck.checks.web import _pricing as pr
from launchcheck.checks.web._common import WebCheck, page_tree
from launchcheck.collectors.web_collector import WebContext

# Kartla, abonelikle ya da mağazadan otomatik satış yapan ödeme ve satış kanalları
CHECKOUT_HOSTS = (
    "stripe.com",
    "paddle.com",
    "lemonsqueezy.com",
    "gumroad.com",
    "polar.sh",
    "fastspring.com",
    "onfastspring.com",
    "chargebee.com",
    "paypal.com",
    "myshopify.com",
    "iyzico.com",
    "iyzipay.com",
    "paytr.com",
    "apps.apple.com",
    "play.google.com",
    "apps.microsoft.com",
    "itch.io",
    "steampowered.com",
)
MAX_METHODS = 3
# Ödeme yöntemi ile talimat aynı metin düğümünde ya da bu kadar karakter içinde olmalı
NEAR_CHARS = 60


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def has_checkout(tree: LexborHTMLParser) -> bool:
    for node in tree.css("script[src], a[href], form[action], iframe[src]"):
        attrs = node.attributes
        url = str(attrs.get("src") or attrs.get("href") or attrs.get("action") or "")
        host = _host(url)
        if host and any(host == d or host.endswith("." + d) for d in CHECKOUT_HOSTS):
            return True
    return False


def mailto_buy_links(tree: LexborHTMLParser) -> list[str]:
    """Metni satın alma diyen `mailto:` bağlantıları ("Email to buy a licence")."""
    out = []
    for node in tree.css("a[href]"):
        href = str(node.attributes.get("href") or "").strip().lower()
        if not href.startswith("mailto:"):
            continue
        text = squash(node.text(deep=True) or "") or str(node.attributes.get("aria-label") or "")
        if text and keywords.has("manual_payment.buy_words", fold(text)):
            out.append(text[:80])
    return out


def manual_methods(html: str) -> list[str]:
    """Talimatla birlikte geçen elle ödeme yöntemleri ("We reply with Zelle payment details",
    "pay by bank transfer", "IBAN'a havale"). Yöntemin adı tek başına yetmez."""
    text = pr.page_text(pr.clean_tree(html, drop_struck=False).body)
    methods = keywords.pattern("manual_payment.methods")
    instructions = keywords.pattern("manual_payment.instructions")
    if methods is None or instructions is None:
        return []
    near = [(m.start(), m.end()) for m in instructions.finditer(text.flat)]
    found: list[str] = []
    for match in methods.finditer(text.flat):
        node = text.node_at(match.start())
        for start, end in near:
            same = text.node_at(start) == node
            close = start - NEAR_CHARS <= match.end() and match.start() <= end + NEAR_CHARS
            if same or close:
                name = match.group(0).strip()
                if name not in found:
                    found.append(name)
                break
    return found


@register
class ManualPayment(WebCheck):
    id = "web.funnel.manual_payment"
    category = Category.CONVERSION
    default_severity = Severity.MEDIUM

    async def check(self, ctx: WebContext) -> list[Finding]:
        hit: dict[str, Any] | None = None
        for page in ctx.pages or []:
            tree = page_tree(ctx, page)
            if has_checkout(tree):
                return []
            if hit is not None:
                continue
            links = mailto_buy_links(tree)
            methods = manual_methods(page.html)
            if not links and not methods:
                continue
            clean = pr.clean_tree(page.html, drop_struck=False)
            if not pr.find_prices(pr.page_text(clean.body)):
                continue  # fiyatı olmayan sayfa: ücretli ürünün satın alma yolu değil
            hit = {
                "page": urlsplit(page.url).path or "/",
                "mailto_buy": bool(links),
                "methods": methods[:MAX_METHODS],
            }
        return [self.finding(hit)] if hit else []

    def text_params(self, evidence: dict[str, Any], fragment: FragmentFn) -> dict[str, str]:
        return {"page": str(evidence.get("page", "/"))}

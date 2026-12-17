"""web.trust.personal_contact_only: ücretli üründe görünen tek iletişim yolu serbest posta adresi.

Faz 1, ağ yok: toplanmış sayfaların HTML'i. Form gönderilmez, adrese istek atılmaz.
Kanıta yalnızca serbest posta alan adı yazılır (adres, yerel kısım ve görünen ad asla).
Spec: docs/specs/web.trust.personal_contact_only.md
"""

import json
import re
from typing import Any
from urllib.parse import unquote, urlsplit

from selectolax.lexbor import LexborHTMLParser, LexborNode

from launchcheck.checks.base import Category, Finding, FragmentFn, Severity
from launchcheck.checks.registry import register
from launchcheck.checks.shared import keywords
from launchcheck.checks.shared.domains import registered_domain
from launchcheck.checks.shared.text import fold, squash
from launchcheck.checks.web import _pricing as pr
from launchcheck.checks.web._common import WebCheck, page_tree
from launchcheck.collectors.web_collector import PageSnapshot, WebContext
from launchcheck.config import get_settings

PAYMENT_PROVIDERS = ("stripe.com", "js.stripe.com", "paddle.com", "lemonsqueezy.com")
CHROME_SELECTOR = "footer, header, address, [role=contentinfo]"
SHORT_SELECTOR = "button, a, h1, h2, h3"
PLAN_CLASS_RE = re.compile(r"plan|price|pricing", re.IGNORECASE)
# Kısa öğe / kısa footer satırı üst sınırı
SHORT_CHARS = 80
EMAIL_RE = re.compile(r"[a-z0-9._%+-]+@([a-z0-9-]+(?:\.[a-z0-9-]+)+)")
LEGAL_SUFFIX_RE = re.compile(r"(?<![a-z0-9])(?:ltd|llc|inc|gmbh|a\.s|sti|limited)(?![a-z0-9])")
COPYRIGHT_RE = re.compile(r"©|\(c\)|(?<![a-z])copyright(?![a-z])|(?<![a-z])telif(?![a-z])")
COPYRIGHT_STRIP_RE = re.compile(r"©|\(c\)|copyright|telif|\b(?:19|20)\d{2}\b")
WORD_RE = re.compile(r"[a-z0-9]+")
MAX_DOMAINS = 3
MIN_PART_CHARS = 4  # "3 karakterden uzun"


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _provider(host: str) -> bool:
    return any(host == d or host.endswith("." + d) for d in PAYMENT_PROVIDERS)


def _text(node: LexborNode) -> str:
    return squash(node.text(deep=True) or "")


def paid_signal(tree: LexborHTMLParser, html: str) -> str | None:
    """provider > price > plan (önem provider'da yükselir)."""
    for node in tree.css("script[src], a[href]"):
        url = node.attributes.get("src") or node.attributes.get("href") or ""
        if _provider(_host(str(url))):
            return "provider"
    clean = pr.clean_tree(html, drop_struck=False)
    if pr.find_prices(pr.page_text(clean.body)):
        return "price"
    for node in tree.css("*"):
        short = node.tag in ("button", "a", "h1", "h2", "h3")
        classy = PLAN_CLASS_RE.search(
            f"{node.attributes.get('class') or ''} {node.attributes.get('id') or ''}"
        )
        if not (short or classy) or node.tag in ("script", "style"):
            continue
        text = _text(node)
        if text and len(text) <= SHORT_CHARS and keywords.has("pricing.plan_words", fold(text)):
            return "plan"
    return None


def _emails(text: str) -> list[str]:
    return [m.group(1).rstrip(".") for m in EMAIL_RE.finditer(fold(text))]


def mail_domains(page: PageSnapshot, tree: LexborHTMLParser) -> list[str]:
    """Aranan yerlerdeki adreslerin alan adları: mailto (her yer), footer/header/address,
    iletişim yolundaki sayfanın tamamı. Gövde paragrafı sayılmaz."""
    found: list[str] = []
    for node in tree.css("a[href]"):
        href = str(node.attributes.get("href") or "")
        if href.lower().startswith("mailto:"):
            found += _emails(unquote(href[7:].split("?", 1)[0]))
    for node in tree.css(CHROME_SELECTOR):
        found += _emails(node.text(deep=True) or "")
    if keywords.has("contact.paths", fold(urlsplit(page.url).path)):
        clean = pr.clean_tree(page.html, drop_struck=False)
        if clean.body is not None:
            found += _emails(clean.body.text(deep=True) or "")
    return found


def has_contact_form(tree: LexborHTMLParser) -> bool:
    for form in tree.css("form"):
        if form.css_first("input[type=email]") is not None:
            return True
        labels = [_text(n) for n in form.css("button, legend, h1, h2, h3, h4, h5, h6")]
        labels += [
            str(n.attributes.get("value") or "")
            for n in form.css("input[type=submit], input[type=button]")
        ]
        if any(keywords.has("contact.actions", fold(t)) for t in labels if t):
            return True
    return False


def has_contact_link(tree: LexborHTMLParser, site: str) -> bool:
    for node in tree.css("a[href]"):
        href = str(node.attributes.get("href") or "")
        if href.lower().startswith(("mailto:", "tel:", "javascript:")):
            continue
        host = _host(href)
        if host and registered_domain(host) != site:
            continue
        path = urlsplit(href).path if "://" in href or href.startswith("/") else "/" + href
        if keywords.has("contact.paths", fold(unquote(path))):
            return True
    return False


def _jsonld_types(data: Any) -> list[tuple[set[str], str]]:
    out = []
    if isinstance(data, list):
        for item in data:
            out += _jsonld_types(item)
    elif isinstance(data, dict):
        kind = data.get("@type")
        kinds = {str(k) for k in (kind if isinstance(kind, list) else [kind]) if k}
        out.append((kinds, str(data.get("name") or "").strip()))
        for value in data.values():
            if isinstance(value, (dict, list)):
                out += _jsonld_types(value)
    return out


def has_jsonld_org(tree: LexborHTMLParser) -> bool:
    for node in tree.css('script[type="application/ld+json"]'):
        try:
            data = json.loads(node.text(deep=True) or "")
        except (ValueError, TypeError):
            continue
        for kinds, name in _jsonld_types(data):
            if name and kinds & {"Organization", "LocalBusiness"}:
                return True
    return False


def has_legal_suffix(tree: LexborHTMLParser) -> bool:
    for chrome in tree.css("footer, header, [role=contentinfo]"):
        for node in [chrome, *chrome.traverse(include_text=False)]:
            text = _text(node)
            if text and len(text) <= SHORT_CHARS and LEGAL_SUFFIX_RE.search(fold(text)):
                return True
    return False


def _has_name_part(text: str) -> bool:
    parts = WORD_RE.findall(COPYRIGHT_STRIP_RE.sub(" ", text))
    return any(len(p) >= MIN_PART_CHARS for p in parts)


def copyright_line(tree: LexborHTMLParser) -> str | None:
    """Telif işareti taşıyan metin düğümünden başlayıp adı da içeren en kısa satır."""
    body = tree.body
    if body is None:
        return None
    best: str | None = None
    for node in body.traverse(include_text=True):
        if node.tag != "-text" or not COPYRIGHT_RE.search(fold(node.text_content or "")):
            continue
        element = node.parent
        for _ in range(3):  # metin düğümü + en fazla 2 üst öğe ("© 2026 <span>Ad</span>")
            if element is None or element.tag in ("script", "style", "noscript"):
                break
            text = fold(_text(element))
            if len(text) > SHORT_CHARS * 2:
                break
            if _has_name_part(text):
                if best is None or len(text) < len(best):
                    best = text
                break
            element = element.parent
    return best


def copyright_overlaps(line: str, site: str, tree: LexborHTMLParser) -> bool:
    words = WORD_RE.findall(COPYRIGHT_STRIP_RE.sub(" ", line))
    parts = {w for w in words if len(w) >= MIN_PART_CHARS}
    label = site.split(".", 1)[0]
    names = []
    for selector in ("title", "h1"):
        node = tree.css_first(selector)
        if node is not None:
            names += WORD_RE.findall(fold(_text(node)))
    name_words = {w for w in names if len(w) >= MIN_PART_CHARS}
    joined = "".join(words)
    if parts & name_words:
        return True
    return bool(label) and (any(p in label for p in parts) or bool(joined and joined in label))


@register
class PersonalContactOnly(WebCheck):
    id = "web.trust.personal_contact_only"
    category = Category.CONVERSION
    default_severity = Severity.LOW

    async def check(self, ctx: WebContext) -> list[Finding]:
        pages = ctx.pages or []
        if not pages:
            return []
        site = registered_domain(_host(ctx.final_url) or _host(pages[0].url))
        free = {d.lower() for d in get_settings().web_free_mail_domains}
        signals: set[str] = set()
        free_found: set[str] = set()
        first_page = ""
        copyright_mismatch = False
        for page in pages:
            tree = page_tree(ctx, page)
            signal = paid_signal(tree, page.html)
            if signal:
                signals.add(signal)
            if has_contact_form(tree) or has_contact_link(tree, site):
                return []
            if has_jsonld_org(tree) or has_legal_suffix(tree):
                return []
            line = copyright_line(tree)
            if line is not None:
                if copyright_overlaps(line, site, tree):
                    return []
                copyright_mismatch = True
            for domain in mail_domains(page, tree):
                registered = registered_domain(domain)
                if registered not in free:
                    # Alan adına ait (veya başka bir kurumsal) adres: tek yol serbest posta değil
                    return []
                free_found.add(registered)
                first_page = first_page or (urlsplit(page.url).path or "/")
        if not free_found or not signals:
            return []
        signal = next(s for s in ("provider", "price", "plan") if s in signals)
        evidence = {
            "page": first_page,
            "mail_domains": sorted(free_found)[:MAX_DOMAINS],
            "paid_signal": signal,
            "copyright_mismatch": copyright_mismatch,
        }
        severity = Severity.MEDIUM if signal == "provider" else Severity.LOW
        return [self.finding(evidence, severity)]

    def text_params(self, evidence: dict[str, Any], fragment: FragmentFn) -> dict[str, str]:
        return {"domain": ", ".join(str(d) for d in evidence.get("mail_domains") or [])}

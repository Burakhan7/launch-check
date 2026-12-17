"""Sunucu HTML'inden fiyat, dönem ve indirim iddiası çıkarma (ağ yok).

`web.funnel.annual_discount_mismatch` ve `web.trust.personal_contact_only` kullanır. Metin,
düğüm sırasıyla tek bir dizeye dizilir (düğümler arası `\\n`); her fiyat ve işaret bu dizideki
konumuyla ve ait olduğu metin düğümüyle tutulur. Dönem kelimeleri `keywords/<dil>.yaml` →
`pricing.*` listelerindedir.
"""

import bisect
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from functools import cached_property, lru_cache

from selectolax.lexbor import LexborHTMLParser, LexborNode

from launchcheck.checks.shared import keywords
from launchcheck.checks.shared.text import fold, squash

SKIP_TAGS = "script, style, noscript, template"
STRUCK_TAGS = "s, del, strike"
# Para birimi sayının en fazla bu kadar karakter yanında olmalı
CURRENCY_GAP = 8
# Bir fiyatın penceresi: metin düğümü + iki yanında bu kadar karakter
WINDOW = 40

NUMBER_RE = re.compile(
    r"(?<![\d.,])(\d{1,3}(?:[ .,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)(?!\d|[.,]\d)"
)
THOUSANDS_ONLY_RE = re.compile(r"\d{1,3}(?:[ .,]\d{3})+")
DECIMAL_TAIL_RE = re.compile(r"(.*?)[.,](\d{1,2})")
SYMBOL_RE = re.compile(r"[$€£₺]")
# Para birimi kelimeleri büyük harfle aranır ("Try it" fiyat değildir)
CURRENCY_WORD_RE = re.compile(r"(?<![A-Za-z0-9])(?:TL|TRY|USD|EUR|GBP)(?![A-Za-z0-9])")
PERCENT_RE = r"(?:%\s?(\d{1,3})(?!\d)|(?<!\d)(\d{1,3})\s?%)"


class Period(StrEnum):
    MONTHLY = "monthly"
    TOTAL = "total"  # yıllık toplam
    PER_MONTH = "per_month"  # yıllık planın aylık karşılığı ("billed yearly")


@dataclass
class TextNode:
    text: str
    start: int
    end: int
    parent: LexborNode


@dataclass
class Price:
    value: Decimal
    raw: str
    start: int
    end: int
    node: int
    period: Period | None = None


@dataclass
class Marker:
    kind: str  # monthly | yearly | billed
    start: int
    end: int
    node: int


@dataclass
class Claim:
    percent: float
    start: int
    node: int


@dataclass
class PageText:
    flat: str  # sadeleştirilmiş (fold) metin
    original: str  # aynı uzunlukta, harf büyüklüğü korunmuş metin
    nodes: list[TextNode] = field(default_factory=list)

    @cached_property
    def starts(self) -> list[int]:
        return [n.start for n in self.nodes]

    def node_at(self, pos: int) -> int:
        """Konumun düğümü (düğümler arası ayraç bir önceki düğüme sayılır)."""
        return max(0, bisect.bisect_right(self.starts, pos) - 1)


def clean_tree(html: str, drop_struck: bool) -> LexborHTMLParser:
    """Kendi kopyası: script/style/noscript (ve istenirse üstü çizili) öğeler atılmış."""
    tree = LexborHTMLParser(html)
    for node in tree.css(SKIP_TAGS + (", " + STRUCK_TAGS if drop_struck else "")):
        node.decompose()
    return tree


def page_text(root: LexborNode | None) -> PageText:
    original_parts: list[str] = []
    nodes: list[TextNode] = []
    pos = 0
    if root is not None:
        for node in root.traverse(include_text=True):
            if node.tag != "-text" or node.parent is None:
                continue
            text = squash(node.text_content or "")
            if not text:
                continue
            nodes.append(TextNode(text, pos, pos + len(text), node.parent))
            original_parts.append(text)
            pos += len(text) + 1
    original = "\n".join(original_parts)
    return PageText(flat=fold(original), original=original, nodes=nodes)


def parse_amount(raw: str) -> Decimal | None:
    tail = DECIMAL_TAIL_RE.fullmatch(raw)
    if tail and not THOUSANDS_ONLY_RE.fullmatch(raw):
        integer, decimals = tail.groups()
    else:
        integer, decimals = raw, ""
    digits = re.sub(r"[ .,]", "", integer)
    try:
        return Decimal(f"{digits}.{decimals}" if decimals else digits)
    except InvalidOperation:
        return None


def _currency_spans(text: PageText) -> list[tuple[int, int]]:
    spans = [(m.start(), m.end()) for m in SYMBOL_RE.finditer(text.original)]
    spans += [(m.start(), m.end()) for m in CURRENCY_WORD_RE.finditer(text.original)]
    return sorted(spans)


def _near_currency(
    text: PageText, start: int, end: int, currencies: list[tuple[int, int]]
) -> tuple[int, int] | None:
    best: tuple[int, int] | None = None
    best_gap = CURRENCY_GAP + 1
    for c_start, c_end in currencies:
        if c_end <= start:
            gap, between = start - c_end, text.original[c_end:start]
        elif c_start >= end:
            gap, between = c_start - end, text.original[end:c_start]
        else:
            continue
        if gap < best_gap and not re.search(r"\d", between):
            best, best_gap = (c_start, c_end), gap
    return best


def find_prices(text: PageText) -> list[Price]:
    """Para birimli sayılar (dönem henüz atanmamış)."""
    currencies = _currency_spans(text)
    prices = []
    for match in NUMBER_RE.finditer(text.original):
        currency = _near_currency(text, match.start(), match.end(), currencies)
        if currency is None:
            continue
        value = parse_amount(match.group(1))
        if value is None:
            continue
        start, end = min(match.start(), currency[0]), max(match.end(), currency[1])
        prices.append(Price(value, match.group(1), start, end, text.node_at(match.start())))
    return prices


@lru_cache(maxsize=64)
def marker_regex(path: str) -> re.Pattern[str] | None:
    """Liste öğeleri; `/` gibi harf olmayan karakterle başlayan öğede sol sınır aranmaz."""
    parts = []
    for item in sorted({fold(w) for w in keywords.words(path)}, key=len, reverse=True):
        prefix = item.endswith("*")
        core = item[:-1] if prefix else item
        if not core:
            continue
        left = r"(?<![a-z0-9])" if core[0].isalnum() else ""
        right = "" if prefix or not core[-1].isalnum() else r"(?![a-z0-9])"
        parts.append(left + re.escape(core) + right)
    return re.compile("|".join(parts)) if parts else None


def _matches(path: str, flat: str) -> list[tuple[int, int]]:
    rx = marker_regex(path)
    return [(m.start(), m.end()) for m in rx.finditer(flat)] if rx else []


def find_markers(text: PageText) -> list[Marker]:
    billed = _matches("pricing.yearly_billed", text.flat)

    def free(span: tuple[int, int]) -> bool:
        return not any(s < span[1] and span[0] < e for s, e in billed)

    markers = [Marker("billed", s, e, text.node_at(s)) for s, e in billed]
    for kind, path in (("yearly", "pricing.yearly_total"), ("monthly", "pricing.monthly")):
        markers += [Marker(kind, s, e, text.node_at(s)) for s, e in _matches(path, text.flat)]
    return [m for m in markers if m.kind == "billed" or free((m.start, m.end))]


def _distance(price: Price, start: int, end: int) -> int:
    if end <= price.start:
        return price.start - end
    if start >= price.end:
        return start - price.end
    return 0


def assign_periods(text: PageText, prices: list[Price]) -> None:
    """Her işaret en yakın fiyata bağlanır: önce aynı metin düğümündekiler, yoksa 40 karakter
    içindekiler (eşitlikte soldaki fiyat). Fiyat, kendi düğümünde işareti varsa yalnızca onlara
    bakar; böylece iki planın cümlesi birbirine karışmaz."""
    attached: dict[int, list[tuple[Marker, bool]]] = {i: [] for i in range(len(prices))}
    for marker in find_markers(text):
        same = [i for i, p in enumerate(prices) if p.node == marker.node]
        pool = same or [
            i for i, p in enumerate(prices) if _distance(p, marker.start, marker.end) <= WINDOW
        ]
        if not pool:
            continue
        target = min(pool, key=lambda i: (_distance(prices[i], marker.start, marker.end), i))
        attached[target].append((marker, bool(same)))
    for index, price in enumerate(prices):
        items = attached[index]
        own = [m for m, in_node in items if in_node]
        kinds = {m.kind for m in (own or [m for m, _ in items])}
        monthly, billed = "monthly" in kinds, "billed" in kinds
        yearly = billed or "yearly" in kinds
        if yearly and not monthly:
            price.period = Period.TOTAL
        elif monthly and billed:
            price.period = Period.PER_MONTH
        elif monthly and not yearly:
            price.period = Period.MONTHLY


def _word_alternation(path: str) -> str | None:
    rx = marker_regex(path)
    return rx.pattern if rx else None


def find_claims(text: PageText) -> list[Claim]:
    """Yüzde ("Save 22%", "%20 tasarruf", "yüzde 20") ve ay hediyesi ("2 ay bedava")."""
    claims: list[Claim] = []
    discount = _word_alternation("pricing.discount_words")
    patterns = []
    if discount:
        patterns.append(re.compile(rf"(?:{discount})\s+{PERCENT_RE}"))
        patterns.append(re.compile(rf"{PERCENT_RE}\s*(?:{discount})"))
    percent_words = _word_alternation("pricing.percent_words")
    if percent_words:
        patterns.append(re.compile(rf"(?:{percent_words})\s+(\d{{1,3}})(?!\d)"))
    seen: set[int] = set()
    for rx in patterns:
        for match in rx.finditer(text.flat):
            group = next(g for g in range(1, (rx.groups or 0) + 1) if match.group(g))
            value = int(match.group(group))
            pos = match.start(group)
            if pos in seen or not 1 <= value <= 80:
                continue
            seen.add(pos)
            claims.append(Claim(float(value), pos, text.node_at(pos)))
    free_months = _word_alternation("pricing.free_months")
    if free_months:
        for match in re.finditer(rf"(?<!\d)(\d)\s+(?:{free_months})", text.flat):
            months = int(match.group(1))
            if 1 <= months <= 3:
                pos = match.start(1)
                claims.append(Claim(months / 12 * 100, pos, text.node_at(pos)))
    return sorted(claims, key=lambda c: c.start)


def near_words(text: PageText, path: str, start: int, end: int, node: int) -> bool:
    """`path` listesinden bir kelime aynı düğümde ya da 40 karakter içinde mi?"""
    for s, e in _matches(path, text.flat):
        if text.node_at(s) == node or (start - WINDOW <= e and s <= end + WINDOW):
            return True
    return False

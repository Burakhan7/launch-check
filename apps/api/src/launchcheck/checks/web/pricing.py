"""web.funnel.annual_discount_mismatch: yazılan yıllık indirim, aynı plandaki fiyatlarla tutmuyor.

Faz 1, ağ yok: ana sayfa ve collector'ın zaten çektiği fiyat sayfaları (`pricing.paths`).
Spec: docs/specs/web.funnel.annual_discount_mismatch.md
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from urllib.parse import urlsplit

from selectolax.lexbor import LexborNode

from launchcheck.checks.base import Category, Finding, FragmentFn, Severity
from launchcheck.checks.registry import register
from launchcheck.checks.shared import keywords
from launchcheck.checks.shared.text import fold, squash
from launchcheck.checks.web import _pricing as pr
from launchcheck.checks.web._common import WebCheck, page_tree
from launchcheck.collectors.web_collector import PageSnapshot, WebContext
from launchcheck.config import get_settings

MAX_PLANS = 5
# İddia, planın en fazla bu kadar üst kapsayıcısında duruyorsa "kartın içinde" sayılır
CARD_LEVELS = 3


@dataclass
class Plan:
    element: LexborNode
    monthly: pr.Price
    yearly: pr.Price


def _number(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return text


def _rounded(value: float) -> float | int:
    value = round(value, 1)
    return int(value) if value == int(value) else value


def _chain(node: LexborNode) -> list[LexborNode]:
    out = []
    current: LexborNode | None = node
    while current is not None and current.tag not in ("html", "#document", None):
        out.append(current)
        current = current.parent
    return out


def is_pricing_page(ctx: WebContext, index: int, page: PageSnapshot) -> bool:
    if index == 0:
        return True
    tree = page_tree(ctx, page)
    title = tree.css_first("title")
    h1 = tree.css_first("h1")
    texts = [
        urlsplit(page.url).path,
        title.text() if title else "",
        h1.text() if h1 else "",
    ]
    return any(keywords.has("pricing.paths", fold(squash(t))) for t in texts)


def _plans(text: pr.PageText, prices: list[pr.Price]) -> list[Plan]:
    """İçinde tam bir aylık ve tam bir yıllık fiyat olan en küçük öğeler."""
    chains = [_chain(text.nodes[p.node].parent) for p in prices]
    counts: dict[int, tuple[LexborNode, list[int], list[int]]] = {}
    for index, (price, chain) in enumerate(zip(prices, chains, strict=True)):
        for element in chain:
            entry = counts.setdefault(element.mem_id, (element, [], []))
            (entry[1] if price.period == pr.Period.MONTHLY else entry[2]).append(index)

    def qualifies(mem_id: int) -> bool:
        _, monthly, yearly = counts[mem_id]
        return len(monthly) == 1 and len(yearly) == 1

    plans = []
    for mem_id, (element, monthly, yearly) in counts.items():
        if not qualifies(mem_id):
            continue
        smaller = False
        for index in (monthly[0], yearly[0]):
            for below in chains[index]:
                if below.mem_id == mem_id:
                    break
                if qualifies(below.mem_id):
                    smaller = True
        if not smaller:
            plans.append(Plan(element, prices[monthly[0]], prices[yearly[0]]))
    return sorted(plans, key=lambda p: p.monthly.start)


def _claim_owner(text: pr.PageText, claim: pr.Claim, plans: list[Plan]) -> tuple[Plan | None, bool]:
    """(plan, kartın içinde mi). İddia, içinden yukarı çıkınca ilk plan içeren kapsayıcıda tek
    plan varsa ve o kapsayıcı planın en fazla 3 üstündeyse o planındır; değilse ortak metindir."""
    plan_chains = [{e.mem_id: depth for depth, e in enumerate(_chain(p.element))} for p in plans]
    for element in _chain(text.nodes[claim.node].parent):
        inside = [i for i, chain in enumerate(plan_chains) if element.mem_id in chain]
        if not inside:
            continue
        if len(inside) == 1 and plan_chains[inside[0]][element.mem_id] <= CARD_LEVELS:
            return plans[inside[0]], True
        return None, False
    return None, False


def _actual(plan: Plan) -> float | None:
    monthly = plan.monthly.value
    if monthly == 0:
        return None
    if plan.yearly.period == pr.Period.TOTAL:
        ratio = plan.yearly.value / (monthly * 12)
    else:
        ratio = plan.yearly.value / monthly
    return float((1 - ratio) * 100)


def mismatched_plans(html: str) -> list[dict[str, Any]]:
    tree = pr.clean_tree(html, drop_struck=True)
    text = pr.page_text(tree.body)
    prices = pr.find_prices(text)
    pr.assign_periods(text, prices)
    prices = [p for p in prices if p.period is not None]
    plans = _plans(text, prices)
    if not plans:
        return []
    own: dict[int, set[float]] = {}
    shared: set[float] = set()
    for claim in pr.find_claims(text):
        plan, in_card = _claim_owner(text, claim, plans)
        if plan is not None and in_card:
            own.setdefault(plan.element.mem_id, set()).add(round(claim.percent, 2))
        elif pr.near_words(text, "pricing.toggle", claim.start, claim.start, claim.node) or (
            pr.near_words(text, "pricing.monthly", claim.start, claim.start, claim.node)
            or pr.near_words(text, "pricing.yearly_total", claim.start, claim.start, claim.node)
        ):
            shared.add(round(claim.percent, 2))
    tolerance = get_settings().web_annual_discount_tolerance_points
    out = []
    for plan in plans:
        claims = own.get(plan.element.mem_id) or shared
        if len(claims) != 1:  # iddia yok ya da bulanık
            continue
        claimed = next(iter(claims))
        actual = _actual(plan)
        if actual is None or abs(actual - claimed) <= tolerance:
            continue
        out.append(
            {
                "monthly": _number(plan.monthly.value),
                "yearly": _number(plan.yearly.value),
                "yearly_kind": str(plan.yearly.period),
                "claimed": _rounded(claimed),
                "actual": _rounded(actual),
            }
        )
    return out[:MAX_PLANS]


@register
class AnnualDiscountMismatch(WebCheck):
    id = "web.funnel.annual_discount_mismatch"
    category = Category.CONVERSION
    default_severity = Severity.MEDIUM

    async def check(self, ctx: WebContext) -> list[Finding]:
        findings = []
        for index, page in enumerate(ctx.pages or []):
            if not is_pricing_page(ctx, index, page):
                continue
            plans = mismatched_plans(page.html)
            if plans:
                path = urlsplit(page.url).path or "/"
                findings.append(self.finding({"page": path, "plans": plans}))
        return findings

    def text_params(self, evidence: dict[str, Any], fragment: FragmentFn) -> dict[str, str]:
        plans = evidence.get("plans") or [{}]
        return {
            "page": str(evidence.get("page", "/")),
            "claimed": str(plans[0].get("claimed", "")),
            "actual": str(plans[0].get("actual", "")),
        }

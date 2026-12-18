"""web.funnel.annual_discount_mismatch ve web.trust.personal_contact_only.

Spec: docs/specs/web.funnel.annual_discount_mismatch.md, docs/specs/web.trust.personal_contact_only.md
Her check üç yapıda denenir: düz HTML, Next.js benzeri, WordPress benzeri.
"""

import json
from collections.abc import Callable

import pytest

from launchcheck.checks.base import Severity
from launchcheck.checks.web.pricing import AnnualDiscountMismatch
from launchcheck.checks.web.trust import PersonalContactOnly
from launchcheck.i18n import finding_text, fragment_fn
from tests.checks.helpers import SITE, make_ctx, run

ANNUAL = AnnualDiscountMismatch
CONTACT = PersonalContactOnly


def plain(body: str, title: str = "Acme", head: str = "", footer: str = "") -> str:
    return (
        f"<!doctype html><html><head><title>{title}</title>{head}</head>"
        f"<body><main>{body}</main>{footer}</body></html>"
    )


def next_like(body: str, title: str = "Acme", head: str = "", footer: str = "") -> str:
    data = '{"props":{"pageProps":{"plans":[{"m":"$5/mo","y":"$99/yr","save":"Save 50%"}]}}}'
    return (
        f'<!doctype html><html><head><title>{title}</title>{head}</head><body><div id="__next">'
        f'<div class="flex flex-col">{body}</div>{footer}</div>'
        f'<script id="__NEXT_DATA__" type="application/json">{data}</script>'
        '<script src="/_next/static/chunks/main.js"></script></body></html>'
    )


def wp_like(body: str, title: str = "Acme", head: str = "", footer: str = "") -> str:
    footer = footer or (
        '<footer class="wp-block-template-part"><p>Proudly powered by '
        '<a href="https://wordpress.org/">WordPress</a></p></footer>'
    )
    return (
        f"<!doctype html><html><head><title>{title}</title>{head}"
        '<link rel="stylesheet" href="/wp-content/themes/twentytwentyfour/style.css"></head>'
        '<body class="home page-template-default"><div class="wp-site-blocks">'
        f'<div class="wp-block-group">{body}</div>{footer}</div></body></html>'
    )


STRUCTURES: list[Callable[..., str]] = [plain, next_like, wp_like]


def card(name: str, *lines: str) -> str:
    return f'<div class="card"><h3>{name}</h3>' + "".join(f"<p>{x}</p>" for x in lines) + "</div>"


async def annual(html: str, pages: list[tuple[str, str]] | None = None):
    return await run(ANNUAL, make_ctx(html, pages=pages))


# --- annual_discount_mismatch: spec tablosu


@pytest.mark.parametrize("structure", STRUCTURES)
async def test_plain_card_that_holds(structure: Callable[..., str]) -> None:
    assert await annual(structure(card("Pro", "$10/mo", "$96/yr", "Save 20%"))) == []


@pytest.mark.parametrize("structure", STRUCTURES)
async def test_claim_with_no_discount(structure: Callable[..., str]) -> None:
    (finding,) = await annual(structure(card("Pro", "$7/mo", "$84/yr", "Save 22%")))
    assert finding.severity == Severity.MEDIUM
    assert finding.evidence == {
        "page": "/",
        "plans": [
            {"monthly": "7", "yearly": "84", "yearly_kind": "total", "claimed": 22, "actual": 0}
        ],
    }


TOGGLE = '<div class="toggle"><span>Monthly</span><span>Yearly</span><span>{claim}</span></div>'


async def test_toggle_per_month_that_holds() -> None:
    body = TOGGLE.format(claim="Save 20%") + card("Pro", "$10/mo", "$8/mo billed yearly")
    assert await annual(plain(body)) == []


async def test_toggle_per_month_that_does_not_hold() -> None:
    body = TOGGLE.format(claim="Save 40%") + card("Pro", "$10/mo", "$8/mo billed yearly")
    (finding,) = await annual(next_like(body))
    (plan,) = finding.evidence["plans"]
    assert plan["yearly_kind"] == "per_month"
    assert (plan["claimed"], plan["actual"]) == (40, 20)


async def test_free_months_that_hold() -> None:
    assert await annual(plain(card("Pro", "$10/mo", "$100/year", "2 ay bedava"))) == []


async def test_free_months_that_do_not_hold() -> None:
    (finding,) = await annual(wp_like(card("Pro", "$10/mo", "$120/year", "2 months free")))
    (plan,) = finding.evidence["plans"]
    assert plan["actual"] == 0 and plan["claimed"] == 16.7


async def test_turkish_prices_and_claim() -> None:
    bad = plain(card("Pro", "aylık 100 TL", "yıllık 1.200 TL", "%20 tasarruf"))
    (finding,) = await annual(bad)
    assert finding.evidence["plans"][0]["yearly"] == "1200"
    good = plain(card("Pro", "aylık 100 TL", "yıllık 960 TL", "%20 tasarruf"))
    assert await annual(good) == []


async def test_decimal_per_month_price() -> None:
    body = card("Pro", "$10/mo", "$7.80/mo billed yearly", "Save 22%")
    assert await annual(plain(body)) == []


async def test_only_monthly_price_is_not_a_plan() -> None:
    assert await annual(plain(card("Pro", "$7/mo", "Save 22%"))) == []


async def test_prices_only_in_script() -> None:
    body = (
        '<div class="card"><h3>Pro</h3><p><span class="price"></span>/mo</p>'
        '<p><span class="price"></span>/yr</p><p>Save 20%</p></div>'
        '<script>window.prices = {m: "$10/mo", y: "$120/yr"}</script>'
    )
    assert await annual(plain(body)) == []
    assert await annual(next_like(body)) == []


async def test_within_tolerance() -> None:
    assert await annual(plain(card("Pro", "$9/mo", "$84/year", "Save 22%"))) == []


async def test_non_pricing_inner_page_is_not_read() -> None:
    bad = card("Pro", "$7/mo", "$84/yr", "Save 22%")
    blog = (SITE + "/blog/indirim", plain(bad, title="Blog yazısı"))
    assert await annual(plain("<p>Hoş geldin</p>"), pages=[blog]) == []
    pricing = (SITE + "/pricing", plain(bad, title="Pricing"))
    (finding,) = await annual(plain("<p>Hoş geldin</p>"), pages=[pricing])
    assert finding.evidence["page"] == "/pricing"


async def test_claim_belongs_to_its_own_card() -> None:
    body = card("Basic", "$7/mo", "$84/yr", "Save 22%") + card("Pro", "$20/mo", "$240/yr")
    (finding,) = await annual(plain(body))
    assert [p["monthly"] for p in finding.evidence["plans"]] == ["7"]


# --- annual_discount_mismatch: ek yanlış pozitifler


async def test_struck_old_price_is_ignored() -> None:
    body = card("Pro", "<s>$12/mo</s> $10/mo", "$96/yr", "Save 20%")
    assert await annual(plain(body)) == []


async def test_lowercase_try_is_not_a_currency() -> None:
    body = card("Pro", "Try it 10 days free", "$10/mo", "$96/yr", "Save 20%")
    assert await annual(plain(body)) == []


async def test_annual_texts_render() -> None:
    (finding,) = await annual(plain(card("Pro", "$7/mo", "$84/yr", "Save 22%")))
    for lang in ("tr", "en"):
        params = ANNUAL().text_params(finding.evidence, fragment_fn(ANNUAL.id, lang))
        text = finding_text(ANNUAL.id, lang, params)
        assert "/" in text.description and "{" not in text.description
        assert text.fix_steps


# --- personal_contact_only


PRICE = '<section class="pricing"><h2>Plans</h2><p>Pro: $9/mo</p></section>'


def jane_footer(extra: str = "") -> str:
    return (
        '<footer><p><a href="mailto:jane@gmail.com">jane@gmail.com</a></p>'
        f"<p>© 2026 Jane Doe</p>{extra}</footer>"
    )


async def contact(html: str, pages: list[tuple[str, str]] | None = None):
    return await run(CONTACT, make_ctx(html, pages=pages))


@pytest.mark.parametrize("structure", STRUCTURES)
async def test_paid_product_with_only_gmail(structure: Callable[..., str]) -> None:
    html = structure(PRICE, title="Invoice to CSV", footer=jane_footer())
    (finding,) = await contact(html)
    assert finding.severity == Severity.LOW
    assert finding.evidence["mail_domains"] == ["gmail.com"]
    assert finding.evidence["paid_signal"] == "price"
    assert finding.evidence["copyright_mismatch"] is True
    dumped = json.dumps(finding.evidence)
    assert "@" not in dumped and "jane" not in dumped.lower()


async def test_own_domain_address_silences() -> None:
    footer = jane_footer('<p><a href="mailto:hello@example.com">hello@example.com</a></p>')
    assert await contact(plain(PRICE, title="Invoice to CSV", footer=footer)) == []


async def test_contact_form_with_email_input_silences() -> None:
    form = (
        '<form><input type="email" name="email"><textarea></textarea><button>Gönder</button></form>'
    )
    html = plain(PRICE + form, title="Invoice to CSV", footer=jane_footer())
    assert await contact(html) == []


async def test_no_paid_signal() -> None:
    html = plain("<p>Ücretsiz bir araç.</p>", title="Invoice to CSV", footer=jane_footer())
    assert await contact(html) == []


async def test_address_only_inside_article() -> None:
    body = PRICE + "<article><p>Yazar: jane@gmail.com</p></article>"
    assert await contact(plain(body, title="Invoice to CSV")) == []


async def test_payment_provider_raises_severity() -> None:
    head = '<script src="https://js.stripe.com/v3/"></script>'
    footer = "<footer><p>Destek: helpdesk.team@outlook.com</p></footer>"
    (finding,) = await contact(next_like("<h1>Snap Resize</h1>", head=head, footer=footer))
    assert finding.severity == Severity.MEDIUM
    assert finding.evidence["paid_signal"] == "provider"
    assert finding.evidence["mail_domains"] == ["outlook.com"]


async def test_plan_button_is_a_paid_signal() -> None:
    body = '<a class="btn" href="/upgrade">Pro</a>'
    footer = '<footer><a href="mailto:support@outlook.com">Bize yaz</a></footer>'
    (finding,) = await contact(plain(body, title="Snap Resize", footer=footer))
    assert finding.severity == Severity.LOW and finding.evidence["paid_signal"] == "plan"


async def test_legal_suffix_silences() -> None:
    footer = jane_footer("<p>Acme Ltd.</p>")
    assert await contact(plain(PRICE, title="Invoice to CSV", footer=footer)) == []


async def test_copyright_matching_product_silences() -> None:
    footer = (
        '<footer><p><a href="mailto:jane@gmail.com">E-posta</a></p><p>© 2026 Invoicer</p></footer>'
    )
    assert await contact(plain(PRICE, title="Invoicer | CSV faturaları", footer=footer)) == []


async def test_wordpress_footer_finding() -> None:
    footer = (
        '<footer class="wp-block-template-part"><p>Sipariş: ayse.kek@gmail.com</p>'
        '<p>© 2026 Ayşe Mutfak · Proudly powered by <a href="https://wordpress.org/">WordPress</a>'
        "</p></footer>"
    )
    body = '<div class="wp-block-group"><h2>Doğum günü pastası</h2><p>Fiyat: 850 TL</p></div>'
    (finding,) = await contact(wp_like(body, title="Ev Yapımı Kekler", footer=footer))
    assert finding.evidence["mail_domains"] == ["gmail.com"]
    assert "ayse" not in json.dumps(finding.evidence)


# --- personal_contact_only: ek yanlış pozitifler


async def test_internal_contact_link_silences() -> None:
    footer = jane_footer('<p><a href="/contact">Contact</a></p>')
    assert await contact(plain(PRICE, title="Invoice to CSV", footer=footer)) == []


async def test_jsonld_organization_silences() -> None:
    head = '<script type="application/ld+json">{"@type":"Organization","name":"Acme"}</script>'
    html = plain(PRICE, title="Invoice to CSV", head=head, footer=jane_footer())
    assert await contact(html) == []


async def test_contact_texts_render() -> None:
    (finding,) = await contact(plain(PRICE, title="Invoice to CSV", footer=jane_footer()))
    for lang in ("tr", "en"):
        params = CONTACT().text_params(finding.evidence, fragment_fn(CONTACT.id, lang))
        text = finding_text(CONTACT.id, lang, params)
        assert "gmail.com" in text.description

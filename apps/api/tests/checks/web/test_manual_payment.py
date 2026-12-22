"""web.funnel.manual_payment: satın alma yolu e-posta ve elle ödeme.

Spec: docs/specs/web.funnel.manual_payment.md
Üç yapıda denenir (düz HTML, Next.js benzeri, WordPress benzeri) ve yanlış alarmlar ayrıca.
Kaynak: hushwise.app gece taraması (22 Ara 2026): /pricing "Email to buy a licence",
"We reply with Zelle payment details".
"""

from collections.abc import Callable

import pytest

from launchcheck.checks.base import Severity
from launchcheck.checks.web.manual_payment import ManualPayment
from launchcheck.i18n import finding_text, fragment_fn
from tests.checks.helpers import SITE, make_ctx, run
from tests.checks.web.test_pricing_trust import STRUCTURES, plain

LICENCE = (
    "<h2>The licence</h2><p>Usually $59.99 now $39.99. One payment, not a subscription.</p>"
    '<p><a href="mailto:support@example.com">Email to buy a licence</a></p>'
    "<p>Write to support@example.com. We reply with Zelle payment details and email your "
    "licence key once you've paid.</p>"
)


async def manual(html: str, pages: list[tuple[str, str]] | None = None):
    return await run(ManualPayment, make_ctx(html, pages=pages))


@pytest.mark.parametrize("structure", STRUCTURES)
async def test_email_to_buy_and_zelle(structure: Callable[..., str]) -> None:
    (finding,) = await manual(structure(LICENCE))
    assert finding.severity == Severity.MEDIUM
    assert finding.evidence == {"page": "/", "mailto_buy": True, "methods": ["zelle"]}


async def test_turkish_bank_transfer_on_pricing_page() -> None:
    body = (
        "<h1>Fiyatlar</h1><p>Pro lisans 499 TL</p>"
        "<p>Ödemeyi IBAN numaramıza havale ile yapıp dekontu e-postayla gönderin.</p>"
    )
    home = plain("<h1>Ana sayfa</h1>")
    (finding,) = await manual(home, pages=[(f"{SITE}/fiyatlar", plain(body))])
    assert finding.evidence["page"] == "/fiyatlar"
    assert finding.evidence["mailto_buy"] is False
    assert set(finding.evidence["methods"]) >= {"iban", "havale"}


async def test_mailto_buy_alone_is_enough() -> None:
    body = '<p>Pro $19</p><a class="btn" href="mailto:me@example.com?subject=Order">Buy now</a>'
    (finding,) = await manual(plain(body))
    assert finding.evidence == {"page": "/", "mailto_buy": True, "methods": []}


# --- yanlış alarm


@pytest.mark.parametrize(
    "provider",
    [
        '<a href="https://buy.stripe.com/test_123">Pay by card</a>',
        '<script src="https://app.lemonsqueezy.com/js/lemon.js"></script>',
        '<a href="https://apps.microsoft.com/detail/9abc">Get it from Microsoft Store</a>',
    ],
)
async def test_checkout_provider_silences(provider: str) -> None:
    assert await manual(plain(LICENCE + provider)) == []


async def test_provider_on_another_page_silences() -> None:
    other = plain('<a href="https://acme.gumroad.com/l/pro">Buy on Gumroad</a>')
    assert await manual(plain(LICENCE), pages=[(f"{SITE}/download", other)]) == []


async def test_no_price_no_finding() -> None:
    body = (
        '<p><a href="mailto:hi@example.com">Email to order a free sample</a></p>'
        "<p>Donations: pay by bank transfer if you like the project.</p>"
    )
    assert await manual(plain(body)) == []


async def test_method_name_without_instruction_no_finding() -> None:
    # Fintech ürünü Zelle'den söz ediyor ama elle ödeme talimatı yok
    body = "<p>Pro $9/mo</p><p>Track every Zelle and Venmo transfer in one dashboard.</p>"
    assert await manual(plain(body)) == []


async def test_contact_sales_mailto_no_finding() -> None:
    body = '<p>Team $49/mo</p><a href="mailto:sales@example.com">Contact sales</a>'
    assert await manual(plain(body)) == []


async def test_texts_render() -> None:
    (finding,) = await manual(plain(LICENCE))
    for lang in ("tr", "en"):
        params = ManualPayment().text_params(finding.evidence, fragment_fn(ManualPayment.id, lang))
        text = finding_text(ManualPayment.id, lang, params)
        assert "/" in text.description and "{" not in text.description
        assert text.fix_steps

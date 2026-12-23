"""web.conversion.header_cta_offsite ve web.trust.social_proof_missing: sentetik RenderData ile.

Spec: docs/specs/web.conversion.header_cta_offsite.md, docs/specs/web.trust.social_proof_missing.md
"""

import pytest

from launchcheck.checks.base import Severity, TargetType
from launchcheck.checks.registry import load_builtin_checks
from launchcheck.checks.web.deep.conversion import HeaderCtaOffsite, SocialProofMissing, has_count
from launchcheck.deep.browser.viewport import parse_header_actions, parse_star_labels
from launchcheck.deep.context import DeepContext
from launchcheck.deep.funnel_data import FunnelData, PricingInfo
from launchcheck.deep.render_data import HeaderAction, RenderedPage, SdSignals
from launchcheck.i18n import finding_text
from tests.deep.test_render_checks import SITE, ctx, page, run

HEADER = HeaderCtaOffsite
PROOF = SocialProofMissing


def act(text: str, href: str, prominent: bool = False) -> HeaderAction:
    return HeaderAction(
        text=text, href=SITE + href if href.startswith("/") else href, prominent=prominent
    )


def home(*actions: HeaderAction, **kw: object) -> RenderedPage:
    return page("/", header_actions=list(actions), **kw)


def priced(text: str = "", prices: int = 2, **kw: object) -> RenderedPage:
    return page("/", text=text, sd=SdSignals(prices=prices), **kw)


# --- genel


def test_ids_registered_phase2_and_not_in_phase1() -> None:
    registry = load_builtin_checks()
    phase1 = {c.id for c in registry.for_target(TargetType.WEB, 1)}
    for check_id in ("web.conversion.header_cta_offsite", "web.trust.social_proof_missing"):
        check = registry.get(check_id)
        assert check is not None and check.phase == 2 and check.module == "render"
        assert check_id not in phase1


def test_header_actions_and_star_labels_parsed_from_measure_output() -> None:
    raw = {
        "headerActions": [
            {"text": "Join", "href": "https://discord.gg/abc", "prominent": True},
            {"text": "", "href": ""},
            "bozuk",
        ]
        + [{"text": f"l{i}", "href": f"{SITE}/p{i}"} for i in range(20)],
        "starLabels": ["5 stars", 3, "", "x" * 60],
    }
    parsed = parse_header_actions(raw)
    assert parsed[0] == HeaderAction(text="Join", href="https://discord.gg/abc", prominent=True)
    assert all(a.text or a.href for a in parsed)
    assert len(parsed) <= 12
    assert parse_star_labels(raw) == ["5 stars", "x" * 40]
    assert parse_header_actions({}) == [] and parse_star_labels({}) == []


# --- web.conversion.header_cta_offsite: üç yapı


async def test_plain_header_community_button_found_without_invite_code() -> None:
    c = ctx(home(act("Docs", "/docs"), act("Join the Community", "https://discord.gg/abc", True)))
    (finding,) = await run(HEADER, c)
    assert finding.severity == Severity.MEDIUM
    assert finding.evidence == {
        "page": "/",
        "button": "Join the Community",
        "host": "discord.gg",
        "start_in_header": False,
    }
    assert "abc" not in str(finding.evidence)


async def test_next_like_header_hero_start_does_not_count() -> None:
    """Hero'daki "Hemen başla" header_actions'a girmez; sd.actions'ta durur."""
    c = ctx(
        home(
            act("Özellikler", "/#ozellikler"),
            act("Topluluğa katıl", "https://t.me/ornek", True),
            sd=SdSignals(actions=["Hemen başla"]),
            internal_links=[SITE + "/kayit"],
        )
    )
    (finding,) = await run(HEADER, c)
    assert finding.evidence["host"] == "t.me"


async def test_wordpress_like_btn_to_facebook_found_www_dropped() -> None:
    c = ctx(
        home(
            act("Anasayfa", "/"),
            act("Hakkımızda", "/hakkimizda"),
            act("Bizi takip et", "https://www.facebook.com/ornek", True),
        )
    )
    (finding,) = await run(HEADER, c)
    assert finding.evidence["host"] == "facebook.com"


async def test_discord_invite_on_discord_com_is_community() -> None:
    c = ctx(home(act("Join", "https://discord.com/invite/abc", True)))
    (finding,) = await run(HEADER, c)
    assert finding.evidence["host"] == "discord.com"


# --- header_cta_offsite: yanlış alarm


async def test_community_and_get_started_in_header_no_finding() -> None:
    c = ctx(home(act("Join", "https://discord.gg/abc", True), act("Get started", "/signup", True)))
    assert await run(HEADER, c) == []


async def test_discord_oauth_install_is_the_product() -> None:
    url = "https://discord.com/oauth2/authorize"
    assert await run(HEADER, ctx(home(act("Add to Discord", url, True)))) == []
    api = "https://discord.com/api/oauth2/authorize"
    assert await run(HEADER, ctx(home(act("Invite bot", api, True)))) == []


async def test_plain_community_link_is_not_prominent() -> None:
    c = ctx(home(act("Docs", "/docs"), act("X", "https://x.com/ornek")))
    assert await run(HEADER, c) == []


async def test_plain_start_link_in_header_drops_finding() -> None:
    """Vurgusuz "/install" linki de başlangıç sayılır."""
    c = ctx(home(act("Join", "https://discord.gg/abc", True), act("Kur", "/install")))
    assert await run(HEADER, c) == []
    c = ctx(home(act("Join", "https://discord.gg/abc", True), act("Fiyatlar", "/pricing")))
    assert await run(HEADER, c) == []


async def test_prominent_same_site_button_no_finding() -> None:
    c = ctx(home(act("Join", "https://discord.gg/abc", True), act("Docs", "/docs", True)))
    assert await run(HEADER, c) == []


async def test_js_buttons_without_href_ignored_for_prominence() -> None:
    c = ctx(home(act("Tema", "", True), act("Join", "https://discord.gg/abc", True)))
    (finding,) = await run(HEADER, c)
    assert finding.evidence["button"] == "Join"
    # Metni başlangıç olan adressiz düğme bulguyu düşürür
    c = ctx(home(act("Sign up", "", True), act("Join", "https://discord.gg/abc", True)))
    assert await run(HEADER, c) == []


async def test_no_prominent_or_bot_challenge_no_finding() -> None:
    assert await run(HEADER, ctx(home(act("Docs", "/docs")))) == []
    challenged = home(act("Join", "https://discord.gg/abc", True), bot_challenge=True)
    assert await run(HEADER, ctx(challenged)) == []


async def test_youtube_video_with_start_button_no_finding() -> None:
    c = ctx(
        home(
            act("Watch demo", "https://www.youtube.com/watch", True), act("Try free", "/app", True)
        )
    )
    assert await run(HEADER, c) == []


async def test_only_home_page_header_counts() -> None:
    other = page("/blog", header_actions=[act("Join", "https://discord.gg/abc", True)])
    assert await run(HEADER, ctx(home(act("Docs", "/docs")), other)) == []


# --- web.trust.social_proof_missing: üç yapı


async def test_plain_page_two_prices_no_proof_medium() -> None:
    c = ctx(priced("Pro $14.99. Assist $4.99/mo. Fast tune-ups for every bike."))
    (finding,) = await run(PROOF, c)
    assert finding.severity == Severity.MEDIUM
    assert finding.evidence == {
        "page": "/",
        "prices": 2,
        "checked": ["words", "headings", "stars", "schema", "count", "quote", "badge"],
    }


async def test_next_like_empty_jsonld_feature_list_found() -> None:
    c = ctx(priced("Features\nSync\nOffline mode\nExport", prices=3, jsonld=[]))
    (finding,) = await run(PROOF, c)
    assert finding.evidence["prices"] == 3


async def test_wordpress_like_single_price_low() -> None:
    (finding,) = await run(PROOF, ctx(priced("Premium plan $7.99", prices=1)))
    assert finding.severity == Severity.LOW


async def test_funnel_prices_trigger_when_rendered_count_is_zero() -> None:
    funnel = FunnelData(site=SITE, pricing=[PricingInfo(page="/pricing", prices=2)])
    c = ctx(priced("Plans", prices=0))
    deep = DeepContext(
        target_type=c.target_type, target_label=c.target_label, render=c.render, funnel=funnel
    )
    (finding,) = await run(PROOF, deep)
    assert finding.evidence["prices"] == 2


# --- social_proof_missing: yanlış alarm


@pytest.mark.parametrize(
    "text",
    [
        "Pro $14.99. Trusted by 1,200 riders.",
        "Featured on Product Hunt",
        "Used by 10k teams",
        "10.000 kullanıcı bu uygulamayı seçti",
        "Read our customer reviews",
        "Kullanıcı yorumları",
        "★★★★★ from the App Store",
        "Trustpilot",
    ],
)
async def test_text_signals_no_finding(text: str) -> None:
    assert await run(PROOF, ctx(priced(text))) == []


@pytest.mark.parametrize(
    "path",
    ["/compare", "/vs/clean-email", "/mailclean-vs-sanebox", "/alternatives", "/tr/compare/"],
)
async def test_competitor_prices_on_comparison_page_no_finding(path: str) -> None:
    table = page(path, text="Clean Email from $9/month. SaneBox $2.04", sd=SdSignals(prices=3))
    c = ctx(page("/", text="Free and open source"), table)
    assert await run(PROOF, c) == []


async def test_comparison_pricing_in_funnel_ignored() -> None:
    funnel = FunnelData(site=SITE, pricing=[PricingInfo(page=SITE + "/compare", prices=4)])
    c = ctx(priced("Free", prices=0))
    deep = DeepContext(
        target_type=c.target_type, target_label=c.target_label, render=c.render, funnel=funnel
    )
    assert await run(PROOF, deep) == []


async def test_own_pricing_next_to_comparison_page_still_found() -> None:
    c = ctx(priced("Pro $12/mo. Team $30/mo", prices=2), page("/compare", sd=SdSignals(prices=5)))
    (finding,) = await run(PROOF, c)
    assert finding.evidence["page"] == "/"
    assert finding.evidence["prices"] == 2


def test_comparison_path_needs_whole_word() -> None:
    from launchcheck.checks.web.deep.conversion import is_comparison_page

    assert not is_comparison_page(SITE + "/canvas")
    assert not is_comparison_page(SITE + "/compare-plans-pricing")
    assert is_comparison_page(SITE + "/notion-vs-obsidian")


@pytest.mark.parametrize(
    "text",
    [
        "★ My Shop now. Still thinking about those trainers? Growth $40 / month",
        "★)) Overview Events Growth $40 / month",
        "Order 4812 ★ arrives tomorrow. Growth $40 / month",
    ],
)
async def test_single_star_icon_is_not_proof(text: str) -> None:
    # Bildirim/ikon yıldızı puan değildir (harkstar.com gece taraması, 22 Ara 2026)
    (finding,) = await run(PROOF, ctx(priced(text)))
    assert finding.evidence["prices"] == 2


@pytest.mark.parametrize("text", ["Rated 4.8 ★ by riders", "★ 4,9 on the App Store", "5 ★ ride"])
async def test_star_with_rating_is_proof(text: str) -> None:
    assert await run(PROOF, ctx(priced(f"Pro $14.99. {text}"))) == []


def with_funnel(c: DeepContext, signals: list[str]) -> DeepContext:
    funnel = FunnelData(site=SITE, paid_signals=signals)
    return DeepContext(
        target_type=c.target_type, target_label=c.target_label, render=c.render, funnel=funnel
    )


async def test_demo_amounts_on_inner_page_without_paid_signal_no_finding() -> None:
    # Ödeme hatası demosundaki tutarlar ürün fiyatı değil (forkscript.com, 23 Ara 2026)
    demo = page("/forkrace/", text="Card statement $98.00 Total $196.00", sd=SdSignals(prices=26))
    c = with_funnel(
        ctx(page("/", text="10 demos of async race conditions"), demo), ["prices_on_site"]
    )
    assert await run(PROOF, c) == []


async def test_inner_page_prices_count_with_pricing_signal() -> None:
    shop = page("/collections/bikes", text="Road bike $899. Gravel $1,099", sd=SdSignals(prices=2))
    c = with_funnel(ctx(page("/", text="Bikes for every road"), shop), ["pricing_page"])
    (finding,) = await run(PROOF, c)
    assert finding.evidence["page"] == "/collections/bikes"


@pytest.mark.parametrize("path", ["/", "/pricing", "/products/pro"])
async def test_home_and_sales_pages_count_without_other_signal(path: str) -> None:
    priced_page = page(path, text="Pro $12/mo. Team $30/mo", sd=SdSignals(prices=2))
    pages = [priced_page] if path == "/" else [page("/", text="Welcome"), priced_page]
    (finding,) = await run(PROOF, with_funnel(ctx(*pages), ["prices_on_site"]))
    assert finding.evidence["prices"] == 2


async def test_no_price_no_finding() -> None:
    assert await run(PROOF, ctx(priced("Free and open source", prices=0))) == []


async def test_aggregate_rating_jsonld_no_finding() -> None:
    block = '{"@type": "Product", "aggregateRating": {"@type": "AggregateRating"}}'
    assert await run(PROOF, ctx(priced("Pro $9", jsonld=[block]))) == []
    assert await run(PROOF, ctx(priced("Pro $9", jsonld=['{"@type":"Review"}']))) == []
    microdata = ["https://schema.org/AggregateRating"]
    assert await run(PROOF, ctx(priced("Pro $9", microdata=microdata))) == []


async def test_star_label_no_finding() -> None:
    assert await run(PROOF, ctx(priced("Pro $9", star_labels=["5 stars"]))) == []
    assert await run(PROOF, ctx(priced("Pro $9", star_labels=["5 yıldız"]))) == []


async def test_named_quote_and_badge_host_no_finding() -> None:
    assert await run(PROOF, ctx(priced("Pro $9", named_quotes=1))) == []
    links = {"https://www.producthunt.com/posts/x": "content"}
    assert await run(PROOF, ctx(priced("Pro $9", external_links=links))) == []
    assert await run(PROOF, ctx(priced("Pro $9", loaded_hosts=["widget.trustpilot.com"]))) == []


async def test_proof_on_another_rendered_page_counts() -> None:
    other = page("/about", text="What our customers say: testimonials")
    assert await run(PROOF, ctx(priced("Pro $9"), other)) == []


# sottoring.com ve docuview.ai gece taraması (19 Ara 2026): logo şeridinin başlığı ("Used by
# people at", "Trusted by agents at") sayı olmadan da kanıttır; "review" fiili kanıt değildir.
@pytest.mark.parametrize(
    "heading",
    [
        "Used by people at",
        "Trusted by agents at",
        "Customer reviews",
        "Rated 4.8 on the App Store",
        "Bize güveniyorlar",
        "Müşteri yorumları",
    ],
)
async def test_logo_and_review_headings_are_proof(heading: str) -> None:
    sd = SdSignals(prices=2, headings=[heading])
    assert await run(PROOF, ctx(page("/", text="Pro $9", sd=sd))) == []


async def test_review_verb_is_not_proof() -> None:
    text = "Pro $40 a month. Anyone you invite can review for free. Leave a rating later."
    sd = SdSignals(prices=2, headings=["Review every offer with your seller."])
    (finding,) = await run(PROOF, ctx(page("/", text=text, sd=sd)))
    assert finding.severity == Severity.MEDIUM


async def test_yc_launch_badge_link_is_proof() -> None:
    links = {"https://www.ycombinator.com/launches/a4C-sotto": "content"}
    assert await run(PROOF, ctx(priced("Ring $159", external_links=links))) == []


def test_count_word_alone_is_not_proof() -> None:
    assert not has_count("our users love simple tools")
    assert not has_count("kullanici paneli")
    assert has_count("trusted by 2,000 teams")
    assert has_count("500+ users")


# --- metinler


@pytest.mark.parametrize("lang", ["tr", "en"])
async def test_texts_render_with_params(lang: str) -> None:
    (finding,) = await run(HEADER, ctx(home(act("Join", "https://discord.gg/abc", True))))
    text = finding_text(HEADER.id, lang, HEADER().text_params(finding.evidence, None))
    assert "Join" in text.description and "discord.gg" in text.description
    (proof,) = await run(PROOF, ctx(priced("Pro $9")))
    text = finding_text(PROOF.id, lang, PROOF().text_params(proof.evidence, None))
    assert text.title != PROOF.id and text.fix_steps and "{" not in text.description

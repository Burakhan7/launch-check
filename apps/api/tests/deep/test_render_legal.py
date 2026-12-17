"""web.render.privacy_missing ve web.render.terms_missing: sentetik RenderData ile.

Spec: docs/specs/web.render.privacy_missing.md, docs/specs/web.render.terms_missing.md
"""

from launchcheck.checks.base import Category, Severity, TargetType
from launchcheck.checks.registry import load_builtin_checks
from launchcheck.checks.web.deep.legal import RenderedPrivacyMissing, RenderedTermsMissing
from launchcheck.deep.browser.viewport import parse_link_labels
from launchcheck.deep.context import ParentFinding
from launchcheck.deep.render_data import LinkLabel, SdSignals
from launchcheck.i18n import finding_text
from tests.deep.test_render_checks import SITE, ctx, page, run

PRIVACY = RenderedPrivacyMissing
TERMS = RenderedTermsMissing


def labels(*pairs: tuple[str, str]) -> list[LinkLabel]:
    return [LinkLabel(url=SITE + path, text=text) for path, text in pairs]


def papa_like():
    """JS ile çizilmiş, menüsü ve footer'ı link vermeyen tek sayfalık site."""
    return page("/", internal_links=[SITE + "/"], sd=SdSignals(actions=["Dinle"]))


def parent(check_id: str) -> ParentFinding:
    return ParentFinding(
        check_id=check_id, severity=Severity.LOW, category=Category.PROD_READINESS, evidence={}
    )


# --- genel


def test_ids_registered_phase2_and_not_in_phase1() -> None:
    registry = load_builtin_checks()
    phase1 = {c.id for c in registry.for_target(TargetType.WEB, 1)}
    for check_id in ("web.render.privacy_missing", "web.render.terms_missing"):
        check = registry.get(check_id)
        assert check is not None and check.phase == 2 and check.module == "render"
        assert check_id not in phase1


def test_link_labels_parsed_from_measure_output() -> None:
    raw = {
        "linkLabels": [
            {"url": SITE + "/privacy", "text": "Gizlilik"},
            {"url": "", "text": "boş"},
            "bozuk",
        ]
        + [{"url": f"{SITE}/p{i}", "text": "x"} for i in range(100)]
    }
    parsed = parse_link_labels(raw)
    assert parsed[0] == LinkLabel(url=SITE + "/privacy", text="Gizlilik")
    assert all(item.url for item in parsed)
    assert len(parsed) <= 80
    assert parse_link_labels({}) == []


# --- kabul tablosu (iki check birlikte)


async def test_papa_like_page_both_find_low() -> None:
    c = ctx(papa_like())
    (privacy,) = await run(PRIVACY, c)
    (terms,) = await run(TERMS, c)
    assert privacy.severity == Severity.LOW and terms.severity == Severity.LOW
    assert privacy.evidence == {"pages": ["/"], "severity_reason": "no_commerce"}
    assert terms.evidence["severity_reason"] == "no_commerce"


async def test_footer_privacy_path_and_text_silences_privacy() -> None:
    p = page("/", link_labels=labels(("/privacy", "Privacy")), internal_links=[SITE + "/privacy"])
    c = ctx(p)
    assert await run(PRIVACY, c) == []
    assert len(await run(TERMS, c)) == 1


async def test_legal_path_with_privacy_text_is_privacy_only() -> None:
    p = page("/", link_labels=labels(("/legal", "Privacy")), internal_links=[SITE + "/legal"])
    c = ctx(p)
    assert await run(PRIVACY, c) == []
    assert len(await run(TERMS, c)) == 1  # "/legal" + "Privacy" terms sayılmaz


async def test_legal_text_counts_as_terms() -> None:
    p = page("/", link_labels=labels(("/hukuk", "Legal")))
    assert await run(TERMS, ctx(p)) == []
    assert len(await run(PRIVACY, ctx(p))) == 1


async def test_unlabelled_legal_path_counts_as_terms() -> None:
    p = page("/", priority_links=[SITE + "/legal"])
    assert await run(TERMS, ctx(p)) == []


async def test_banner_labels_count() -> None:
    gizlilik = page("/", sd=SdSignals(actions=["Kabul et", "Gizlilik"]))
    assert await run(PRIVACY, ctx(gizlilik)) == []
    terms = page("/", sd=SdSignals(actions=["Accept", "Terms"]))
    assert await run(TERMS, ctx(terms)) == []


async def test_phase1_parent_silences_only_its_own_check() -> None:
    c = ctx(papa_like())
    c.parent_findings = [parent("web.legal.privacy_missing")]
    assert await run(PRIVACY, c) == []
    assert len(await run(TERMS, c)) == 1


async def test_commerce_raises_privacy_only() -> None:
    priced = page("/", sd=SdSignals(prices=2))
    stripe = page("/", external_links={"https://checkout.stripe.com/pay": "content"})
    for p in (priced, stripe):
        (privacy,) = await run(PRIVACY, ctx(p))
        (terms,) = await run(TERMS, ctx(p))
        assert privacy.severity == Severity.MEDIUM
        assert privacy.evidence["severity_reason"] == "commerce"
        assert terms.severity == Severity.LOW
        assert terms.evidence["severity_reason"] == "commerce"


async def test_signup_link_counts_as_commerce() -> None:
    p = page("/", link_labels=labels(("/signup", "Sign up")))
    (privacy,) = await run(PRIVACY, ctx(p))
    assert privacy.severity == Severity.MEDIUM


async def test_policy_host_counts_as_privacy() -> None:
    p = page("/", external_links={"https://www.iubenda.com/privacy-policy/123": "chrome"})
    assert await run(PRIVACY, ctx(p)) == []


async def test_kvkk_text_counts_as_privacy() -> None:
    p = page("/", link_labels=labels(("/sayfa/7", "KVKK Aydınlatma Metni")))
    assert await run(PRIVACY, ctx(p)) == []


# --- terms tablosu


async def test_terms_link_by_text_or_path() -> None:
    by_text = page("/", link_labels=labels(("/x", "Terms")))
    by_path = page("/", internal_links=[SITE + "/terms-of-service"])
    assert await run(TERMS, ctx(by_text)) == []
    assert await run(TERMS, ctx(by_path)) == []


async def test_only_privacy_link_gives_terms_finding() -> None:
    p = page("/", link_labels=labels(("/privacy", "Privacy")))
    (terms,) = await run(TERMS, ctx(p))
    assert terms.severity == Severity.LOW


async def test_turkish_terms_texts() -> None:
    banner = page("/", sd=SdSignals(actions=["Kullanım koşulları"]))
    footer = page("/", link_labels=labels(("/sayfa", "Kullanım şartları")))
    assert await run(TERMS, ctx(banner)) == []
    assert await run(TERMS, ctx(footer)) == []


async def test_terms_parent_silences_terms() -> None:
    c = ctx(papa_like())
    c.parent_findings = [parent("web.legal.terms_missing")]
    assert await run(TERMS, c) == []
    assert len(await run(PRIVACY, c)) == 1


# --- yanlış pozitif ve kapsam


async def test_link_on_another_rendered_page_counts() -> None:
    home = papa_like()
    about = page(
        "/about", link_labels=labels(("/gizlilik", "Gizlilik"), ("/sartlar", "Kullanım şartları"))
    )
    c = ctx(home, about)
    assert await run(PRIVACY, c) == []
    assert await run(TERMS, c) == []


async def test_bot_challenge_pages_are_ignored() -> None:
    blocked = page("/", bot_challenge=True)
    assert await run(PRIVACY, ctx(blocked)) == []
    assert await run(TERMS, ctx(blocked)) == []


async def test_one_finding_with_page_list() -> None:
    pages = [page(f"/p{i}") for i in range(7)]
    (finding,) = await run(PRIVACY, ctx(*pages))
    assert len(finding.evidence["pages"]) == 5


async def test_texts_render_in_both_languages() -> None:
    for check in (PRIVACY, TERMS):
        (finding,) = await run(check, ctx(papa_like()))
        for lang in ("tr", "en"):
            text = finding_text(check.id, lang, check().text_params(finding.evidence, None))
            assert text.title != check.id and text.description and text.fix_steps

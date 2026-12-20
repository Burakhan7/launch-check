"""Her kayıtlı check için tr ve en metinleri eksiksiz olmalı (AGENTS.md §9)."""

import pytest

from launchcheck.active.model import load_active_packs
from launchcheck.active.results import CheckStatus, NotApplicableReason, SkipReason
from launchcheck.checks.registry import load_builtin_checks
from launchcheck.i18n import (
    REQUIRED_ACTIVE_CHECK_FIELDS,
    REQUIRED_CHECK_FIELDS,
    SUPPORTED_LANGS,
    error_message,
    finding_text,
    load_catalog,
    normalize_lang,
)

ACTIVE_IDS = [c.id for c in load_active_packs().all()]
CHECK_IDS = [c.id for c in load_builtin_checks().all()] + ACTIVE_IDS


def _check_problems(check_id: str, lang: str) -> list[str]:
    """Faz 3 (active.*) bulgularında `escalation` da zorunlu (PHASE3-ASAMA1 §11)."""
    entry = load_catalog(lang)["checks"].get(check_id)
    if not entry:
        return [f"{lang}: {check_id} eksik"]
    problems = []
    fields = (
        REQUIRED_ACTIVE_CHECK_FIELDS if check_id.startswith("active.") else REQUIRED_CHECK_FIELDS
    )
    for field in fields:
        value = entry.get(field)
        if field == "fix_steps":
            ok = isinstance(value, list) and value and all(isinstance(s, str) and s for s in value)
        else:
            ok = isinstance(value, str) and value.strip()
        if not ok:
            problems.append(f"{lang}: {check_id}.{field} eksik/boş")
    return problems


@pytest.mark.parametrize("lang", SUPPORTED_LANGS)
def test_every_check_has_complete_texts(lang: str) -> None:
    problems = [p for cid in CHECK_IDS for p in _check_problems(cid, lang)]
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("lang", SUPPORTED_LANGS)
def test_no_orphan_check_texts(lang: str) -> None:
    orphans = set(load_catalog(lang)["checks"]) - set(CHECK_IDS)
    assert not orphans, f"kayıtlı olmayan check metni: {sorted(orphans)}"


def test_error_codes_same_in_all_langs() -> None:
    keys = {lang: set(load_catalog(lang)["errors"]) for lang in SUPPORTED_LANGS}
    assert keys["tr"] == keys["en"]


def test_normalize_lang() -> None:
    assert normalize_lang("en-US,en;q=0.9") == "en"
    assert normalize_lang("EN") == "en"
    assert normalize_lang("de") == "tr"
    assert normalize_lang(None) == "tr"


def test_error_message_fallback() -> None:
    assert error_message("not_found", "en").startswith("This report")
    assert error_message("bilinmeyen_kod", "tr") == error_message("internal_error", "tr")


def test_finding_text_fallback_for_unknown_check() -> None:
    text = finding_text("web.unknown.check", "tr")
    assert text.title == "web.unknown.check"
    assert text.fix_steps == []


@pytest.mark.parametrize("lang", SUPPORTED_LANGS)
def test_templated_titles_have_passed_title(lang: str) -> None:
    """Başlığı şablonlu ({...}) check'ler "geçti" listesi için sabit passed_title tanımlamalı."""
    problems = []
    for cid in CHECK_IDS:
        entry = load_catalog(lang)["checks"][cid]
        if "{" in str(entry.get("title", "")) and not entry.get("passed_title"):
            problems.append(cid)
    assert not problems, problems


@pytest.mark.parametrize("lang", SUPPORTED_LANGS)
def test_apk_checks_have_passed_title(lang: str) -> None:
    """APK başlıkları sorunu anlatır ("debug sertifikasıyla imzalanmış"); "geçti" listesinde
    olumlu başlık görünmeli."""
    missing = [
        cid
        for cid in CHECK_IDS
        if cid.startswith("apk.") and not load_catalog(lang)["checks"][cid].get("passed_title")
    ]
    assert not missing, missing


@pytest.mark.parametrize("lang", SUPPORTED_LANGS)
def test_passed_titles_have_no_placeholders(lang: str) -> None:
    from launchcheck.i18n import passed_title

    for cid in CHECK_IDS:
        assert "{" not in passed_title(cid, lang), cid


# --- etki kartları (PHASE2 §11): Faz 2 check'leri + Faz 1'in critical/high web check'leri


def _impact_required() -> list[str]:
    from launchcheck.checks.base import Severity, TargetType

    return [
        c.id
        for c in load_builtin_checks().all()
        if c.target == TargetType.WEB
        and (c.phase == 2 or c.default_severity in (Severity.CRITICAL, Severity.HIGH))
    ]


@pytest.mark.parametrize("lang", SUPPORTED_LANGS)
def test_impact_blocks_complete(lang: str) -> None:
    from launchcheck.i18n import load_impacts
    from launchcheck.i18n.loader import IMPACT_EASE, IMPACT_WHEN, REQUIRED_IMPACT_FIELDS

    impacts = load_impacts(lang)
    problems = []
    for cid in _impact_required():
        entry = impacts.get(cid)
        if not entry:
            problems.append(f"{lang}: {cid} etki kartı eksik")
            continue
        for field in REQUIRED_IMPACT_FIELDS:
            if not entry.get(field):
                problems.append(f"{lang}: {cid}.{field} eksik")
        if entry.get("ease") not in IMPACT_EASE:
            problems.append(f"{lang}: {cid}.ease geçersiz")
        if not isinstance(entry.get("fix_minutes"), int) or entry["fix_minutes"] <= 0:
            problems.append(f"{lang}: {cid}.fix_minutes geçersiz")
        timeline = entry.get("timeline") or {}
        if set(timeline) != set(IMPACT_WHEN) or not all(timeline.values()):
            problems.append(f"{lang}: {cid}.timeline 3 madde olmalı")
    assert not problems, "\n".join(problems)


def test_impact_blocks_same_in_all_langs_and_no_orphans() -> None:
    from launchcheck.i18n import load_impacts

    ids = set(CHECK_IDS)
    keys = {lang: set(load_impacts(lang)) for lang in SUPPORTED_LANGS}
    assert keys["tr"] == keys["en"]
    assert keys["tr"] <= ids, sorted(keys["tr"] - ids)


def test_impact_texts_have_no_made_up_numbers() -> None:
    """Uydurma istatistik yok: etki metinlerinde rakam yalnızca yasal metin adı veya {param}
    olabilir (fix_minutes hariç)."""
    import re

    from launchcheck.i18n import load_impacts

    for lang in SUPPORTED_LANGS:
        for cid, entry in load_impacts(lang).items():
            texts = [
                entry.get("who"),
                entry.get("consequence"),
                *(entry.get("timeline") or {}).values(),
            ]
            for text in texts:
                assert not re.search(r"\d", str(text or "")), (lang, cid, text)


def test_missing_escalation_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """Faz 3 bulgusunda escalation yoksa eksik-metin testi yakalar."""
    entry = {f: "x" for f in REQUIRED_CHECK_FIELDS} | {"fix_steps": ["x"]}
    catalog = {"checks": {"active.fake.probe": entry}}
    monkeypatch.setattr("tests.test_i18n.load_catalog", lambda lang: catalog)
    assert _check_problems("active.fake.probe", "tr") == [
        "tr: active.fake.probe.escalation eksik/boş"
    ]
    entry["escalation"] = "Sürümü okuyabilmek, tabloları da okuyabilmek demektir."
    assert _check_problems("active.fake.probe", "tr") == []


@pytest.mark.parametrize("lang", SUPPORTED_LANGS)
def test_phase3_result_texts_complete(lang: str) -> None:
    catalog = load_catalog(lang)
    assert set(catalog["phase3_status"]) == {s.value for s in CheckStatus}
    reasons = {r.value for r in SkipReason} | {r.value for r in NotApplicableReason}
    assert reasons <= set(catalog["phase3_reasons"])
    assert {"volatile_rpc", "sms_otp", "post_injection"} <= set(catalog["phase3_untested"])
    surface = catalog["surface"]
    assert {"no_auth_list", "db_error_leak", "lock_missing_one"} <= set(surface["outcome"])
    assert {
        "ownership_missing",
        "session_not_given",
        "seen_only",
        "no_listed_result",
        "names_only",
        "untested_part",
        "second_host",
        "apk_static",
    } <= set(surface["reason"])
    assert {"web", "apk", "both"} <= set(surface["client"])
    assert {"env_mismatch", "secret_only", "apk_only", "shared_backend"} <= set(surface["cross"])
    assert {
        "page_request",
        "js_bundle",
        "detection",
        "source_map",
        "manifest",
        "client_calls",
        "certificate",
    } <= set(surface["source"])
    for key in ("headline", "offsite", "file_signals"):
        assert isinstance(surface[key], str) and surface[key].strip()
    for group in surface.values():
        if isinstance(group, dict):
            assert all(isinstance(text, str) and text.strip() for text in group.values())

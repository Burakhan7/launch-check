"""Mağaza modülü check'leri (meta.store / meta.app_links ile sentetik bağlam)."""

from pathlib import Path
from typing import Any

import pytest

from launchcheck.checks.apk.store import (
    AssetLinksInvalid,
    ContactMismatch,
    DataSafetyMismatch,
    PolicyNoKvkkGdpr,
    PrivacyPolicyMissing,
)
from launchcheck.collectors.apk_collector import ApkContext
from launchcheck.i18n import finding_text, fragment_fn
from tests.checks.apk_helpers import make_apk_ctx, manifest, run

POLICY_OK: dict[str, Any] = {
    "status": "ok",
    "mentions_kvkk": False,
    "mentions_gdpr": False,
    "emails": ["privacy@myapp.example"],
}


def _ctx(tmp_path: Path, store: dict[str, Any] | None, **kwargs: Any) -> ApkContext:
    ctx = make_apk_ctx(tmp_path, **kwargs)
    if store is not None:
        ctx.meta["store"] = {"status": "found", **store}
    return ctx


def _text(check: Any, evidence: dict[str, Any], lang: str = "tr") -> str:
    params = check().text_params(evidence, fragment_fn(check.id, lang))
    return finding_text(check.id, lang, params).description


async def test_data_safety_says_none_but_sdks_collect(tmp_path: Path) -> None:
    ctx = _ctx(
        tmp_path,
        {"data_collected": "none", "data_shared": "none"},
        manifest_xml=manifest(extra='<uses-permission android:name="android.permission.CAMERA"/>'),
        smali_packages=["com/google/firebase/auth", "com/google/firebase/storage"],
    )
    (finding,) = await run(DataSafetyMismatch, ctx)
    assert finding.evidence["reasons"] == ["collected"]
    assert finding.evidence["sdks"] == ["Firebase Authentication", "Firebase Storage"]
    assert finding.evidence["permissions"] == ["CAMERA"]
    for lang in ("tr", "en"):
        text = _text(DataSafetyMismatch, finding.evidence, lang)
        assert "{" not in text and "Firebase Authentication" in text


async def test_data_safety_sharing_sdk(tmp_path: Path) -> None:
    ctx = _ctx(
        tmp_path,
        {"data_collected": "declared", "data_shared": "none"},
        smali_packages=["com/google/android/gms/ads"],
    )
    (finding,) = await run(DataSafetyMismatch, ctx)
    assert finding.evidence["reasons"] == ["shared"]


async def test_data_safety_consistent_or_not_checked(tmp_path: Path) -> None:
    declared = _ctx(
        tmp_path,
        {"data_collected": "declared", "data_shared": "none"},
        smali_packages=["com/google/firebase/auth"],
    )
    assert await run(DataSafetyMismatch, declared) == []
    no_sdk = _ctx(tmp_path / "b", {"data_collected": "none", "data_shared": "none"})
    assert await run(DataSafetyMismatch, no_sdk) == []
    unchecked = _ctx(tmp_path / "c", None, smali_packages=["com/google/firebase/auth"])
    assert await run(DataSafetyMismatch, unchecked) == []


@pytest.mark.parametrize(
    ("store", "reason"),
    [
        ({"privacy_policy_url": ""}, "no_link"),
        (
            {"privacy_policy_url": "https://x.example/p", "policy": {"status": "http_error"}},
            "unreachable",
        ),
    ],
)
async def test_privacy_policy_missing(tmp_path: Path, store: dict[str, Any], reason: str) -> None:
    (finding,) = await run(PrivacyPolicyMissing, _ctx(tmp_path, store))
    assert finding.evidence["reason"] == reason
    assert "{" not in _text(PrivacyPolicyMissing, finding.evidence)


async def test_privacy_policy_ok(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, {"privacy_policy_url": "https://x.example/p", "policy": POLICY_OK})
    assert await run(PrivacyPolicyMissing, ctx) == []


async def test_policy_without_kvkk_or_gdpr(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, {"privacy_policy_url": "https://x.example/p", "policy": POLICY_OK})
    assert len(await run(PolicyNoKvkkGdpr, ctx)) == 1
    gdpr = _ctx(
        tmp_path / "g",
        {
            "privacy_policy_url": "https://x.example/p",
            "policy": {**POLICY_OK, "mentions_gdpr": True},
        },
    )
    assert await run(PolicyNoKvkkGdpr, gdpr) == []
    unreachable = _ctx(tmp_path / "u", {"policy": {"status": "unreachable"}})
    assert await run(PolicyNoKvkkGdpr, unreachable) == []


async def test_contact_mismatch(tmp_path: Path) -> None:
    store = {"support_emails": ["help@myapp.example"], "policy": POLICY_OK}
    (finding,) = await run(ContactMismatch, _ctx(tmp_path, store))
    assert finding.evidence["policy_emails"] == ["privacy@myapp.example"]
    assert "{" not in _text(ContactMismatch, finding.evidence, "en")
    same = {"support_emails": ["privacy@myapp.example"], "policy": POLICY_OK}
    assert await run(ContactMismatch, _ctx(tmp_path / "s", same)) == []
    no_policy_email = {
        "support_emails": ["help@myapp.example"],
        "policy": {**POLICY_OK, "emails": []},
    }
    assert await run(ContactMismatch, _ctx(tmp_path / "n", no_policy_email)) == []


async def test_assetlinks_invalid(tmp_path: Path) -> None:
    ctx = make_apk_ctx(tmp_path)
    ctx.meta["app_links"] = [
        {"host": "a.myapp.example", "status": "ok"},
        {"host": "b.myapp.example", "status": "missing", "http_status": "404"},
    ]
    (finding,) = await run(AssetLinksInvalid, ctx)
    assert [h["host"] for h in finding.evidence["hosts"]] == ["b.myapp.example"]
    assert "b.myapp.example" in _text(AssetLinksInvalid, finding.evidence)
    ok = make_apk_ctx(tmp_path / "ok")
    ok.meta["app_links"] = [{"host": "a.myapp.example", "status": "ok"}]
    assert await run(AssetLinksInvalid, ok) == []
    assert await run(AssetLinksInvalid, make_apk_ctx(tmp_path / "none")) == []

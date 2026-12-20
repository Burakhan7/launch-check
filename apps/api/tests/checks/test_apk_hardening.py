"""APK sertleştirme check'leri: kod karıştırma, Firebase App Check, eski minSdk."""

from pathlib import Path

from launchcheck.api.report import _passed
from launchcheck.checks.apk.hardening import (
    FirebaseAppCheckMissing,
    MinSdkTrustsUserCa,
    ObfuscationOff,
)
from launchcheck.checks.base import TargetType
from launchcheck.checks.registry import load_builtin_checks
from launchcheck.db.models import Scan, ScanStatus
from launchcheck.i18n import finding_text, fragment_fn
from tests.checks.apk_helpers import PACKAGE, make_apk_ctx, run

DART_NAMES = [
    "_ScaffoldState",
    "NavigatorState",
    "_MaterialAppState",
    "LoginScreen",
    "_LoginScreenState",
    "HomePage",
    "_HomePageState",
    "WardrobeService",
    "OutfitRepository",
    "AuthController",
    "ProfileScreen",
    "_ProfileScreenState",
    "SettingsPage",
    "WeatherService",
    "PhotoProvider",
    "OutfitViewModel",
]


async def test_flutter_without_obfuscation(tmp_path: Path) -> None:
    libapp = "\x00".join(DART_NAMES)
    ctx = make_apk_ctx(tmp_path, framework="flutter", sources=[("lib/libapp.so", libapp)])
    (finding,) = await run(ObfuscationOff, ctx)
    assert finding.evidence["platform"] == "flutter"
    assert finding.evidence["count"] == len(DART_NAMES)
    text = finding_text(
        ObfuscationOff.id,
        "tr",
        ObfuscationOff().text_params(finding.evidence, fragment_fn(ObfuscationOff.id, "tr")),
    )
    assert "{" not in text.description


async def test_flutter_obfuscated_or_other_frameworks(tmp_path: Path) -> None:
    obfuscated = "\x00".join(["a0", "Xq", "_Bc", "package:flutter/material.dart", "LoginScreen"])
    ctx = make_apk_ctx(tmp_path, framework="flutter", sources=[("lib/libapp.so", obfuscated)])
    assert await run(ObfuscationOff, ctx) == []
    rn = make_apk_ctx(
        tmp_path, framework="react_native", sources=[("lib/libapp.so", "\x00".join(DART_NAMES))]
    )
    assert await run(ObfuscationOff, rn) == []


def _smali(tmp_path: Path, names: list[str]) -> None:
    base = tmp_path / "decoded" / "smali" / PACKAGE.replace(".", "/")
    base.mkdir(parents=True, exist_ok=True)
    for name in names:
        (base / f"{name}.smali").write_text(".class public L;\n")


async def test_native_not_minified(tmp_path: Path) -> None:
    ctx = make_apk_ctx(tmp_path)
    names = ["MainActivity", "LoginActivity", "ApiClient", "UserRepository", "SessionManager"]
    _smali(tmp_path, [*names, "PaymentHelper", "CartFragment", "Settings", "Profile", "Outfit"])
    _smali(tmp_path, ["R", "R$string", "BuildConfig", "MainActivity$1"])
    (finding,) = await run(ObfuscationOff, ctx)
    assert finding.evidence["platform"] == "native"
    assert finding.evidence["count"] == 10


async def test_native_minified(tmp_path: Path) -> None:
    ctx = make_apk_ctx(tmp_path)
    _smali(tmp_path, ["MainActivity", *list("abcdefghijk")])
    assert await run(ObfuscationOff, ctx) == []
    few = make_apk_ctx(tmp_path / "few")
    assert await run(ObfuscationOff, few) == []


async def test_app_check_missing(tmp_path: Path) -> None:
    ctx = make_apk_ctx(
        tmp_path,
        smali_packages=["com/google/firebase/firestore", "com/google/firebase/storage"],
    )
    (finding,) = await run(FirebaseAppCheckMissing, ctx)
    assert finding.evidence["products"] == ["firestore", "storage"]
    params = FirebaseAppCheckMissing().text_params(
        finding.evidence, fragment_fn(FirebaseAppCheckMissing.id, "en")
    )
    assert params["products"] == "Firestore, Storage"


async def test_app_check_present_or_no_data_service(tmp_path: Path) -> None:
    with_check = make_apk_ctx(
        tmp_path,
        smali_packages=[
            "com/google/firebase/firestore",
            "com/google/firebase/appcheck/playintegrity",
        ],
    )
    assert await run(FirebaseAppCheckMissing, with_check) == []
    analytics_only = make_apk_ctx(tmp_path / "a", smali_packages=["com/google/firebase/analytics"])
    assert await run(FirebaseAppCheckMissing, analytics_only) == []


async def test_min_sdk_user_ca(tmp_path: Path) -> None:
    ctx = make_apk_ctx(tmp_path)
    ctx.apktool_info = {"sdkInfo": {"minSdkVersion": 21, "targetSdkVersion": 36}}
    (finding,) = await run(MinSdkTrustsUserCa, ctx)
    assert finding.evidence == {"min_sdk": 21}
    assert await run(MinSdkTrustsUserCa, make_apk_ctx(tmp_path / "b")) == []  # helper: 24


async def test_app_check_interop_only_is_missing(tmp_path: Path) -> None:
    """firebase-appcheck-interop Storage/Firestore ile her zaman gelir; App Check değildir."""
    ctx = make_apk_ctx(
        tmp_path,
        smali_packages=["com/google/firebase/storage", "com/google/firebase/appcheck/interop"],
    )
    (finding,) = await run(FirebaseAppCheckMissing, ctx)
    assert finding.evidence["products"] == ["storage"]
    lib = make_apk_ctx(
        tmp_path / "lib",
        smali_packages=["com/google/firebase/storage", "com/google/firebase/appcheck"],
    )
    (
        tmp_path
        / "lib"
        / "decoded"
        / "smali"
        / "com/google/firebase/appcheck"
        / "FirebaseAppCheck.smali"
    ).write_text(".class public L;\n")
    assert await run(FirebaseAppCheckMissing, lib) == []


def test_framework_checks_hidden_from_passed_list_of_other_frameworks() -> None:
    """Flutter uygulamasının "geçti" listesinde React Native/Expo kontrolü görünmez."""
    registry = load_builtin_checks()

    def passed_ids(framework: str) -> set[str]:
        scan = Scan(
            target_type=TargetType.APK,
            target_label="com.example.app",
            status=ScanStatus.DONE,
            phase=1,
            meta={"framework": framework},
        )
        return {p.check_id for p in _passed(scan, [], registry, "tr")}

    flutter = passed_ids("flutter")
    assert "apk.build.flutter_debug" in flutter
    assert "apk.build.rn_dev_mode" not in flutter
    assert "apk.build.rn_dev_mode" in passed_ids("react_native")
    assert "apk.build.flutter_debug" not in passed_ids("react_native")

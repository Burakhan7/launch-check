"""Sertleştirme: kod karıştırma, Firebase App Check, eski Android sürümleri.

Hepsi düşük önemli: yayını engellemez, ama uygulamayı kurcalamayı ve sunucuya sahte istek atmayı
zorlaştırır. Yanlış alarm vermemek için her biri sadece net işarete bakar.
"""

import re
from pathlib import Path
from typing import Any

from launchcheck.checks.apk._common import ApkCheck
from launchcheck.checks.base import Category, Finding, FragmentFn, Severity
from launchcheck.checks.registry import register
from launchcheck.collectors.apk_collector import ApkContext
from launchcheck.collectors.apk_framework import Framework

LIBAPP = "lib/libapp.so"
# Dart sınıf adları: --obfuscate olmadan libapp.so'da düz metin durur (framework'ün kendi
# sınıfları dahil: _ScaffoldState, NavigatorState...). Karıştırılmış build'de kısa rastgele adlar.
DART_CLASS_RE = re.compile(
    r"\b_?[A-Z][A-Za-z0-9]{2,}(?:State|Screen|Page|Widget|Controller|Repository|Service|"
    r"Provider|Bloc|Cubit|ViewModel)\b"
)
MIN_DART_CLASSES = 15
# Native: R8/ProGuard küçültmesi açıkken uygulama sınıfları a, b, c... olur (manifest'teki
# Activity'ler hariç). Paket altında çok sayıda okunur adlı sınıf = küçültme kapalı.
MIN_APP_CLASSES = 10
READABLE_SHARE = 0.8
MIN_READABLE_NAME = 4
GENERATED_CLASSES = ("R", "BuildConfig")
# App Check'in koruduğu Firebase ürünleri (Analytics veya bildirim tek başına korunmaz)
FIREBASE_DATA_PACKAGES = (
    "com/google/firebase/firestore",
    "com/google/firebase/database",
    "com/google/firebase/storage",
    "com/google/firebase/functions",
)
# firebase-appcheck-interop (com/google/firebase/appcheck/interop) Firestore/Storage ile her zaman
# gelir; App Check'in gerçekten eklendiğini kütüphanenin kendisi veya bir sağlayıcı gösterir.
APP_CHECK_CLASS = "com/google/firebase/appcheck/FirebaseAppCheck.smali"
APP_CHECK_PROVIDERS = (
    "com/google/firebase/appcheck/playintegrity",
    "com/google/firebase/appcheck/debug",
    "com/google/firebase/appcheck/safetynet",
    "com/google/firebase/appcheck/recaptchaenterprise",
)
# Android 7 (API 24) öncesinde uygulamalar kullanıcının yüklediği sertifikalara da güvenir;
# network security config bu sürümlerde yoktur.
USER_CA_TRUSTED_UNTIL_SDK = 24


def _smali_dirs(decoded: Path, package_path: str) -> list[Path]:
    return [p for p in decoded.glob(f"smali*/{package_path}") if p.is_dir()]


def _has_app_check(decoded: Path) -> bool:
    if any(decoded.glob(f"smali*/{APP_CHECK_CLASS}")):
        return True
    return any(_smali_dirs(decoded, pkg) for pkg in APP_CHECK_PROVIDERS)


def _libapp_text(ctx: ApkContext) -> str:
    return next((text for name, text in ctx.string_sources if name == LIBAPP), "")


def _dart_not_obfuscated(ctx: ApkContext) -> dict[str, object] | None:
    names = sorted(set(DART_CLASS_RE.findall(_libapp_text(ctx))))
    if len(names) < MIN_DART_CLASSES:
        return None
    return {"platform": "flutter", "examples": names[:5], "count": len(names)}


def _native_not_minified(ctx: ApkContext) -> dict[str, object] | None:
    package = ctx.package.strip()
    if not package:
        return None
    stems = set()
    for directory in _smali_dirs(ctx.decoded_dir, package.replace(".", "/")):
        for path in directory.rglob("*.smali"):
            stem = path.stem.split("$", 1)[0]
            if stem not in GENERATED_CLASSES:
                stems.add(stem)
    if len(stems) < MIN_APP_CLASSES:
        return None
    readable = sorted(s for s in stems if len(s) >= MIN_READABLE_NAME)
    if len(readable) / len(stems) < READABLE_SHARE:
        return None
    return {"platform": "native", "examples": readable[:5], "count": len(stems)}


@register
class ObfuscationOff(ApkCheck):
    id = "apk.build.obfuscation_off"
    frameworks = ("flutter", "flutterflow", "native")
    category = Category.SECURITY
    default_severity = Severity.LOW

    async def check(self, ctx: ApkContext) -> list[Finding]:
        framework = str(ctx.framework)
        if framework in (Framework.FLUTTER, Framework.FLUTTERFLOW):
            evidence = _dart_not_obfuscated(ctx)
        elif framework == Framework.NATIVE:
            evidence = _native_not_minified(ctx)
        else:  # React Native / Expo: kod JS bundle'da, bu kontrol uygulanmaz
            evidence = None
        return [self.finding(evidence)] if evidence else []

    def text_params(self, evidence: dict[str, Any], fragment: FragmentFn) -> dict[str, str]:
        return {"examples": ", ".join(str(e) for e in evidence.get("examples") or [])}


@register
class FirebaseAppCheckMissing(ApkCheck):
    id = "apk.firebase.app_check_missing"
    category = Category.SECURITY
    default_severity = Severity.LOW

    async def check(self, ctx: ApkContext) -> list[Finding]:
        used = [
            pkg.rsplit("/", 1)[-1]
            for pkg in FIREBASE_DATA_PACKAGES
            if _smali_dirs(ctx.decoded_dir, pkg)
        ]
        if not used or _has_app_check(ctx.decoded_dir):
            return []
        return [self.finding({"products": used})]

    def text_params(self, evidence: dict[str, Any], fragment: FragmentFn) -> dict[str, str]:
        names = {"firestore": "Firestore", "database": "Realtime Database"}
        products = [names.get(str(p), str(p).capitalize()) for p in evidence.get("products") or []]
        return {"products": ", ".join(products)}


@register
class MinSdkTrustsUserCa(ApkCheck):
    id = "apk.sdk.min_sdk_user_ca"
    category = Category.SECURITY
    default_severity = Severity.LOW

    async def check(self, ctx: ApkContext) -> list[Finding]:
        min_sdk = ctx.min_sdk
        if min_sdk is None or min_sdk >= USER_CA_TRUSTED_UNTIL_SDK:
            return []
        return [self.finding({"min_sdk": min_sdk})]

    def text_params(self, evidence: dict[str, Any], fragment: FragmentFn) -> dict[str, str]:
        return {"min_sdk": str(evidence.get("min_sdk") or "")}

"""Mağaza modülü check'leri: Play sayfası, gizlilik politikası, App Links.

Veri collector'da okunur (collectors/store_listing.py); okunamadıysa check'ler bulgu üretmez ve
"geçti" listesinde gösterilmez (`checks_skipped`).
"""

from pathlib import Path
from typing import Any

from launchcheck.checks.apk._common import ApkCheck, uses_permissions
from launchcheck.checks.base import Category, Finding, FragmentFn, Severity
from launchcheck.checks.registry import register
from launchcheck.collectors.apk_collector import ApkContext

# Veriyi cihazdan çıkaran SDK'lar → Play "Veri güvenliği" formunda beyan gerekir.
# (smali paket yolu, raporda görünen ad, paylaşım da sayılır mı)
DATA_SDKS: tuple[tuple[str, str, bool], ...] = (
    ("com/google/firebase/auth", "Firebase Authentication", False),
    ("com/google/firebase/analytics", "Firebase Analytics", False),
    ("com/google/android/gms/measurement", "Google Analytics for Firebase", False),
    ("com/google/firebase/crashlytics", "Firebase Crashlytics", False),
    ("com/google/firebase/messaging", "Firebase Cloud Messaging", False),
    ("com/google/firebase/firestore", "Cloud Firestore", False),
    ("com/google/firebase/storage", "Firebase Storage", False),
    ("com/google/firebase/database", "Firebase Realtime Database", False),
    ("com/google/android/gms/auth/api/signin", "Google Sign-In", False),
    ("com/google/android/gms/ads", "Google AdMob", True),
    ("com/facebook/appevents", "Facebook SDK", True),
    ("com/facebook/ads", "Meta Audience Network", True),
    ("io/sentry", "Sentry", False),
    ("com/onesignal", "OneSignal", False),
    ("com/revenuecat", "RevenueCat", False),
    ("com/mixpanel", "Mixpanel", True),
    ("com/amplitude", "Amplitude", True),
    ("com/appsflyer", "AppsFlyer", True),
    ("com/adjust/sdk", "Adjust", True),
)
# Kişisel veri toplandığını destekleyen izinler (tek başına bulgu üretmez, kanıta eklenir)
DATA_PERMISSIONS = {
    f"android.permission.{name}"
    for name in (
        "CAMERA",
        "ACCESS_FINE_LOCATION",
        "ACCESS_COARSE_LOCATION",
        "RECORD_AUDIO",
        "READ_CONTACTS",
        "READ_MEDIA_IMAGES",
        "READ_MEDIA_VIDEO",
        "READ_EXTERNAL_STORAGE",
    )
}


def _store(ctx: ApkContext) -> dict[str, Any] | None:
    store = ctx.meta.get("store")
    return store if isinstance(store, dict) and store.get("status") == "found" else None


def _has_smali(decoded: Path, package_path: str) -> bool:
    return any(p.is_dir() for p in decoded.glob(f"smali*/{package_path}"))


@register
class DataSafetyMismatch(ApkCheck):
    id = "apk.store.data_safety_mismatch"
    category = Category.PROD_READINESS
    default_severity = Severity.HIGH

    async def check(self, ctx: ApkContext) -> list[Finding]:
        store = _store(ctx)
        if store is None:
            return []
        sdks = [
            (name, shares) for path, name, shares in DATA_SDKS if _has_smali(ctx.decoded_dir, path)
        ]
        if ctx.meta.get("supabase_urls"):
            sdks.append(("Supabase", False))
        reasons = []
        if store.get("data_collected") == "none" and sdks:
            reasons.append("collected")
        sharing = [name for name, shares in sdks if shares]
        if store.get("data_shared") == "none" and sharing:
            reasons.append("shared")
        if not reasons:
            return []
        permissions = [p.rsplit(".", 1)[-1] for p in uses_permissions(ctx) if p in DATA_PERMISSIONS]
        return [
            self.finding(
                {
                    "reasons": reasons,
                    "sdks": [name for name, _ in sdks],
                    "sharing_sdks": sharing,
                    "permissions": permissions,
                }
            )
        ]

    def text_params(self, evidence: dict[str, Any], fragment: FragmentFn) -> dict[str, str]:
        reasons = [str(r) for r in evidence.get("reasons") or []]
        sdks = ", ".join(str(s) for s in evidence.get("sdks") or [])
        permissions = ", ".join(str(p) for p in evidence.get("permissions") or [])
        parts = [fragment(f"reason_{r}") for r in reasons] or [fragment("reason_collected")]
        return {
            "reason_text": " ".join(parts),
            "sdks": sdks,
            "permissions_note": fragment("permissions_note", permissions=permissions)
            if permissions
            else "",
        }


@register
class PrivacyPolicyMissing(ApkCheck):
    id = "apk.store.privacy_policy_missing"
    category = Category.PROD_READINESS
    default_severity = Severity.MEDIUM

    async def check(self, ctx: ApkContext) -> list[Finding]:
        store = _store(ctx)
        if store is None:
            return []
        if not store.get("privacy_policy_url"):
            return [self.finding({"reason": "no_link"})]
        policy = store.get("policy") or {}
        if policy.get("status") == "ok":
            return []
        evidence: dict[str, Any] = {"reason": "unreachable", "url": store["privacy_policy_url"]}
        if policy.get("http_status"):
            evidence["http_status"] = policy["http_status"]
        return [self.finding(evidence)]

    def text_params(self, evidence: dict[str, Any], fragment: FragmentFn) -> dict[str, str]:
        reason = str(evidence.get("reason") or "no_link")
        return {"reason_text": fragment(reason, url=str(evidence.get("url") or ""))}


def _policy(ctx: ApkContext) -> dict[str, Any] | None:
    store = _store(ctx)
    policy = (store or {}).get("policy")
    return policy if isinstance(policy, dict) and policy.get("status") == "ok" else None


@register
class PolicyNoKvkkGdpr(ApkCheck):
    id = "apk.store.policy_no_kvkk_gdpr"
    category = Category.PROD_READINESS
    default_severity = Severity.LOW

    async def check(self, ctx: ApkContext) -> list[Finding]:
        policy = _policy(ctx)
        if policy is None or policy.get("mentions_kvkk") or policy.get("mentions_gdpr"):
            return []
        return [self.finding({"url": (_store(ctx) or {}).get("privacy_policy_url", "")})]


@register
class ContactMismatch(ApkCheck):
    id = "apk.store.contact_mismatch"
    category = Category.PROD_READINESS
    default_severity = Severity.LOW

    async def check(self, ctx: ApkContext) -> list[Finding]:
        store, policy = _store(ctx), _policy(ctx)
        if store is None or policy is None:
            return []
        listing = set(store.get("support_emails") or [])
        in_policy = set(policy.get("emails") or [])
        if not listing or not in_policy or listing & in_policy:
            return []
        return [
            self.finding({"listing_emails": sorted(listing), "policy_emails": sorted(in_policy)})
        ]

    def text_params(self, evidence: dict[str, Any], fragment: FragmentFn) -> dict[str, str]:
        return {
            "listing_emails": ", ".join(str(e) for e in evidence.get("listing_emails") or []),
            "policy_emails": ", ".join(str(e) for e in evidence.get("policy_emails") or []),
        }


@register
class AssetLinksInvalid(ApkCheck):
    id = "apk.links.assetlinks_invalid"
    category = Category.PROD_READINESS
    default_severity = Severity.MEDIUM

    async def check(self, ctx: ApkContext) -> list[Finding]:
        links = ctx.meta.get("app_links") or []
        bad = [
            item
            for item in links
            if isinstance(item, dict)
            and item.get("status") in ("missing", "invalid_json", "no_package")
        ]
        if not bad:
            return []
        return [self.finding({"hosts": bad})]

    def text_params(self, evidence: dict[str, Any], fragment: FragmentFn) -> dict[str, str]:
        lines = [
            fragment(str(item.get("status")), host=str(item.get("host") or ""))
            for item in evidence.get("hosts") or []
            if isinstance(item, dict)
        ]
        return {"host_list": "; ".join(lines)}

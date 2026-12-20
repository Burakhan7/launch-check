"""Mağaza modülü: APK'nın herkese açık Play sayfası, gizlilik politikası ve App Links.

Sadece normal bir ziyaretçinin açacağı sayfalar okunur (SafeFetcher, SSRF korumalı). Metin
işaretlerine bakılır; Play'in sınıf adlarına değil (sık değişir). Play sayfası İngilizce
(`hl=en`) istenir, böylece işaretler tek dilde aranır.
"""

import html as html_lib
import json
import logging
import re
from typing import Any
from xml.etree.ElementTree import Element

from launchcheck.collectors.fetcher import FetchError, FetchResult, SafeFetcher

logger = logging.getLogger(__name__)

HTTP_OK = 200
HTTP_ERROR_MIN = 400
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"
# Bu check'ler mağaza verisi okunamadıysa "geçti" listesinde gösterilmez.
STORE_CHECK_IDS = (
    "apk.store.data_safety_mismatch",
    "apk.store.privacy_policy_missing",
    "apk.store.policy_no_kvkk_gdpr",
    "apk.store.contact_mismatch",
)
APP_LINKS_CHECK_ID = "apk.links.assetlinks_invalid"

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<(script|style)\b.*?</\1>", re.S | re.I)
_ANCHOR_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S | re.I)
_HREF_RE = re.compile(r"""\bhref\s*=\s*["']([^"']+)["']""", re.I)
_ARIA_RE = re.compile(r"""\baria-label\s*=\s*["']([^"']+)["']""", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
NO_DATA_COLLECTED = re.compile(
    r"No data collected|doesn.t collect (?:or share )?any user data", re.I
)
DATA_COLLECTED = re.compile(r"may collect these data types|Data collected", re.I)
NO_DATA_SHARED = re.compile(
    r"No data shared with third parties|doesn.t (?:collect or )?share", re.I
)
DATA_SHARED = re.compile(r"may share these data types|Data shared", re.I)
PRIVACY_LABEL = re.compile(r"privacy policy|gizlilik politikası", re.I)
WEBSITE_LABEL = re.compile(r"^\s*website\b", re.I)
KVKK_RE = re.compile(r"KVKK|6698|Kişisel Verilerin Korunması|veri sorumlusu", re.I)
GDPR_RE = re.compile(
    r"GDPR|General Data Protection Regulation|2016/679|data controller|Genel Veri Koruma", re.I
)
MAX_EMAILS = 5


def _text(markup: str) -> str:
    stripped = _TAG_RE.sub(" ", _SCRIPT_RE.sub(" ", markup))
    return re.sub(r"\s+", " ", html_lib.unescape(stripped)).strip()


def _anchors(markup: str) -> list[tuple[str, str]]:
    """(href, etiket): etiket aria-label + görünen metin."""
    out = []
    for attrs, inner in _ANCHOR_RE.findall(markup):
        href = _HREF_RE.search(attrs)
        if not href:
            continue
        aria = _ARIA_RE.search(attrs)
        label = " ".join(filter(None, [aria.group(1) if aria else "", _text(inner)]))
        out.append((html_lib.unescape(href.group(1)).strip(), html_lib.unescape(label)))
    return out


def _declared(text: str, none_re: re.Pattern[str], some_re: re.Pattern[str]) -> str:
    if none_re.search(text):
        return "none"
    if some_re.search(text):
        return "declared"
    return "unknown"


def _emails(values: list[str]) -> list[str]:
    found: list[str] = []
    for value in values:
        for email in EMAIL_RE.findall(value):
            email = email.lower().rstrip(".")
            if email not in found:
                found.append(email)
    return found[:MAX_EMAILS]


def parse_play_listing(markup: str) -> dict[str, Any]:
    text = _text(markup)
    anchors = _anchors(markup)
    policy = next(
        (
            h
            for h, label in anchors
            if h.startswith("http")
            and PRIVACY_LABEL.search(label)
            and "policies.google.com" not in h
        ),
        "",
    )
    website = next(
        (h for h, label in anchors if h.startswith("http") and WEBSITE_LABEL.search(label)), ""
    )
    return {
        "status": "found",
        "data_collected": _declared(text, NO_DATA_COLLECTED, DATA_COLLECTED),
        "data_shared": _declared(text, NO_DATA_SHARED, DATA_SHARED),
        "support_emails": _emails(
            [h.removeprefix("mailto:") for h, _ in anchors if h.startswith("mailto:")]
        ),
        "privacy_policy_url": policy,
        "website": website,
    }


def parse_policy(markup: str) -> dict[str, Any]:
    text = _text(markup)
    return {
        "status": "ok",
        "mentions_kvkk": bool(KVKK_RE.search(text)),
        "mentions_gdpr": bool(GDPR_RE.search(text)),
        "emails": _emails([text]),
        "chars": len(text),
    }


def _ok(res: FetchResult) -> bool:
    return HTTP_OK <= res.status < HTTP_ERROR_MIN


async def lookup_store(
    fetcher: SafeFetcher, listing_url: str, listing_max: int, policy_max: int
) -> dict[str, Any]:
    try:
        res = await fetcher.fetch(listing_url, listing_max)
    except FetchError:
        return {"status": "error"}
    if res.status == 404:
        return {"status": "not_found"}  # yayında değil veya kapalı test
    if not _ok(res):
        return {"status": "error"}
    store = parse_play_listing(res.text)
    url = store["privacy_policy_url"]
    if url:
        try:
            policy_res = await fetcher.fetch(url, policy_max)
            store["policy"] = (
                parse_policy(policy_res.text)
                if _ok(policy_res)
                else {"status": "http_error", "http_status": policy_res.status}
            )
        except FetchError as exc:
            store["policy"] = {"status": "unreachable", "code": exc.code}
    return store


def app_link_hosts(manifest: Element | None, limit: int) -> list[str]:
    """autoVerify="true" intent-filter'lardaki https host'ları (joker host'lar hariç)."""
    if manifest is None:
        return []
    hosts: list[str] = []
    for intent in manifest.iter("intent-filter"):
        if (intent.get(f"{ANDROID_NS}autoVerify") or "").lower() != "true":
            continue
        datas = intent.findall("data")
        schemes = {(d.get(f"{ANDROID_NS}scheme") or "").lower() for d in datas}
        if "https" not in schemes and "http" not in schemes:
            continue
        for data in datas:
            host = (data.get(f"{ANDROID_NS}host") or "").lower().strip()
            if host and "*" not in host and host not in hosts:
                hosts.append(host)
    return hosts[:limit]


def _has_package(data: object, package: str) -> bool:
    if not isinstance(data, list):
        return False
    for statement in data:
        if not isinstance(statement, dict):
            continue
        target = statement.get("target") or {}
        relations = statement.get("relation") or []
        if (
            isinstance(target, dict)
            and target.get("namespace") == "android_app"
            and target.get("package_name") == package
            and "delegate_permission/common.handle_all_urls" in relations
        ):
            return True
    return False


async def check_app_links(
    fetcher: SafeFetcher, hosts: list[str], package: str, max_bytes: int
) -> list[dict[str, str]]:
    results = []
    for host in hosts:
        url = f"https://{host}/.well-known/assetlinks.json"
        try:
            # Google doğrulayıcısı yönlendirmeyi izlemez: dosya tam bu adreste olmalı
            res = await fetcher.fetch(url, max_bytes, follow_redirects=False)
        except FetchError:
            results.append({"host": host, "status": "unreachable"})
            continue
        if res.status != HTTP_OK:
            results.append({"host": host, "status": "missing", "http_status": str(res.status)})
            continue
        try:
            data = json.loads(res.text)
        except ValueError:
            results.append({"host": host, "status": "invalid_json"})
            continue
        status = "ok" if _has_package(data, package) else "no_package"
        results.append({"host": host, "status": status})
    return results

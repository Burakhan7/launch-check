"""APK'nın konuştuğu, uygulama sahibine ait olabilecek sunucular (İş: arka uç köprüsü).

Kütüphanelerin ve bilinen servislerin adresleri (Google, Firebase, Supabase, analitik, sosyal
ağlar...) elenir: onları taramak kullanıcının kendi sunucusu hakkında bir şey söylemez. Kalanlar
APK raporunda "bu sunucuyu da tara" olarak önerilir; web taraması sadece bu listeden bir host'a
API modunda başlatılabilir.
"""

import ipaddress
import re
from collections.abc import Iterable
from typing import Any

from launchcheck.checks.shared.domains import registered_domain

MAX_BACKEND_HOSTS = 5
_HTTPS_HOST = re.compile(r"https://([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)(?::\d+)?(?=[/\"'\s?#]|$)")
# Ortak bir servis alan adı altında ama uygulama sahibinin kendi uç noktası (ör. AWS API Gateway,
# Lambda URL): listeden elenmez.
_OWN_ON_SHARED = re.compile(
    r"\.(?:execute-api|lambda-url)\.[a-z0-9-]+\.(?:amazonaws\.com|on\.aws)$"
)
# Kayıtlı alan adı (eTLD+1) düzeyinde: alt alan adları da elenir.
THIRD_PARTY_DOMAINS = frozenset(
    {
        # Google / Firebase / Android
        "google.com",
        "googleapis.com",
        "gstatic.com",
        "googleusercontent.com",
        "google.co",
        "googlesyndication.com",
        "googleadservices.com",
        "doubleclick.net",
        "admob.com",
        "firebaseio.com",
        "firebaseapp.com",
        "firebasestorage.app",
        "appspot.com",
        "app.goo.gl",
        "goo.gl",
        "android.com",
        "crashlytics.com",
        "youtube.com",
        "g.co",
        "googletagmanager.com",
        "recaptcha.net",
        "gvt1.com",
        "gvt2.com",
        "ggpht.com",
        "app-measurement.com",
        "googletagservices.com",
        "googlevideo.com",
        "google-analytics.com",
        "withgoogle.com",
        "chromium.org",
        # Apple
        "apple.com",
        "icloud.com",
        "mzstatic.com",
        # Backend as a service
        "supabase.co",
        "supabase.in",
        "supabase.com",
        "appwrite.io",
        "parse.com",
        # Meta / sosyal
        "facebook.com",
        "facebook.net",
        "fbcdn.net",
        "instagram.com",
        "whatsapp.com",
        "twitter.com",
        "x.com",
        "twimg.com",
        "tiktok.com",
        "linkedin.com",
        "pinterest.com",
        "snapchat.com",
        "discord.com",
        "telegram.org",
        "t.me",
        # Analitik / hata / bildirim / ödeme
        "sentry.io",
        "amplitude.com",
        "mixpanel.com",
        "segment.io",
        "segment.com",
        "branch.io",
        "app.link",
        "appsflyer.com",
        "adjust.com",
        "onesignal.com",
        "revenuecat.com",
        "stripe.com",
        "paypal.com",
        "iyzipay.com",
        "braintreegateway.com",
        "bugsnag.com",
        "datadoghq.com",
        "newrelic.com",
        "posthog.com",
        "intercom.io",
        "zendesk.com",
        "unity3d.com",
        "applovin.com",
        "ironsrc.com",
        "vungle.com",
        "chartboost.com",
        # Bulut / CDN / ortak altyapı
        "amazonaws.com",
        "cloudfront.net",
        "cloudflare.com",
        "cloudinary.com",
        "jsdelivr.net",
        "unpkg.com",
        "azure.com",
        "microsoft.com",
        "windows.net",
        "akamaihd.net",
        "fastly.net",
        # Yapay zekâ / harita / hava durumu
        "openai.com",
        "anthropic.com",
        "mapbox.com",
        "openweathermap.org",
        "here.com",
        # Geliştirme, standartlar, dokümantasyon
        "github.com",
        "githubusercontent.com",
        "gitlab.com",
        "w3.org",
        "apache.org",
        "mozilla.org",
        "example.com",
        "example.org",
        "flutter.dev",
        "dart.dev",
        "pub.dev",
        "expo.dev",
        "expo.io",
        "exp.host",
        "reactnative.dev",
        "reactjs.org",
        "react.dev",
        "npmjs.com",
        "npmjs.org",
        "jquery.com",
        "gravatar.com",
        "unsplash.com",
        "schema.org",
        "xmlpull.org",
        "ietf.org",
        "json-schema.org",
        "opensource.org",
        "bouncycastle.org",
        "kotlinlang.org",
        "jetbrains.com",
        "square.com",
        "squareup.com",
        "okhttp.com",
        "gradle.org",
        "oracle.com",
        "java.com",
        "wikipedia.org",
        "creativecommons.org",
    }
)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def is_backend_candidate(host: str) -> bool:
    host = host.lower().rstrip(".")
    if not host or "." not in host or _is_ip(host) or host.endswith((".local", ".internal")):
        return False
    if _OWN_ON_SHARED.search(host):
        return True
    domain = registered_domain(host)
    return domain != host.split(".")[-1] and domain not in THIRD_PARTY_DOMAINS


def backend_hosts(texts: Iterable[str]) -> list[str]:
    """https:// adreslerinden aday sunucular, ilk görülme sırasıyla."""
    found: list[str] = []
    for text in texts:
        if not text:
            continue
        for match in _HTTPS_HOST.finditer(text):
            host = match.group(1).lower().rstrip(".")
            if host in found or not is_backend_candidate(host):
                continue
            found.append(host)
            if len(found) >= MAX_BACKEND_HOSTS:
                return found
    return found


def scannable_hosts(meta: dict[str, Any] | None) -> list[str]:
    """Rapora yazılmış adaylar (eski taramalar için api_endpoints'ten türetilir)."""
    meta = meta or {}
    stored = meta.get("backend_hosts")
    if isinstance(stored, list):
        return [str(h) for h in stored if is_backend_candidate(str(h))]
    hosts: list[str] = []
    for item in meta.get("api_endpoints") or []:
        host = str((item or {}).get("host") or "").lower()
        if host and host not in hosts and is_backend_candidate(host):
            hosts.append(host)
    return hosts[:MAX_BACKEND_HOSTS]

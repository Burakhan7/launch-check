"""Kütüphanelere gömülü, istek adresi olmayan URL'ler (doküman, hata takipçisi, XML namespace,
OAuth kapsamı). APK yüzey haritası ve meta.api_endpoints bunları sunucu gibi göstermez."""

from launchcheck.checks.shared.domains import registered_domain

# Uygulamanın istek attığı yer değil, kütüphanelerin içine gömülü doküman, hata takipçisi, XML
# namespace veya iç kütüphane adresleri: yüzey haritasında sunucu gibi görünmemeli.
NON_API_DOMAINS = frozenset(
    {
        "github.com",
        "jetbrains.com",
        "adobe.com",
        "w3.org",
        "android.com",
        "flutter.dev",
        "dart.dev",
        "pub.dev",
        "kotlinlang.org",
        "reactnative.dev",
        "stackoverflow.com",
        "apache.org",
        "mozilla.org",
        "schema.org",
        "xmlpull.org",
        "recaptcha.net",
        "chromium.org",
    }
)
NON_API_HOSTS = frozenset(
    {
        "issuetracker.google.com",
        "developers.google.com",
        "developer.apple.com",
        "support.google.com",
        "play.google.com",
        "firebase.google.com",
        "console.firebase.google.com",
        "cloud.google.com",
        "goo.gl",
    }
)


def is_non_api(host: str, path: str = "/") -> bool:
    """Doküman/kütüphane adresi mi? OAuth kapsam adresleri (googleapis.com/auth/...) de istek
    adresi değildir."""
    host = host.lower().rstrip(".")
    if host in NON_API_HOSTS or registered_domain(host) in NON_API_DOMAINS:
        return True
    return host == "www.googleapis.com" and path.startswith("/auth/")

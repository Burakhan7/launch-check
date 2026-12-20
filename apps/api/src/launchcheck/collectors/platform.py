"""Web platform tespiti (meta.platform). Saf fonksiyonlar; sadece işaretlere bakar."""

import re
from collections.abc import Iterable
from urllib.parse import urlsplit

from launchcheck.checks.shared.backends import FIREBASE_PROJECT_RE, SUPABASE_URL_RE
from launchcheck.checks.shared.domains import registered_domain

MAX_META_ITEMS = 5
MAX_API_ENDPOINTS = 20
_SECRET_URL = re.compile(r"sk-|sb_secret_|AKIA|BEGIN PRIVATE|eyJ[A-Za-z0-9_-]{8,}\.eyJ")
_API_URL = re.compile(
    r"https?://([A-Za-z0-9.-]+|\d{1,3}(?:\.\d{1,3}){3})(?::\d+)?(/[A-Za-z0-9._~%+=/@-]*)?",
    re.I,
)
_ASSET_SUFFIX = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".css", ".woff", ".woff2", ".ico")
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


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def detect_platforms(
    final_url: str,
    headers: dict[str, str],
    html: str,
    script_urls: Iterable[str],
    js_sources: Iterable[str],
) -> list[str]:
    host = _host(final_url)
    urls = " ".join(script_urls)
    js = "\n".join(js_sources)
    everything = f"{html}\n{urls}\n{js}"
    lower_html = html.lower()
    server = headers.get("server", "").lower()
    powered = headers.get("x-powered-by", "").lower()

    signals = {
        "lovable": host.endswith(".lovable.app")
        or "lovable-tagger" in everything
        or 'content="lovable' in lower_html
        or "cdn.gpteng.co" in everything,
        "bolt": host.endswith(".bolt.host") or "bolt.new" in lower_html,
        "nextjs": "/_next/static/" in everything or "__NEXT_DATA__" in html or "next.js" in powered,
        "vite": "/@vite/client" in html
        or bool(re.search(r"/assets/index-[\w-]+\.js", urls))
        or "__vitePreload" in js,
        "supabase": ".supabase.co" in everything,
        "firebase": "firebaseapp.com" in everything
        or ("apiKey" in js and "projectId" in js and "authDomain" in js),
        "vercel": "x-vercel-id" in headers or server == "vercel" or host.endswith(".vercel.app"),
        "netlify": "x-nf-request-id" in headers
        or server == "netlify"
        or host.endswith(".netlify.app"),
    }
    return sorted(name for name, hit in signals.items() if hit)


def backend_hints(sources: Iterable[str]) -> dict[str, list[str]]:
    """Faz 3 hazırlığı: herkese açık backend adresleri. Faz 1'de bunlara istek atılmaz."""
    text = "\n".join(sources)
    supabase = list(dict.fromkeys(m.group(0) for m in SUPABASE_URL_RE.finditer(text)))
    firebase = list(dict.fromkeys(m.group(1) for m in FIREBASE_PROJECT_RE.finditer(text)))
    hints: dict[str, list[str]] = {}
    if supabase:
        hints["supabase_urls"] = supabase[:MAX_META_ITEMS]
    if firebase:
        hints["firebase_project_ids"] = firebase[:MAX_META_ITEMS]
    return hints


def api_endpoints(sources: Iterable[str]) -> list[dict[str, str]]:
    """APK string'lerinde zaten duran adresler. Yalnızca host + yol; sorgu ve secret yok."""
    found: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for text in sources:
        if not text:
            continue
        for match in _API_URL.finditer(text):
            if _SECRET_URL.search(match.group(0)):
                continue
            host = match.group(1).lower().rstrip(".")
            path = (match.group(2) or "/").split("?", 1)[0] or "/"
            if ".." in path or path.lower().endswith(_ASSET_SUFFIX):
                continue
            if not host or len(host) > 253 or (host, path) in seen or is_non_api(host, path):
                continue
            seen.add((host, path))
            found.append({"host": host, "path": path})
            if len(found) >= MAX_API_ENDPOINTS:
                return found
    return found

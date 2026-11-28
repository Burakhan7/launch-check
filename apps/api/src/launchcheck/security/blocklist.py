"""Taranmak istemeyen sitelerin listesi (`LC_BLOCKED_ORIGINS`, PRE_PHASE3 R3).

Site sahibi bot sayfasındaki iletişim adresinden talep eder; alan adı config'e eklenir. Liste
`UrlGuard.resolve` içinde uygulanır, yani her bağlantıda geçerlidir: API ön kontrolü, hızlı tarama
(yönlendirmeler dahil), derin taramadaki tarayıcı proxy'si, rakip ve örnek site taramaları.

Eşleşme: girilen alan adının kendisi ve tüm alt alan adları (`example.com` → `www.example.com`,
`app.example.com`). Girdi `https://example.com/yol`, `example.com:443` veya `*.example.com`
biçiminde de olabilir; sadece host kısmı alınır.
"""

from collections.abc import Iterable
from urllib.parse import urlsplit


def _host_of(entry: str) -> str | None:
    text = entry.strip().lower()
    if not text:
        return None
    if "://" not in text:
        text = "http://" + text
    try:
        host = urlsplit(text).hostname or ""
    except ValueError:
        return None
    host = host.removeprefix("*.").rstrip(".")
    if not host:
        return None
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return host


def blocked_hosts(entries: Iterable[str]) -> frozenset[str]:
    return frozenset(h for h in (_host_of(e) for e in entries) if h)


def is_blocked(host: str, blocked: frozenset[str]) -> bool:
    if not blocked:
        return False
    name = host.strip("[]").lower().rstrip(".")
    return any(name == b or name.endswith("." + b) for b in blocked)

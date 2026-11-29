"""Jenerik paket ortak yardımcıları. Yalnızca güvenli metotlar (GET/HEAD/OPTIONS)."""

import json
import re
import secrets
from collections.abc import Iterator
from typing import Any

from launchcheck.active.context import ActiveContext
from launchcheck.active.engine.client import ActiveResponse
from launchcheck.active.errors import ActiveRequestError, OutOfScopeError
from launchcheck.checks.shared import keywords
from launchcheck.checks.shared.text import fold

BASELINE_KEY = "generic.baseline"
MAX_WALK_ITEMS = 5
MAX_WALK_DEPTH = 3
LENGTH_TOLERANCE = 0.05
_CAMEL = re.compile(r"([a-z0-9])([A-Z])")


def root(ctx: ActiveContext) -> str:
    """Doğrulanmış SİTE origin'i (kapsamda vendor backend'leri de olabilir; onlar buraya girmez)."""
    if ctx.site_origin:
        return ctx.site_origin
    return str(sorted(ctx.scope.origins)[0])  # yalnızca tek origin'li test bağlamları


def nonce_host() -> str:
    """Hiçbir zaman çözülmeyen (RFC 2606 `.invalid`), tahmin edilemez sahte alan adı."""
    return f"lc-{secrets.token_hex(6)}.invalid"


async def safe_get(
    ctx: ActiveContext, url: str, headers: dict[str, str] | None = None
) -> ActiveResponse | None:
    """Kapsam dışı veya yanıtsız istekte None (test o adayı atlar). İptal/bütçe yükselir."""
    try:
        return await ctx.client.get(url, headers=headers)
    except (ActiveRequestError, OutOfScopeError):
        return None


def is_html(response: ActiveResponse) -> bool:
    return "html" in response.headers.get("content-type", "") or response.body.lstrip()[
        :15
    ].lower().startswith((b"<!doctype", b"<html"))


def json_body(response: ActiveResponse) -> Any:
    if response.truncated or is_html(response):
        return None
    try:
        return json.loads(response.body)
    except ValueError:
        return None


async def baseline(ctx: ActiveContext) -> ActiveResponse | None:
    """Var olmayan rastgele bir yolun yanıtı (SPA "her yola 200 + index.html" ayırt etmek için)."""
    if BASELINE_KEY not in ctx.cache:
        ctx.cache[BASELINE_KEY] = await safe_get(ctx, f"{root(ctx)}/lc-{secrets.token_hex(8)}-yok")
    cached: ActiveResponse | None = ctx.cache[BASELINE_KEY]
    return cached


def looks_like_baseline(response: ActiveResponse, base: ActiveResponse | None) -> bool:
    if base is None or response.status != base.status:
        return False
    a, b = len(response.body), len(base.body)
    return abs(a - b) <= max(a, b) * LENGTH_TOLERANCE


def _words(key: str) -> str:
    return fold(_CAMEL.sub(r"\1 \2", key).replace("_", " ").replace("-", " "))


def _keys(data: Any, depth: int = 0) -> Iterator[str]:
    if depth > MAX_WALK_DEPTH:
        return
    if isinstance(data, dict):
        for key, value in data.items():
            yield str(key)
            yield from _keys(value, depth + 1)
    elif isinstance(data, list):
        for item in data[:MAX_WALK_ITEMS]:
            yield from _keys(item, depth + 1)


def sensitive_fields(data: Any) -> list[str]:
    """Yanıttaki hassas görünen alan ADLARI (değerler asla). Bir "güçlü" alan (parola, token,
    T.C. kimlik, IBAN...) tek başına; diğerleri (e-posta, telefon, adres...) en az iki farklı alan
    birlikteyse sayılır. Böylece yalnızca "author.email" taşıyan bir blog API'si tek başına
    bulgu üretmez."""
    matched: list[str] = []
    strong = False
    for key in dict.fromkeys(_keys(data)):
        words = _words(key)
        if keywords.has("phase3.sensitive_fields", words):
            matched.append(key)
            strong = strong or keywords.has("phase3.sensitive_fields_strong", words)
    return matched if strong or len(matched) >= 2 else []


def record_count(data: Any) -> int:
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list) and value and isinstance(value[0], dict):
                return len(value)
        return 1
    return 0


def endpoints(ctx: ActiveContext, limit: int) -> list[str]:
    return [u for u in ctx.discovery.endpoints if ctx.scope.is_in_scope(u)][:limit]

"""Kanıt (§7): açığı kanıtlayan asgari kısım + tekrarlanabilir güvenli `curl` eşdeğeri.

- Tam yanıt gövdesi SAKLANMAZ; en fazla `MAX_EXCERPT_CHARS` karakterlik alıntı.
- Kanıtta ve curl'de tam secret, token veya kişisel veri olmaz: bilinen secret desenleri, JWT'ler,
  e-posta, telefon ve uzun kimlik/token benzeri değerler `mask_secret` ile maskelenir. Hassas
  başlıklar (Authorization, Cookie, apikey...) ve sorgu değerleri de maskelenir.
- Maskeli curl çalıştırılabilir hâlde değildir (değerler eksik); kullanıcı kendi anahtarını koyarak
  sonucu tekrar üretebilir. Bizim başlığımız (`X-LaunchCheck-Scan`) kanıtta görünür.
"""

import re
import shlex
from collections.abc import Mapping
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from launchcheck.active.engine.client import ActiveResponse
from launchcheck.checks.shared.masking import mask_secret
from launchcheck.checks.shared.secret_patterns import PATTERNS, SUPABASE_JWT_RE

MAX_EXCERPT_CHARS = 300
SENSITIVE_HEADERS = frozenset(
    {"authorization", "cookie", "set-cookie", "apikey", "x-api-key", "proxy-authorization"}
)
# Kanıtta tutulan yanıt başlıkları (CORS, içerik tipi, sunucu türü); diğerleri atılır
KEPT_RESPONSE_HEADERS = frozenset(
    {
        "content-type",
        "access-control-allow-origin",
        "access-control-allow-credentials",
        "access-control-allow-methods",
        "access-control-allow-headers",
        "www-authenticate",
        "content-range",
    }
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
PHONE_RE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{8,}\d(?!\w)")
TOKENISH_RE = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_\-]{32,}(?![A-Za-z0-9_-])")


def _mask_match(match: re.Match[str]) -> str:
    return mask_secret(match.group(0))


def mask_text(text: str) -> str:
    for pattern in PATTERNS:
        text = pattern.regex.sub(_mask_match, text)
    for rx in (SUPABASE_JWT_RE, EMAIL_RE, PHONE_RE, TOKENISH_RE):
        text = rx.sub(_mask_match, text)
    return text


ELLIPSIS_ENCODED = "%E2%80%A6"
# Bizim kimliğimiz: müşteri trafiğimizi kendi loglarında bunlarla ayırt eder, maskelenmez
OWN_HEADERS = frozenset({"x-launchcheck-scan", "user-agent"})
# Değeri her zaman maskelenen sorgu parametreleri (adında geçerse)
SENSITIVE_PARAM_PARTS = ("key", "token", "secret", "pass", "auth", "sig", "session", "code", "jwt")


def _mask_param(name: str, value: str) -> str:
    if not value:
        return value
    if any(part in name.lower() for part in SENSITIVE_PARAM_PARTS):
        return mask_secret(value)
    return mask_text(value)  # secret/JWT/e-posta/telefon/uzun token gibi görünüyorsa maskelenir


def mask_url(url: str) -> str:
    """Kullanıcı bilgisi ve fragment atılır; yol ve sorgu değerleri maskelenir. Zararsız değerler
    (`select=*`, `limit=1`) kalır ki kanıt tekrar üretilebilsin."""
    parts = urlsplit(url)
    query = urlencode(
        [(k, _mask_param(k, v)) for k, v in parse_qsl(parts.query, True)], safe="*,()"
    ).replace(ELLIPSIS_ENCODED, "…")
    path = mask_text(parts.path)
    netloc = parts.hostname or ""
    if parts.port:
        netloc += f":{parts.port}"
    return urlunsplit((parts.scheme, netloc, path, query, ""))


def mask_headers(headers: Mapping[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for name, value in headers.items():
        key = name.lower()
        if key in OWN_HEADERS:
            out[name] = value
        elif key in SENSITIVE_HEADERS:
            out[name] = mask_secret(value)
        else:
            out[name] = mask_text(value)
    return out


def excerpt(body: bytes, limit: int = MAX_EXCERPT_CHARS) -> str:
    return mask_text(body[: limit * 4].decode("utf-8", errors="replace")[:limit])


def to_curl(method: str, url: str, headers: Mapping[str, str]) -> str:
    parts = ["curl", "-sS", "-X", method.upper(), shlex.quote(mask_url(url))]
    for name, value in mask_headers(headers).items():
        parts += ["-H", shlex.quote(f"{name}: {value}")]
    return " ".join(parts)


def capture(
    response: ActiveResponse,
    request_headers: Mapping[str, str] | None = None,
    proof: str | None = None,
) -> dict[str, Any]:
    """Bir bulgunun `evidence` alanı. `proof`: açığı gösteren asgari parça (ör. "1 satır döndü");
    verilmezse gövdenin kısa, maskeli alıntısı."""
    kept = {k: v for k, v in response.headers.items() if k.lower() in KEPT_RESPONSE_HEADERS}
    return {
        "request": {"method": response.method, "url": mask_url(response.url)},
        "response": {
            "status": response.status,
            "headers": mask_headers(kept),
            "excerpt": mask_text(proof) if proof is not None else excerpt(response.body),
        },
        "curl": to_curl(response.method, response.url, request_headers or {}),
    }

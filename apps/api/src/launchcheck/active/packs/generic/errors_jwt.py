"""Jenerik paket: ayrıntılı hata mesajları ve JWT zayıflıkları (yalnızca okuma)."""

import base64
import json
import re
from typing import Any, ClassVar

from launchcheck.active.context import ActiveContext
from launchcheck.active.evidence import capture
from launchcheck.active.model import register_active
from launchcheck.active.packs.generic._common import endpoints, root, safe_get
from launchcheck.active.packs.generic.exposure import GenericCheck
from launchcheck.active.results import NotApplicable, NotApplicableReason
from launchcheck.checks.base import Finding, Severity
from launchcheck.checks.shared.secret_patterns import SUPABASE_JWT_RE, decode_jwt_payload
from launchcheck.config import get_settings

# Hata yanıtında iç ayrıntı sızıntısı: tür → imza
ERROR_SIGNATURES: dict[str, re.Pattern[str]] = {
    "python_traceback": re.compile(r"Traceback \(most recent call last\)"),
    "node_stack": re.compile(r"\n\s+at [\w.$<>]+ \((?:/|[A-Z]:\\)[^)]+:\d+:\d+\)"),
    "java_stack": re.compile(r"\n\s+at (?:java|javax|org|com)\.[\w.$]+\([\w.]+\.java:\d+\)"),
    "php_error": re.compile(r"(?:Fatal error|Warning|Parse error)</b>:.+ in <b>/"),
    "dotnet_error": re.compile(r"Server Error in '/' Application|System\.\w+Exception"),
    "sql_error": re.compile(
        r"SQLSTATE\[|syntax error at or near|You have an error in your SQL syntax"
        r"|ORA-\d{5}|SQLite3::|PrismaClient\w*Error|QueryFailedError"
    ),
    "debug_page": re.compile(
        r"Werkzeug Debugger|Whitelabel Error Page|DEBUG = True|Laravel\b.*Whoops|Ignition"
    ),
    "server_path": re.compile(r"(?:/home/\w+|/var/www|/usr/src/app|/app/node_modules)/[\w./-]+"),
}
MALFORMED = ("'\"<>%00", "-1'", "%")


@register_active
class VerboseErrors(GenericCheck):
    """Bozuk girdiyle tetiklenen hata yanıtında yığın izi, SQL hatası, sunucu yolu, sürüm var mı."""

    id: ClassVar[str] = "active.generic.verbose_errors"
    default_severity: ClassVar[Severity] = Severity.MEDIUM
    authed_rerun: ClassVar[bool] = True

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        base = root(ctx)
        urls = [*endpoints(ctx, get_settings().phase3_generic_max_endpoints), base + "/api"]
        for url in list(dict.fromkeys(urls))[:10]:
            for bad in MALFORMED:
                response = await safe_get(ctx, f"{url}?id={bad}&{bad}=1")
                if response is None or response.status < 400:
                    continue
                kinds = [k for k, rx in ERROR_SIGNATURES.items() if rx.search(response.text())]
                if kinds:
                    return [
                        self.finding(
                            {
                                "path": url.removeprefix(base) or "/",
                                "kinds": kinds,
                                **capture(response),
                            }
                        )
                    ]
        return []


JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*")
DAY_S = 86400


def _b64(data: dict[str, Any]) -> str:
    return (
        base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode())
        .decode()
        .rstrip("=")
    )


def _header(token: str) -> dict[str, Any]:
    try:
        part = token.split(".")[0]
        decoded = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except ValueError:
        return {}
    return decoded if isinstance(decoded, dict) else {}


def unsigned_variant(token: str) -> str:
    """Aynı içerik, `alg: none`, imzasız."""
    payload = token.split(".")[1]
    return f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{payload}."


@register_active
class JwtWeaknesses(GenericCheck):
    """Ziyaretçiye verilen JWT'ler: `alg=none`/imzasız kabul ediliyor mu, ömrü aşırı uzun mu.
    Supabase anon anahtarı (herkese açık olması tasarım gereği) hariç."""

    id: ClassVar[str] = "active.generic.jwt_weaknesses"
    default_severity: ClassVar[Severity] = Severity.HIGH

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        base = root(ctx)
        home = await safe_get(ctx, base + "/")
        if home is None:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        tokens = self._observed(home)
        if not tokens:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        findings: list[Finding] = []
        token = tokens[0]
        header, claims = _header(token), decode_jwt_payload(token) or {}
        details: dict[str, Any] = {"alg": header.get("alg"), "claims": sorted(claims)[:15]}
        if str(header.get("alg", "")).lower() == "none":
            findings.append(self.finding({**details, "issue": "alg_none_issued"}))
        accepted = await self._unsigned_accepted(ctx, token)
        if accepted is not None:
            findings.append(
                self.finding({**details, "issue": "unsigned_accepted", **capture(accepted)})
            )
        lifetime = self._lifetime_days(claims)
        max_days = get_settings().phase3_jwt_max_lifetime_days
        if not findings and lifetime is not None and lifetime > max_days:
            findings.append(
                self.finding(
                    {**details, "issue": "long_lived", "lifetime_days": lifetime},
                    severity=Severity.MEDIUM,
                )
            )
        return findings[:1]

    @staticmethod
    def _observed(response: Any) -> list[str]:
        sources = [response.headers.get("set-cookie", ""), response.text()]
        found = []
        for text in sources:
            for m in JWT_RE.finditer(text):
                token = m.group(0)
                claims = decode_jwt_payload(token) or {}
                if SUPABASE_JWT_RE.fullmatch(token) and str(claims.get("iss", "")).startswith(
                    "supabase"
                ):
                    continue
                if claims and token not in found:
                    found.append(token)
        return found

    @staticmethod
    def _lifetime_days(claims: dict[str, Any]) -> int | None:
        exp, iat = claims.get("exp"), claims.get("iat")
        if isinstance(exp, int | float) and isinstance(iat, int | float) and exp > iat:
            return int((exp - iat) // DAY_S)
        return None

    async def _unsigned_accepted(self, ctx: ActiveContext, token: str) -> Any:
        """Kimliksiz 401/403 dönen bir uca imzasız token ile gidildiğinde 2xx dönüyor mu."""
        forged = unsigned_variant(token)
        for url in endpoints(ctx, 8):
            plain = await safe_get(ctx, url)
            if plain is None or plain.status not in (401, 403):
                continue
            forged_response = await safe_get(
                ctx, url, headers={"Authorization": f"Bearer {forged}"}
            )
            if forged_response is not None and 200 <= forged_response.status < 300:
                return forged_response
            return None  # bir korumalı uçta denemek yeterli
        return None

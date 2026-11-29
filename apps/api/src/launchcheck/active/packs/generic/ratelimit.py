"""Rate-limit testleri (docs/PHASE3-ASAMA1.md §8; düzeltme 6).

- Hep var olmayan, bariz sahte kimlik (`nonexistent-<nonce>@test.invalid`): hiçbir gerçek hesap
  kilitlenmez, hiçbir e-posta teslim edilmez (guard'ın prob kuralları; `mutation/probe.py`).
- Login (para harcatmaz): `LC_PHASE3_RATELIMIT_FREE_ATTEMPTS` (20) deneme.
- E-posta OTP / şifre sıfırlama (para/e-posta harcatabilir):
  `LC_PHASE3_RATELIMIT_COST_ATTEMPTS` (5).
  Bu pencerede sınır görülmezse bulgu; sınır daha yüksek bir eşikteyse bilinemez, eşik tüketilmez.
- SMS gönderen uçlar ATLANIR (`untested: sms_otp`): sahte numara gerçek birinin numarası olabilir.
- 429, kilit/captcha mesajı ya da RateLimit başlıkları görülür görülmez durulur: sınır vardır.
"""

import re
from typing import Any, ClassVar

from launchcheck.active.context import ActiveContext
from launchcheck.active.engine.client import ActiveResponse
from launchcheck.active.errors import ActiveRequestError
from launchcheck.active.evidence import capture
from launchcheck.active.model import register_active
from launchcheck.active.mutation.probe import FakeIdentity, ProbeRequest, ProbeSpec, Purpose
from launchcheck.active.packs.generic._common import is_html, root
from launchcheck.active.packs.generic.exposure import GenericCheck
from launchcheck.active.results import NotApplicable, NotApplicableReason, Skipped, SkipReason
from launchcheck.checks.base import Finding, Severity
from launchcheck.config import get_settings

LIMIT_HEADERS = (
    "retry-after",
    "x-ratelimit-limit",
    "x-ratelimit-remaining",
    "ratelimit-limit",
    "ratelimit-remaining",
    "ratelimit",
)
LIMIT_TEXT = re.compile(
    r"too many|rate.?limit|try again later|temporarily locked|account locked|captcha"
    r"|çok fazla|deneme sınırı|kilitlendi|daha sonra tekrar dene",
    re.IGNORECASE,
)
AUTH_STATUSES = (400, 401, 403, 404, 422)
LOGIN_RE = re.compile(
    r"(?:^|/)(?:login|signin|sign-in|log-in|auth/(?:login|signin|token|session))(?:/|$)", re.I
)
OTP_RE = re.compile(
    r"(?:forgot|reset|recover|otp|magic|passwordless|send-?code|verify-?email|sifre)", re.I
)
SMS_RE = re.compile(r"(?:sms|phone|mobile|telefon|gsm)", re.I)
LOGIN_PATHS = ("/api/auth/login", "/api/login", "/auth/login", "/login", "/api/session")
OTP_PATHS = (
    "/api/auth/forgot-password",
    "/api/forgot-password",
    "/forgot-password",
    "/api/auth/reset-password",
    "/api/password/reset",
    "/api/auth/otp",
)


def limited(response: ActiveResponse) -> bool:
    if response.status == 429 or any(h in response.headers for h in LIMIT_HEADERS):
        return True
    return response.status >= 400 and bool(LIMIT_TEXT.search(response.text()[:2000]))


def looks_like_auth_api(response: ActiveResponse) -> bool:
    """Gerçek bir kimlik ucu mu: sahte kimliğe JSON hata ya da 4xx döner. SPA'nın her POST'a döndüğü
    HTML sayfası, 404/405 ve 5xx sayılmaz."""
    if response.status in (404, 405) or response.status >= 500:
        return False
    if is_html(response):
        return False
    return response.status in AUTH_STATUSES or response.headers.get("content-type", "").startswith(
        "application/json"
    )


def _candidates(
    ctx: ActiveContext, pattern: re.Pattern[str], defaults: tuple[str, ...]
) -> list[str]:
    base = root(ctx)
    found = [u for u in ctx.discovery.endpoints if pattern.search(u.removeprefix(base))]
    found += [base + p for p in defaults]
    return list(dict.fromkeys(found))


class RateLimitCheck(GenericCheck):
    purpose: ClassVar[Purpose]

    def _spec(self, url: str) -> ProbeSpec:
        raise NotImplementedError

    async def _probe(
        self, ctx: ActiveContext, url: str
    ) -> tuple[ActiveResponse | None, FakeIdentity]:
        return await ctx.mutations.probe(self._spec(url))

    async def _hammer(
        self, ctx: ActiveContext, url: str, first: ActiveResponse, attempts: int
    ) -> Finding | None:
        statuses = [first.status]
        last = first
        for _ in range(attempts - 1):
            response, _ = await self._probe(ctx, url)
            if response is None:
                return None
            if limited(response):
                return None  # sınır var: kanıtlandı, hemen dur
            statuses.append(response.status)
            last = response
        evidence: dict[str, Any] = {
            "path": url.removeprefix(root(ctx)) or "/",
            "attempts": len(statuses),
            "statuses": sorted(set(statuses)),
            "identity": "nonexistent-…@test.invalid",
            **capture(last, proof=f"{len(statuses)} denemenin hiçbiri sınırlanmadı"),
        }
        return self.finding(evidence)

    async def _first_endpoint(
        self, ctx: ActiveContext, urls: list[str]
    ) -> tuple[str, ActiveResponse] | None:
        for url in urls[:6]:
            try:
                response, _ = await self._probe(ctx, url)
            except ActiveRequestError:
                continue
            if response is None:
                return None  # kuru mod
            if limited(response):
                raise _AlreadyLimited
            if looks_like_auth_api(response):
                return url, response
        return None


class _AlreadyLimited(Exception):
    pass


@register_active
class RatelimitLogin(RateLimitCheck):
    id: ClassVar[str] = "active.generic.ratelimit_login"
    default_severity: ClassVar[Severity] = Severity.HIGH
    purpose: ClassVar[Purpose] = "auth_attempt"

    def _spec(self, url: str) -> ProbeSpec:
        return ProbeSpec(
            "generic.login_attempt",
            "auth_attempt",
            lambda who: ProbeRequest(
                url, json={"email": who.email, "username": who.username, "password": who.password}
            ),
        )

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        try:
            found = await self._first_endpoint(ctx, _candidates(ctx, LOGIN_RE, LOGIN_PATHS))
        except _AlreadyLimited:
            return []
        if found is None:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        url, first = found
        finding = await self._hammer(ctx, url, first, get_settings().phase3_ratelimit_free_attempts)
        return [finding] if finding else []


@register_active
class RatelimitOtpReset(RateLimitCheck):
    id: ClassVar[str] = "active.generic.ratelimit_otp_reset"
    default_severity: ClassVar[Severity] = Severity.HIGH
    purpose: ClassVar[Purpose] = "otp_request"

    def _spec(self, url: str) -> ProbeSpec:
        return ProbeSpec(
            "generic.otp_request",
            "otp_request",
            lambda who: ProbeRequest(url, json={"email": who.email}),
        )

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        # SMS uçları da aday sayılır ki atlandıkları raporda görünsün (hiç çağrılmazlar)
        urls = _candidates(ctx, re.compile(f"{OTP_RE.pattern}|{SMS_RE.pattern}", re.I), OTP_PATHS)
        sms = [u for u in urls if SMS_RE.search(u.removeprefix(root(ctx)))]
        if sms:
            ctx.untested("sms_otp")
        email_urls = [u for u in urls if u not in sms]
        try:
            found = await self._first_endpoint(ctx, email_urls)
        except _AlreadyLimited:
            return []
        if found is None:
            if sms:
                raise Skipped(SkipReason.SAFETY)
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        url, first = found
        finding = await self._hammer(ctx, url, first, get_settings().phase3_ratelimit_cost_attempts)
        return [finding] if finding else []

"""Jenerik paket: CORS yansıtma, açık yönlendirme, Host başlığı zehirleme.

Sahte adresler `.invalid` (RFC 2606) alan adıdır: hiçbir zaman çözülmez, yönlendirme takip edilmez.
Yalnızca yanıt başlıklarına/gövdesine bakılır.
"""

from typing import Any, ClassVar
from urllib.parse import urlencode, urlsplit

from launchcheck.active.context import ActiveContext
from launchcheck.active.engine.client import ActiveResponse
from launchcheck.active.errors import ActiveRequestError, OutOfScopeError
from launchcheck.active.evidence import capture
from launchcheck.active.model import register_active
from launchcheck.active.packs.generic._common import endpoints, nonce_host, root, safe_get
from launchcheck.active.packs.generic.exposure import GenericCheck
from launchcheck.checks.base import Finding, Severity
from launchcheck.config import get_settings

REDIRECT_STATUSES = (301, 302, 303, 307, 308)
CORS_TARGETS = 5


@register_active
class CorsReflectCredentials(GenericCheck):
    """Sahte bir site (Origin) adına yapılan isteğe "izin var + çerezle" yanıtı veriliyor mu.
    Yansıtılan Origin ya da `null` + `Access-Control-Allow-Credentials: true` → başka bir site
    ziyaretçinin oturumuyla API'yi okuyabilir."""

    id: ClassVar[str] = "active.generic.cors_reflect_credentials"
    default_severity: ClassVar[Severity] = Severity.HIGH

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        base = root(ctx)
        evil = f"https://{nonce_host()}"
        targets = [base + "/", *endpoints(ctx, CORS_TARGETS)]
        for url in targets:
            for origin in (evil, "null"):
                response = await self._probe(ctx, url, origin)
                if response is None:
                    continue
                allowed = response.headers.get("access-control-allow-origin", "")
                creds = response.headers.get("access-control-allow-credentials", "").lower()
                if allowed == origin and creds == "true":
                    return [
                        self.finding(
                            {
                                "path": url.removeprefix(base) or "/",
                                "origin": "null" if origin == "null" else "(sahte site)",
                                **capture(response, {"Origin": origin}),
                            }
                        )
                    ]
        return []

    @staticmethod
    async def _probe(ctx: ActiveContext, url: str, origin: str) -> ActiveResponse | None:
        response = await safe_get(ctx, url, headers={"Origin": origin})
        if response is not None and "access-control-allow-origin" in response.headers:
            return response
        try:  # preflight (OPTIONS) yalnızca başlık döner
            return await ctx.client.options(
                url,
                headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
            )
        except (ActiveRequestError, OutOfScopeError):
            return response


@register_active
class RedirectOpen(GenericCheck):
    """`?next=//sahte-site` gibi parametreler kullanıcıyı başka siteye yolluyor mu (oltalama).
    Yalnızca `Location` başlığına bakılır; yönlendirme takip edilmez."""

    id: ClassVar[str] = "active.generic.redirect_open"
    default_severity: ClassVar[Severity] = Severity.MEDIUM
    authed_rerun: ClassVar[bool] = True

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        """Yol başına tüm parametreler TEK istekte denenir; yönlendirme görülürse parametre
        yalnızca o
        yolda tek tek bulunur. Temiz sitede istek sayısı = yol sayısı × 2 (değer biçimi)."""
        settings = get_settings()
        base = root(ctx)
        host = nonce_host()
        params = list(dict.fromkeys(settings.phase3_redirect_params))
        for path in dict.fromkeys(settings.phase3_redirect_paths):
            for value in (f"//{host}/", f"https://{host}/"):
                combined = await self._redirects(
                    ctx, base, path, dict.fromkeys(params, value), host
                )
                if combined is None:
                    continue
                for param in params:
                    single = await self._redirects(ctx, base, path, {param: value}, host)
                    if single is not None:
                        return [self.finding({"path": path, "param": param, **capture(single)})]
                return [self.finding({"path": path, "param": None, **capture(combined)})]
        return []

    @staticmethod
    async def _redirects(
        ctx: ActiveContext, base: str, path: str, query: dict[str, str], host: str
    ) -> ActiveResponse | None:
        response = await safe_get(ctx, f"{base}{path}?{urlencode(query)}")
        if response is None or response.status not in REDIRECT_STATUSES:
            return None
        location = response.headers.get("location", "")
        target = urlsplit(location if "//" in location else f"https:{location}")
        return response if (target.hostname or "") == host else None


@register_active
class HostHeaderInjection(GenericCheck):
    """Sahte `Host` / `X-Forwarded-Host` başlığı yanıttaki linklere/yönlendirmeye yansıyor mu.
    Yansıyorsa "şifremi unuttum" e-postasındaki sıfırlama linki saldırganın sitesine gidebilir."""

    id: ClassVar[str] = "active.generic.host_header_injection"
    default_severity: ClassVar[Severity] = Severity.MEDIUM

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        base = root(ctx)
        paths = ["/", "/login", "/forgot-password", "/reset-password", "/password/reset"]
        for path in paths:
            for header in ("X-Forwarded-Host", "Host"):
                host = nonce_host()
                response = await safe_get(ctx, base + path, headers={header: host})
                if response is None or response.status >= 500:
                    continue
                where = self._reflected(response, host)
                if where:
                    evidence: dict[str, Any] = {
                        "path": path,
                        "header": header,
                        "reflected_in": where,
                    }
                    evidence.update(capture(response, {header: "(sahte alan adı)"}))
                    return [self.finding(evidence)]
        return []

    @staticmethod
    def _reflected(response: ActiveResponse, host: str) -> str | None:
        if host in response.headers.get("location", ""):
            return "location"
        text = response.text()
        for marker in (f"//{host}", f'"{host}', f"'{host}"):
            if marker in text:
                return "body_link"
        return None

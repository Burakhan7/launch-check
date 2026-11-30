"""Güvenli istek istemcisi (§5.1). Faz 3'ün TÜM aktif istekleri buradan geçer.

Her istekte, bu sırayla:
1. Kill-switch ve bütçe (temizlik istekleri hariç).
2. **Kapsam guard'ı**: isteği gönderecek `httpx.Request`'in kendi URL'si üzerinden; kapsam dışıysa
   `OutOfScopeError` ve istek GÖNDERİLMEZ.
3. Hız sınırı (hedef başına saniyede `LC_PHASE3_RPS`) ve eşzamanlı bağlantı sınırı.
4. Kendini tanıtma: `User-Agent: LaunchCheckBot/...` ve `X-LaunchCheck-Scan: <scan_id>` (çağıranın
   başlıkları bunları ezemez).
5. Gönderim, Faz 2'nin egress proxy'si üzerinden (iç ağ/metadata/özel IP engeli + ikinci kapsam
   katmanı).
6. Yanıt en fazla `LC_PHASE3_MAX_RESPONSE_BYTES` kadar okunur; sağlık, bütçe ve denetim logu
   güncellenir.

GET/HEAD/OPTIONS dışındaki metotlar `request()` ile gönderilemez (`UnsafeMethodError`). Yazma
yalnızca `write()` ile ve istemcinin bir kez verdiği `WritePermit` ile yapılır; o izni yalnızca
mutation guard tutar (context.py). Yönlendirmeler takip edilmez: her yeni adres ayrı istek, ayrı
kapsam kontrolüdür.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any

import httpx

from launchcheck.active.audit import AuditLog
from launchcheck.active.engine.budget import Budget
from launchcheck.active.engine.health import HealthAction, TargetHealth
from launchcheck.active.engine.killswitch import KillSwitch
from launchcheck.active.errors import (
    AbortReason,
    ActiveRequestError,
    MutationError,
    OutOfScopeError,
    ScanAborted,
    UnsafeMethodError,
)
from launchcheck.active.ownership.scope import Scope
from launchcheck.deep.browser.egress_proxy import BLOCKED_HEADER

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
SCAN_HEADER = "X-LaunchCheck-Scan"
FORCED_HEADERS = frozenset({"user-agent", SCAN_HEADER.lower()})
# httpx her isteğin tam URL'sini INFO'da loglar; Faz 3 URL'leri token/anahtar taşıyabilir.
# Denetim kaydı zaten maskeli şablonu tutar; ham URL hiçbir loga düşmesin.
logging.getLogger("httpx").setLevel(logging.WARNING)


class Pacer:
    """İstek başlangıçları arasında en az 1/rps saniye. `slow_down` hızı yarıya indirir."""

    def __init__(
        self,
        rps: float,
        min_rps: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.rps = rps
        self._min_rps = min_rps
        self._clock = clock
        self._sleep = sleep
        self._next = 0.0
        self._last = 0.0
        self._lock = asyncio.Lock()

    def slow_down(self) -> None:
        """Hız yarıya iner; zaten planlanmış sıradaki istek de yeni aralığa göre ertelenir."""
        self.rps = max(self._min_rps, self.rps / 2)
        self._next = max(self._next, self._last + 1.0 / self.rps)

    async def wait(self) -> None:
        async with self._lock:
            now = self._clock()
            if self._next > now:
                await self._sleep(self._next - now)
                now = self._next
            self._last = now
            self._next = now + 1.0 / self.rps


class WritePermit:
    """Yazma yetkisi. İstemci başına tek bir tane üretilir; sahibi mutation guard'dır."""

    __slots__ = ()


@dataclass(frozen=True)
class ActiveResponse:
    method: str
    url: str
    status: int
    headers: Mapping[str, str]
    body: bytes
    truncated: bool
    elapsed_ms: int

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


class ActiveClient:
    def __init__(
        self,
        *,
        http: httpx.AsyncClient,
        scope: Scope,
        scan_id: str,
        user_agent: str,
        budget: Budget,
        health: TargetHealth,
        killswitch: KillSwitch,
        audit: AuditLog,
        pacer: Pacer,
        max_connections: int,
        max_response_bytes: int,
    ) -> None:
        self._http = http
        self._scope = scope
        self._identity = {"User-Agent": user_agent, SCAN_HEADER: scan_id}
        self.budget = budget
        self.health = health
        self.killswitch = killswitch
        self.audit = audit
        self.pacer = pacer
        self._connections = asyncio.Semaphore(max_connections)
        self._max_response_bytes = max_response_bytes
        self._permit: WritePermit | None = None
        self._permit_issued = False

    @property
    def scope(self) -> Scope:
        return self._scope

    # --- okuma (güvenli metotlar)

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, str] | None = None,
    ) -> ActiveResponse:
        method = method.upper()
        if method not in SAFE_METHODS:
            raise UnsafeMethodError(method)
        return await self._send(method, url, headers=headers, params=params, enforce=True)

    async def get(self, url: str, **kwargs: Any) -> ActiveResponse:
        return await self.request("GET", url, **kwargs)

    async def head(self, url: str, **kwargs: Any) -> ActiveResponse:
        return await self.request("HEAD", url, **kwargs)

    async def options(self, url: str, **kwargs: Any) -> ActiveResponse:
        return await self.request("OPTIONS", url, **kwargs)

    # --- yazma (yalnızca mutation guard)

    def issue_write_permit(self) -> WritePermit:
        if self._permit_issued:
            raise MutationError("yazma izni zaten verildi")
        self._permit_issued = True
        self._permit = WritePermit()
        return self._permit

    async def write(
        self,
        permit: WritePermit,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        json: Any = None,
        content: bytes | None = None,
        cleanup: bool = False,
    ) -> ActiveResponse:
        """`cleanup=True`: telafi isteği. İptal/bütçe/sağlık engellerine takılmaz (yarım kalan test
        kaydı bırakmamak için); kapsam guard'ı, proxy ve denetim logu yine geçerlidir."""
        if self._permit is None or permit is not self._permit:
            raise MutationError("geçersiz yazma izni")
        method = method.upper()
        if method not in WRITE_METHODS | SAFE_METHODS:
            raise UnsafeMethodError(method)
        return await self._send(
            method, url, headers=headers, json=json, content=content, enforce=not cleanup
        )

    # --- gönderim

    def _build(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str] | None,
        params: Mapping[str, str] | None,
        json: Any,
        content: bytes | None,
    ) -> httpx.Request:
        merged = {k: v for k, v in (headers or {}).items() if k.lower() not in FORCED_HEADERS}
        merged.update(self._identity)
        request = self._http.build_request(
            method, url, headers=merged, params=params, json=json, content=content
        )
        # Kapsam, httpx'in göndereceği URL'nin kendi ayrıştırmasıyla kontrol edilir. URL'ye
        # gömülü kimlik bilgisi (`user@host`) hiç gönderilmez.
        if request.url.userinfo:
            raise OutOfScopeError(request.url.host)
        self._scope.require(
            request.url.scheme,
            request.url.host,
            request.url.port,
            request.url.raw_path.decode("ascii", "replace").split("?", 1)[0],
        )
        return request

    async def _send(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, str] | None = None,
        json: Any = None,
        content: bytes | None = None,
        enforce: bool,
    ) -> ActiveResponse:
        request = self._build(method, url, headers, params, json, content)
        if enforce:
            await self.killswitch.check()
            self.budget.reserve_request()
        async with self._connections:
            if enforce:
                await self.pacer.wait()
            started = time.monotonic()
            try:
                response, body, truncated = await self._fetch(request)
            except httpx.HTTPError as exc:
                elapsed = time.monotonic() - started
                await self.audit.http(method, str(request.url), None, _ms(elapsed), 0)
                blocked = isinstance(exc, httpx.ProxyError)
                if not blocked:
                    self._observe(None, elapsed, enforce)
                raise ActiveRequestError(
                    "proxy_rejected" if blocked else type(exc).__name__
                ) from exc
        elapsed = time.monotonic() - started
        self.budget.add_bytes(len(body))
        await self.audit.http(
            method, str(request.url), response.status_code, _ms(elapsed), len(body)
        )
        blocked_reason = response.headers.get(BLOCKED_HEADER)
        if blocked_reason:  # egress proxy'nin kendi reddi: hedefin sağlığına sayılmaz
            raise ActiveRequestError("proxy_rejected", blocked_reason)
        self._observe(response.status_code, elapsed, enforce)
        return ActiveResponse(
            method=method,
            url=str(request.url),
            status=response.status_code,
            headers={k.lower(): v for k, v in response.headers.items()},
            body=body,
            truncated=truncated,
            elapsed_ms=_ms(elapsed),
        )

    async def _fetch(self, request: httpx.Request) -> tuple[httpx.Response, bytes, bool]:
        limit = min(self._max_response_bytes, max(self.budget.remaining_bytes(), 0))
        response = await self._http.send(request, stream=True, follow_redirects=False)
        chunks: list[bytes] = []
        size = 0
        truncated = False
        try:
            if response.is_stream_consumed:  # gövdesi önceden okunmuş yanıt (testlerde)
                chunks.append(response.content)
                truncated = len(response.content) > limit
            else:
                async for chunk in response.aiter_bytes():
                    chunks.append(chunk)
                    size += len(chunk)
                    if size >= limit:
                        truncated = size > limit
                        break
        finally:
            await response.aclose()
        return response, b"".join(chunks)[:limit], truncated

    def _observe(self, status: int | None, elapsed_s: float, enforce: bool) -> None:
        action = self.health.record(status, elapsed_s)
        if action == HealthAction.BACKOFF:
            self.pacer.slow_down()
        elif action == HealthAction.STOP:
            self.killswitch.trip(AbortReason.TARGET_UNHEALTHY)
            if enforce:
                raise ScanAborted(AbortReason.TARGET_UNHEALTHY)


def _ms(seconds: float) -> int:
    return int(seconds * 1000)


def no_cookie_jar() -> CookieJar:
    """Hiçbir `Set-Cookie`'yi saklamayan kavanoz. Aksi hâlde hedefin verdiği (ör. oturumlu bir
    isteğe dönen yenilenmiş oturum) çerez sonraki OTURUMSUZ isteklere de eklenirdi: Seviye A
    sonuçları bozulur, oturum kasadan ve kapsam kilidinden kaçar (PHASE3-ASAMA2 §3). Oturum
    çerezleri yalnızca `AuthedClient` tarafından, açık `Cookie` başlığıyla gönderilir."""
    return CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))


def open_http(
    proxy_port: int, connect_timeout_s: float, timeout_s: float, max_conn: int
) -> httpx.AsyncClient:
    """Tüm trafik yerel egress proxy'den geçer (proxy'siz üretim istemcisi yoktur)."""
    return httpx.AsyncClient(
        proxy=f"http://127.0.0.1:{proxy_port}",
        cookies=no_cookie_jar(),
        trust_env=False,
        follow_redirects=False,
        timeout=httpx.Timeout(timeout_s, connect=connect_timeout_s),
        limits=httpx.Limits(max_connections=max_conn, max_keepalive_connections=max_conn),
    )

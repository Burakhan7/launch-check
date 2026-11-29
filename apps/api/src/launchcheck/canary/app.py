"""SSRF kanarya dinleyicisi: bilerek en küçük hâliyle bir ASGI uygulaması.

- Gelen isteğin Host'u geçerli bir kanarya adıysa isabeti kaydeder (kaynak IP, metot, kısaltılmış
  yol, zaman). Gövde okunmaz, başlıklar saklanmaz.
- **Dışarıya hiçbir istek atmaz** (kendisi SSRF/kötüye kullanım vektörü olmasın); bu modül HTTP
  istemcisi import etmez (testli).
- Hız sınırlı: dakikada `LC_PHASE3_CANARY_RATE_PER_MIN` kayıttan fazlası yazılmaz.
- Her isteğe aynı küçük yanıtı verir (`200 ok`): hedef sunucu bir şey öğrenmez.
"""

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from redis.asyncio import Redis

from launchcheck.active.engine.canary import RATE_KEY_PREFIX, CanaryRedis, CanaryStore
from launchcheck.config import get_settings

logger = logging.getLogger(__name__)
Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]
BODY = b"ok"
RATE_WINDOW_S = 60


class CanaryApp:
    def __init__(self, redis: CanaryRedis | None = None, domain: str | None = None) -> None:
        settings = get_settings()
        self._redis = redis
        self._domain = domain if domain is not None else settings.phase3_canary_domain
        self._rate = settings.phase3_canary_rate_per_min

    def _store(self) -> CanaryStore | None:
        if not self._domain:
            return None
        if self._redis is None:
            self._redis = Redis.from_url(get_settings().redis_url)
        return CanaryStore(self._redis, self._domain)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            while (await receive())["type"] != "lifespan.shutdown":
                await send({"type": "lifespan.startup.complete"})
            await send({"type": "lifespan.shutdown.complete"})
            return
        if scope["type"] != "http":
            return
        try:
            await self._record(scope)
        except Exception as exc:  # kayıt başarısız olsa da yanıt aynı
            logger.warning("kanarya kaydı yazılamadı (%s)", type(exc).__name__)
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain"), (b"content-length", b"2")],
            }
        )
        await send({"type": "http.response.body", "body": BODY})

    async def _record(self, scope: Scope) -> None:
        store = self._store()
        if store is None:
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        host = headers.get("host", "")
        if store.label_of(host) is None:
            return
        if not await self._within_rate():
            return
        client = scope.get("client") or ("", 0)
        await store.record(host, str(client[0]), scope.get("method", ""), scope.get("path", ""))

    async def _within_rate(self) -> bool:
        assert self._redis is not None
        key = f"{RATE_KEY_PREFIX}{int(time.time()) // RATE_WINDOW_S}"
        count = int(await self._redis.get(key) or 0) + 1
        await self._redis.set(key, str(count), ex=RATE_WINDOW_S * 2)
        return count <= self._rate


app = CanaryApp()

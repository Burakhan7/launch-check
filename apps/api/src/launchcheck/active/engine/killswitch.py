"""Acil durdurma (§5.4).

- Kullanıcı iptali: API Redis'e `lc:p3:abort:<scan_id>` yazar; worker bunu her istekten önce ve
  bekçi görevinde okur.
- Otomatik iptal: sağlık bozulması, bütçe, sahiplik iptali, hata eşiği → `trip(reason)`. İptal her
  durumda orkestratörün `finally` bloğundaki temizliği (mutation/cleanup) çalıştırır.
"""

import logging
from typing import Any, Protocol

from launchcheck.active.errors import AbortReason, ScanAborted

logger = logging.getLogger(__name__)
ABORT_KEY_PREFIX = "lc:p3:abort:"
ABORT_KEY_TTL_S = 6 * 3600


def abort_key(scan_id: str) -> str:
    return f"{ABORT_KEY_PREFIX}{scan_id}"


class AbortRedis(Protocol):
    async def get(self, key: str) -> Any: ...
    async def set(self, key: str, value: str, ex: int | None = None) -> Any: ...


async def request_abort(redis: AbortRedis, scan_id: str) -> None:
    await redis.set(abort_key(scan_id), "1", ex=ABORT_KEY_TTL_S)


class KillSwitch:
    def __init__(self, scan_id: str, redis: AbortRedis | None = None) -> None:
        self._key = abort_key(scan_id)
        self._redis = redis
        self.reason: AbortReason | None = None

    @property
    def tripped(self) -> bool:
        return self.reason is not None

    def trip(self, reason: AbortReason) -> None:
        if self.reason is None:  # ilk neden kalır
            self.reason = reason

    async def poll(self) -> None:
        """Kullanıcı iptalini okur. Redis okunamazsa tarama sürer (bekçi tekrar dener); ama
        süre/bütçe sınırları zaten bağımsız olarak taramayı bitirir."""
        if self._redis is None or self.tripped:
            return
        try:
            if await self._redis.get(self._key):
                self.trip(AbortReason.USER_ABORT)
        except Exception as exc:
            logger.warning("iptal bayrağı okunamadı (%s)", type(exc).__name__)

    async def check(self) -> None:
        await self.poll()
        if self.reason is not None:
            raise ScanAborted(self.reason)

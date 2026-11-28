"""İç durum özeti (/api/health, PRE_PHASE3 B1). Kişisel veri içermez.

- db / redis: bağlantı çalışıyor mu (kısa zaman aşımıyla)
- queues: Faz 1 ve derin tarama kuyruğunda bekleyen iş sayısı ve worker ayakta mı. Worker'lar
  arq'ın `<kuyruk>:health-check` anahtarını `worker_health_check_interval_s` aralıkla yeniler;
  anahtar yoksa worker çökmüş veya takılmış demektir.
- last_success: en son başarıyla biten hızlı ve derin taramanın zamanı (hangi site olduğu yok)

status: "ok" | "degraded" (bir worker yok; API çalışıyor) | "down" (db veya redis yok → HTTP 503)
"""

import asyncio
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.api.queue import ACTIVE_QUEUE, DEEP_QUEUE
from launchcheck.config import get_settings
from launchcheck.db.models import Scan, ScanStatus

SCAN_QUEUE = "arq:queue"  # arq varsayılan kuyruğu (Faz 1)
CHECK_TIMEOUT_S = 2.0


class HealthRedis(Protocol):
    async def ping(self) -> Any: ...
    async def zcard(self, name: str) -> int: ...
    async def exists(self, *names: str) -> int: ...


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


async def _db(sm: async_sessionmaker[AsyncSession]) -> tuple[str, dict[str, str | None]]:
    try:
        async with asyncio.timeout(CHECK_TIMEOUT_S), sm() as session:
            await session.execute(text("SELECT 1"))
            last: dict[str, str | None] = {}
            for name, phase in (("quick", 1), ("deep", 2)):
                value = await session.scalar(
                    select(func.max(Scan.finished_at)).where(
                        Scan.status == ScanStatus.DONE, Scan.phase == phase
                    )
                )
                last[name] = _iso(value)
            return "ok", last
    except Exception:
        return "error", {"quick": None, "deep": None}


async def _queue(redis: HealthRedis, name: str) -> dict[str, Any]:
    waiting = await redis.zcard(name)
    alive = await redis.exists(f"{name}:health-check")
    return {"worker": "up" if alive else "down", "waiting": int(waiting)}


async def _redis(redis: HealthRedis | None) -> tuple[str, dict[str, Any]]:
    unknown = {"worker": "unknown", "waiting": None}
    if redis is None:
        return "error", {"scan": unknown, "deep": unknown}
    try:
        async with asyncio.timeout(CHECK_TIMEOUT_S):
            await redis.ping()
            queues = {
                "scan": await _queue(redis, SCAN_QUEUE),
                "deep": await _queue(redis, DEEP_QUEUE),
            }
            # Faz 3 worker'ı yalnızca Faz 3 açıkken beklenir (kapalıyken çalıştırılmaz)
            if get_settings().phase3_enabled:
                queues["active"] = await _queue(redis, ACTIVE_QUEUE)
            return "ok", queues
    except Exception:
        return "error", {"scan": unknown, "deep": unknown}


async def collect(
    sm: async_sessionmaker[AsyncSession], redis: HealthRedis | None, crux: str
) -> dict[str, Any]:
    (db, last), (rds, queues) = await asyncio.gather(_db(sm), _redis(redis))
    if db != "ok" or rds != "ok":
        status = "down"
    elif any(q["worker"] != "up" for q in queues.values()):
        status = "degraded"
    else:
        status = "ok"
    return {
        "status": status,
        "db": db,
        "redis": rds,
        "queues": queues,
        "last_success": last,
        "crux": crux,
    }

"""/api/health (PRE_PHASE3 B1): db, redis, kuyruklar, worker'lar ve son başarılı tarama."""

from datetime import timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.checks.base import TargetType
from launchcheck.db.models import Scan, ScanStatus, utcnow
from launchcheck.main import app
from launchcheck.worker.tasks import hello

SITE = "https://gizli-musteri.example"


class HealthRedis:
    def __init__(self, workers: set[str], waiting: dict[str, int], fail: bool = False) -> None:
        self.workers = workers
        self.waiting = waiting
        self.fail = fail

    async def ping(self) -> bool:
        if self.fail:
            raise ConnectionError("redis yok")
        return True

    async def zcard(self, name: str) -> int:
        return self.waiting.get(name, 0)

    async def exists(self, *names: str) -> int:
        return sum(n.removesuffix(":health-check") in self.workers for n in names)


BOTH = {"arq:queue", "arq:deep"}


async def get_health(
    sm: Any, redis: Any, monkeypatch: pytest.MonkeyPatch
) -> tuple[int, dict[str, Any]]:
    monkeypatch.setattr(app.state, "sessionmaker", sm, raising=False)
    monkeypatch.setattr(app.state, "redis", redis, raising=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/health")
    return resp.status_code, resp.json()


async def test_all_ok_with_last_success(
    sessionmaker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    finished = utcnow() - timedelta(minutes=3)
    async with sessionmaker() as s:
        s.add_all(
            [
                Scan(
                    target_type=TargetType.WEB,
                    target_label=SITE,
                    status=ScanStatus.DONE,
                    finished_at=finished,
                ),
                Scan(target_type=TargetType.WEB, target_label=SITE, status=ScanStatus.FAILED),
            ]
        )
        await s.commit()
    redis = HealthRedis(BOTH, {"arq:queue": 2, "arq:deep": 1})
    code, body = await get_health(sessionmaker, redis, monkeypatch)
    assert code == 200
    assert body["status"] == "ok" and body["db"] == "ok" and body["redis"] == "ok"
    assert body["queues"] == {
        "scan": {"worker": "up", "waiting": 2},
        "deep": {"worker": "up", "waiting": 1},
    }
    assert body["last_success"]["quick"].startswith(finished.isoformat()[:16])
    assert body["last_success"]["deep"] is None
    assert body["crux"] in {"disabled", "pending", "ok"}
    assert "gizli-musteri" not in str(body)  # hangi sitenin tarandığı yok


async def test_worker_down_is_degraded_but_200(
    sessionmaker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    code, body = await get_health(sessionmaker, HealthRedis({"arq:queue"}, {}), monkeypatch)
    assert (code, body["status"]) == (200, "degraded")
    assert body["queues"]["deep"]["worker"] == "down"


async def test_redis_down_is_503(
    sessionmaker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    code, body = await get_health(sessionmaker, HealthRedis(BOTH, {}, fail=True), monkeypatch)
    assert (code, body["status"], body["redis"]) == (503, "down", "error")
    assert body["queues"]["scan"] == {"worker": "unknown", "waiting": None}


async def test_db_down_is_503(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> Any:
        raise ConnectionError("db yok")

    code, body = await get_health(broken, HealthRedis(BOTH, {}), monkeypatch)
    assert (code, body["status"], body["db"]) == (503, "down", "error")
    assert body["last_success"] == {"quick": None, "deep": None}


async def test_hello_job() -> None:
    assert await hello({}, "launch") == "hello launch"


async def test_active_worker_watched_only_when_phase3_enabled(
    sessionmaker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    from launchcheck.config import get_settings

    async def health(redis: HealthRedis) -> tuple[int, dict[str, Any]]:
        with monkeypatch.context() as m:
            return await get_health(sessionmaker, redis, m)

    code, body = await health(HealthRedis(BOTH, {}))
    assert body["status"] == "ok" and "active" not in body["queues"]  # kapalıyken beklenmez
    monkeypatch.setattr(get_settings(), "phase3_enabled", True)
    code, body = await health(HealthRedis(BOTH, {}))
    assert (code, body["status"]) == (200, "degraded")
    assert body["queues"]["active"] == {"worker": "down", "waiting": 0}
    code, body = await health(HealthRedis(BOTH | {"arq:active"}, {"arq:active": 1}))
    assert body["status"] == "ok" and body["queues"]["active"] == {"worker": "up", "waiting": 1}

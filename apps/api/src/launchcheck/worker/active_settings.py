"""Faz 3 worker'ı. Çalıştırma: `arq launchcheck.worker.active_settings.ActiveWorkerSettings`.

Sadece `arq:active` kuyruğunu dinler. Tarayıcı/LLM kullanmaz (httpx + DNS); eşzamanlılık
`LC_PHASE3_MAX_CONCURRENT` (varsayılan 1). Aşama 0'da kayıtlı test yoktur: orkestratör atıl çalışır.
"""

import logging
import uuid
from typing import Any, ClassVar

from arq.connections import RedisSettings

from launchcheck.active.auth.vault import make_vault
from launchcheck.active.model import load_active_packs
from launchcheck.active.orchestrator import ActiveOrchestrator, proxied_http
from launchcheck.active.ownership.authdns import AuthoritativeDns
from launchcheck.api.queue import ACTIVE_QUEUE
from launchcheck.config import get_settings
from launchcheck.db.session import get_engine, get_sessionmaker
from launchcheck.deep.external.dns import SystemDns
from launchcheck.security.ssrf import UrlGuard

logger = logging.getLogger(__name__)
_settings = get_settings()
JOB_TIMEOUT_MARGIN_S = 120


async def startup(ctx: dict[str, Any]) -> None:
    ctx["sessionmaker"] = get_sessionmaker()
    registry = load_active_packs()
    logger.info("Faz 3 worker hazır: %d kayıtlı test", len(registry))


async def shutdown(ctx: dict[str, Any]) -> None:
    await get_engine().dispose()


async def run_active_scan(ctx: dict[str, Any], scan_id: str) -> str | None:
    settings = get_settings()
    orchestrator = ActiveOrchestrator(
        ctx["sessionmaker"],
        settings,
        dns=AuthoritativeDns(
            SystemDns(settings.phase3_dns_timeout_s), settings.phase3_dns_authoritative_timeout_s
        ),
        registry=load_active_packs(),
        http_factory=proxied_http(settings, UrlGuard(timeout_s=settings.dns_timeout_s)),
        redis=ctx["redis"],  # arq'nın kendi bağlantısı: kullanıcı iptal bayrağı
        vault=make_vault(
            ctx["redis"], settings.phase3_session_vault_key, settings.phase3_session_max_ttl_s
        ),
    )
    status = await orchestrator.run(uuid.UUID(scan_id))
    return str(status) if status else None


class ActiveWorkerSettings:
    functions: ClassVar[list[Any]] = [run_active_scan]
    on_startup = startup
    on_shutdown = shutdown
    queue_name = ACTIVE_QUEUE
    redis_settings = RedisSettings.from_dsn(_settings.redis_url)
    max_jobs = _settings.phase3_max_concurrent
    job_timeout = int(_settings.phase3_scan_timeout_s) + JOB_TIMEOUT_MARGIN_S
    health_check_interval = _settings.worker_health_check_interval_s
    max_tries = 1

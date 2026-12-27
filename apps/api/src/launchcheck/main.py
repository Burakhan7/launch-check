"""FastAPI uygulama girişi."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis

from launchcheck.active.backends import guarded_getter, guarded_poster
from launchcheck.active.ownership.authdns import AuthoritativeDns
from launchcheck.active.ownership.http_proof import proof_getter
from launchcheck.api.errors import install_error_handlers
from launchcheck.api.queue import build_queue
from launchcheck.api.routes import benchmark, deep, health, phase3, scans
from launchcheck.checks.registry import load_builtin_checks
from launchcheck.config import Settings, get_settings
from launchcheck.deep.external.dns import SystemDns
from launchcheck.deep.perf.crux import PROBE_DISABLED, CruxClient
from launchcheck.security.ratelimit import RateLimiter
from launchcheck.security.ssrf import UrlGuard

logger = logging.getLogger(__name__)


async def probe_crux(app: FastAPI, settings: Settings) -> None:
    """Açılışta bir kez: Google API anahtarı CrUX'ta çalışıyor mu (PRE_PHASE3 R1).
    Sonuç /api/health'te görünür; anahtarın kendisi asla loglanmaz veya döndürülmez."""
    client = CruxClient(
        settings.google_api_key, settings.deep_crux_endpoint, settings.deep_crux_timeout_s
    )
    status = await client.probe()
    app.state.crux_status = status
    if status != PROBE_DISABLED:
        logger.info("CrUX anahtar kontrolü: %s", status)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    load_builtin_checks()
    redis = Redis.from_url(settings.redis_url)
    app.state.queue = build_queue()
    app.state.redis = redis  # /api/health: kuyruk ve worker durumu
    app.state.rate_limiter = RateLimiter(redis, settings.rate_limit_ip_salt)
    app.state.url_guard = UrlGuard(timeout_s=settings.dns_timeout_s)
    # Sahiplik TXT sorgusu: yetkili sunuculara (negatif önbellek yüzünden kilitlenmesin)
    app.state.phase3_dns = AuthoritativeDns(
        SystemDns(settings.phase3_dns_timeout_s), settings.phase3_dns_authoritative_timeout_s
    )
    # Vendor backend kanıtı (Supabase fonksiyonu): SSRF korumalı, yönlendirmesiz GET
    app.state.phase3_backend_get = guarded_getter(
        app.state.url_guard, settings.phase3_backend_check_timeout_s
    )
    # Sahiplik kanıtı (dosya / meta etiketi): SSRF korumalı, yönlendirmeyi kendisi izler
    app.state.phase3_proof_get = proof_getter(
        app.state.url_guard, settings.phase3_backend_check_timeout_s, settings.bot_user_agent
    )
    # Seviye B sağlayıcı girişi (Firebase/Supabase Auth): yalnızca giriş host'larına POST
    app.state.phase3_provider_post = guarded_poster(
        app.state.url_guard, settings.phase3_backend_check_timeout_s
    )
    # Açılışı bekletmez: sonuç gelene kadar health "pending" der
    probe = asyncio.create_task(probe_crux(app, settings))
    try:
        yield
    finally:
        probe.cancel()
        await app.state.queue.close()
        await redis.aclose()


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    is_dev = settings.env == "dev"
    app = FastAPI(
        title="Launch Check API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs" if is_dev else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if is_dev else None,
    )
    install_error_handlers(app)
    app.include_router(health.router, prefix="/api")
    app.include_router(scans.router, prefix="/api")
    app.include_router(deep.router, prefix="/api")
    app.include_router(benchmark.router, prefix="/api")
    app.include_router(phase3.router, prefix="/api")  # LC_PHASE3_ENABLED=false iken 404
    return app


app = create_app()

"""PRE_PHASE3 R1: açılışta CrUX anahtar kontrolü. Anahtar asla loglanmaz/döndürülmez (respx, ağ yok)."""

import logging

import httpx
import pytest
import respx
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from launchcheck.api.routes import health
from launchcheck.config import Settings
from launchcheck.deep.perf.crux import API_KEY_HEADER, CruxClient
from launchcheck.main import probe_crux

ENDPOINT = "https://crux.test/v1/records:queryRecord"
KEY = "AIzaFAKEKEYFORTESTS_0123456789abcdefghij"


def client(key: str = KEY) -> CruxClient:
    return CruxClient(key, ENDPOINT, 5)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (200, "ok"),
        (404, "ok"),  # anahtar geçerli, origin için veri yok
        (400, "unauthorized"),  # geçersiz anahtar
        (403, "unauthorized"),  # IP veya API kısıtına takıldı
        (429, "quota"),
        (500, "error"),
    ],
)
@respx.mock
async def test_probe_maps_status(status: int, expected: str) -> None:
    route = respx.post(ENDPOINT).respond(status, json={})
    assert await client().probe() == expected
    request = route.calls.last.request
    assert request.headers[API_KEY_HEADER] == KEY
    assert KEY not in str(request.url)  # anahtar URL'de değil (httpx URL'leri loglar)


@respx.mock
async def test_probe_network_error() -> None:
    respx.post(ENDPOINT).mock(side_effect=httpx.ConnectTimeout("t"))
    assert await client().probe() == "error"


@respx.mock
async def test_probe_without_key_sends_nothing() -> None:
    route = respx.post(ENDPOINT).respond(200)
    assert await client("").probe() == "disabled"
    assert not route.called


@respx.mock
async def test_startup_probe_sets_health_and_never_leaks_key(
    caplog: pytest.LogCaptureFixture,
) -> None:
    respx.post(ENDPOINT).respond(403, json={"error": {"message": f"key {KEY} blocked"}})
    app = FastAPI()
    app.include_router(health.router, prefix="/api")
    app.state.sessionmaker = lambda: (_ for _ in ()).throw(ConnectionError("db yok"))
    app.state.redis = None
    settings = Settings(google_api_key=KEY, deep_crux_endpoint=ENDPOINT)
    with caplog.at_level(logging.DEBUG):
        await probe_crux(app, settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        body = (await c.get("/api/health")).json()
    assert body["crux"] == "unauthorized"
    assert "CrUX anahtar kontrolü: unauthorized" in caplog.text
    assert KEY not in caplog.text
    assert KEY not in str(body)

"""PRE_PHASE3 B1: cron işleri bitince heartbeat ping (respx, ağ yok). Adres asla loglanmaz."""

import logging

import httpx
import pytest
import respx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.config import get_settings
from launchcheck.worker import heartbeat
from launchcheck.worker.tasks import cleanup_expired

URL = "https://hc-ping.test/0f3c2b9e-secret-uuid"


@respx.mock
async def test_ping_sent(caplog: pytest.LogCaptureFixture) -> None:
    route = respx.get(URL).respond(200)
    with caplog.at_level(logging.DEBUG):
        assert await heartbeat.ping("cleanup", URL) is True
    assert route.called
    assert "secret-uuid" not in caplog.text


async def test_empty_url_does_nothing() -> None:
    assert await heartbeat.ping("cleanup", "") is False


@respx.mock
@pytest.mark.parametrize(
    "response",
    [httpx.Response(500), httpx.ConnectTimeout("t")],
    ids=["service-error", "timeout"],
)
async def test_failure_is_logged_without_url(
    response: object, caplog: pytest.LogCaptureFixture
) -> None:
    if isinstance(response, Exception):
        respx.get(URL).mock(side_effect=response)
    else:
        respx.get(URL).mock(return_value=response)
    with caplog.at_level(logging.WARNING):
        assert await heartbeat.ping("cleanup", URL) is False
    assert "heartbeat cleanup" in caplog.text
    assert "hc-ping" not in caplog.text and "secret-uuid" not in caplog.text


@respx.mock
async def test_cleanup_cron_pings_after_success(
    sessionmaker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "heartbeat_cleanup_url", URL)
    route = respx.get(URL).respond(200)
    assert await cleanup_expired({"sessionmaker": sessionmaker}) == 0
    assert route.call_count == 1


@respx.mock
async def test_cleanup_cron_survives_heartbeat_outage(
    sessionmaker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "heartbeat_cleanup_url", URL)
    respx.get(URL).mock(side_effect=httpx.ConnectError("yok"))
    assert await cleanup_expired({"sessionmaker": sessionmaker}) == 0

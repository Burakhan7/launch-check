"""Faz 3 testleri için ortak parçalar: sahte DNS, sahte backend (yazma çerçevesi), istemci kurucu.

Dış ağa çıkan test yok: HTTP `httpx.MockTransport` ya da 127.0.0.1'deki yerel sunucu, DNS sahte.
"""

import json
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from launchcheck.active.audit import AuditLog, MemoryAuditSink
from launchcheck.active.engine.budget import Budget
from launchcheck.active.engine.client import ActiveClient, Pacer
from launchcheck.active.engine.health import TargetHealth
from launchcheck.active.engine.killswitch import KillSwitch
from launchcheck.active.ownership.scope import Scope
from launchcheck.deep.external.dns import DnsError

SITE = "https://siten.com"
SCAN_ID = "3f1c2d4e-5a6b-4c7d-8e9f-0a1b2c3d4e5f"
UA = "LaunchCheckBot/1.0 (+https://sonoyun.space/bot)"


class FakeDns:
    """name → TXT kayıtları. `None`: NXDOMAIN; "error": sunucu hatası/zaman aşımı."""

    def __init__(self, records: dict[str, list[str] | str | None] | None = None) -> None:
        self.records: dict[str, list[str] | str | None] = records or {}
        self.queries: list[tuple[str, str]] = []

    async def query(self, name: str, rdtype: str) -> list[str] | None:
        self.queries.append((name, rdtype))
        value = self.records.get(name)
        if value == "error":
            raise DnsError("Timeout")
        return value if not isinstance(value, str) else None


class NoSleep:
    def __init__(self) -> None:
        self.calls: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@dataclass
class Recorder:
    """MockTransport işleyicisi: gelen her isteği kaydeder."""

    handler: Callable[[httpx.Request], httpx.Response]
    requests: list[httpx.Request] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)


def ok_handler(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text="ok")


def make_client(
    handler: Callable[[httpx.Request], httpx.Response] = ok_handler,
    *,
    origins: tuple[str, ...] = (SITE,),
    max_requests: int = 100,
    max_bytes: int = 10 * 1024 * 1024,
    max_response_bytes: int = 1024 * 1024,
    rps: float = 1000.0,
    streak: int = 5,
    redis: Any = None,
    sleep: NoSleep | None = None,
    clock: FakeClock | None = None,
) -> tuple[ActiveClient, Recorder, MemoryAuditSink]:
    recorder = Recorder(handler)
    http = httpx.AsyncClient(transport=httpx.MockTransport(recorder), follow_redirects=False)
    sink = MemoryAuditSink()
    pacer = (
        Pacer(rps, 0.25, clock=clock, sleep=sleep or NoSleep())
        if clock
        else Pacer(rps, 0.25, sleep=sleep or NoSleep())
    )
    client = ActiveClient(
        http=http,
        scope=Scope(origins),
        scan_id=SCAN_ID,
        user_agent=UA,
        budget=Budget(max_requests, max_bytes, 600.0),
        health=TargetHealth(streak, 3.0, window=2),
        killswitch=KillSwitch(SCAN_ID, redis),
        audit=AuditLog(sink),
        pacer=pacer,
        max_connections=2,
        max_response_bytes=max_response_bytes,
    )
    return client, recorder, sink


class FakeBackend:
    """Bir REST API taklidi (sahte backend). `/items` koleksiyonu:

    - POST /items → yeni kayıt (gövde JSON), yanıt `{"id": "...", ...}`
    - GET /items/<id> → 200 veya 404
    - DELETE /items/<id> → 204 (`fail_delete` ise 403; `fake_delete` ise 204 ama silmez)
    Önceden var olan, sentinel taşımayan bir kayıt (id "1") vardır: hiçbir koşulda dokunulmamalı.
    """

    def __init__(self, fail_delete: bool = False, fake_delete: bool = False) -> None:
        self.items: dict[str, dict[str, Any]] = {"1": {"id": "1", "name": "gerçek müşteri kaydı"}}
        self.fail_delete = fail_delete
        self.fake_delete = fake_delete
        self.calls: list[tuple[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append((request.method, path))
        match = re.fullmatch(r"/items/([\w-]+)", path)
        if request.method == "POST" and path == "/items":
            item_id = uuid.uuid4().hex[:12]
            item = {"id": item_id, **json.loads(request.content or b"{}")}
            self.items[item_id] = item
            return httpx.Response(201, json=item)
        if match and request.method == "GET":
            item = self.items.get(match.group(1))
            return httpx.Response(200, json=item) if item else httpx.Response(404)
        if match and request.method == "DELETE":
            if self.fail_delete:
                return httpx.Response(403, json={"error": "forbidden"})
            if not self.fake_delete:
                self.items.pop(match.group(1), None)
            return httpx.Response(204)
        return httpx.Response(404)

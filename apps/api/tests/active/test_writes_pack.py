"""A1.8: webhook imza testi (sahte başarı GÖNDERİLEMEZ), mass assignment ve upload (API yazma onayı)."""

import json
import re
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from launchcheck.active.context import ActiveContext
from launchcheck.active.discovery import Discovery
from launchcheck.active.errors import MutationError
from launchcheck.active.model import ActiveCheck
from launchcheck.active.mutation.cleanup import run_cleanup
from launchcheck.active.mutation.guard import MemoryMutationLog, MutationGuard
from launchcheck.active.mutation.probe import ProbeRequest, ProbeSpec
from launchcheck.active.packs.generic.writes import (
    MassAssignmentUnauth,
    UploadAbuse,
    WebhookNoSignature,
)
from launchcheck.active.results import NotApplicable
from launchcheck.checks.base import Finding
from launchcheck.deep.events import MemoryEventSink
from tests.active.helpers import SCAN_ID, SITE, make_client

Handler = Callable[[httpx.Request], httpx.Response]


async def run(
    check: type[ActiveCheck], handler: Handler, endpoints: tuple[str, ...] = (), api: bool = True
) -> tuple[list[Finding], ActiveContext, MutationGuard, list[httpx.Request]]:
    client, recorder, _ = make_client(handler)
    guard = MutationGuard(
        client,
        MemoryMutationLog(),
        SCAN_ID,
        allowed_kinds=frozenset({"api"}) if api else frozenset(),
        dry_run=False,
    )
    ctx = ActiveContext(
        scan_id=SCAN_ID,
        scope=client.scope,
        level="A",
        fingerprint={},
        client=client,
        mutations=guard,
        events=MemoryEventSink(),
        discovery=Discovery(endpoints=[SITE + e for e in endpoints]),
        site_origin=SITE,
    )
    ctx.current_check = check.id
    findings = await check().run(ctx)
    return findings, ctx, guard, recorder.requests


# --- webhook probu kuralları


@pytest.mark.parametrize(
    "event",
    [
        {"type": "payment_intent.succeeded", "id": "evt_1"},  # sahte başarı
        {"type": "launchcheck.test", "data": {"amount": 100}},  # tutar
        {"type": "launchcheck.test", "data": {"status": "paid"}},
        {"type": "launchcheck.test", "plan": "pro"},  # izinli olmayan anahtar
        {"type": "checkout.session.completed"},
    ],
)
async def test_webhook_probe_cannot_carry_success(event: dict[str, Any]) -> None:
    client, recorder, _ = make_client(lambda r: httpx.Response(200))
    guard = MutationGuard(
        client, MemoryMutationLog(), SCAN_ID, allowed_kinds=frozenset(), dry_run=False
    )
    spec = ProbeSpec(
        "t", "webhook_unsigned", lambda _: ProbeRequest(f"{SITE}/api/webhook", json=event)
    )
    with pytest.raises(MutationError):
        await guard.probe(spec)
    assert recorder.requests == []


# --- webhook_no_signature


def accepts(path: str, body: Any = None, status: int = 200) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path != path or request.method != "POST":
            return httpx.Response(404)
        return (
            httpx.Response(status, json=body)
            if body is not None
            else httpx.Response(status, text="OK")
        )

    return handler


@pytest.mark.parametrize(
    ("handler", "endpoints", "path"),
    [
        (accepts("/api/webhook", {"received": True}), (), "/api/webhook"),  # Express, imzasız
        (accepts("/api/stripe/webhook", {"ok": 1}), (), "/api/stripe/webhook"),  # Next.js route
        (
            accepts("/api/odeme/iyzico-callback"),
            ("/api/odeme/iyzico-callback",),
            "/api/odeme/iyzico-callback",
        ),
    ],
)
async def test_webhook_without_signature(
    handler: Handler, endpoints: tuple[str, ...], path: str
) -> None:
    findings, _, _, requests = await run(WebhookNoSignature, handler, endpoints, api=False)
    (finding,) = findings
    assert finding.evidence["path"] == path
    for request in requests:
        if request.method == "POST":
            body = json.loads(request.content)
            assert body["type"] == "launchcheck.test" and set(body) <= {"id", "type", "data"}
            assert not re.search(r"paid|succe|amount|status", request.content.decode())


@pytest.mark.parametrize(
    "handler",
    [
        accepts(
            "/api/webhook", {"error": "No signatures found matching the expected signature"}, 400
        ),
        accepts("/api/webhook", {"error": "unauthorized"}, 401),
    ],
)
async def test_webhook_with_signature_is_safe(handler: Handler) -> None:
    findings, _, _, _ = await run(WebhookNoSignature, handler, api=False)
    assert findings == []


async def test_webhook_absent_or_spa_is_not_applicable() -> None:
    def spa(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, text="<!doctype html><div id=root></div>", headers={"content-type": "text/html"}
        )

    with pytest.raises(NotApplicable):
        await run(WebhookNoSignature, spa, api=False)


async def test_webhook_attempts_capped() -> None:
    findings, _, _, requests = await run(
        WebhookNoSignature, accepts("/api/webhook", {"error": "bad sig"}, 400), api=False
    )
    assert findings == []
    assert sum(r.url.path == "/api/webhook" for r in requests) <= 2


# --- mass_assignment_unauth


class FakeApi:
    def __init__(self, keep_extra: bool = True, uploads: str = "html") -> None:
        self.records: dict[str, dict[str, Any]] = {}
        self.files: dict[str, tuple[str, bytes]] = {}
        self.keep_extra = keep_extra
        self.uploads = uploads
        self.posts: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST":
            self.posts.append(path)
        if path == "/api/projects" and request.method == "POST":
            body = json.loads(request.content)
            rid = uuid.uuid4().hex[:8]
            row = body if self.keep_extra else {k: body[k] for k in ("title", "name")}
            self.records[rid] = {"id": rid, **row}
            return httpx.Response(201, json=self.records[rid])
        if m := re.fullmatch(r"/api/projects/(\w+)", path):
            if request.method == "DELETE":
                self.records.pop(m.group(1), None)
                return httpx.Response(204)
            return (
                httpx.Response(200, json=self.records[m.group(1)])
                if m.group(1) in self.records
                else httpx.Response(404)
            )
        if path == "/api/upload" and request.method == "POST":
            if self.uploads == "reject":
                return httpx.Response(415, json={"error": "type not allowed"})
            name = re.search(rb'filename="([^"]+)"', request.content).group(1).decode()  # type: ignore[union-attr]
            rid = uuid.uuid4().hex[:8]
            self.files[rid] = (name, request.content)
            return httpx.Response(201, json={"id": rid, "url": f"/uploads/{rid}/{name}"})
        if m := re.fullmatch(r"/api/upload/(\w+)", path):
            if request.method == "DELETE":
                self.files.pop(m.group(1), None)
                return httpx.Response(204)
            return httpx.Response(404 if m.group(1) not in self.files else 200)
        if m := re.fullmatch(r"/uploads/(\w+)/.+", path):
            if m.group(1) not in self.files:
                return httpx.Response(404)
            content = self.files[m.group(1)][1].decode()
            html = re.search(r"<p>.*</p>", content).group(0)  # type: ignore[union-attr]
            headers = {"content-type": "text/html"}
            if self.uploads == "attachment":
                headers["content-disposition"] = "attachment"
            if self.uploads == "plain":
                headers["content-type"] = "text/plain"
            return httpx.Response(200, text=html, headers=headers)
        return httpx.Response(404)


ENDPOINTS = ("/api/auth/register", "/api/orders", "/api/users", "/api/contact", "/api/projects")


async def test_mass_assignment_accepted_and_cleaned() -> None:
    api = FakeApi(keep_extra=True)
    findings, _, guard, _ = await run(MassAssignmentUnauth, api, ENDPOINTS)
    (finding,) = findings
    assert "role" in finding.evidence["accepted_fields"]
    assert api.posts == ["/api/projects"]  # hesap/sipariş/iletişim uçlarına hiç yazılmadı
    assert await run_cleanup(guard) == [] and api.records == {}


async def test_mass_assignment_stripped_is_safe() -> None:
    api = FakeApi(keep_extra=False)
    findings, _, guard, _ = await run(MassAssignmentUnauth, api, ENDPOINTS)
    assert findings == []
    assert await run_cleanup(guard) == [] and api.records == {}


async def test_mass_assignment_without_api_consent_writes_nothing() -> None:
    api = FakeApi()
    with pytest.raises(MutationError):
        await run(MassAssignmentUnauth, api, ENDPOINTS, api=False)
    assert api.posts == []
    assert MassAssignmentUnauth.write_kind == "api" and MassAssignmentUnauth.mutates


async def test_mass_assignment_only_side_effect_endpoints_is_na() -> None:
    with pytest.raises(NotApplicable):
        await run(MassAssignmentUnauth, FakeApi(), ENDPOINTS[:4])


# --- upload_abuse


async def test_upload_html_served_inline() -> None:
    api = FakeApi(uploads="html")
    findings, ctx, guard, requests = await run(UploadAbuse, api, ("/api/upload",))
    (finding,) = findings
    assert finding.evidence["served_as"] == "text/html"
    uploaded = next(r for r in requests if r.method == "POST").content.decode()
    assert "<script" not in uploaded.lower() and "launchcheck-test-" in uploaded
    assert ctx.untested_parts[UploadAbuse.id] == ["upload_path_traversal"]
    assert await run_cleanup(guard) == [] and api.files == {}


@pytest.mark.parametrize("mode", ["attachment", "plain", "reject"])
async def test_upload_safe_serving(mode: str) -> None:
    api = FakeApi(uploads=mode)
    findings, _, guard, _ = await run(UploadAbuse, api, ("/api/upload",))
    assert findings == []
    await run_cleanup(guard)
    assert api.files == {}

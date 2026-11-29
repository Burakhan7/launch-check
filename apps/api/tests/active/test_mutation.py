"""§14 Zarar vermeyen çerçeve (sahte backend ile): kuru mod, garantili temizlik, yetim raporu,
mevcut kayda dokunmama, kural ihlalleri."""

import json
from typing import Any

import pytest

from launchcheck.active.engine.client import ActiveResponse
from launchcheck.active.errors import MutationError, UnsafeMethodError
from launchcheck.active.mutation.cleanup import run_cleanup
from launchcheck.active.mutation.guard import (
    Compensation,
    CreateSpec,
    MemoryMutationLog,
    MutationGuard,
    WriteRequest,
)
from launchcheck.active.mutation.sentinel import is_sentinel
from tests.active.helpers import SCAN_ID, SITE, FakeBackend, make_client

ITEMS = f"{SITE}/items"


def _compensate(response: ActiveResponse, sentinel: str) -> Compensation:
    item_id = json.loads(response.body)["id"]
    return Compensation(
        record_id=item_id,
        undo=WriteRequest("DELETE", f"{ITEMS}/{item_id}"),
        check=WriteRequest("GET", f"{ITEMS}/{item_id}"),
        gone=lambda r: r.status == 404,
    )


SPEC = CreateSpec(
    label="fake.insert",
    build=lambda s: WriteRequest("POST", ITEMS, json={"name": s}),
    compensate=_compensate,
)


def make_guard(
    backend: FakeBackend, *, allowed: bool = True, dry_run: bool = False
) -> tuple[MutationGuard, MemoryMutationLog, Any]:
    client, recorder, _audit = make_client(backend)
    log = MemoryMutationLog()
    return (
        MutationGuard(
            client,
            log,
            SCAN_ID,
            allowed_kinds=frozenset({"baas"}) if allowed else frozenset(),
            dry_run=dry_run,
        ),
        log,
        recorder,
    )


def untouched(backend: FakeBackend) -> bool:
    calls_on_existing = [c for c in backend.calls if c[1] == "/items/1"]
    return backend.items["1"] == {"id": "1", "name": "gerçek müşteri kaydı"} and not any(
        method != "GET" for method, _ in calls_on_existing
    )


async def test_dry_run_writes_nothing_and_returns_plan() -> None:
    backend = FakeBackend()
    guard, log, recorder = make_guard(backend, dry_run=True)
    assert await guard.create(SPEC) is None
    assert recorder.requests == [] and log.rows == {}
    assert guard.plan.to_json() == [
        {"label": "fake.insert", "method": "POST", "target_ref": f"{SITE}/items"}
    ]
    assert await run_cleanup(guard) == []


async def test_real_mode_creates_sentinel_record_and_cleanup_verifies_deletion() -> None:
    backend = FakeBackend()
    guard, log, _ = make_guard(backend)
    record = await guard.create(SPEC)
    assert record is not None and is_sentinel(record.sentinel, SCAN_ID)
    created = [i for i in backend.items.values() if i.get("name") == record.sentinel]
    assert len(created) == 1
    assert next(iter(log.rows.values()))["status"] == "pending"  # telafi kaydı istekten önce

    orphans = await run_cleanup(guard)

    assert orphans == []
    assert all(i.get("name") != record.sentinel for i in backend.items.values())
    assert [c[0] for c in backend.calls] == ["POST", "DELETE", "GET"]  # sil + doğrula
    assert next(iter(log.rows.values()))["status"] == "done"
    assert untouched(backend)


@pytest.mark.parametrize(
    ("backend", "reason"),
    [
        (FakeBackend(fail_delete=True), "undo_failed"),
        (FakeBackend(fake_delete=True), "still_present"),
    ],
)
async def test_cleanup_failure_produces_orphan_report(backend: FakeBackend, reason: str) -> None:
    guard, log, _ = make_guard(backend)
    record = await guard.create(SPEC)
    assert record is not None
    (orphan,) = await run_cleanup(guard)
    assert orphan.reason == reason
    assert orphan.sentinel == record.sentinel  # tam tanımlayıcı
    assert orphan.record_id == json.loads(record.response.body)["id"]
    assert orphan.target_ref == f"{SITE}/items"
    assert next(iter(log.rows.values()))["status"] == "failed"
    assert untouched(backend)


async def test_cleanup_is_lifo_and_idempotent() -> None:
    backend = FakeBackend()
    guard, _, _ = make_guard(backend)
    first = await guard.create(SPEC)
    second = await guard.create(SPEC)
    assert first and second
    await run_cleanup(guard)
    deletes = [p for m, p in backend.calls if m == "DELETE"]
    ids = [json.loads(r.response.body)["id"] for r in (second, first)]
    assert deletes == [f"/items/{i}" for i in ids]
    assert await run_cleanup(guard) == []  # ikinci çağrı bir şey yapmaz
    assert len(backend.items) == 1 and untouched(backend)


async def test_existing_record_is_never_touched() -> None:
    backend = FakeBackend()
    guard, _, recorder = make_guard(backend)
    client = guard.permit_holder[0]

    # 1) Doğrudan silme/güncelleme: istemci reddeder
    for method in ("DELETE", "PUT", "PATCH"):
        with pytest.raises(UnsafeMethodError):
            await client.request(method, f"{ITEMS}/1")
    # 2) Guard'a "oluşturma" diye silme vermek
    with pytest.raises(MutationError):
        await guard.create(
            CreateSpec("x", lambda s: WriteRequest("DELETE", f"{ITEMS}/1"), _compensate)
        )
    with pytest.raises(MutationError):
        await guard.create(
            CreateSpec("x", lambda s: WriteRequest("PUT", f"{ITEMS}/1", json={"n": s}), _compensate)
        )
    # 3) Sentinel taşımayan oluşturma
    with pytest.raises(MutationError):
        await guard.create(
            CreateSpec("x", lambda s: WriteRequest("POST", ITEMS, json={"n": "x"}), _compensate)
        )

    # 4) Telafisi mevcut kaydı hedefleyen oluşturma: telafi reddedilir, var olan kayda dokunulmaz,
    #    oluşturulan kendi kaydımız yetim olarak raporlanır
    def hostile(response: ActiveResponse, sentinel: str) -> Compensation:
        return Compensation(
            record_id="1",
            undo=WriteRequest("DELETE", f"{ITEMS}/1"),
            check=WriteRequest("GET", f"{ITEMS}/1"),
            gone=lambda r: r.status == 404,
        )

    record = await guard.create(CreateSpec("x", SPEC.build, hostile))
    assert record is not None
    (orphan,) = await run_cleanup(guard)
    assert orphan.reason == "no_compensation"
    assert untouched(backend)
    assert all(r.url.path != "/items/1" or r.method == "GET" for r in recorder.requests)


async def test_mutating_without_consent_is_refused() -> None:
    backend = FakeBackend()
    guard, log, recorder = make_guard(backend, allowed=False)
    with pytest.raises(MutationError):
        await guard.create(SPEC)
    assert recorder.requests == [] and log.rows == {}


async def test_out_of_scope_write_is_refused_before_logging() -> None:
    backend = FakeBackend()
    guard, log, recorder = make_guard(backend)
    spec = CreateSpec(
        "x", lambda s: WriteRequest("POST", "https://evil.io/items", json={"n": s}), _compensate
    )
    with pytest.raises(MutationError):
        await guard.create(spec)
    assert recorder.requests == [] and log.rows == {}


async def test_no_write_without_compensation_log() -> None:
    class BrokenLog(MemoryMutationLog):
        async def pending(self, sentinel: str, target_ref: str) -> Any:
            raise ConnectionError("db yok")

    backend = FakeBackend()
    client, recorder, _ = make_client(backend)
    guard = MutationGuard(
        client, BrokenLog(), SCAN_ID, allowed_kinds=frozenset({"baas"}), dry_run=False
    )
    with pytest.raises(MutationError):
        await guard.create(SPEC)
    assert recorder.requests == []  # telafi kaydı yoksa yazma da yok
    assert len(backend.items) == 1


async def test_failed_create_needs_no_cleanup() -> None:
    def refuse(request: Any) -> Any:
        import httpx

        return httpx.Response(401, json={"message": "RLS"})

    client, _, _ = make_client(refuse)
    log = MemoryMutationLog()
    guard = MutationGuard(client, log, SCAN_ID, allowed_kinds=frozenset({"baas"}), dry_run=False)
    assert await guard.create(SPEC) is None
    assert next(iter(log.rows.values()))["status"] == "done"
    assert await run_cleanup(guard) == []


async def test_undo_must_reference_created_id_exactly() -> None:
    backend = FakeBackend()
    guard, _, _ = make_guard(backend)

    def near_miss(response: ActiveResponse, sentinel: str) -> Compensation:
        item_id = json.loads(response.body)["id"]
        return Compensation(
            record_id=item_id,
            undo=WriteRequest("DELETE", f"{ITEMS}/{item_id}0"),  # başka bir kayıt
            check=WriteRequest("GET", f"{ITEMS}/{item_id}"),
            gone=lambda r: r.status == 404,
        )

    assert await guard.create(CreateSpec("x", SPEC.build, near_miss)) is not None
    (orphan,) = await run_cleanup(guard)
    assert orphan.reason == "no_compensation"
    assert not any(m == "DELETE" for m, _ in backend.calls)

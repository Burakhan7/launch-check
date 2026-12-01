"""B2.7: rapordaki Seviye B bölümü ve 7 gün ücretsiz tekrar (PHASE3-ASAMA2 §7.2)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.auth.report import b_summary
from launchcheck.active.auth.vault import SessionVault, parse_vault_key
from launchcheck.db.models import Scan, ScanStatus, utcnow
from tests.active.test_orchestrator import Harness, fake_check, get_one, seed
from tests.active.test_phase3_api import p3, verified_id  # noqa: F401 (fixture)
from tests.active.test_session_setup import (  # noqa: F401 (fixture)
    VAULT_KEY,
    b3,
    paste,
    setup,
)
from tests.conftest import FakeQueue, FakeRedis

SM = async_sessionmaker[AsyncSession]
NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


def b(status: str, reason: str | None = None) -> dict[str, Any]:
    return {"status": status, "level": "B", **({"reason": reason} if reason else {})}


def summary(results: dict[str, Any], **kw: Any) -> dict[str, Any] | None:
    args: dict[str, Any] = {
        "level": "A+B",
        "options": {},
        "results": results,
        "status": "done",
        "finished_at": NOW - timedelta(days=1),
        "now": NOW,
        "retry_days": 7,
    }
    args.update(kw)
    return b_summary(**args)


def test_ran_without_session_problems_has_no_retry() -> None:
    s = summary({"x": b("safe"), "y": b("vulnerable"), "a": {"status": "safe"}})
    assert s is not None and s["state"] == "ran" and s["ran"] == 2 and s["vulnerable"] == 1
    assert s["retry"]["eligible"] is False


@pytest.mark.parametrize(
    ("results", "options", "state"),
    [
        ({"x": b("skipped", "b_skipped_by_user")}, {"b_skipped": True}, "user_skipped"),
        ({"x": b("skipped", "session_not_verified")}, {}, "not_run"),
        ({"x": b("safe"), "y": b("skipped", "session_expired")}, {}, "ran"),  # yarım kaldı
    ],
)
def test_not_run_or_partial_invites_free_retry(
    results: dict[str, Any], options: dict[str, Any], state: str
) -> None:
    s = summary(results, options=options)
    assert s is not None and s["state"] == state
    assert s["retry"]["eligible"] is True
    assert s["retry"]["until"].startswith("2026-12-07")


@pytest.mark.parametrize(
    "kw",
    [
        {"finished_at": NOW - timedelta(days=8)},  # pencere doldu
        {"options": {"b_retry_scan": "x"}},  # hak kullanıldı
        {"options": {"b_only": True}},  # tekrarın tekrarı yok
        {"status": "failed"},
    ],
)
def test_retry_not_eligible(kw: dict[str, Any]) -> None:
    s = summary({"x": b("skipped", "session_not_verified")}, **kw)
    assert s is not None and s["retry"]["eligible"] is False


def test_level_a_has_no_b_section() -> None:
    assert summary({}, level="A") is None


# --- orkestratör: yalnızca B tekrarı


async def test_b_only_scan_runs_only_level_b(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker, level="A+B", options={"b_only": True})
    h = Harness(sessionmaker, token)
    h.registry.register(fake_check("active.fake.public", get_one))
    h.registry.register(fake_check("active.fake.private", get_one, level="B"))
    results = (await h.run(scan_id)).meta["phase3"]["results"]
    assert set(results) == {"active.fake.private"}
    assert results["active.fake.private"]["level"] == "B"


# --- API


async def finish(sm: SM, scan_id: str, results: dict[str, Any]) -> None:
    async with sm() as s:
        scan = await s.get(Scan, uuid.UUID(scan_id))
        assert scan is not None
        scan.status = ScanStatus.DONE
        scan.finished_at = utcnow()
        scan.meta = {"phase3": {"results": results}}
        await s.commit()


async def test_report_shows_skipped_b_and_retry_runs_once(
    b3: AsyncClient,  # noqa: F811
    sessionmaker: SM,
    fake_redis: FakeRedis,
    queue: FakeQueue,
) -> None:
    vid = await verified_id(b3)
    first = await setup(b3, vid)
    await b3.post(f"/api/phase3/sessions/{first['setup_id']}/skip")
    created = await b3.post(
        "/api/phase3/scans",
        json={
            "verification_id": vid,
            "consent": True,
            "level": "A+B",
            "session_setup_id": first["setup_id"],
        },
    )
    scan_id = created.json()["scan_id"]
    await finish(
        sessionmaker,
        scan_id,
        {
            "active.authz.idor_read": b("skipped", "b_skipped_by_user"),
            "active.generic.x": {"status": "safe"},
        },
    )
    report = (await b3.get(f"/api/phase3/scans/{scan_id}")).json()
    level_b = report["level_b"]
    assert level_b["state"] == "user_skipped" and level_b["retry"]["eligible"] is True
    assert level_b["reason_texts"] and "atla" in level_b["reason_texts"][0]

    # Tekrar: yeni oturum kurulumu (geçerli) → yalnızca B, ücretsiz, aynı onay
    second = await setup(b3, vid)
    await paste(b3, second["setup_id"])
    retry = await b3.post(
        f"/api/phase3/scans/{scan_id}/retry-b", json={"session_setup_id": second["setup_id"]}
    )
    assert retry.status_code == 202, retry.text
    new_id = retry.json()["scan_id"]
    async with sessionmaker() as s:
        new = await s.get(Scan, uuid.UUID(new_id))
        old = await s.get(Scan, uuid.UUID(scan_id))
        assert new is not None and old is not None
        assert new.options["b_only"] is True and new.options["retry_of"] == scan_id
        assert new.consent_id == old.consent_id and new.scope == old.scope
        assert old.options["b_retry_scan"] == new_id
    vault = SessionVault(fake_redis, parse_vault_key(VAULT_KEY), 1800)
    assert "a" in await vault.get(new_id)
    assert [j for j in queue.jobs if j[1] == (new_id,)]

    # Hak bir kez
    third = await setup(b3, vid)
    await paste(b3, third["setup_id"])
    again = await b3.post(
        f"/api/phase3/scans/{scan_id}/retry-b", json={"session_setup_id": third["setup_id"]}
    )
    assert again.status_code == 409 and again.json()["error"]["code"] == "retry_not_available"
    shown = (await b3.get(f"/api/phase3/scans/{scan_id}")).json()["level_b"]["retry"]
    assert shown["eligible"] is False and shown["scan_id"] == new_id


async def test_retry_needs_valid_session(
    b3: AsyncClient,  # noqa: F811
    sessionmaker: SM,
) -> None:
    vid = await verified_id(b3)
    first = await setup(b3, vid)
    await b3.post(f"/api/phase3/sessions/{first['setup_id']}/skip")
    created = await b3.post(
        "/api/phase3/scans",
        json={
            "verification_id": vid,
            "consent": True,
            "level": "A+B",
            "session_setup_id": first["setup_id"],
        },
    )
    scan_id = created.json()["scan_id"]
    await finish(
        sessionmaker, scan_id, {"active.authz.idor_read": b("skipped", "b_skipped_by_user")}
    )
    empty = await setup(b3, vid)
    response = await b3.post(
        f"/api/phase3/scans/{scan_id}/retry-b", json={"session_setup_id": empty["setup_id"]}
    )
    assert response.status_code == 409 and response.json()["error"]["code"] == "sessions_not_ready"

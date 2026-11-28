"""Faz 3 tabloları da 7 günlük silmeye ve takılı tarama temizliğine dahil (§9)."""

import logging
from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.ownership.challenge import new_verification
from launchcheck.checks.base import TargetType
from launchcheck.db.models import (
    ActiveAudit,
    ConsentRecord,
    MutationLog,
    OwnershipVerification,
    Scan,
    ScanStatus,
    utcnow,
)
from launchcheck.worker.cron import StaleLimits, delete_expired_scans, fail_stale_scans

SM = async_sessionmaker[AsyncSession]


async def _count(session: AsyncSession, model: type) -> int:
    return int(await session.scalar(select(func.count()).select_from(model)) or 0)


async def seed(sm: SM, age_days: float, cleanup_status: str = "done") -> None:
    created = utcnow() - timedelta(days=age_days)
    async with sm() as session:
        v = new_verification("https://siten.com", "siten.com", 24)
        v.created_at = created
        consent = ConsentRecord(
            scope={"origins": ["https://siten.com"]},
            level="A",
            consent_text_version="1",
            ip_hash="x" * 64,
            created_at=created,
        )
        session.add_all([v, consent])
        await session.flush()
        scan = Scan(
            target_type=TargetType.WEB,
            target_label="https://siten.com",
            status=ScanStatus.DONE,
            phase=3,
            ownership_id=v.id,
            consent_id=consent.id,
            created_at=created,
        )
        session.add(scan)
        await session.flush()
        session.add(
            MutationLog(
                scan_id=scan.id,
                sentinel="launchcheck-test-x",
                target_ref="https://siten.com/items",
                cleanup_status=cleanup_status,
            )
        )
        session.add(
            ActiveAudit(scan_id=scan.id, method="GET", url_template="u", status=200, duration_ms=1)
        )
        await session.commit()


async def test_expired_phase3_data_is_deleted_recent_kept(
    sessionmaker: SM, caplog: pytest.LogCaptureFixture
) -> None:
    await seed(sessionmaker, age_days=8, cleanup_status="failed")
    await seed(sessionmaker, age_days=1)
    with caplog.at_level(logging.WARNING):
        assert await delete_expired_scans(sessionmaker, retention_days=7) == 1
    async with sessionmaker() as session:
        for model in (Scan, ConsentRecord, OwnershipVerification, MutationLog, ActiveAudit):
            assert await _count(session, model) == 1, model.__name__
    # Silinen taramada temizlenemeyen test kaydı vardı: uyarı (tanımlayıcı olmadan)
    assert "1 temizlenemeyen" in caplog.text and "launchcheck-test-x" not in caplog.text


async def test_old_unreferenced_verification_deleted_even_without_scans(sessionmaker: SM) -> None:
    async with sessionmaker() as session:
        v = new_verification("https://siten.com", "siten.com", 24)
        v.created_at = utcnow() - timedelta(days=9)
        session.add(v)
        await session.commit()
    assert await delete_expired_scans(sessionmaker, retention_days=7) == 0
    async with sessionmaker() as session:
        assert await _count(session, OwnershipVerification) == 0


async def test_stuck_phase3_scan_is_failed(sessionmaker: SM) -> None:
    async with sessionmaker() as session:
        scan = Scan(
            target_type=TargetType.WEB,
            target_label="https://siten.com",
            status=ScanStatus.RUNNING,
            phase=3,
            started_at=utcnow() - timedelta(hours=2),
        )
        session.add(scan)
        await session.commit()
    limits = StaleLimits(quick_s=900, active_queued_s=3600, active_running_s=1920)
    assert await fail_stale_scans(sessionmaker, limits) == 1

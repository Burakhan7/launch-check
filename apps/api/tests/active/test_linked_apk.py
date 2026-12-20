"""Sunucuyu kullanan mobil uygulamanın (bağlı APK taraması) giriş servisleri: kurulum ekranı
bunlarla mobil yöntemi öne alır. Derin tarama (Faz 2) bağı üst Faz 1 taramasından okur."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.linked_apk import linked_apk_backends
from launchcheck.checks.base import TargetType
from launchcheck.db.models import Scan, ScanStatus, utcnow
from tests.active.helpers import SITE

SM = async_sessionmaker[AsyncSession]


async def _apk(session: AsyncSession) -> Scan:
    apk = Scan(
        target_type=TargetType.APK,
        target_label="com.example.app",
        status=ScanStatus.DONE,
        phase=1,
        meta={"firebase": {"project_id": "demo-proj"}, "api_endpoints": []},
        finished_at=utcnow(),
    )
    session.add(apk)
    await session.flush()
    return apk


async def test_backends_come_from_the_linked_apk(sessionmaker: SM) -> None:
    async with sessionmaker() as session:
        apk = await _apk(session)
        session.add(
            Scan(
                target_type=TargetType.WEB,
                target_label=SITE,
                status=ScanStatus.DONE,
                phase=1,
                options={"mode": "api", "linked_scan_id": str(apk.id)},
                finished_at=utcnow(),
            )
        )
        await session.commit()
        assert await linked_apk_backends(session, SITE) == ["firebase"]


async def test_deep_scan_reads_the_link_from_its_parent(sessionmaker: SM) -> None:
    async with sessionmaker() as session:
        apk = await _apk(session)
        parent = Scan(
            target_type=TargetType.WEB,
            target_label=SITE,
            status=ScanStatus.DONE,
            phase=1,
            options={"mode": "api", "linked_scan_id": str(apk.id)},
            finished_at=utcnow(),
        )
        session.add(parent)
        await session.flush()
        session.add(
            Scan(
                target_type=TargetType.WEB,
                target_label=SITE,
                status=ScanStatus.DONE,
                phase=2,
                parent_scan_id=parent.id,
                finished_at=utcnow(),
            )
        )
        await session.commit()
        assert await linked_apk_backends(session, SITE) == ["firebase"]


async def test_no_linked_apk_means_no_backends(sessionmaker: SM) -> None:
    async with sessionmaker() as session:
        session.add(
            Scan(
                target_type=TargetType.WEB,
                target_label=SITE,
                status=ScanStatus.DONE,
                phase=1,
                finished_at=utcnow(),
            )
        )
        await session.commit()
        assert await linked_apk_backends(session, SITE) == []
        assert await linked_apk_backends(session, "https://baska.example.com") == []

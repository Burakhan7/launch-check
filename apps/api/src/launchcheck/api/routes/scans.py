import asyncio
import logging
import re
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from launchcheck.api.deep_queue import queue_info
from launchcheck.api.deps import get_url_guard, rate_limit
from launchcheck.api.errors import ApiError
from launchcheck.api.partner import find_partner
from launchcheck.api.queue import RUN_SCAN_JOB, JobQueue, get_queue
from launchcheck.api.report import build_report
from launchcheck.api.schemas import ScanCreated, ScanReport, WebScanRequest
from launchcheck.checks.base import SCAN_MODE_API, TargetType
from launchcheck.checks.registry import load_builtin_checks
from launchcheck.collectors.backend_hosts import scannable_hosts
from launchcheck.config import get_settings
from launchcheck.db.models import FindingRow, Scan, ScanAsset, ScanStatus
from launchcheck.db.session import get_session
from launchcheck.i18n import normalize_lang
from launchcheck.security.ssrf import UrlGuard
from launchcheck.security.upload import (
    UploadError,
    ZipLimits,
    delete_upload,
    inspect_zip,
    save_upload,
    validate_filename,
)
from launchcheck.security.url import TargetValidationError, normalize_target_url

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/scans", tags=["scans"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
GuardDep = Annotated[UrlGuard, Depends(get_url_guard)]
web_rate_limit = rate_limit("web", lambda: get_settings().rate_limit_web_per_hour)
apk_rate_limit = rate_limit("apk", lambda: get_settings().rate_limit_apk_per_hour)


async def _enqueue(
    session: AsyncSession, queue: JobQueue, scan: Scan, args: dict[str, Any]
) -> None:
    try:
        await queue.enqueue_job(RUN_SCAN_JOB, str(scan.id), args, _job_id=str(scan.id))
    except Exception as exc:
        logger.error("kuyruğa eklenemedi (%s)", type(exc).__name__)
        scan.status = ScanStatus.FAILED
        scan.error_code = "queue_unavailable"
        await session.commit()
        raise ApiError("queue_unavailable", 503) from exc


@router.post(
    "/web", status_code=202, response_model=ScanCreated, dependencies=[Depends(web_rate_limit)]
)
async def create_web_scan(
    body: WebScanRequest, session: SessionDep, queue: QueueDep, guard: GuardDep
) -> ScanCreated:
    try:
        target = normalize_target_url(body.url)
        # Erken geri bildirim için DNS + IP kontrolü. Worker bağlantı anında tekrar doğrular.
        await guard.resolve_public(target.host, target.port)
    except TargetValidationError as exc:
        raise ApiError(exc.code, 403 if exc.code == "origin_blocked" else 400) from exc

    apk = await _apk_for_backend(session, body.apk_scan_id, target.host)
    scan = Scan(target_type=TargetType.WEB, target_label=target.origin, status=ScanStatus.QUEUED)
    args: dict[str, Any] = {"url": target.url}
    if apk is not None:
        scan.options = {"mode": SCAN_MODE_API, "linked_scan_id": str(apk.id)}
        args["mode"] = SCAN_MODE_API
    session.add(scan)
    await session.flush()
    if apk is not None and not (apk.options or {}).get("linked_scan_id"):
        # APK zaten bir site raporuna bağlıysa o bağ korunur; sunucu taraması tek yönlü bağlanır.
        apk.options = {**(apk.options or {}), "linked_scan_id": str(scan.id)}
    await session.commit()
    # Tam URL DB'ye yazılmaz, sadece job argümanı olarak kuyruğa gider.
    await _enqueue(session, queue, scan, args)
    return ScanCreated(scan_id=scan.id)


async def _apk_for_backend(session: AsyncSession, raw: str, host: str) -> Scan | None:
    """APK raporundan başlatılan sunucu taraması: host, o raporun önerdiği sunuculardan biri
    olmalı (bağlantı başka sitelere API modu tarama açmak için kullanılamasın)."""
    text = raw.strip()
    if not text:
        return None
    parsed = _scan_id_in(text)
    apk = await session.get(Scan, parsed) if parsed is not None else None
    if apk is None or apk.target_type != TargetType.APK or apk.status != ScanStatus.DONE:
        raise ApiError("link_not_found", 400)
    if host.lower() not in scannable_hosts(apk.meta):
        raise ApiError("host_not_in_apk", 400)
    return apk


async def _store_apk(file: UploadFile) -> Path:
    settings = get_settings()
    upload_dir = Path(settings.upload_dir)
    path = await save_upload(file, upload_dir, settings.max_apk_bytes)
    limits = ZipLimits(
        max_entries=settings.max_apk_entries,
        max_uncompressed_bytes=settings.max_apk_uncompressed_bytes,
        max_compression_ratio=settings.max_apk_compression_ratio,
    )
    try:
        await asyncio.to_thread(inspect_zip, path, limits)
    except UploadError:
        delete_upload(path.name, upload_dir)
        raise
    return path


def _scan_id_in(value: str) -> uuid.UUID | None:
    match = re.search(
        r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
        value,
    )
    if match is None:
        return None
    return uuid.UUID(match.group(0))


async def _linked_web(session: AsyncSession, raw: str) -> Scan | None:
    text = raw.strip()
    if not text:
        return None
    parsed = _scan_id_in(text)
    if parsed is None:
        raise ApiError("link_not_found", 400)
    web = await session.get(Scan, parsed)
    if web is None or web.target_type != TargetType.WEB:
        raise ApiError("link_not_found", 400)
    return web


@router.post(
    "/apk", status_code=202, response_model=ScanCreated, dependencies=[Depends(apk_rate_limit)]
)
async def create_apk_scan(
    session: SessionDep,
    queue: QueueDep,
    file: Annotated[UploadFile, File()],
    consent: Annotated[bool, Form()] = False,
    web_scan_id: Annotated[str, Form()] = "",
) -> ScanCreated:
    """APK yüklemesi. Dosya adı saklanmaz; target_label tarama sonunda paket adı olur."""
    if not consent:
        raise ApiError("consent_required", 400)
    linked = await _linked_web(session, web_scan_id)
    try:
        validate_filename(file.filename)
        path = await _store_apk(file)
    except UploadError as exc:
        raise ApiError(exc.code, 413 if exc.code == "apk_too_large" else 400) from exc
    finally:
        await file.close()
    scan = Scan(target_type=TargetType.APK, target_label="", status=ScanStatus.QUEUED)
    if linked is not None:
        scan.options = {"linked_scan_id": str(linked.id)}
    session.add(scan)
    await session.flush()
    if linked is not None:
        linked.options = {**(linked.options or {}), "linked_scan_id": str(scan.id)}
    await session.commit()
    try:
        await _enqueue(session, queue, scan, {"upload_path": path.name})
    except ApiError:
        delete_upload(path.name, Path(get_settings().upload_dir))
        raise
    return ScanCreated(scan_id=scan.id)


@router.get("/{scan_id}", response_model=ScanReport)
async def get_scan(
    scan_id: str,
    session: SessionDep,
    lang: Annotated[str | None, Query(max_length=16)] = None,
) -> ScanReport:
    try:
        parsed_id = uuid.UUID(scan_id)
    except ValueError as exc:
        raise ApiError("not_found", 404) from exc

    scan = await session.get(Scan, parsed_id)
    if scan is None:
        raise ApiError("not_found", 404)
    rows = list(
        (await session.scalars(select(FindingRow).where(FindingRow.scan_id == scan.id))).all()
    )
    settings = get_settings()
    parent = await session.get(Scan, scan.parent_scan_id) if scan.parent_scan_id else None
    assets: list[ScanAsset] = []
    previous = None
    if scan.phase == 2:
        assets = list(
            (await session.scalars(select(ScanAsset).where(ScanAsset.scan_id == scan.id))).all()
        )
        before = await session.get(Scan, scan.compare_to_id) if scan.compare_to_id else None
        if before is not None:
            before_rows = list(
                (
                    await session.scalars(select(FindingRow).where(FindingRow.scan_id == before.id))
                ).all()
            )
            previous = (before, before_rows)
    partner = await find_partner(session, scan, parent)
    return build_report(
        scan,
        rows,
        registry=load_builtin_checks(),
        lang=normalize_lang(lang),
        retention_days=settings.report_retention_days,
        parent=parent,
        queue=await queue_info(session, scan, settings.deep_default_duration_s),
        assets=assets,
        previous=previous,
        partner=partner,
    )

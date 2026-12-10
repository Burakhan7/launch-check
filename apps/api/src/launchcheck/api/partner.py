"""İki taramanın haritasını okuma anında birleştirir. Yeni istek yok."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from launchcheck.active.join import keys_from_apk, keys_from_web, pick_partner
from launchcheck.active.surface import build_surface
from launchcheck.checks.base import TargetType
from launchcheck.config import get_settings
from launchcheck.db.models import FindingRow, Scan, ScanStatus


def _rows(rows: list[FindingRow]) -> list[dict[str, Any]]:
    return [{"check_id": row.check_id, "evidence": row.evidence or {}} for row in rows]


def _keys(scan: Scan, parent: Scan | None, findings: list[dict[str, Any]]) -> dict[str, Any]:
    if scan.target_type == TargetType.APK:
        return keys_from_apk(scan.meta, findings)
    return keys_from_web(
        scan.target_label,
        scan.meta,
        parent.meta if parent is not None else None,
        findings,
        None,
    )


def _card(scan: Scan, parent: Scan | None) -> dict[str, Any]:
    linked = (scan.options or {}).get("linked_scan_id")
    if parent is not None and not linked:
        linked = (parent.options or {}).get("linked_scan_id")
    kind = "apk" if scan.target_type == TargetType.APK else "web"
    return {
        "id": str(scan.id),
        "type": kind,
        "linked_to": str(linked) if linked else "",
        "keys": _keys(scan, parent, []),
        "scan": scan,
    }


async def _findings(session: AsyncSession, scan_id: uuid.UUID) -> list[FindingRow]:
    return list(
        (await session.scalars(select(FindingRow).where(FindingRow.scan_id == scan_id))).all()
    )


async def _rich_web(session: AsyncSession, scan: Scan) -> tuple[Scan, Scan | None]:
    """Faz 2 varsa onun haritası daha dolu. Faz 1 ebeveyn meta'sı kimlik için durur."""
    if scan.phase == 2:
        parent = await session.get(Scan, scan.parent_scan_id) if scan.parent_scan_id else None
        return scan, parent
    child = await session.scalar(
        select(Scan)
        .where(
            Scan.parent_scan_id == scan.id,
            Scan.phase == 2,
            Scan.status == ScanStatus.DONE,
        )
        .order_by(Scan.finished_at.desc())
        .limit(1)
    )
    if child is not None:
        return child, scan
    return scan, None


async def find_partner(
    session: AsyncSession, scan: Scan, parent: Scan | None
) -> tuple[Scan, Scan | None, list[FindingRow]] | None:
    """Eş tarama: açık bağ, yoksa son taramalar arasında güçlü kimlik. Yoksa None."""
    if scan.status != ScanStatus.DONE:
        return None
    current = _card(scan, parent)
    wanted = TargetType.WEB if scan.target_type == TargetType.APK else TargetType.APK
    explicit: list[Scan] = []
    linked = current["linked_to"]
    if linked:
        try:
            other = await session.get(Scan, uuid.UUID(linked))
        except ValueError:
            other = None
        if other is not None and other.status == ScanStatus.DONE and other.target_type == wanted:
            explicit.append(other)
    limit = get_settings().surface_join_lookback
    recent = list(
        (
            await session.scalars(
                select(Scan)
                .where(
                    Scan.target_type == wanted,
                    Scan.status == ScanStatus.DONE,
                    Scan.id != scan.id,
                )
                .order_by(Scan.finished_at.desc())
                .limit(limit)
            )
        ).all()
    )
    cards = [_card(item, None) for item in explicit]
    seen = {card["id"] for card in cards}
    for item in recent:
        if str(item.id) not in seen:
            cards.append(_card(item, None))
    chosen = pick_partner(current, cards)
    if chosen is None:
        return None
    partner: Scan = chosen["scan"]
    partner_parent = None
    if partner.target_type == TargetType.WEB:
        partner, partner_parent = await _rich_web(session, partner)
    return partner, partner_parent, await _findings(session, partner.id)


def join_report_surface(
    scan: Scan,
    parent: Scan | None,
    rows: list[FindingRow],
    surface: dict[str, Any] | None,
    partner: Scan,
    partner_parent: Scan | None,
    partner_rows: list[FindingRow],
    linked_via: Scan | None = None,
) -> dict[str, Any] | None:
    from launchcheck.active.join import joined_or_original

    web_scan, web_parent, web_rows, web_surface = scan, parent, rows, surface
    apk_scan, apk_rows = partner, partner_rows
    if scan.target_type == TargetType.APK:
        web_scan, web_parent, web_rows = partner, partner_parent, partner_rows
        apk_scan, apk_rows = scan, rows
        web_surface = None
        if partner.phase == 2:
            meta = partner.meta or {}
            web_surface = build_surface(
                mode="observed",
                site_origin=partner.target_label,
                gates=meta.get("gates"),
                routes=meta.get("routes"),
                second_hosts=meta.get("second_hosts"),
            ).to_json()
    elif scan.phase == 3 and partner_parent is not None:
        web_parent = partner_parent
    web = keys_from_web(
        web_scan.target_label,
        web_scan.meta,
        web_parent.meta if web_parent is not None else None,
        _rows(web_rows),
        web_surface,
    )
    apk = keys_from_apk(apk_scan.meta, _rows(apk_rows))
    force = _explicit(scan, parent, partner, linked_via)
    return joined_or_original(web_surface, web, apk, force=force)


def _explicit(*scans: Scan | None) -> bool:
    known = [item for item in scans if item is not None]
    ids = {str(item.id) for item in known}
    for item in known:
        linked = str((item.options or {}).get("linked_scan_id") or "")
        if linked and linked in ids and linked != str(item.id):
            return True
    return False

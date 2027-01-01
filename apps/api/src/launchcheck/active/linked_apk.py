"""Bir web/API sunucusunu kullanan mobil uygulamanın (bağlı APK taraması) bilgileri.

API sunucusunun kökü sayfa döndürmediği için ana sayfa keşfi uygulamanın adreslerini ve giriş
servisini bulamaz. Sunucu taraması bir APK raporundan başlatıldıysa (`options.linked_scan_id`) APK
taramasının bulduğu bu sunucuya giden yollar ve kullanılan backend'ler buradan okunur. Yalnızca
yol ve varlık bilgisi: anahtar ya da başka bir değer taşınmaz.
"""

import uuid
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from launchcheck.checks.base import TargetType
from launchcheck.db.models import Scan, ScanStatus


async def latest_passive_scan(session: AsyncSession, origin: str) -> Scan | None:
    """Aynı origin'in en son tamamlanmış Faz 1/2 taraması."""
    return await session.scalar(
        select(Scan)
        .where(
            Scan.target_label == origin,
            Scan.target_type == TargetType.WEB,
            Scan.phase.in_([1, 2]),
            Scan.status == ScanStatus.DONE,
        )
        .order_by(Scan.phase.desc(), Scan.finished_at.desc())
        .limit(1)
    )


async def _linked_id(session: AsyncSession, scan: Scan) -> str | None:
    """Bağ taramanın kendisinde ya da (derin tarama ise) üst Faz 1 taramasında durur."""
    linked = (scan.options or {}).get("linked_scan_id")
    if not linked and scan.parent_scan_id:
        parent = await session.get(Scan, scan.parent_scan_id)
        linked = (parent.options or {}).get("linked_scan_id") if parent is not None else None
    return str(linked) if linked else None


async def linked_apk(session: AsyncSession, scan: Scan, origin: str) -> dict[str, Any] | None:
    """Kaynak taramaya bağlı tamamlanmış APK taramasının bu sunucuya giden yolları ve
    kullandığı giriş/veri servisleri (firebase, supabase)."""
    linked = await _linked_id(session, scan)
    if not linked:
        return None
    try:
        apk = await session.get(Scan, uuid.UUID(linked))
    except ValueError:
        return None
    if apk is None or apk.target_type != TargetType.APK or apk.status != ScanStatus.DONE:
        return None
    meta = apk.meta or {}
    host = (urlsplit(origin).hostname or origin).lower()
    paths = [
        str(item.get("path") or "")
        for item in meta.get("api_endpoints") or []
        if isinstance(item, dict) and str(item.get("host") or "").lower() == host
    ]
    backends = []
    if (meta.get("firebase") or {}).get("project_id") or meta.get("firebase_project_ids"):
        backends.append("firebase")
    if meta.get("supabase_urls"):
        backends.append("supabase")
    return {"scan_id": str(apk.id), "paths": paths, "backends": backends}


def web_endpoints(meta: dict[str, Any] | None) -> list[dict[str, str]]:
    """Faz 2 taramasının gördüğü API uçları: tarayıcının attığı istekler (`gates.api_endpoints`)
    ve menüde olmayan yüksek güvenli adresler (`routes.endpoints`). Yalnızca host, yol ve yöntem;
    değer taşınmaz. Kapsam kararı aktif testte verilir."""
    meta = meta or {}
    out: list[dict[str, str]] = []
    for item in (meta.get("gates") or {}).get("api_endpoints") or []:
        if isinstance(item, dict):
            out.append(
                {
                    "host": str(item.get("host") or ""),
                    "path": str(item.get("path") or ""),
                    "method": str(item.get("method") or ""),
                }
            )
    for item in (meta.get("routes") or {}).get("endpoints") or []:
        if isinstance(item, dict):
            out.append(
                {
                    "host": urlsplit(str(item.get("origin") or "")).netloc,
                    "path": str(item.get("path") or ""),
                    "method": str(item.get("method") or ""),
                }
            )
    for item in (meta.get("routes") or {}).get("offsite") or []:
        if isinstance(item, dict):
            out.append(
                {
                    "host": str(item.get("host") or ""),
                    "path": str(item.get("path") or ""),
                    "method": "",
                }
            )
    return out


async def linked_apk_backends(session: AsyncSession, origin: str) -> list[str]:
    """Kurulum ekranı için: sunucuyu kullanan mobil uygulamada görülen giriş servisleri."""
    scan = await latest_passive_scan(session, origin)
    if scan is None:
        return []
    apk = await linked_apk(session, scan, origin)
    return list(apk["backends"]) if apk else []

"""APK'dan bulunan sunucunun API modunda taranması (APK revizyonu, adım 2)."""

import uuid

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.checks.base import SCAN_MODE_API, TargetType
from launchcheck.checks.registry import load_builtin_checks
from launchcheck.collectors.backend_hosts import backend_hosts, scannable_hosts
from launchcheck.db.models import Scan, ScanStatus
from tests.conftest import FakeQueue

APK_META = {
    "backend_hosts": ["api.luviaapp.uk"],
    "api_endpoints": [{"host": "api.luviaapp.uk", "path": "/v1"}],
}


def test_backend_hosts_skip_third_parties() -> None:
    text = (
        '"https://firestore.googleapis.com/v1" "https://schemas.android.com/x" '
        '"https://api.openweathermap.org/data" "https://api.luviaapp.uk/v1/photos" '
        '"https://abc.supabase.co/rest" "https://10.0.2.2/api" "https://localhost/x" '
        '"https://abc123.execute-api.eu-west-1.amazonaws.com/prod" '
        '"https://cognito-idp.eu-west-1.amazonaws.com/" "https://api.luviaapp.uk/v2" '
        '"https://www.recaptcha.net/recaptcha/api.js" "https://dl.google.com/x" '
        '"https://redirector.gvt1.com/edgedl"'
    )
    assert backend_hosts([text]) == [
        "api.luviaapp.uk",
        "abc123.execute-api.eu-west-1.amazonaws.com",
    ]


def test_scannable_hosts_fallback_for_older_reports() -> None:
    meta = {"api_endpoints": [{"host": "maps.googleapis.com"}, {"host": "api.myapp.com"}]}
    assert scannable_hosts(meta) == ["api.myapp.com"]
    assert scannable_hosts({"backend_hosts": ["www.google.com", "api.myapp.com"]}) == [
        "api.myapp.com"
    ]


def test_api_mode_runs_only_server_checks() -> None:
    registry = load_builtin_checks()
    api = registry.for_scan(TargetType.WEB, 1, SCAN_MODE_API)
    ids = {c.id for c in api}
    assert "web.files.env_exposed" in ids
    assert "web.headers.hsts_missing" in ids
    assert not ids & {"web.seo.noindex_left", "web.legal.privacy_missing", "web.meta.og_missing"}
    assert len(registry.for_scan(TargetType.WEB, 1, None)) > len(api)
    # CORS kontrolü sadece API modunda çalışır
    assert "web.headers.cors_permissive" in ids
    normal = {c.id for c in registry.for_scan(TargetType.WEB, 1, None)}
    assert "web.headers.cors_permissive" not in normal


async def _apk(sessionmaker: async_sessionmaker[AsyncSession], **kwargs: object) -> Scan:
    async with sessionmaker() as s:
        apk = Scan(
            target_type=TargetType.APK,
            target_label="com.bglabs.luvia",
            status=kwargs.get("status", ScanStatus.DONE),
            meta=APK_META,
            options=kwargs.get("options"),
        )
        s.add(apk)
        await s.commit()
        return apk


async def test_backend_scan_from_apk_report(
    client: AsyncClient, queue: FakeQueue, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    apk = await _apk(sessionmaker)
    resp = await client.post(
        "/api/scans/web", json={"url": "https://api.luviaapp.uk", "apk_scan_id": str(apk.id)}
    )
    assert resp.status_code == 202
    scan_id = uuid.UUID(resp.json()["scan_id"])
    async with sessionmaker() as s:
        web = await s.get(Scan, scan_id)
        linked_apk = await s.get(Scan, apk.id)
    assert web is not None and linked_apk is not None
    assert web.options == {"mode": SCAN_MODE_API, "linked_scan_id": str(apk.id)}
    assert (linked_apk.options or {}).get("linked_scan_id") == str(scan_id)
    _, args, _ = queue.jobs[0]
    assert args == (str(scan_id), {"url": "https://api.luviaapp.uk/", "mode": SCAN_MODE_API})


async def test_backend_scan_keeps_existing_site_link(
    client: AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    site = str(uuid.uuid4())
    apk = await _apk(sessionmaker, options={"linked_scan_id": site})
    resp = await client.post(
        "/api/scans/web", json={"url": "https://api.luviaapp.uk", "apk_scan_id": str(apk.id)}
    )
    assert resp.status_code == 202
    async with sessionmaker() as s:
        linked_apk = await s.get(Scan, apk.id)
    assert linked_apk is not None and linked_apk.options == {"linked_scan_id": site}


async def test_backend_scan_rejects_other_hosts(
    client: AsyncClient, queue: FakeQueue, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    apk = await _apk(sessionmaker)
    resp = await client.post(
        "/api/scans/web", json={"url": "https://example.com", "apk_scan_id": str(apk.id)}
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "host_not_in_apk"
    unknown = await client.post(
        "/api/scans/web", json={"url": "https://api.luviaapp.uk", "apk_scan_id": "x"}
    )
    assert unknown.json()["error"]["code"] == "link_not_found"
    assert queue.jobs == []

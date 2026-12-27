"""§10, §14 API: sahiplik ve onay ön koşulları, değiştirilemez onay kaydı, iptal, olaylar."""

import hashlib
import hmac
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.engine.killswitch import abort_key
from launchcheck.api.queue import ACTIVE_QUEUE, RUN_ACTIVE_SCAN_JOB
from launchcheck.checks.base import TargetType
from launchcheck.config import get_settings
from launchcheck.db.models import (
    ActiveAudit,
    AppendOnlyError,
    ConsentRecord,
    OwnershipVerification,
    Scan,
    ScanEvent,
    ScanStatus,
    utcnow,
)
from launchcheck.main import app
from tests.active.helpers import FakeDns
from tests.conftest import FakeQueue, FakeRedis

SALT = "test-tuz-sabit"
SM = async_sessionmaker[AsyncSession]


@pytest.fixture
async def p3(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, fake_redis: FakeRedis
) -> AsyncIterator[AsyncClient]:
    settings = get_settings()
    monkeypatch.setattr(settings, "phase3_enabled", True)
    monkeypatch.setattr(settings, "phase3_consent_ip_salt", SALT)
    saved = {k: getattr(app.state, k, None) for k in ("redis", "phase3_dns")}
    app.state.redis = fake_redis
    app.state.phase3_dns = FakeDns()
    yield client
    for key, value in saved.items():
        setattr(app.state, key, value)


async def start(c: AsyncClient, origin: str = "https://siten.com") -> dict[str, Any]:
    response = await c.post("/api/phase3/verify/start", json={"origin": origin})
    assert response.status_code == 201, response.text
    return dict(response.json())


async def verified_id(c: AsyncClient) -> str:
    data = await start(c)
    app.state.phase3_dns.records[data["dns_record"]["host"]] = [data["dns_record"]["value"]]
    check = await c.post(
        "/api/phase3/verify/check", json={"verification_id": data["verification_id"]}
    )
    assert check.json()["status"] == "verified"
    return str(data["verification_id"])


async def test_disabled_by_default_returns_404(client: AsyncClient) -> None:
    assert not get_settings().phase3_enabled
    response = await client.post("/api/phase3/verify/start", json={"origin": "siten.com"})
    assert response.status_code == 404


async def test_verify_start_returns_txt_record(p3: AsyncClient) -> None:
    data = await start(p3, "https://api.siten.com/giris")
    assert data["origin"] == "https://api.siten.com"
    assert data["dns_record"]["host"] == "_launchcheck.siten.com"
    assert data["dns_record"]["type"] == "TXT"
    assert data["dns_record"]["value"].startswith("launchcheck-verify=lc_verify_")


@pytest.mark.parametrize(
    ("origin", "status", "code"),
    [
        ("https://93.184.216.34", 400, "ownership_ip_not_supported"),
        ("ftp://siten.com", 400, "url_scheme_not_allowed"),
    ],
)
async def test_verify_start_rejects(p3: AsyncClient, origin: str, status: int, code: str) -> None:
    response = await p3.post("/api/phase3/verify/start", json={"origin": origin})
    assert response.status_code == status and response.json()["error"]["code"] == code


def serve_proof(monkeypatch: pytest.MonkeyPatch, routes: dict[str, tuple[int, str]]) -> list[str]:
    """Sahte site: url → (durum, gövde); diğer yollar 404."""
    calls: list[str] = []

    async def get(url: str) -> tuple[int, str, str | None]:
        calls.append(url)
        status, body = routes.get(url, (404, "Not Found"))
        return status, body, None

    monkeypatch.setattr(app.state, "phase3_proof_get", get, raising=False)
    return calls


async def test_verify_start_offers_file_and_meta(p3: AsyncClient) -> None:
    data = await start(p3)
    token = data["dns_record"]["value"].removeprefix("launchcheck-verify=")
    assert data["dns_available"] is True
    assert data["http_file"] == {
        "url": "https://siten.com/.well-known/launchcheck.txt",
        "path": "/.well-known/launchcheck.txt",
        "content": token,
    }
    assert data["meta_tag"]["html"] == f'<meta name="launchcheck-verification" content="{token}">'


async def test_shared_hosting_starts_without_dns(p3: AsyncClient) -> None:
    data = await start(p3, "https://benim-app.vercel.app")
    assert data["origin"] == "https://benim-app.vercel.app"
    assert data["dns_available"] is False and data["dns_record"] is None
    assert data["http_file"]["url"] == "https://benim-app.vercel.app/.well-known/launchcheck.txt"


async def test_verify_check_by_file(p3: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    data = await start(p3, "https://benim-app.vercel.app")
    calls = serve_proof(
        monkeypatch, {data["http_file"]["url"]: (200, data["http_file"]["content"])}
    )
    response = await p3.post(
        "/api/phase3/verify/check", json={"verification_id": data["verification_id"]}
    )
    body = response.json()
    assert body["status"] == "verified" and body["method"] == "http_file"
    assert body["ownership_expires_at"] is not None
    assert calls == [data["http_file"]["url"]]


async def test_verify_check_reports_each_method(
    p3: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = await start(p3)
    serve_proof(monkeypatch, {"https://siten.com/": (200, "<html><head></head></html>")})
    response = await p3.post(
        "/api/phase3/verify/check", json={"verification_id": data["verification_id"]}
    )
    body = response.json()
    assert body["status"] == "pending" and body["method"] is None
    assert body["errors"] == {
        "http_file": "http_file_not_found",
        "meta_tag": "meta_not_found",
        "dns_txt": "txt_not_found",
    }


async def test_restart_keeps_token_for_the_same_browser(
    p3: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Doğrulamayı yeniden başlatmak token'ı değiştirmez (dosya her denemede güncellenmesin);
    yalnızca önceki doğrulamanın kimliğini bilen tarayıcı için, aynı adreste."""
    first = await start(p3)
    again = await p3.post(
        "/api/phase3/verify/start",
        json={"origin": "https://siten.com", "previous_verification_id": first["verification_id"]},
    )
    assert again.status_code == 201
    body = again.json()
    assert body["verification_id"] == first["verification_id"]
    assert body["http_file"]["content"] == first["http_file"]["content"]
    assert body["status"] == "pending"
    # Başka ağdan, kimliği olmayan biri (aynı adres) yeni token alır: sitedeki token'la kayıt
    # doğrulatamaz
    async with other_network() as stranger_client:
        stranger = await start(stranger_client)
    assert stranger["http_file"]["content"] != first["http_file"]["content"]
    # Başka adres için önceki kimlik kullanılmaz
    other = await p3.post(
        "/api/phase3/verify/start",
        json={"origin": "https://baska.com", "previous_verification_id": first["verification_id"]},
    )
    assert other.json()["verification_id"] != first["verification_id"]


def other_network(host: str = "203.0.113.9") -> AsyncClient:
    """Başka bir internet bağlantısından gelen istemci (varsayılan istemci 127.0.0.1)."""
    return AsyncClient(
        transport=ASGITransport(app=app, client=(host, 40000)), base_url="http://test"
    )


async def test_same_network_other_browser_gets_same_token(p3: AsyncClient) -> None:
    """Aynı ağdan, doğrulama kimliği olmayan başka bir tarayıcı/cihaz aynı adres için aynı kaydı
    ve token'ı alır (karar 2026-12-28); başka ağ yeni token alır."""
    first = await start(p3)
    second = await start(p3)  # kimlik yok, aynı ağ
    assert second["verification_id"] == first["verification_id"]
    assert second["http_file"]["content"] == first["http_file"]["content"]
    async with other_network() as other:
        third = await start(other)
    assert third["verification_id"] != first["verification_id"]
    assert third["http_file"]["content"] != first["http_file"]["content"]
    # Aynı ağ, başka adres: ayrı kayıt
    elsewhere = await start(p3, "https://baska.com")
    assert elsewhere["verification_id"] != first["verification_id"]


async def test_verified_on_same_network_skips_step_in_other_browser(
    p3: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = await start(p3)
    serve_proof(monkeypatch, {first["http_file"]["url"]: (200, first["http_file"]["content"])})
    await p3.post("/api/phase3/verify/check", json={"verification_id": first["verification_id"]})
    again = await start(p3)
    assert again["verification_id"] == first["verification_id"]
    assert again["status"] == "verified" and again["method"] == "http_file"
    async with other_network() as other:
        stranger = await start(other)
    assert stranger["status"] == "pending"
    assert stranger["verification_id"] != first["verification_id"]


async def test_record_from_before_network_is_kept(p3: AsyncClient, sessionmaker: SM) -> None:
    """Ağ özeti eklenmeden önce başlatılmış kayıt: tarayıcıdaki kimlikle açılınca token korunur ve
    ağ özeti yazılır; sonra aynı ağdaki başka tarayıcı da aynı token'ı alır."""
    first = await start(p3)
    async with sessionmaker() as s:
        row = await s.get(OwnershipVerification, uuid.UUID(first["verification_id"]))
        assert row is not None and row.network_hash is not None
        row.network_hash = None
        await s.commit()
    async with other_network("198.51.100.4") as laptop:
        resumed = await laptop.post(
            "/api/phase3/verify/start",
            json={
                "origin": "https://siten.com",
                "previous_verification_id": first["verification_id"],
            },
        )
        assert resumed.json()["http_file"]["content"] == first["http_file"]["content"]
        phone = await start(laptop)
    assert phone["verification_id"] == first["verification_id"]


async def test_restart_after_verification_skips_the_step(
    p3: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = await start(p3)
    serve_proof(monkeypatch, {first["http_file"]["url"]: (200, first["http_file"]["content"])})
    vid = first["verification_id"]
    await p3.post("/api/phase3/verify/check", json={"verification_id": vid})
    again = await p3.post(
        "/api/phase3/verify/start",
        json={"origin": "siten.com", "previous_verification_id": vid},
    )
    body = again.json()
    assert body["status"] == "verified" and body["method"] == "http_file"
    assert body["ownership_expires_at"] is not None


async def test_verify_check_shows_found_value(
    p3: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = await start(p3)
    serve_proof(monkeypatch, {data["http_file"]["url"]: (200, "lc_verify_eski_deger")})
    response = await p3.post(
        "/api/phase3/verify/check", json={"verification_id": data["verification_id"]}
    )
    body = response.json()
    assert body["error"] == "http_file_mismatch"
    assert body["found"] == {"http_file": "lc_verify_eski_deger"}


async def test_verify_check_wrong_token_stays_pending(p3: AsyncClient) -> None:
    data = await start(p3)
    app.state.phase3_dns.records["_launchcheck.siten.com"] = ["launchcheck-verify=lc_verify_x"]
    response = await p3.post(
        "/api/phase3/verify/check", json={"verification_id": data["verification_id"]}
    )
    assert response.json() == {
        "status": "pending",
        "error": "token_mismatch",
        "errors": {"dns_txt": "token_mismatch"},
        "found": {},
        "method": None,
        "ownership_expires_at": None,
    }


async def test_unverified_origin_scan_rejected(p3: AsyncClient, queue: FakeQueue) -> None:
    data = await start(p3)
    response = await p3.post(
        "/api/phase3/scans", json={"verification_id": data["verification_id"], "consent": True}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ownership_required"
    assert queue.jobs == []


async def test_scan_without_consent_rejected(p3: AsyncClient, queue: FakeQueue) -> None:
    vid = await verified_id(p3)
    for body in ({"verification_id": vid}, {"verification_id": vid, "consent": False}):
        response = await p3.post("/api/phase3/scans", json=body)
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "consent_required"
    assert queue.jobs == []


async def test_expired_ownership_rejected(p3: AsyncClient, sessionmaker: SM) -> None:
    vid = await verified_id(p3)
    async with sessionmaker() as session:
        v = await session.get(OwnershipVerification, uuid.UUID(vid))
        assert v is not None
        v.verified_at = utcnow() - timedelta(hours=get_settings().phase3_ownership_ttl_h + 1)
        await session.commit()
    response = await p3.post("/api/phase3/scans", json={"verification_id": vid, "consent": True})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ownership_expired"


async def test_level_b_and_outdated_consent_rejected(p3: AsyncClient) -> None:
    vid = await verified_id(p3)
    response = await p3.post(
        "/api/phase3/scans", json={"verification_id": vid, "consent": True, "level": "A+B"}
    )
    assert response.json()["error"]["code"] == "level_not_available"
    response = await p3.post(
        "/api/phase3/scans",
        json={"verification_id": vid, "consent": True, "consent_text_version": 0},
    )
    assert response.status_code == 409 and response.json()["error"]["code"] == "consent_outdated"


async def test_scan_created_with_immutable_consent_record(
    p3: AsyncClient, queue: FakeQueue, sessionmaker: SM
) -> None:
    vid = await verified_id(p3)
    response = await p3.post(
        "/api/phase3/scans",
        json={"verification_id": vid, "consent": True, "consent_text_version": 2},
    )
    assert response.status_code == 202
    scan_id = response.json()["scan_id"]
    ((function, args, kwargs),) = queue.jobs
    assert function == RUN_ACTIVE_SCAN_JOB and args == (scan_id,)
    assert kwargs["_queue_name"] == ACTIVE_QUEUE

    async with sessionmaker() as session:
        scan = await session.get(Scan, uuid.UUID(scan_id))
        assert scan is not None and scan.phase == 3 and scan.level == "A"
        assert scan.scope == {"origins": ["https://siten.com"]}
        consent = await session.get(ConsentRecord, scan.consent_id)
        assert consent is not None
        assert consent.consent_text_version == "2"
        # Varsayılan yazma onayları: BaaS açık, uygulama API'si kapalı (§10.1)
        assert consent.allow_baas_writes is True and consent.allow_api_writes is False
        assert scan.options == {"write_baas": True, "write_api": False, "backends": []}
        # IP özeti: sistem geneli sabit tuzla HMAC; ham IP yok, aynı IP aynı özet
        expected = hmac.new(SALT.encode(), b"127.0.0.1", hashlib.sha256).hexdigest()
        assert consent.ip_hash == expected and "127.0.0.1" not in str(consent.__dict__)
        consent.level = "A+B"
        with pytest.raises(AppendOnlyError):
            await session.commit()


async def test_scan_refused_when_salt_missing(
    p3: AsyncClient, monkeypatch: pytest.MonkeyPatch, sessionmaker: SM
) -> None:
    vid = await verified_id(p3)
    monkeypatch.setattr(get_settings(), "phase3_consent_ip_salt", "")
    response = await p3.post("/api/phase3/scans", json={"verification_id": vid, "consent": True})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "phase3_unavailable"
    async with sessionmaker() as session:
        assert (await session.scalars(select(ConsentRecord))).all() == []


async def test_consent_text_versions(p3: AsyncClient) -> None:
    """v2 (PHASE3-UYUM U5): IP özeti, yazma türleri ve geri alma, Seviye B test hesabı uyarısı,
    oturum/parola işleme, çıkış testi, saklama süresi."""
    must = {
        "tr": (
            "özet",
            "launchcheck-test",
            "geri al",
            "gerçek müşteri",
            "parola",
            "çıkış testi",
            "7 gün",
        ),
        "en": (
            "digest",
            "launchcheck-test",
            "undo",
            "real customer",
            "password",
            "logout test",
            "7 days",
        ),
    }
    for lang, words in must.items():
        data = (await p3.get(f"/api/phase3/consent?lang={lang}")).json()
        assert data["version"] == "2" and len(data["body"]) >= 8
        joined = " ".join(data["body"]).lower()
        assert [w for w in words if w not in joined] == []


async def test_consent_v1_is_outdated(p3: AsyncClient) -> None:
    """Metin değişti: eski sürümü (v1) okuyup onaylayan istek yeni metni görmeli."""
    vid = await verified_id(p3)
    response = await p3.post(
        "/api/phase3/scans",
        json={"verification_id": vid, "consent": True, "consent_text_version": 1},
    )
    assert response.status_code == 409 and response.json()["error"]["code"] == "consent_outdated"


async def _scan(sessionmaker: SM, status: ScanStatus, phase: int = 3) -> uuid.UUID:
    async with sessionmaker() as session:
        scan = Scan(
            target_type=TargetType.WEB,
            target_label="https://siten.com",
            status=status,
            phase=phase,
            scope={"origins": ["https://siten.com"]},
            level="A",
        )
        session.add(scan)
        await session.flush()
        session.add(
            ActiveAudit(
                scan_id=scan.id,
                method="DNS",
                url_template="_launchcheck.siten.com TXT",
                status=200,
                duration_ms=3,
            )
        )
        session.add(ScanEvent(scan_id=scan.id, module="active", key="active.event.started"))
        await session.commit()
        return scan.id


async def test_get_scan_and_events(p3: AsyncClient, sessionmaker: SM) -> None:
    scan_id = await _scan(sessionmaker, ScanStatus.RUNNING)
    data = (await p3.get(f"/api/phase3/scans/{scan_id}")).json()
    assert data["status"] == "running" and data["scope"] == {"origins": ["https://siten.com"]}
    assert data["audit_summary"] == {"total": 1, "by_method": {"DNS": 1}, "by_status": {"2xx": 1}}
    events = (await p3.get(f"/api/phase3/scans/{scan_id}/events?lang=tr")).json()
    assert events["events"][0]["text"] == "Aktif güvenlik testi başladı."
    other = await _scan(sessionmaker, ScanStatus.DONE, phase=2)
    assert (await p3.get(f"/api/phase3/scans/{other}")).status_code == 404


async def test_abort_running_sets_flag_and_queued_finishes(
    p3: AsyncClient, sessionmaker: SM, fake_redis: FakeRedis
) -> None:
    running = await _scan(sessionmaker, ScanStatus.RUNNING)
    response = await p3.post(f"/api/phase3/scans/{running}/abort")
    assert response.status_code == 202 and response.json() == {"status": "aborting"}
    assert fake_redis.values[abort_key(str(running))] == "1"

    queued = await _scan(sessionmaker, ScanStatus.QUEUED)
    assert (await p3.post(f"/api/phase3/scans/{queued}/abort")).json() == {"status": "aborted"}
    async with sessionmaker() as session:
        scan = await session.get(Scan, queued)
        assert scan is not None and scan.status == ScanStatus.DONE
        assert scan.abort_reason == "user_abort"

    done = await _scan(sessionmaker, ScanStatus.DONE)
    response = await p3.post(f"/api/phase3/scans/{done}/abort")
    assert response.status_code == 409 and response.json()["error"]["code"] == "scan_not_running"


async def test_consent_table_has_no_raw_ip_column(sessionmaker: SM) -> None:
    async with sessionmaker() as session:
        columns = (await session.execute(text("PRAGMA table_info(consent_records)"))).all()
    names = {c[1] for c in columns}
    assert "ip_hash" in names and not {"ip", "ip_address", "client_ip"} & names


async def test_scan_report_lists_results_summary_and_findings(
    p3: AsyncClient, sessionmaker: SM, monkeypatch: pytest.MonkeyPatch
) -> None:
    from launchcheck.api.routes import phase3 as routes
    from launchcheck.checks.base import Category, Severity
    from launchcheck.db.models import FindingRow
    from launchcheck.i18n import FindingText

    scan_id = await _scan(sessionmaker, ScanStatus.DONE)
    async with sessionmaker() as session:
        scan = await session.get(Scan, scan_id)
        assert scan is not None
        scan.meta = {
            "phase3": {
                "results": {
                    "active.fake.x": {"pack": "fake", "status": "vulnerable", "findings": 2}
                },
                "groups": {"vulnerable": ["active.fake.x"]},
                "summary": {"findings": 2, "score": 20},
            }
        }
        for sev in (Severity.HIGH, Severity.CRITICAL):
            session.add(
                FindingRow(
                    scan_id=scan_id,
                    check_id="active.fake.x",
                    severity=sev,
                    category=Category.SECURITY,
                    evidence={"curl": "curl -sS ..."},
                    source_phase=3,
                    module="fake",
                )
            )
        await session.commit()
    monkeypatch.setattr(
        routes,
        "finding_text",
        lambda cid, lang: FindingText(f"{lang}:t", "d", "w", ["s"], "p", escalation=f"{lang}:esc"),
    )
    data = (await p3.get(f"/api/phase3/scans/{scan_id}?lang=en")).json()
    assert data["summary"] == {"findings": 2, "score": 20}
    result = data["results"]["active.fake.x"]
    assert result["status"] == "vulnerable" and result["title"] == "en:t"
    assert result["status_text"] == "Tested, vulnerability found"
    assert data["mutations"] == {"created": 0, "cleaned": 0, "failed": 0}
    assert data["target_label"] == "https://siten.com"
    assert data["checks"] == {"vulnerable": ["active.fake.x"]}
    assert [f["severity"] for f in data["findings"]] == ["critical", "high"]  # önem sırası
    assert data["findings"][0]["escalation"] == "en:esc"
    assert data["findings"][0]["pack"] == "fake"


async def test_api_write_consent_is_opt_in(p3: AsyncClient, sessionmaker: SM) -> None:
    vid = await verified_id(p3)
    response = await p3.post(
        "/api/phase3/scans",
        json={"verification_id": vid, "consent": True, "write_baas": False, "write_api": True},
    )
    async with sessionmaker() as session:
        scan = await session.get(Scan, uuid.UUID(response.json()["scan_id"]))
        assert scan is not None
        assert scan.options == {"write_baas": False, "write_api": True, "backends": []}
        consent = await session.get(ConsentRecord, scan.consent_id)
        assert consent is not None
        assert (consent.allow_baas_writes, consent.allow_api_writes) == (False, True)


async def test_consent_lists_write_options_with_defaults(p3: AsyncClient) -> None:
    data = (await p3.get("/api/phase3/consent?lang=tr")).json()
    options = {o["key"]: o for o in data["write_options"]}
    assert options["write_baas"]["default"] is True and options["write_api"]["default"] is False
    assert "geri alınamaz" in options["write_api"]["description"]
    en = (await p3.get("/api/phase3/consent?lang=en")).json()
    assert en["write_options"][1]["label"].startswith("Test writing to my app")


async def test_check_limit_is_per_verification(
    p3: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Açık sayfanın kendi otomatik kontrolleri doğrulama başına sayılır; başka bir doğrulamanın
    hakkını yemez. IP sınırı ayrıca yüksek bir üst sınır olarak durur."""
    settings = get_settings()
    monkeypatch.setattr(settings, "rate_limit_phase3_check_per_verification_per_hour", 2)
    first = await start(p3)
    other = await start(p3, "https://baska.com")

    def check(vid: str) -> Any:
        return p3.post("/api/phase3/verify/check", json={"verification_id": vid})

    assert (await check(first["verification_id"])).status_code == 200
    assert (await check(first["verification_id"])).status_code == 200
    limited = await check(first["verification_id"])
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    assert (await check(other["verification_id"])).status_code == 200

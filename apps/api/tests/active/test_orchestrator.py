"""§14 Orkestratör: atıl tarama, test seçimi, iptal yolları ve her yolda temizlik (sahte backend)."""

import contextlib
import json
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from typing import Any, ClassVar

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.audit import MemoryAuditSink
from launchcheck.active.context import ActiveContext
from launchcheck.active.engine.client import ActiveResponse
from launchcheck.active.engine.killswitch import request_abort
from launchcheck.active.errors import AbortReason
from launchcheck.active.model import ActiveCheck, ActiveRegistry
from launchcheck.active.mutation.guard import Compensation, CreateSpec, WriteRequest
from launchcheck.active.orchestrator import ActiveOrchestrator
from launchcheck.active.ownership.challenge import new_verification
from launchcheck.active.results import NotApplicableReason, SkipReason
from launchcheck.checks.base import Category, Finding, Severity, TargetType
from launchcheck.config import get_settings
from launchcheck.db.models import (
    FindingRow,
    MutationLog,
    OwnershipStatus,
    Scan,
    ScanStatus,
    utcnow,
)
from launchcheck.deep.events import MemoryEventSink
from tests.active.helpers import SITE, FakeBackend, FakeDns, Recorder
from tests.conftest import FakeRedis

RECORD = "_launchcheck.siten.com"
SM = async_sessionmaker[AsyncSession]


async def seed(
    sm: SM,
    *,
    write_baas: bool = False,
    write_api: bool = False,
    level: str = "A",
    scope: list[str] | None = None,
    phase1_meta: dict[str, Any] | None = None,
    options: dict[str, Any] | None = None,
    method: str = "dns_txt",
) -> tuple[uuid.UUID, str]:
    v = new_verification(SITE, "siten.com", 24)
    v.method = method
    v.status = OwnershipStatus.VERIFIED
    v.verified_at = utcnow() - timedelta(hours=1)
    async with sm() as session:
        session.add(v)
        await session.flush()
        if phase1_meta is not None:
            session.add(
                Scan(
                    target_type=TargetType.WEB,
                    target_label=SITE,
                    status=ScanStatus.DONE,
                    phase=1,
                    meta=phase1_meta,
                    finished_at=utcnow(),
                )
            )
        scan = Scan(
            target_type=TargetType.WEB,
            target_label=SITE,
            status=ScanStatus.QUEUED,
            phase=3,
            scope={"origins": scope or [SITE]},
            ownership_id=v.id,
            level=level,
            options={"write_baas": write_baas, "write_api": write_api, **(options or {})},
        )
        session.add(scan)
        await session.commit()
        return scan.id, v.token


class Harness:
    def __init__(
        self,
        sm: SM,
        token: str,
        handler: Callable[[httpx.Request], httpx.Response] | None = None,
        dns: FakeDns | None = None,
        vault: Any = None,
        **overrides: Any,
    ) -> None:
        self.vault = vault
        self.recorder = Recorder(handler or (lambda r: httpx.Response(200, text="ok")))
        self.dns = dns or FakeDns({RECORD: [f"launchcheck-verify={token}"]})
        self.audit = MemoryAuditSink()
        self.events = MemoryEventSink()
        self.redis = FakeRedis()
        self.registry = ActiveRegistry()
        self.settings = get_settings().model_copy(
            update={"phase3_rps": 1000.0, "phase3_max_check_errors": 3, **overrides}
        )
        self.sm = sm

    @contextlib.asynccontextmanager
    async def http(self, scope: Any) -> AsyncIterator[httpx.AsyncClient]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(self.recorder)) as client:
            yield client

    async def run(self, scan_id: uuid.UUID, dry_run: bool = False) -> Scan:
        orchestrator = ActiveOrchestrator(
            self.sm,
            self.settings,
            dns=self.dns,
            registry=self.registry,
            http_factory=self.http,
            redis=self.redis,
            audit_sink=lambda _: self.audit,
            events=lambda _: self.events,
            dry_run=dry_run,
            vault=self.vault,
        )
        await orchestrator.run(scan_id)
        async with self.sm() as session:
            scan = await session.get(Scan, scan_id)
            assert scan is not None
            return scan


def fake_check(
    check_id: str,
    body: Callable[[ActiveContext], Any] | None = None,
    *,
    applies: bool | Exception = True,
    level: str = "A",
    write_kind: str | None = None,
    requires_backend: str | None = None,
    accounts: int | None = None,
) -> type[ActiveCheck]:
    pack = check_id.split(".")[1]

    class Fake(ActiveCheck):
        id: ClassVar[str] = check_id
        category: ClassVar[Category] = Category.SECURITY
        default_severity: ClassVar[Severity] = Severity.HIGH

        def applies_when(self, ctx: ActiveContext) -> bool:
            if isinstance(applies, Exception):
                raise applies
            return applies

        async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
            result = await body(ctx) if body else None
            return [self.finding({"result": result})]

    Fake.pack = pack  # type: ignore[misc]
    Fake.level = level  # type: ignore[assignment]
    Fake.mutates = write_kind is not None  # type: ignore[misc]
    Fake.write_kind = write_kind  # type: ignore[assignment]
    Fake.requires_backend = requires_backend  # type: ignore[assignment]
    Fake.accounts = accounts if accounts is not None else (1 if level == "B" else 0)  # type: ignore[misc]
    return Fake


async def get_one(ctx: ActiveContext) -> int:
    response = await ctx.client.get(f"{SITE}/health")
    return response.status


# --- atıl orkestratör


async def test_inert_scan_sends_only_the_ownership_dns_check(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token)
    scan = await h.run(scan_id)
    assert scan.status == ScanStatus.DONE and scan.abort_reason is None
    assert [(e.method, e.url_template, e.status) for e in h.audit.entries] == [
        ("DNS", f"{RECORD} TXT", 200)
    ]
    assert h.recorder.requests == []  # hedefe HTTP isteği yok
    assert scan.meta["phase3"]["audit"] == {"total": 1, "by_method": {"DNS": 1}}
    assert scan.meta["phase3"]["results"] == {}
    assert scan.meta["phase3"]["summary"] == {
        "findings": 0,
        "by_severity": {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0},
        "score": 100,
    }
    keys = [k for _, k, _ in h.events.events]
    assert keys == ["active.event.started", "active.event.ownership_ok", "active.event.finished"]


async def test_applies_when_selects_checks(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker, phase1_meta={"platform": ["supabase"]})
    h = Harness(sessionmaker, token)
    seen: list[dict[str, Any]] = []

    async def remember(ctx: ActiveContext) -> int:
        seen.append(ctx.fingerprint)
        return await get_one(ctx)

    h.registry.register(fake_check("active.fake.runs", remember))
    h.registry.register(fake_check("active.fake.skipped", get_one, applies=False))
    h.registry.register(fake_check("active.fake.broken", get_one, applies=RuntimeError("x")))
    scan = await h.run(scan_id)

    results = scan.meta["phase3"]["results"]
    assert results == {
        "active.fake.broken": {
            "pack": "fake",
            "status": "not_applicable",
            "reason": NotApplicableReason.APPLIES_WHEN_ERROR,
        },
        "active.fake.runs": {"pack": "fake", "status": "vulnerable", "findings": 1},
        "active.fake.skipped": {
            "pack": "fake",
            "status": "not_applicable",
            "reason": NotApplicableReason.TECH_NOT_DETECTED,
        },
    }
    # keşif (ana sayfa) + testin kendi isteği
    assert [r.url.path for r in h.recorder.requests] == ["/", "/health"]
    assert seen[0]["platform"] == ["supabase"]  # Faz 1/2 parmak izi
    async with sessionmaker() as session:
        (row,) = (await session.scalars(select(FindingRow))).all()
    assert (row.check_id, row.source_phase, row.module) == ("active.fake.runs", 3, "fake")


async def test_mutating_and_level_b_checks_skipped_without_permission(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker, write_baas=False)
    h = Harness(sessionmaker, token)
    h.registry.register(fake_check("active.fake.writes", get_one, write_kind="baas"))
    h.registry.register(fake_check("active.fake.session", get_one, level="B"))
    scan = await h.run(scan_id)
    results = scan.meta["phase3"]["results"]
    assert results["active.fake.writes"]["reason"] == SkipReason.BAAS_WRITE_CONSENT_MISSING
    assert "active.fake.session" not in results  # A taramasında B testi hiç yok (§10)
    assert {r["status"] for r in results.values()} == {"skipped"}
    assert [r.url.path for r in h.recorder.requests] == ["/"]  # sadece keşif


# --- tarama başında sahiplik


@pytest.mark.parametrize(
    ("records", "reason"),
    [
        (None, AbortReason.OWNERSHIP_REVOKED),
        (["launchcheck-verify=lc_verify_yeni_sahip"], AbortReason.OWNERSHIP_REVOKED),
        ("error", AbortReason.OWNERSHIP_UNCONFIRMED),
    ],
)
async def test_removed_txt_stops_scan_before_any_request(
    sessionmaker: SM, records: Any, reason: AbortReason
) -> None:
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token, dns=FakeDns({RECORD: records}))
    h.registry.register(fake_check("active.fake.runs", get_one))
    scan = await h.run(scan_id)
    assert scan.status == ScanStatus.DONE and scan.abort_reason == reason
    assert h.recorder.requests == []


@pytest.mark.parametrize(
    "extra",
    [
        "https://api.baska-site.com",  # başka alan adı
        "https://evil-siten.com",  # sonek benzerliği kapsam değil
        "http://api.siten.com",  # alt alan adı ama https değil
        "https://api.siten.com:8443",  # alt alan adı ama varsayılan port değil
    ],
)
async def test_scope_must_match_verified_origin(sessionmaker: SM, extra: str) -> None:
    scan_id, token = await seed(sessionmaker, scope=[SITE, extra])
    h = Harness(sessionmaker, token)
    h.registry.register(fake_check("active.fake.runs", get_one))
    scan = await h.run(scan_id)
    assert scan.abort_reason == AbortReason.OWNERSHIP_REVOKED
    assert h.recorder.requests == []


async def test_same_site_subdomain_in_scope_is_kept(sessionmaker: SM) -> None:
    """Girişte oturumun gittiği alt alan adı (ör. ayrı API sunucusu) onayda kapsama eklenir;
    DNS sahibi alt alan adlarının da sahibidir (karar 2026-12-03)."""
    scan_id, token = await seed(sessionmaker, scope=[SITE, "https://api.siten.com"])
    h = Harness(sessionmaker, token)
    h.registry.register(fake_check("active.fake.runs", get_one))
    scan = await h.run(scan_id)
    assert scan.abort_reason is None


def proof_handler(body: str | None) -> Callable[[httpx.Request], httpx.Response]:
    """Sahiplik dosyası `body` ile yayında (None: kaldırılmış); diğer yollar 200."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.well-known/launchcheck.txt":
            return httpx.Response(404) if body is None else httpx.Response(200, text=body)
        return httpx.Response(200, text="ok")

    return handler


async def test_http_file_ownership_rechecked_and_audited(sessionmaker: SM) -> None:
    """Dosyayla kanıtlanan sahiplik tarama başında dosyaya tekrar bakar (DNS'e değil); istek
    denetim kaydına düşer."""
    scan_id, token = await seed(sessionmaker, method="http_file")
    h = Harness(sessionmaker, token, handler=proof_handler(token), dns=FakeDns())
    h.registry.register(fake_check("active.fake.runs", get_one))
    scan = await h.run(scan_id)
    assert scan.abort_reason is None
    assert h.dns.queries == []
    assert h.recorder.requests[0].url.path == "/.well-known/launchcheck.txt"
    assert any(e.url_template.endswith("/.well-known/launchcheck.txt") for e in h.audit.entries)


@pytest.mark.parametrize("body", [None, "lc_verify_baskasi"])
async def test_removed_proof_file_stops_scan(sessionmaker: SM, body: str | None) -> None:
    scan_id, token = await seed(sessionmaker, method="http_file")
    h = Harness(sessionmaker, token, handler=proof_handler(body))
    h.registry.register(fake_check("active.fake.runs", get_one))
    scan = await h.run(scan_id)
    assert scan.abort_reason == AbortReason.OWNERSHIP_REVOKED
    # Yalnızca kanıt isteği gitti; hiçbir test çalışmadı
    assert [r.url.path for r in h.recorder.requests] == ["/.well-known/launchcheck.txt"]


async def test_http_ownership_does_not_cover_subdomains(sessionmaker: SM) -> None:
    """Dosya/meta yalnızca o host'u kanıtlar: alt alan adı kapsamdaysa tarama başlamaz."""
    scan_id, token = await seed(
        sessionmaker, scope=[SITE, "https://api.siten.com"], method="http_file"
    )
    h = Harness(sessionmaker, token, handler=proof_handler(token))
    h.registry.register(fake_check("active.fake.runs", get_one))
    scan = await h.run(scan_id)
    assert scan.abort_reason == AbortReason.OWNERSHIP_REVOKED


async def test_abort_before_start_touches_nothing(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token)
    h.registry.register(fake_check("active.fake.runs", get_one))
    await request_abort(h.redis, str(scan_id))
    scan = await h.run(scan_id)
    assert scan.abort_reason == AbortReason.USER_ABORT
    assert h.dns.queries == [] and h.recorder.requests == []


# --- iptal ve garantili temizlik


def _items_spec(site: str = SITE) -> CreateSpec:
    def compensate(response: ActiveResponse, sentinel: str) -> Compensation:
        item_id = json.loads(response.body)["id"]
        return Compensation(
            item_id,
            WriteRequest("DELETE", f"{site}/items/{item_id}"),
            WriteRequest("GET", f"{site}/items/{item_id}"),
            lambda r: r.status == 404,
        )

    return CreateSpec(
        "fake.insert", lambda s: WriteRequest("POST", f"{site}/items", json={"n": s}), compensate
    )


async def test_killswitch_mid_scan_runs_cleanup(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker, write_baas=True)
    backend = FakeBackend()
    h = Harness(sessionmaker, token, handler=backend)

    async def create_then_abort(ctx: ActiveContext) -> None:
        await ctx.mutations.create(_items_spec())
        await request_abort(h.redis, ctx.scan_id)  # kullanıcı "durdur"a bastı
        for _ in range(5):
            await ctx.client.get(f"{SITE}/items/1")

    h.registry.register(fake_check("active.fake.writes", create_then_abort, write_kind="baas"))
    scan = await h.run(scan_id)

    assert scan.abort_reason == AbortReason.USER_ABORT
    assert list(backend.items) == ["1"]  # test kaydı silindi, mevcut kayıt duruyor
    # keşif GET'i, oluşturma, telafi (sil + doğrula); iptalden sonra testin GET'leri gitmedi
    assert backend.calls == [
        ("GET", "/"),
        ("POST", "/items"),
        ("DELETE", backend.calls[2][1]),
        ("GET", backend.calls[2][1]),
    ]
    async with sessionmaker() as session:
        (log,) = (await session.scalars(select(MutationLog))).all()
    assert log.cleanup_status == "done" and log.scan_id == scan_id
    assert scan.meta["phase3"]["orphans"] == []


async def test_orphans_reported_when_cleanup_fails(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker, write_baas=True)
    backend = FakeBackend(fail_delete=True)
    h = Harness(sessionmaker, token, handler=backend)

    async def create(ctx: ActiveContext) -> None:
        await ctx.mutations.create(_items_spec())

    h.registry.register(fake_check("active.fake.writes", create, write_kind="baas"))
    scan = await h.run(scan_id)
    (orphan,) = scan.meta["phase3"]["orphans"]
    assert orphan["reason"] == "undo_failed" and orphan["sentinel"].startswith("launchcheck-test-")
    async with sessionmaker() as session:
        (log,) = (await session.scalars(select(MutationLog))).all()
    assert log.cleanup_status == "failed"
    assert any(k == "active.event.orphans" for _, k, _ in h.events.events)


async def test_dry_run_plans_but_does_not_write(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker, write_baas=True)
    backend = FakeBackend()
    h = Harness(sessionmaker, token, handler=backend)

    async def create(ctx: ActiveContext) -> None:
        await ctx.mutations.create(_items_spec())

    h.registry.register(fake_check("active.fake.writes", create, write_kind="baas"))
    scan = await h.run(scan_id, dry_run=True)
    assert backend.calls == [("GET", "/")]  # yalnızca keşif okuması; yazma yok
    assert scan.meta["phase3"]["dry_run_plan"] == [
        {"label": "fake.insert", "method": "POST", "target_ref": f"{SITE}/items"}
    ]


async def test_budget_exceeded_stops_with_partial_result(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token, phase3_max_requests=3)

    async def many(ctx: ActiveContext) -> None:
        for _ in range(10):
            await ctx.client.get(f"{SITE}/")

    h.registry.register(fake_check("active.fake.a_first", get_one))
    h.registry.register(fake_check("active.fake.b_many", many))
    scan = await h.run(scan_id)
    assert scan.status == ScanStatus.DONE
    assert scan.abort_reason == AbortReason.BUDGET_EXCEEDED
    assert len(h.recorder.requests) == 3  # keşif + a_first + b_many'nin ilki
    results = scan.meta["phase3"]["results"]
    assert results["active.fake.a_first"]["status"] == "vulnerable"  # kısmi sonuç
    assert results["active.fake.b_many"]["status"] == "skipped"
    assert results["active.fake.b_many"]["reason"] == SkipReason.SCAN_STOPPED
    async with sessionmaker() as session:
        rows = (await session.scalars(select(FindingRow))).all()
    assert [r.check_id for r in rows] == ["active.fake.a_first"]


async def test_unhealthy_target_stops_scan(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker)
    h = Harness(
        sessionmaker, token, handler=lambda r: httpx.Response(503), phase3_unhealthy_5xx_streak=3
    )

    async def hammer(ctx: ActiveContext) -> None:
        for _ in range(20):
            await ctx.client.get(f"{SITE}/")

    h.registry.register(fake_check("active.fake.hammer", hammer))
    scan = await h.run(scan_id)
    assert scan.abort_reason == AbortReason.TARGET_UNHEALTHY
    assert len(h.recorder.requests) == 3


async def test_repeated_check_errors_stop_scan(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token, phase3_max_check_errors=2)

    async def boom(ctx: ActiveContext) -> None:
        raise RuntimeError("hata")

    for name in ("a", "b", "c"):
        h.registry.register(fake_check(f"active.fake.{name}", boom))
    scan = await h.run(scan_id)
    assert scan.abort_reason == AbortReason.TOO_MANY_ERRORS
    results = scan.meta["phase3"]["results"]
    assert [results[f"active.fake.{n}"]["status"] for n in "abc"] == ["error", "error", "skipped"]


async def test_only_queued_phase3_scans_are_picked_up(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker)
    async with sessionmaker() as session:
        scan = await session.get(Scan, scan_id)
        assert scan is not None
        scan.status = ScanStatus.DONE
        await session.commit()
    h = Harness(sessionmaker, token)
    orchestrator = ActiveOrchestrator(
        sessionmaker, h.settings, dns=h.dns, registry=h.registry, http_factory=h.http
    )
    assert await orchestrator.run(scan_id) is None
    assert h.dns.queries == []


async def test_linked_apk_paths_join_discovery_and_firebase_is_not_absent(sessionmaker: SM) -> None:
    """API sunucusunun kökü sayfa döndürmez: uçlar, sunucu taramasının bağlı olduğu APK
    raporundan gelir. Çıkış/silme adlı yollar GET ile bile denenmez. APK'nın kullandığı ama
    sunucuda görünmeyen teknoloji "yok" diye değil, "uygulamada var" diye raporlanır."""
    async with sessionmaker() as session:
        apk = Scan(
            target_type=TargetType.APK,
            target_label="com.example.app",
            status=ScanStatus.DONE,
            phase=1,
            meta={
                "firebase": {"project_id": "demo-proj"},
                "api_endpoints": [
                    {"host": "siten.com", "path": "/"},
                    {"host": "siten.com", "path": "/wardrobe/items"},
                    {"host": "siten.com", "path": "/wardrobe/items/delete"},
                    {"host": "api.openweathermap.org", "path": "/data/2.5/weather"},
                ],
            },
            finished_at=utcnow(),
        )
        session.add(apk)
        await session.flush()
        session.add(
            Scan(
                target_type=TargetType.WEB,
                target_label=SITE,
                status=ScanStatus.DONE,
                phase=1,
                meta={"scan_mode": "api"},
                options={"mode": "api", "linked_scan_id": str(apk.id)},
                finished_at=utcnow(),
            )
        )
        await session.commit()
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token)
    seen: list[list[str]] = []

    async def remember(ctx: ActiveContext) -> int:
        seen.append(list(ctx.discovery.endpoints))
        return await get_one(ctx)

    h.registry.register(fake_check("active.fake.runs", remember))
    h.registry.register(fake_check("active.firebase.rules", get_one, applies=False))
    scan = await h.run(scan_id)

    assert seen[0] == [f"{SITE}/wardrobe/items"]
    phase3 = scan.meta["phase3"]
    assert phase3["results"]["active.firebase.rules"]["reason"] == (
        NotApplicableReason.TECH_IN_APP_ONLY
    )
    assert phase3["summary"]["endpoints"] == 1
    assert phase3["summary"]["apk_endpoints"] == 1
    # Uçlara keşifte istek atılmaz; yalnızca ana sayfa + testin kendi isteği
    assert [r.url.path for r in h.recorder.requests] == ["/", "/health"]


async def test_deep_scan_endpoints_join_discovery_within_scope(sessionmaker: SM) -> None:
    """Web sitesinde de uçlar Faz 2 taramasından gelir: tarayıcının attığı istekler ve menüde
    olmayan adresler. Yalnızca doğrulanmış origin'deki GET uçları teste girer; aynı alan adının
    doğrulanmamış host'u (api.siten.com) istek atılmadan "kapsam dışı" olarak raporlanır, başka
    şirketlerin host'ları hiç anılmaz."""
    async with sessionmaker() as session:
        session.add(
            Scan(
                target_type=TargetType.WEB,
                target_label=SITE,
                status=ScanStatus.DONE,
                phase=2,
                meta={
                    "gates": {
                        "api_endpoints": [
                            {"method": "GET", "host": "siten.com", "path": "/api/projects"},
                            {"method": "POST", "host": "siten.com", "path": "/api/projects"},
                            {"method": "GET", "host": "siten.com", "path": "/api/items/{id}"},
                            {"method": "GET", "host": "api.siten.com", "path": "/v1/users"},
                            {"method": "GET", "host": "js.stripe.com", "path": "/v3/x"},
                        ]
                    },
                    "routes": {
                        "endpoints": [
                            {"path": "/api/health", "method": "GET", "origin": SITE},
                            {"path": "/api/logout", "method": "GET", "origin": SITE},
                        ],
                        "offsite": [{"host": "admin.siten.com", "path": "/"}],
                    },
                },
                finished_at=utcnow(),
            )
        )
        await session.commit()
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token)
    seen: list[list[str]] = []

    async def remember(ctx: ActiveContext) -> int:
        seen.append(list(ctx.discovery.endpoints))
        return await get_one(ctx)

    h.registry.register(fake_check("active.fake.runs", remember))
    scan = await h.run(scan_id)

    assert seen[0] == [f"{SITE}/api/projects", f"{SITE}/api/health"]
    summary = scan.meta["phase3"]["summary"]
    assert summary["endpoints"] == 2 and summary["web_endpoints"] == 2
    assert summary["offsite_hosts"] == ["api.siten.com"]
    # Kapsam dışı host'lara ve uçlara keşifte istek atılmaz
    assert [r.url.host for r in h.recorder.requests] == ["siten.com", "siten.com"]
    assert [r.url.path for r in h.recorder.requests] == ["/", "/health"]


async def test_summary_says_when_no_endpoint_was_found(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token)
    h.registry.register(fake_check("active.fake.runs", get_one))
    scan = await h.run(scan_id)
    assert scan.meta["phase3"]["summary"]["endpoints"] == 0


async def test_progress_shows_stage_and_current_check(sessionmaker: SM) -> None:
    """Müşteri ekranı için: aşama, kaçıncı test ve o an çalışan test kaydedilir."""
    scan_id, token = await seed(sessionmaker, phase1_meta={"platform": ["supabase"]})
    h = Harness(sessionmaker, token)
    during: list[dict[str, Any] | None] = []

    async def remember(ctx: ActiveContext) -> int:
        async with sessionmaker() as session:
            row = await session.get(Scan, uuid.UUID(ctx.scan_id))
            during.append(row.progress if row else None)
        return await get_one(ctx)

    h.registry.register(fake_check("active.fake.first", remember))
    h.registry.register(fake_check("active.fake.second", remember))
    scan = await h.run(scan_id)

    assert scan.status == ScanStatus.DONE
    assert during == [
        {"stage": "checks", "done": 0, "total": 2, "current": "active.fake.first", "pack": "fake"},
        {"stage": "checks", "done": 1, "total": 2, "current": "active.fake.second", "pack": "fake"},
    ]
    assert scan.progress == {"stage": "cleanup"}

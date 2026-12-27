"""Aşama 1 / A1.1: tespit → paket seçimi, dört sonuç durumu, yazma onayı türleri, backend sahipliği
kapısı, keşif (anahtarlar yalnızca bellekte), Faz 3 skoru."""

import base64
import json
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.context import ActiveContext
from launchcheck.active.discovery import (
    discover,
    extract_endpoints,
    extract_firebase,
    extract_supabase,
    supabase_insert_columns,
)
from launchcheck.active.results import NotApplicable, NotApplicableReason, Skipped, SkipReason
from launchcheck.active.scoring import summarize
from launchcheck.checks.base import Severity, TargetType
from launchcheck.db.models import ActiveAudit, FindingRow, Scan, ScanStatus
from tests.active.helpers import SITE, make_client
from tests.active.test_orchestrator import Harness, fake_check, get_one, seed

SM = async_sessionmaker[AsyncSession]
REF = "abcdefghijklmnopqrst"


def _jwt(payload: dict[str, Any]) -> str:
    def b64(data: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")

    return f"{b64({'alg': 'HS256', 'typ': 'JWT'})}.{b64(payload)}.c2lnbmF0dXJlLWZha2UtdGVzdA"


ANON = _jwt({"iss": "supabase", "ref": REF, "role": "anon"})
SERVICE = _jwt({"iss": "supabase", "ref": REF, "role": "service_role"})


# --- dört durum ve çalışma anı sinyalleri


async def test_runtime_signals_and_untested_parts(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token)

    async def no_graphql(ctx: ActiveContext) -> None:
        raise NotApplicable(NotApplicableReason.NO_TARGET)

    async def sms_only(ctx: ActiveContext) -> None:
        ctx.untested("sms_otp")
        raise Skipped(SkipReason.SAFETY)

    async def partial(ctx: ActiveContext) -> None:
        ctx.untested("volatile_rpc")
        await get_one(ctx)

    h.registry.register(fake_check("active.fake.graphql", no_graphql))
    h.registry.register(fake_check("active.fake.otp", sms_only))
    h.registry.register(fake_check("active.fake.rpc", partial))
    scan = await h.run(scan_id)
    results = scan.meta["phase3"]["results"]
    assert results["active.fake.graphql"] == {
        "pack": "fake",
        "status": "not_applicable",
        "reason": "no_target",
    }
    assert results["active.fake.otp"] == {
        "pack": "fake",
        "status": "skipped",
        "reason": "safety",
        "untested": ["sms_otp"],
    }
    assert results["active.fake.rpc"]["status"] == "vulnerable"  # fake_check bir bulgu döner
    assert results["active.fake.rpc"]["untested"] == ["volatile_rpc"]
    groups = scan.meta["phase3"]["groups"]
    assert groups["not_applicable"] == ["active.fake.graphql"]
    assert groups["skipped"] == ["active.fake.otp"]


async def test_check_without_findings_is_safe(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token)

    class Clean(fake_check("active.fake.clean", get_one)):  # type: ignore[misc]
        async def run(self, ctx: ActiveContext) -> list[Any]:  # type: ignore[override]
            await get_one(ctx)
            return []

    h.registry.register(Clean)
    scan = await h.run(scan_id)
    assert scan.meta["phase3"]["results"]["active.fake.clean"] == {"pack": "fake", "status": "safe"}
    assert scan.score == 100


# --- yazma onayı türleri ve backend sahipliği


@pytest.mark.parametrize(
    ("write_baas", "write_api", "baas", "api"),
    [
        (True, False, "safe", SkipReason.API_WRITE_CONSENT_MISSING),  # varsayılan
        (False, False, SkipReason.BAAS_WRITE_CONSENT_MISSING, SkipReason.API_WRITE_CONSENT_MISSING),
        (True, True, "safe", "safe"),
    ],
)
async def test_write_kinds_gate_separately(
    sessionmaker: SM, write_baas: bool, write_api: bool, baas: str, api: str
) -> None:
    scan_id, token = await seed(sessionmaker, write_baas=write_baas, write_api=write_api)
    h = Harness(sessionmaker, token)

    async def nothing(ctx: ActiveContext) -> None:
        return None

    for name, kind in (("baas", "baas"), ("api", "api")):
        cls = fake_check(f"active.fake.{name}", nothing, write_kind=kind)
        cls.run = _no_findings  # type: ignore[method-assign]
        h.registry.register(cls)
    scan = await h.run(scan_id)
    results = scan.meta["phase3"]["results"]
    for name, expected in (("baas", baas), ("api", api)):
        got = results[f"active.fake.{name}"]
        assert (got["status"] if expected == "safe" else got["reason"]) == expected


async def _no_findings(self: Any, ctx: ActiveContext) -> list[Any]:
    return []


async def test_vendor_check_skipped_without_backend_ownership(sessionmaker: SM) -> None:
    """Supabase sitede tespit edilse de backend sahipliği kanıtlanmadıkça okuma bile yapılmaz."""
    html = f'<script>createClient("https://{REF}.supabase.co", "{ANON}")</script>'
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token, handler=lambda r: httpx.Response(200, text=html))
    h.registry.register(
        fake_check(
            "active.supabase.probe",
            get_one,
            requires_backend="supabase",
            applies=True,
        )
    )
    scan = await h.run(scan_id)
    assert scan.meta["phase3"]["results"]["active.supabase.probe"] == {
        "pack": "supabase",
        "status": "skipped",
        "reason": "backend_ownership_missing",
    }
    assert scan.meta["phase3"]["discovery"]["supabase"] == [REF]
    assert all(REF + ".supabase.co" not in str(r.url) for r in h.recorder.requests)


async def test_applies_when_uses_discovery(sessionmaker: SM) -> None:
    html = f'<script>createClient("https://{REF}.supabase.co", "{ANON}")</script>'
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token, handler=lambda r: httpx.Response(200, text=html))

    class UsesDiscovery(fake_check("active.fake.vendor", get_one)):  # type: ignore[misc]
        def applies_when(self, ctx: ActiveContext) -> bool:
            return bool(ctx.discovery.supabase)

    class NeedsFirebase(fake_check("active.fake.firebase", get_one)):  # type: ignore[misc]
        def applies_when(self, ctx: ActiveContext) -> bool:
            return bool(ctx.discovery.firebase)

    h.registry.register(UsesDiscovery)
    h.registry.register(NeedsFirebase)
    scan = await h.run(scan_id)
    results = scan.meta["phase3"]["results"]
    assert results["active.fake.vendor"]["status"] == "vulnerable"
    assert results["active.fake.firebase"]["reason"] == "tech_not_detected"


async def test_anon_key_never_persisted(sessionmaker: SM) -> None:
    html = f'<script>createClient("https://{REF}.supabase.co", "{ANON}");x="{SERVICE}"</script>'
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token, handler=lambda r: httpx.Response(200, text=html))
    seen: list[str | None] = []

    async def peek(ctx: ActiveContext) -> None:
        seen.append(ctx.discovery.supabase[0].anon_key)

    h.registry.register(fake_check("active.fake.peek", peek))
    scan = await h.run(scan_id)
    assert seen == [ANON]  # bellekte var
    async with sessionmaker() as session:
        rows = (await session.scalars(select(FindingRow))).all()
        audit = (await session.scalars(select(ActiveAudit))).all()
    stored = json.dumps(scan.meta) + json.dumps([r.evidence for r in rows])
    stored += json.dumps([e.__dict__ for e in h.audit.entries]) + str(audit)
    stored += repr(h.registry.all()) + repr(scan.meta["phase3"]["discovery"])
    assert ANON not in stored and SERVICE not in stored and ANON[:30] not in stored


async def test_inert_registry_does_not_trigger_discovery(sessionmaker: SM) -> None:
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token)
    h.registry.register(fake_check("active.fake.session", get_one, level="B"))
    scan = await h.run(scan_id)
    assert h.recorder.requests == []  # tek test seviye B: keşfe gerek yok
    assert "active.fake.session" not in scan.meta["phase3"]["results"]  # A taramasında B yok


# --- keşif: üç farklı yapı + yanlış pozitifler

VITE_SPA = (
    '<!doctype html><script type="module" src="/assets/index-a1b2.js"></script>'
    '<script src="https://cdn.example-cdn.com/lib.js"></script>'
)
VITE_BUNDLE = (
    'const r=await fetch("/api/users/me");axios.post("/api/orders",d);'
    f'const sb=createClient("https://{REF}.supabase.co","{ANON}");'
    'const u=`/api/items/${id}`;const apiary="/apiary";'
)
NEXT_PAGE = (
    '<script src="/_next/static/chunks/main-1.js"></script>'
    '<script id="__NEXT_DATA__">{"props":{}}</script>'
)
NEXT_CHUNK = 'e.exports={endpoint:"/graphql",login:"/auth/login",v:"/v1/health"};'
PLAIN_FIREBASE = """<html><body><script>
const firebaseConfig = {
  apiKey: "AIzaSyFakeFakeFakeFakeFakeFakeFakeFake12",
  authDomain: "demo-app-123.firebaseapp.com",
  databaseURL: "https://demo-app-123-default-rtdb.europe-west1.firebasedatabase.app",
  projectId: "demo-app-123",
  storageBucket: "demo-app-123.appspot.com",
};
</script></body></html>"""


def site(routes: dict[str, str]) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        body = routes.get(request.url.path)
        return httpx.Response(200, text=body) if body is not None else httpx.Response(404)

    return handler


async def test_discovery_vite_spa_with_supabase() -> None:
    client, recorder, _ = make_client(site({"/": VITE_SPA, "/assets/index-a1b2.js": VITE_BUNDLE}))
    found = await discover(client, SITE, 10, 40)
    assert found.endpoints == [f"{SITE}/api/users/me", f"{SITE}/api/orders"]
    (project,) = found.supabase
    assert (project.ref, project.url, project.anon_key) == (REF, f"https://{REF}.supabase.co", ANON)
    assert ANON not in repr(found) and ANON not in json.dumps(found.summary())
    # CDN script'i kapsam dışı: hiç istenmedi
    assert [r.url.path for r in recorder.requests] == ["/", "/assets/index-a1b2.js"]


async def test_discovery_nextjs_graphql_and_versioned_paths() -> None:
    client, _, _ = make_client(site({"/": NEXT_PAGE, "/_next/static/chunks/main-1.js": NEXT_CHUNK}))
    found = await discover(client, SITE, 10, 40)
    assert found.graphql == [f"{SITE}/graphql"]
    assert set(found.endpoints) == {f"{SITE}/graphql", f"{SITE}/auth/login", f"{SITE}/v1/health"}
    assert found.supabase == [] and found.firebase == []


async def test_discovery_plain_html_firebase_config() -> None:
    client, _, _ = make_client(site({"/": PLAIN_FIREBASE}))
    found = await discover(client, SITE, 10, 40)
    (project,) = found.firebase
    assert project.project_id == "demo-app-123"
    assert project.database_url.endswith("firebasedatabase.app")  # type: ignore[union-attr]
    assert project.storage_bucket == "demo-app-123.appspot.com"
    assert project.api_key and project.api_key not in repr(found)


@pytest.mark.parametrize(
    "text",
    [
        'const docs="Read our /api guide at https://example.org/api/v2";',  # dış site
        'const s="/apiary";const t="/restaurant";const u="/version";',  # benzer kelimeler
        "const u=`/api/items/${id}`;",  # şablonlu yol (gerçek uç değil)
    ],
)
def test_endpoint_extraction_false_positives(text: str) -> None:
    assert extract_endpoints([text], SITE, 40) == []


def test_template_literal_endpoints() -> None:
    """Şablon string'deki uçlar: sorgu ya da değişken öncesindeki sabit yol alınır."""
    text = (
        "request(`/api/scans/web?lang=${lang}`);"
        "fetch(`/api/benchmark/categories?lang=${l}`);"
        "const v=`/api/v2/status${suffix}`;"
        "const u=`/api/scans/${encodeURIComponent(id)}/events?after=${a}`;"
    )
    assert extract_endpoints([text], SITE, 40) == [
        f"{SITE}/api/scans/web",
        f"{SITE}/api/benchmark/categories",
        f"{SITE}/api/v2/status",
    ]


def test_supabase_mention_without_url_is_not_a_project() -> None:
    text = f'// Supabase kullanıyoruz; anahtar: "{ANON}"'
    assert extract_supabase([text]) == []
    assert extract_firebase(['const projectId = document.title; // "projectId"']) == []


async def test_discovery_survives_unreachable_home() -> None:
    client, _, _ = make_client(lambda r: httpx.Response(503))
    found = await discover(client, SITE, 10, 40)
    assert found.summary() == {
        "endpoints": 0,
        "graphql": 0,
        "supabase": [],
        "firebase": [],
        "scripts_fetched": 0,
    }


# --- Faz 3 skoru


def test_phase3_score_is_count_first_with_critical_cap() -> None:
    penalties = {"critical": 40, "high": 20, "medium": 8, "low": 3, "info": 0}
    assert summarize([], penalties, 20)["score"] == 100
    one_high = summarize([Severity.HIGH], penalties, 20)
    assert one_high["score"] == 80 and one_high["findings"] == 1
    crit = summarize([Severity.CRITICAL, Severity.LOW], penalties, 20)
    assert crit["score"] == 20 and crit["by_severity"]["critical"] == 1
    assert summarize([Severity.CRITICAL] * 5, penalties, 20)["score"] == 0


async def test_phase3_score_not_blended_with_phase12(sessionmaker: SM) -> None:
    async with sessionmaker() as session:
        session.add(
            Scan(
                target_type=TargetType.WEB,
                target_label=SITE,
                status=ScanStatus.DONE,
                phase=1,
                score=91,
                category_scores={"security": 90},
            )
        )
        await session.commit()
    scan_id, token = await seed(sessionmaker)
    h = Harness(sessionmaker, token)
    h.registry.register(fake_check("active.fake.crit", get_one))  # high bulgu
    scan = await h.run(scan_id)
    assert scan.score == 80 and scan.category_scores is None
    async with sessionmaker() as session:
        phase1 = await session.scalar(select(Scan).where(Scan.phase == 1))
    assert phase1 is not None and phase1.score == 91  # Faz 1 skoruna dokunulmadı


def test_post_endpoints_are_marked() -> None:
    from launchcheck.active.discovery import extract_post_endpoints

    text = (
        'axios.post("/api/projects", d); fetch("/api/notes", { method: "POST" }); fetch("/api/x")'
    )
    assert extract_post_endpoints([text], SITE) == [f"{SITE}/api/projects", f"{SITE}/api/notes"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Lovable/supabase-js tipik
        (
            'await supabase.from("notes").insert({ body: text, user_id: uid })',
            {"notes": ["body", "user_id"]},
        ),
        # küçültülmüş bundle, dizi + kısaltılmış anahtar + tırnaklı anahtar
        (
            "e.from('orders').insert([{title,'user_id':t}]).select()",
            {"orders": ["title", "user_id"]},
        ),
        # upsert, satır arası, yayılım atlanır
        (
            "sb.from(`profiles`)\n  .upsert({\n ...p,\n full_name: n\n})",
            {"profiles": ["full_name"]},
        ),
    ],
)
def test_supabase_insert_columns(text: str, expected: dict[str, list[str]]) -> None:
    assert supabase_insert_columns(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        'supabase.from("notes").select("body").eq("id", x)',  # okuma: insert değil
        'sb.from("notes").insert(payload)',  # değişken: sütunlar bilinmez
        'sb.storage.from("docs").upload("a.pdf", file)',  # storage, tablo değil
    ],
)
def test_supabase_insert_columns_false_positives(text: str) -> None:
    assert supabase_insert_columns(text) == {}

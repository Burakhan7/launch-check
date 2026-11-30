"""A1.6 Supabase paketi + backend sahiplik kanıtı (düzeltmeler 1-3, 7). Sahte Supabase, dış ağ yok."""

import json
import uuid
from datetime import timedelta
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.backends import KEY_REQUIRED, PROOF_MISSING, TOKEN_MISMATCH, supabase_sql
from launchcheck.active.context import ActiveContext
from launchcheck.active.discovery import Discovery, SupabaseProject
from launchcheck.active.model import ActiveCheck
from launchcheck.active.mutation.cleanup import run_cleanup
from launchcheck.active.mutation.guard import MemoryMutationLog, MutationGuard
from launchcheck.active.ownership.challenge import new_verification
from launchcheck.active.packs.supabase import (
    AuthSignupOpen,
    ColumnExposure,
    RlsReadOpen,
    RlsWriteOpen,
    RpcUnauth,
    StorageListable,
    StoragePublicBucket,
)
from launchcheck.active.results import NotApplicable
from launchcheck.checks.base import Finding, TargetType
from launchcheck.config import get_settings
from launchcheck.db.models import BackendVerification, OwnershipStatus, Scan, ScanStatus, utcnow
from launchcheck.deep.events import MemoryEventSink
from launchcheck.main import app
from tests.active.fake_supabase import ANON, ORIGIN, REF, FakeSupabase, definition
from tests.active.helpers import SCAN_ID, SITE, make_client
from tests.active.test_orchestrator import Harness, fake_check, get_one
from tests.conftest import FakeRedis

SM = async_sessionmaker[AsyncSession]
PERSON = {"id": "u1", "email": "a@b.co", "phone": "+905321112233", "full_name": "A B"}


def project(**names: Any) -> SupabaseProject:
    return SupabaseProject(REF, ORIGIN, anon_key=ANON, **names)


async def run(
    check: type[ActiveCheck],
    fake: FakeSupabase,
    proj: SupabaseProject | None = None,
    write: bool = False,
) -> tuple[list[Finding], ActiveContext, MutationGuard]:
    client, _recorder, _ = make_client(fake, origins=(SITE, ORIGIN))
    guard = MutationGuard(
        client,
        MemoryMutationLog(),
        SCAN_ID,
        allowed_kinds=frozenset({"baas"}) if write else frozenset(),
        dry_run=False,
    )
    proj = proj or project()
    ctx = ActiveContext(
        scan_id=SCAN_ID,
        scope=client.scope,
        level="A",
        fingerprint={},
        client=client,
        mutations=guard,
        events=MemoryEventSink(),
        discovery=Discovery(supabase=[proj]),
        verified_backends=frozenset({"supabase"}),
        supabase=[proj],
    )
    ctx.current_check = check.id
    findings = await check().run(ctx)
    assert fake.keys_seen <= {ANON}  # her istekte anahtar başlığı
    dumped = json.dumps([f.evidence for f in findings], ensure_ascii=False)
    assert ANON not in dumped and "a@b.co" not in dumped and "+905321112233" not in dumped
    return findings, ctx, guard


# --- rls_read_open


@pytest.mark.parametrize(
    ("fake", "proj", "table"),
    [
        # Lovable/Bolt tarzı: tablo adı koddan
        (FakeSupabase(tables={"profiles": [PERSON]}), project(tables=["profiles"]), "profiles"),
        # Tablo adı yalnızca OpenAPI şemasından
        (
            FakeSupabase(
                tables={"orders": [{"id": 1, "customer_email": "a@b.co", "address": "x"}]},
                definitions={"orders": definition({"id": None}, [])},
            ),
            project(),
            "orders",
        ),
        # Türkçe tablo adı, hassas alan yok ama tablo adı hassas
        (
            FakeSupabase(tables={"kullanicilar": [{"id": 1, "ad": "A"}]}),
            project(tables=["kullanicilar"]),
            "kullanicilar",
        ),
    ],
)
async def test_rls_read_open_positive(
    fake: FakeSupabase, proj: SupabaseProject, table: str
) -> None:
    findings, _, _ = await run(RlsReadOpen, fake, proj)
    (finding,) = findings
    assert [t["table"] for t in finding.evidence["tables"]] == [table]
    assert all(c[1].endswith(f"/{table}") or "/rest/v1/" in c[1] for c in fake.calls)


@pytest.mark.parametrize(
    "fake",
    [
        FakeSupabase(
            tables={"products": [{"id": 1, "name": "Kalem", "price": 5}]}
        ),  # herkese açık katalog
        FakeSupabase(),  # RLS açık: boş liste
    ],
)
async def test_rls_read_open_false_positives(fake: FakeSupabase) -> None:
    findings, _, _ = await run(RlsReadOpen, fake, project(tables=["products"]))
    assert findings == []


async def test_rls_read_only_asks_one_row() -> None:
    fake = FakeSupabase(tables={"profiles": [PERSON] * 50})
    await run(RlsReadOpen, fake, project(tables=["profiles"]))
    assert ("GET", "/rest/v1/profiles") in fake.calls  # limit=1 sorgusuyla tek istek


# --- column_exposure


async def test_column_exposure_on_public_table() -> None:
    fake = FakeSupabase(tables={"posts": [{"id": 1, "title": "x", "author_token": "t"}]})
    findings, _, _ = await run(ColumnExposure, fake, project(tables=["posts"]))
    (finding,) = findings
    assert finding.evidence["tables"] == [{"table": "posts", "columns": ["author_token"]}]


@pytest.mark.parametrize(
    "tables",
    [
        {"posts": [{"id": 1, "title": "x", "body": "y"}]},  # temiz
        {"profiles": [{"id": 1, "password_hash": "h"}]},  # tablo zaten hassas: read_open raporlar
    ],
)
async def test_column_exposure_false_positives(tables: dict[str, Any]) -> None:
    findings, _, _ = await run(
        ColumnExposure, FakeSupabase(tables=tables), project(tables=list(tables))
    )
    assert findings == []


# --- rpc_unauth (yalnızca GET)


async def test_rpc_returns_data_and_volatile_is_untested() -> None:
    fake = FakeSupabase(rpcs={"get_all_users": [{"id": 1}], "delete_account": 405})
    findings, ctx, _ = await run(RpcUnauth, fake, project(rpcs=["get_all_users", "delete_account"]))
    (finding,) = findings
    assert finding.evidence["functions"] == ["get_all_users"]
    assert ctx.untested_parts[RpcUnauth.id] == ["volatile_rpc"]
    assert all(m == "GET" for m, p in fake.calls)  # RPC asla POST ile çağrılmadı


@pytest.mark.parametrize(
    "rpcs",
    [
        {"list_customers": [{"full_name": "x", "email": "a@b.co", "phone": "1"}]},  # ad + alanlar
        {"search": [{"title": "x", "password_hash": "h"}]},  # nötr ad, güçlü alan
        {"kullanicilari_getir": [{"ad": "x"}]},  # TR hassas ad
    ],
)
async def test_rpc_sensitive_data_structures(rpcs: dict[str, Any]) -> None:
    findings, _, _ = await run(RpcUnauth, FakeSupabase(rpcs=rpcs), project(rpcs=list(rpcs)))
    (finding,) = findings
    assert finding.evidence["functions"] == list(rpcs)


@pytest.mark.parametrize(
    "rpcs",
    [
        {"get_stats": None},
        {"get_stats": []},
        {"get_stats": {"profiles": 2}},  # A1.10 canlı tur: herkese açık sayaç
        {"search_products": [{"name": "Kalem", "price": 5}]},  # herkese açık katalog araması
    ],
)
async def test_rpc_false_positives(rpcs: dict[str, Any]) -> None:
    findings, _, _ = await run(RpcUnauth, FakeSupabase(rpcs=rpcs), project(rpcs=list(rpcs)))
    assert findings == []


async def test_rpc_verify_function_is_never_tested() -> None:
    with pytest.raises(NotApplicable):
        await run(RpcUnauth, FakeSupabase(), project(rpcs=["launchcheck_verify"]))


# --- storage


async def test_storage_listable() -> None:
    fake = FakeSupabase(
        buckets=[{"name": "avatars", "public": True}, {"name": "invoices", "public": False}]
    )
    findings, ctx, _ = await run(StorageListable, fake)
    (finding,) = findings
    assert finding.evidence["buckets"] == ["avatars", "invoices"]
    assert ctx.untested_parts[StorageListable.id] == ["storage_list_post"]


async def test_storage_not_listable_is_safe() -> None:
    findings, _, _ = await run(StorageListable, FakeSupabase(buckets=None))
    assert findings == []


@pytest.mark.parametrize(
    ("buckets", "proj", "expected"),
    [
        ([{"name": "invoices", "public": True}], project(buckets=["invoices"]), ["invoices"]),
        (
            None,
            project(buckets=["kimlik-belgeleri"], public_buckets=["kimlik-belgeleri"]),
            ["kimlik-belgeleri"],
        ),
        ([{"name": "avatars", "public": True}], project(buckets=["avatars"]), []),  # normal
        ([{"name": "contracts", "public": False}], project(buckets=["contracts"]), []),  # private
    ],
)
async def test_storage_public_bucket(
    buckets: Any, proj: SupabaseProject, expected: list[str]
) -> None:
    findings, _, _ = await run(StoragePublicBucket, FakeSupabase(buckets=buckets), proj)
    assert [b for f in findings for b in f.evidence["buckets"]] == expected


@pytest.mark.parametrize(
    "bucket",
    ["invoices", "faturalar", "user-documents"],  # EN, TR, tireli; bucket bilgisi anon'a kapalı
)
async def test_storage_public_bucket_via_object_probe(bucket: str) -> None:
    """A1.10 canlı tur: bucket bilgisi (RLS) ve kodda sabit public URL yok (`getPublicUrl` çalışma
    anında üretir). Var olmayan dosya isteği açık bucket'ta NoSuchKey döner."""
    fake = FakeSupabase(object_buckets={bucket: True})
    findings, _, _ = await run(StoragePublicBucket, fake, project(buckets=[bucket]))
    (finding,) = findings
    assert finding.evidence["buckets"] == [bucket]
    probes = [p for m, p in fake.calls if "/object/public/" in p]
    assert probes and all(m == "GET" for m, p in fake.calls)  # yalnızca okuma


@pytest.mark.parametrize(
    ("bucket", "public"),
    [("contracts", False), ("avatars", True)],  # özel hassas bucket; herkese açık olması normal
)
async def test_storage_object_probe_false_positives(bucket: str, public: bool) -> None:
    fake = FakeSupabase(object_buckets={bucket: public})
    findings, _, _ = await run(StoragePublicBucket, fake, project(buckets=[bucket]))
    assert findings == []
    if bucket == "avatars":
        assert not any("/object/public/" in p for _, p in fake.calls)  # hassas değil: denenmez


# --- auth ayarları (salt okunur; hesap oluşturulmaz)


@pytest.mark.parametrize(
    ("settings", "vulnerable"),
    [
        ({"disable_signup": False, "mailer_autoconfirm": True}, True),
        ({"disable_signup": False, "mailer_autoconfirm": False}, False),
        ({"disable_signup": True, "mailer_autoconfirm": True}, False),
    ],
)
async def test_auth_settings(settings: dict[str, Any], vulnerable: bool) -> None:
    fake = FakeSupabase(settings=settings)
    findings, _, _ = await run(AuthSignupOpen, fake)
    assert bool(findings) is vulnerable
    assert fake.calls == [("GET", "/auth/v1/settings")]  # signup hiç çağrılmadı


# --- rls_write_open (guard: sentinel + telafi)

NOTES = {"notes": definition({"id": "uuid", "body": None}, ["body"])}


async def test_rls_write_open_creates_and_cleans_sentinel() -> None:
    fake = FakeSupabase(definitions=NOTES, insertable={"notes"}, deletable={"notes"})
    findings, _, guard = await run(RlsWriteOpen, fake, write=True)
    (finding,) = findings
    assert finding.evidence["tables"] == ["notes"]
    assert await run_cleanup(guard) == []
    assert fake.tables["notes"] == []  # test satırı silindi, doğrulandı
    body = json.dumps(fake.tables)
    assert "launchcheck-test-" not in body


async def test_insert_only_policy_leaves_reported_orphan() -> None:
    fake = FakeSupabase(definitions=NOTES, insertable={"notes"})  # ekle var, sil yok
    findings, _, guard = await run(RlsWriteOpen, fake, write=True)
    assert len(findings) == 1
    (orphan,) = await run_cleanup(guard)
    assert orphan.reason == "still_present" and orphan.sentinel.startswith("launchcheck-test-")


@pytest.mark.parametrize(
    ("defs", "insertable"),
    [
        (NOTES, set()),  # RLS kapalı değil: insert reddedildi
        (
            {"contact_messages": definition({"id": "uuid", "body": None}, ["body"])},
            {"contact_messages"},
        ),
    ],
)
async def test_rls_write_false_positives(defs: dict[str, Any], insertable: set[str]) -> None:
    fake = FakeSupabase(definitions=defs, insertable=insertable, deletable=insertable)
    try:
        findings, _ctx, _guard = await run(RlsWriteOpen, fake, write=True)
    except NotApplicable:
        findings = []
    assert findings == []
    assert not any(m == "POST" and "contact" in p for m, p in fake.calls)


@pytest.mark.parametrize(
    ("table", "columns", "inserts"),
    [
        ("notes", ["id", "body"], ["body"]),  # Lovable/supabase-js tipik
        ("orders", ["id", "title", "user_id"], ["title", "user_id"]),  # çok sütunlu
        ("mesajlar", ["id", "metin"], ["id", "metin"]),  # TR ad; koddaki id gönderilmez
    ],
)
async def test_rls_write_open_with_hidden_schema_uses_code_columns(
    table: str, columns: list[str], inserts: list[str]
) -> None:
    """A1.10 canlı tur: yeni Supabase projeleri şemayı anon'a göstermiyor. Sütunlar koddaki
    insert çağrısından; `id` varlığı önce GET (limit=0) ile doğrulanır."""
    fake = FakeSupabase(
        columns={table: columns}, insertable={table}, deletable={table}, tables={table: []}
    )
    proj = project(tables=[table], insert_columns={table: inserts})
    findings, ctx, guard = await run(RlsWriteOpen, fake, proj, write=True)
    (finding,) = findings
    assert finding.evidence["tables"] == [table]
    assert await run_cleanup(guard) == [] and fake.tables[table] == []
    assert ctx.untested_parts[RlsWriteOpen.id] == ["supabase_schema_hidden"]
    methods = [m for m, p in fake.calls if p == f"/rest/v1/{table}"]
    assert methods[0] == "GET" and "POST" in methods  # önce yan etkisiz pk doğrulaması


@pytest.mark.parametrize(
    ("columns", "insertable"),
    [
        (["uuid", "body"], {"notes"}),  # `id` sütunu yok: silinemez, hiç eklenmez
        (["id", "body"], set()),  # RLS ekleme reddediyor
    ],
)
async def test_rls_write_hidden_schema_false_positives(
    columns: list[str], insertable: set[str]
) -> None:
    fake = FakeSupabase(columns={"notes": columns}, insertable=insertable, deletable=insertable)
    proj = project(tables=["notes"], insert_columns={"notes": ["body"]})
    try:
        findings, _, guard = await run(RlsWriteOpen, fake, proj, write=True)
        assert await run_cleanup(guard) == []
    except NotApplicable:
        findings = []
    assert findings == []
    if "id" not in columns:
        assert not any(m == "POST" for m, _ in fake.calls)


async def test_write_skipped_when_schema_hidden_or_pk_without_default() -> None:
    with pytest.raises(NotApplicable):
        await run(RlsWriteOpen, FakeSupabase(definitions={}), write=True)
    no_default_pk = {"t": definition({"id": None, "body": None}, ["id", "body"])}
    with pytest.raises(NotApplicable):
        await run(
            RlsWriteOpen, FakeSupabase(definitions=no_default_pk, insertable={"t"}), write=True
        )


# --- backend sahiplik kanıtı: API


@pytest.fixture
async def p3(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, fake_redis: FakeRedis) -> Any:
    from tests.active.helpers import FakeDns

    settings = get_settings()
    monkeypatch.setattr(settings, "phase3_enabled", True)
    monkeypatch.setattr(settings, "phase3_consent_ip_salt", "tuz")
    saved = {k: getattr(app.state, k, None) for k in ("redis", "phase3_dns", "phase3_backend_get")}
    app.state.redis = fake_redis
    app.state.phase3_dns = FakeDns()
    yield client
    for key, value in saved.items():
        setattr(app.state, key, value)


async def verified_site(c: AsyncClient) -> str:
    data = (await c.post("/api/phase3/verify/start", json={"origin": SITE})).json()
    app.state.phase3_dns.records[data["dns_record"]["host"]] = [data["dns_record"]["value"]]
    await c.post("/api/phase3/verify/check", json={"verification_id": data["verification_id"]})
    return str(data["verification_id"])


def proof_getter(fake: FakeSupabase) -> Any:
    async def get(url: str, headers: dict[str, str]) -> tuple[int, str]:
        response = fake(httpx.Request("GET", url, headers=headers))
        return response.status_code, response.text

    return get


async def test_backend_proof_flow_and_scope(p3: AsyncClient, sessionmaker: SM) -> None:
    vid = await verified_site(p3)
    started = await p3.post(
        "/api/phase3/backends/start", json={"verification_id": vid, "kind": "supabase", "ref": REF}
    )
    assert started.status_code == 201
    data = started.json()
    assert data["origin"] == ORIGIN and "launchcheck_verify" in data["instructions"]["sql"]
    token = data["instructions"]["sql"].split("'")[1]
    fake = FakeSupabase(proof="lc_backend_yanlis")
    app.state.phase3_backend_get = proof_getter(fake)
    bid = data["backend_verification_id"]

    def check(key):
        return p3.post(
            "/api/phase3/backends/check", json={"backend_verification_id": bid, "anon_key": key}
        )

    assert (await check(None)).json()["error"] == KEY_REQUIRED
    assert (await check(ANON)).json()["error"] == TOKEN_MISMATCH
    fake.proof = None
    assert (await check(ANON)).json()["error"] == PROOF_MISSING
    fake.proof = token
    assert (await check(ANON)).json() == {"status": "verified", "error": None}

    created = await p3.post("/api/phase3/scans", json={"verification_id": vid, "consent": True})
    async with sessionmaker() as session:
        scan = await session.get(Scan, uuid.UUID(created.json()["scan_id"]))
        assert scan is not None
        assert scan.scope == {"origins": sorted([SITE, ORIGIN])}
        assert scan.options["backends"][0]["ref"] == REF


async def test_backend_requires_verified_site_and_valid_ref(p3: AsyncClient) -> None:
    pending = (await p3.post("/api/phase3/verify/start", json={"origin": SITE})).json()
    body = {"verification_id": pending["verification_id"], "kind": "supabase", "ref": REF}
    assert (await p3.post("/api/phase3/backends/start", json=body)).status_code == 403
    vid = await verified_site(p3)
    bad = await p3.post(
        "/api/phase3/backends/start",
        json={"verification_id": vid, "kind": "supabase", "ref": "../evil"},
    )
    assert bad.json()["error"]["code"] == "invalid_backend_ref"


def test_sql_is_literal_safe() -> None:
    sql = supabase_sql("lc_backend_abcDEF-_123", "launchcheck_verify")
    assert "'lc_backend_abcDEF-_123'::text" in sql and "grant execute" in sql
    assert sql.count("'") == 2


# --- backend sahiplik kanıtı: tarama başında


async def seed_backend(sm: SM, token: str, site_token_holder: dict[str, str]) -> uuid.UUID:
    v = new_verification(SITE, "siten.com", 24)
    v.status = OwnershipStatus.VERIFIED
    v.verified_at = utcnow()
    async with sm() as session:
        session.add(v)
        await session.flush()
        backend = BackendVerification(
            ownership_id=v.id,
            kind="supabase",
            ref=REF,
            origin=ORIGIN,
            token=token,
            status=OwnershipStatus.VERIFIED,
            verified_at=utcnow(),
            expires_at=utcnow() + timedelta(days=1),
        )
        session.add(backend)
        await session.flush()
        scan = Scan(
            target_type=TargetType.WEB,
            target_label=SITE,
            status=ScanStatus.QUEUED,
            phase=3,
            scope={"origins": [ORIGIN, SITE]},
            ownership_id=v.id,
            level="A",
            options={
                "write_baas": False,
                "write_api": False,
                "backends": [
                    {"id": str(backend.id), "kind": "supabase", "ref": REF, "origin": ORIGIN}
                ],
            },
        )
        session.add(scan)
        await session.commit()
        site_token_holder["token"] = v.token
        return scan.id


def site_and_supabase(fake: FakeSupabase, with_key: bool = True) -> Any:
    html = f'<script>const sb=createClient("{ORIGIN}","{ANON if with_key else ""}")</script>'

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == f"{REF}.supabase.co":
            return fake(request)
        return httpx.Response(200, text=html)

    return handler


@pytest.mark.parametrize(
    ("proof", "with_key", "status", "reason"),
    [
        ("lc_backend_dogru", True, "vulnerable", None),
        ("lc_backend_baska", True, "skipped", "backend_proof_failed"),
        ("lc_backend_dogru", False, "skipped", "backend_key_not_found"),
    ],
)
async def test_backend_reverified_at_scan_start(
    sessionmaker: SM, proof: str, with_key: bool, status: str, reason: str | None
) -> None:
    holder: dict[str, str] = {}
    scan_id = await seed_backend(sessionmaker, "lc_backend_dogru", holder)
    fake = FakeSupabase(proof=proof)
    h = Harness(sessionmaker, holder["token"], handler=site_and_supabase(fake, with_key))
    probe = fake_check("active.supabase.probe", get_one, requires_backend="supabase")
    h.registry.register(probe)
    scan = await h.run(scan_id)
    result = scan.meta["phase3"]["results"]["active.supabase.probe"]
    assert result["status"] == status and result.get("reason") == reason
    assert ANON not in json.dumps(scan.meta)


async def test_unlisted_origin_in_scope_aborts(sessionmaker: SM) -> None:
    holder: dict[str, str] = {}
    scan_id = await seed_backend(sessionmaker, "lc_backend_dogru", holder)
    async with sessionmaker() as session:
        scan = await session.get(Scan, scan_id)
        assert scan is not None
        scan.scope = {"origins": [SITE, ORIGIN, "https://kurban.supabase.co"]}
        await session.commit()
    h = Harness(sessionmaker, holder["token"], handler=site_and_supabase(FakeSupabase()))
    h.registry.register(fake_check("active.fake.x", get_one))
    scan = await h.run(scan_id)
    assert scan.abort_reason == "ownership_revoked"


def test_site_requests_never_go_to_backend_origin() -> None:
    """Kapsamda backend varken (alfabetik olarak önce gelse bile) site istekleri siteye gider."""
    from launchcheck.active.packs.generic._common import root

    client, _, _ = make_client(origins=(SITE, ORIGIN))
    ctx = ActiveContext(
        scan_id=SCAN_ID,
        scope=client.scope,
        level="A",
        fingerprint={},
        client=client,
        mutations=MutationGuard(
            client, MemoryMutationLog(), SCAN_ID, allowed_kinds=frozenset(), dry_run=False
        ),
        events=MemoryEventSink(),
        site_origin=SITE,
    )
    assert sorted(str(o) for o in ctx.scope.origins)[0] == ORIGIN  # tuzak: sıralamada önce
    assert root(ctx) == SITE

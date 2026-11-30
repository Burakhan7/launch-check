"""A1.7 Firebase paketi + Hosting kanıtı + yol önekli kapsam (düzeltmeler 1, 4). Dış ağ yok."""

import json
import re
import uuid
from datetime import timedelta
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.backends import PROOF_MISSING, TOKEN_MISMATCH, backend_scope, check_firebase
from launchcheck.active.context import ActiveContext
from launchcheck.active.discovery import Discovery, FirebaseProject, extract_firebase
from launchcheck.active.errors import OutOfScopeError
from launchcheck.active.model import ActiveCheck
from launchcheck.active.mutation.cleanup import run_cleanup
from launchcheck.active.mutation.guard import MemoryMutationLog, MutationGuard
from launchcheck.active.ownership.challenge import new_verification
from launchcheck.active.ownership.scope import Scope
from launchcheck.active.packs.firebase import (
    ApikeyUnrestricted,
    FirestoreReadUnauth,
    FirestoreWriteUnauth,
    RtdbReadUnauth,
    RtdbWriteUnauth,
    StorageRulesOpen,
)
from launchcheck.active.results import NotApplicable
from launchcheck.checks.base import Finding, Severity, TargetType
from launchcheck.config import get_settings
from launchcheck.db.models import BackendVerification, OwnershipStatus, Scan, ScanStatus, utcnow
from launchcheck.deep.events import MemoryEventSink
from launchcheck.main import app
from tests.active.helpers import SCAN_ID, SITE, make_client
from tests.active.test_orchestrator import Harness, fake_check, get_one
from tests.conftest import FakeRedis

PID = "demo-app-123"
KEY = "AIzaSyFakeFakeFakeFakeFakeFakeFakeFake12"
PROOF_PATH = "/.well-known/launchcheck-verify.txt"
SM = async_sessionmaker[AsyncSession]


class FakeFirebase:
    def __init__(self, **cfg: Any) -> None:
        self.rtdb: dict[str, Any] | None = cfg.get("rtdb")  # None: okuma reddedilir
        self.rtdb_write = cfg.get("rtdb_write", False)
        self.rtdb_delete = cfg.get("rtdb_delete", True)
        self.collections: dict[str, list[dict[str, Any]]] = cfg.get("collections", {})
        self.fs_write = cfg.get("fs_write", False)
        self.storage_list = cfg.get("storage_list")
        self.key_open = cfg.get("key_open", False)
        self.proof: str | None = cfg.get("proof")
        self.docs: dict[str, dict[str, Any]] = {}
        self.calls: list[tuple[str, str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        self.calls.append((request.method, host, path))
        if host in (f"{PID}.web.app", f"{PID}.firebaseapp.com"):
            if path == PROOF_PATH and self.proof:
                return httpx.Response(200, text=self.proof + "\n")
            return httpx.Response(200, text="<!doctype html><div id=root></div>")  # SPA rewrite
        if host.endswith(("firebaseio.com", "firebasedatabase.app")):
            return self._rtdb(request, path)
        if host == "firestore.googleapis.com":
            return self._firestore(request, path)
        if host == "firebasestorage.googleapis.com":
            if self.storage_list is None:
                return httpx.Response(403, json={"error": {"code": 403}})
            return httpx.Response(200, json=self.storage_list)
        if host == "www.googleapis.com":
            if not self.key_open:
                return httpx.Response(
                    403, json={"error": {"message": "Requests from referer <empty> are blocked."}}
                )
            return httpx.Response(
                200, json={"projectId": self.key_open if isinstance(self.key_open, str) else PID}
            )
        return httpx.Response(404)

    def _rtdb(self, request: httpx.Request, path: str) -> httpx.Response:
        if request.method == "GET" and path == "/.json":
            if self.rtdb is None:
                return httpx.Response(401, json={"error": "Permission denied"})
            assert request.url.params.get("shallow") == "true"
            return httpx.Response(200, json={k: True for k in self.rtdb} or None)
        if request.method == "POST" and path == "/launchcheck_tests.json":
            if not self.rtdb_write:
                return httpx.Response(401, json={"error": "Permission denied"})
            key = "-N" + uuid.uuid4().hex[:10]
            self.docs[key] = json.loads(request.content)
            return httpx.Response(200, json={"name": key})
        if m := re.fullmatch(r"/launchcheck_tests/(.+)\.json", path):
            if request.method == "DELETE" and self.rtdb_delete:
                self.docs.pop(m.group(1), None)
                return httpx.Response(200, text="null")
            if request.method == "DELETE":
                return httpx.Response(401, json={"error": "Permission denied"})
            doc = self.docs.get(m.group(1))
            return httpx.Response(200, json=doc)
        return httpx.Response(404)

    def _firestore(self, request: httpx.Request, path: str) -> httpx.Response:
        base = f"/v1/projects/{PID}/databases/(default)/documents/"
        if not path.startswith(base):
            return httpx.Response(403)
        rest = path.removeprefix(base)
        if request.method == "GET" and "/" not in rest:
            docs = self.collections.get(rest)
            if docs is None:
                return httpx.Response(403, json={"error": {"status": "PERMISSION_DENIED"}})
            return httpx.Response(200, json={"documents": docs[:1]} if docs else {})
        if request.method == "POST" and rest == "launchcheck_tests":
            if not self.fs_write:
                return httpx.Response(403, json={"error": {"status": "PERMISSION_DENIED"}})
            name = f"projects/{PID}/databases/(default)/documents/launchcheck_tests/{uuid.uuid4().hex[:20]}"
            self.docs[name] = json.loads(request.content)
            return httpx.Response(
                200, json={"name": name, "fields": json.loads(request.content)["fields"]}
            )
        name = path.removeprefix("/v1/")
        if request.method == "DELETE":
            self.docs.pop(name, None)
            return httpx.Response(200, json={})
        if request.method == "GET":
            return (
                httpx.Response(200, json={"name": name})
                if name in self.docs
                else httpx.Response(404)
            )
        return httpx.Response(405)


def firebase_scope() -> Scope:
    origins, paths = backend_scope("firebase", PID)
    return Scope([SITE, *origins], paths)


async def run(
    check: type[ActiveCheck],
    fake: FakeFirebase,
    project: FirebaseProject | None = None,
    write: bool = False,
) -> tuple[list[Finding], ActiveContext, MutationGuard]:
    client, _, _ = make_client(fake)
    client._scope = firebase_scope()  # gerçek Firebase kapsamı (yol önekli)
    guard = MutationGuard(
        client,
        MemoryMutationLog(),
        SCAN_ID,
        allowed_kinds=frozenset({"baas"}) if write else frozenset(),
        dry_run=False,
    )
    project = project or FirebaseProject(PID, api_key=KEY)
    ctx = ActiveContext(
        scan_id=SCAN_ID,
        scope=client.scope,
        level="A",
        fingerprint={},
        client=client,
        mutations=guard,
        events=MemoryEventSink(),
        discovery=Discovery(firebase=[project]),
        verified_backends=frozenset({"firebase"}),
        firebase=[project],
        site_origin=SITE,
    )
    ctx.current_check = check.id
    findings = await check().run(ctx)
    dumped = json.dumps([f.evidence for f in findings], ensure_ascii=False)
    assert KEY not in dumped and "a@b.co" not in dumped
    for _, host, path in fake.calls:  # başka projeye hiçbir istek gitmedi
        assert PID in host or f"/{PID}" in path or host == "www.googleapis.com", (host, path)
    return findings, ctx, guard


# --- yol önekli kapsam


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        (
            f"https://firestore.googleapis.com/v1/projects/{PID}/databases/(default)/documents/users",
            True,
        ),
        (
            f"https://firestore.googleapis.com/v1/projects/{PID}-kurban/databases/(default)/documents/x",
            False,
        ),
        (
            "https://firestore.googleapis.com/v1/projects/baska-proje/databases/(default)/documents/x",
            False,
        ),
        (f"https://firestore.googleapis.com/v1/projects/{PID}/../baska/x", False),
        (f"https://firestore.googleapis.com/v1/projects/{PID}%2F..%2Fbaska/x", False),
        (f"https://firebasestorage.googleapis.com/v0/b/{PID}.appspot.com/o", True),
        ("https://firebasestorage.googleapis.com/v0/b/kurban.appspot.com/o", False),
        (f"https://{PID}-default-rtdb.firebaseio.com/.json", True),
        ("https://kurban-default-rtdb.firebaseio.com/.json", False),
        ("https://www.googleapis.com/identitytoolkit/v3/relyingparty/getProjectConfig", True),
        ("https://www.googleapis.com/youtube/v3/videos", False),
    ],
)
def test_firebase_scope_is_project_bound(url: str, allowed: bool) -> None:
    assert firebase_scope().is_in_scope(url) is allowed


def test_scope_json_roundtrip_and_proxy_hosts() -> None:
    scope = firebase_scope()
    again = Scope.from_json(scope.to_json())
    assert again.to_json() == scope.to_json()
    assert scope.allows_host_port("firestore.googleapis.com", 443)  # proxy: host düzeyi
    assert not scope.allows_host_port("evil.googleapis.com", 443)


async def test_out_of_project_request_never_sent() -> None:
    fake = FakeFirebase()
    client, recorder, _ = make_client(fake)
    client._scope = firebase_scope()
    with pytest.raises(OutOfScopeError):
        await client.get(
            "https://firestore.googleapis.com/v1/projects/kurban/databases/(default)/documents/users"
        )
    assert recorder.requests == []


# --- Hosting kanıtı


def getter(fake: FakeFirebase) -> Any:
    async def get(url: str, headers: dict[str, str]) -> tuple[int, str]:
        response = fake(httpx.Request("GET", url, headers=headers))
        return response.status_code, response.text

    return get


async def test_hosting_proof() -> None:
    assert (
        await check_firebase(
            getter(FakeFirebase(proof="lc_backend_t")), PID, PROOF_PATH, "lc_backend_t"
        )
        is None
    )
    # SPA her yola index.html döner: kanıt değil
    assert (
        await check_firebase(getter(FakeFirebase()), PID, PROOF_PATH, "lc_backend_t")
        == TOKEN_MISMATCH
    )

    async def not_found(url: str, headers: dict[str, str]) -> tuple[int, str]:
        return 404, ""

    assert await check_firebase(not_found, PID, PROOF_PATH, "lc_backend_t") == PROOF_MISSING


# --- RTDB

CONFIG_EU = FirebaseProject(
    PID, api_key=KEY, database_url=f"https://{PID}-default-rtdb.europe-west1.firebasedatabase.app"
)


@pytest.mark.parametrize(
    "project",
    [
        FirebaseProject(PID, api_key=KEY),  # varsayılan örnek (us-central1)
        CONFIG_EU,  # yapılandırmadaki bölgesel örnek
        FirebaseProject(PID, database_url=f"https://{PID}.firebaseio.com"),  # eski adlandırma
    ],
)
async def test_rtdb_read_open(project: FirebaseProject) -> None:
    fake = FakeFirebase(rtdb={"users": 1, "messages": 1})
    findings, _, _ = await run(RtdbReadUnauth, fake, project)
    assert findings and findings[0].evidence["top_level_keys"] == ["messages", "users"]


async def test_rtdb_locked_is_safe() -> None:
    assert (await run(RtdbReadUnauth, FakeFirebase(rtdb=None)))[0] == []


@pytest.mark.parametrize("project", [FirebaseProject(PID, api_key=KEY), CONFIG_EU])
async def test_rtdb_empty_but_open_is_high(project: FirebaseProject) -> None:
    """A1.10 canlı tur: test modunda açılmış boş DB 200 `null` döner (kapalıysa 401). Henüz veri
    sızmıyor ama ilk kayıtla sızar; "güvenli" denmemeli."""
    findings = (await run(RtdbReadUnauth, FakeFirebase(rtdb={}), project))[0]
    assert findings  # bölgesel yapılandırmada her örnek ayrı bulgu
    for finding in findings:
        assert finding.severity == Severity.HIGH and finding.evidence["empty"] is True
        assert "top_level_keys" not in finding.evidence


async def test_rtdb_with_data_stays_critical() -> None:
    (finding,) = (await run(RtdbReadUnauth, FakeFirebase(rtdb={"users": 1})))[0]
    assert finding.severity == Severity.CRITICAL and "empty" not in finding.evidence


async def test_rtdb_other_instance_is_not_touched() -> None:
    project = FirebaseProject(PID, database_url="https://kurban-db.firebaseio.com")
    fake = FakeFirebase(rtdb={"x": 1})
    _, ctx, _ = await run(RtdbReadUnauth, fake, project)
    assert ctx.untested_parts[RtdbReadUnauth.id] == ["rtdb_other_instance"]
    assert all("kurban" not in host for _, host, _ in fake.calls)


async def test_rtdb_write_open_cleans_up() -> None:
    fake = FakeFirebase(rtdb_write=True)
    findings, _, guard = await run(RtdbWriteUnauth, fake, write=True)
    assert len(findings) == 1
    assert await run_cleanup(guard) == [] and fake.docs == {}


async def test_rtdb_write_denied_and_delete_denied() -> None:
    assert (await run(RtdbWriteUnauth, FakeFirebase(), write=True))[0] == []
    fake = FakeFirebase(rtdb_write=True, rtdb_delete=False)
    findings, _, guard = await run(RtdbWriteUnauth, fake, write=True)
    (orphan,) = await run_cleanup(guard)
    assert findings and orphan.reason == "undo_failed" and orphan.record_id.startswith("-N")


# --- Firestore


def doc(**fields: str) -> dict[str, Any]:
    return {"name": "x", "fields": {k: {"stringValue": v} for k, v in fields.items()}}


@pytest.mark.parametrize(
    ("collections", "names"),
    [
        ({"users": [doc(email="a@b.co", phone="1")]}, ["users"]),  # React + Firestore
        ({"orders": [doc(total="9")]}, ["orders"]),  # adı hassas koleksiyon
        ({"kayitlar": [doc(sifre="x")]}, ["kayitlar"]),  # Türkçe güçlü alan
    ],
)
async def test_firestore_read_open(collections: dict[str, Any], names: list[str]) -> None:
    project = FirebaseProject(PID, api_key=KEY, collections=list(collections))
    findings, _, _ = await run(FirestoreReadUnauth, FakeFirebase(collections=collections), project)
    (finding,) = findings
    assert [c["collection"] for c in finding.evidence["collections"]] == names


@pytest.mark.parametrize(
    "collections",
    [{"products": [doc(name="Kalem", price="5")]}, {}],  # herkese açık katalog; kurallar kapalı
)
async def test_firestore_read_false_positives(collections: dict[str, Any]) -> None:
    project = FirebaseProject(PID, api_key=KEY, collections=["products"])
    findings, _, _ = await run(FirestoreReadUnauth, FakeFirebase(collections=collections), project)
    assert findings == []


@pytest.mark.parametrize(
    "names",
    [["users"], ["orders", "products"], ["kullanicilar"]],  # EN, karışık, TR adlar
)
async def test_firestore_sensitive_collection_empty_but_open_is_high(names: list[str]) -> None:
    project = FirebaseProject(PID, api_key=KEY, collections=names)
    fake = FakeFirebase(collections={n: [] for n in names})
    (finding,) = (await run(FirestoreReadUnauth, fake, project))[0]
    assert finding.severity == Severity.HIGH and finding.evidence["empty"] is True
    assert "products" not in [c["collection"] for c in finding.evidence["collections"]]


@pytest.mark.parametrize(
    ("names", "collections"),
    [
        (["products"], {"products": []}),  # boş ama adı hassas değil: katalog olabilir
        (["users"], {}),  # kurallar kapalı (403)
    ],
)
async def test_firestore_empty_false_positives(
    names: list[str], collections: dict[str, Any]
) -> None:
    project = FirebaseProject(PID, api_key=KEY, collections=names)
    findings, _, _ = await run(FirestoreReadUnauth, FakeFirebase(collections=collections), project)
    assert findings == []


async def test_firestore_data_beats_empty() -> None:
    project = FirebaseProject(PID, api_key=KEY, collections=["users", "orders"])
    fake = FakeFirebase(collections={"users": [doc(email="a@b.co")], "orders": []})
    (finding,) = (await run(FirestoreReadUnauth, fake, project))[0]
    assert finding.severity == Severity.CRITICAL and "empty" not in finding.evidence


async def test_firestore_without_known_collections_is_na() -> None:
    with pytest.raises(NotApplicable):
        await run(FirestoreReadUnauth, FakeFirebase())


async def test_firestore_write_open_uses_own_collection_and_cleans() -> None:
    fake = FakeFirebase(fs_write=True)
    findings, _, guard = await run(FirestoreWriteUnauth, fake, write=True)
    assert len(findings) == 1
    posts = [p for m, _, p in fake.calls if m == "POST"]
    assert posts and all(
        p.endswith("/documents/launchcheck_tests") for p in posts
    )  # gerçek koleksiyon yok
    assert await run_cleanup(guard) == [] and fake.docs == {}


async def test_firestore_write_denied() -> None:
    assert (await run(FirestoreWriteUnauth, FakeFirebase(), write=True))[0] == []


# --- Storage ve API anahtarı


@pytest.mark.parametrize(
    ("listing", "vulnerable"),
    [
        ({"items": [{"name": "users/a@b.co/kimlik.jpg"}], "prefixes": []}, True),
        ({"prefixes": ["u/"]}, True),
        (None, False),
    ],
)
async def test_storage_rules(listing: Any, vulnerable: bool) -> None:
    findings, _, _ = await run(StorageRulesOpen, FakeFirebase(storage_list=listing))
    assert bool(findings) is vulnerable
    if findings:
        assert "kimlik.jpg" not in json.dumps(findings[0].evidence)  # dosya adı saklanmaz


async def test_storage_bucket_of_other_project_ignored() -> None:
    project = FirebaseProject(PID, storage_bucket="kurban.appspot.com")
    fake = FakeFirebase(storage_list={"items": []})
    await run(StorageRulesOpen, fake, project)
    assert all("kurban" not in path for _, _, path in fake.calls)


@pytest.mark.parametrize(
    ("key_open", "vulnerable"),
    [
        (True, True),
        (False, False),
        ("baska-proje", False),
    ],  # referrer engeli; başka projenin anahtarı
)
async def test_apikey_unrestricted(key_open: Any, vulnerable: bool) -> None:
    fake = FakeFirebase(key_open=key_open)
    findings, _, _ = await run(ApikeyUnrestricted, fake)
    assert bool(findings) is vulnerable
    assert [(m, p) for m, _, p in fake.calls] == [
        ("GET", "/identitytoolkit/v3/relyingparty/getProjectConfig")
    ]


async def test_apikey_missing_is_na() -> None:
    with pytest.raises(NotApplicable):
        await run(ApikeyUnrestricted, FakeFirebase(), FirebaseProject(PID))


def test_firestore_collections_discovered() -> None:
    text = 'const q=collection(db, "users");db.collection("orders");collectionGroup(db,"messages")'
    config = f'const firebaseConfig={{apiKey:"{KEY}",projectId:"{PID}"}};'
    (project,) = extract_firebase([text + config])
    assert project.collections == ["users", "orders", "messages"]


# --- API + tarama başı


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


async def test_firebase_backend_api_flow(p3: AsyncClient, sessionmaker: SM) -> None:
    data = (await p3.post("/api/phase3/verify/start", json={"origin": SITE})).json()
    app.state.phase3_dns.records[data["dns_record"]["host"]] = [data["dns_record"]["value"]]
    await p3.post("/api/phase3/verify/check", json={"verification_id": data["verification_id"]})
    started = (
        await p3.post(
            "/api/phase3/backends/start",
            json={"verification_id": data["verification_id"], "kind": "firebase", "ref": PID},
        )
    ).json()
    assert started["instructions"]["proof_url"] == f"https://{PID}.web.app{PROOF_PATH}"
    token = started["instructions"]["proof_value"]
    app.state.phase3_backend_get = getter(FakeFirebase(proof=token))
    check = await p3.post(
        "/api/phase3/backends/check",
        json={"backend_verification_id": started["backend_verification_id"]},
    )
    assert check.json() == {"status": "verified", "error": None}
    created = await p3.post(
        "/api/phase3/scans", json={"verification_id": data["verification_id"], "consent": True}
    )
    async with sessionmaker() as session:
        scan = await session.get(Scan, uuid.UUID(created.json()["scan_id"]))
        assert scan is not None
        assert ["https://firestore.googleapis.com", f"/v1/projects/{PID}/"] in scan.scope["paths"]
        assert f"https://{PID}-default-rtdb.firebaseio.com" in scan.scope["origins"]


async def test_firebase_reverified_at_scan_start(sessionmaker: SM) -> None:
    v = new_verification(SITE, "siten.com", 24)
    v.status = OwnershipStatus.VERIFIED
    v.verified_at = utcnow()
    origins, paths = backend_scope("firebase", PID)
    async with sessionmaker() as session:
        session.add(v)
        await session.flush()
        backend = BackendVerification(
            ownership_id=v.id,
            kind="firebase",
            ref=PID,
            origin=f"https://{PID}.web.app",
            token="lc_backend_ok",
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
            scope=Scope([SITE, *origins], paths).to_json(),
            ownership_id=v.id,
            level="A",
            options={
                "backends": [
                    {
                        "id": str(backend.id),
                        "kind": "firebase",
                        "ref": PID,
                        "origin": backend.origin,
                    }
                ]
            },
        )
        session.add(scan)
        await session.commit()
    config = f'<script>const firebaseConfig={{apiKey:"{KEY}",projectId:"{PID}"}};</script>'
    fake = FakeFirebase(proof="lc_backend_ok")

    def handler(request: httpx.Request) -> httpx.Response:
        return (
            httpx.Response(200, text=config) if request.url.host == "siten.com" else fake(request)
        )

    h = Harness(sessionmaker, v.token, handler=handler)
    h.registry.register(fake_check("active.firebase.probe", get_one, requires_backend="firebase"))
    done = await h.run(scan.id)
    assert done.meta["phase3"]["results"]["active.firebase.probe"]["status"] == "vulnerable"
    assert done.meta["phase3"]["discovery"]["backends"] == {"firebase": "verified"}
    assert KEY not in json.dumps(done.meta)

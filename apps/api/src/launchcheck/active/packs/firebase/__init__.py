"""Firebase paketi (docs/PHASE3-ASAMA1.md §6; düzeltmeler 1, 4).

Her test yalnızca sahipliği Firebase Hosting'deki kanıt dosyasıyla doğrulanmış projeye ve yalnızca
adı o proje kimliğine bağlı kaynaklara (RTDB örneği, Firestore yolu, Storage bucket'ı) istek atar.
Kapsam kilidi yol önekiyle bunu zorlar (`firestore.googleapis.com/v1/projects/<id>/`).

Yazma testleri yalnızca bizim açtığımız `launchcheck_tests` yoluna/koleksiyonuna yazar: gerçek bir
koleksiyona (`users`) belge eklemek `onCreate` Cloud Function tetikleyicilerini (e-posta, ödeme)
çalıştırabilir. Kanıt: sentinel kayıt + hemen silme + silindiğini doğrulama (guard).
"""

import json
from typing import Any, ClassVar
from urllib.parse import quote, urlsplit

from launchcheck.active.context import ActiveContext
from launchcheck.active.discovery import FirebaseProject
from launchcheck.active.engine.client import ActiveResponse
from launchcheck.active.errors import ActiveRequestError, OutOfScopeError
from launchcheck.active.evidence import capture
from launchcheck.active.model import ActiveCheck, register_active
from launchcheck.active.mutation.guard import Compensation, CreateSpec, WriteRequest
from launchcheck.active.packs.generic._common import json_body, sensitive_fields
from launchcheck.active.packs.supabase import sensitive_table
from launchcheck.active.results import NotApplicable, NotApplicableReason
from launchcheck.checks.base import Category, Finding, Severity

TEST_PATH = "launchcheck_tests"
FIRESTORE = "https://firestore.googleapis.com/v1"
STORAGE = "https://firebasestorage.googleapis.com/v0/b"
PROJECT_CONFIG = "https://www.googleapis.com/identitytoolkit/v3/relyingparty/getProjectConfig"
MAX_COLLECTIONS = 10
# Kuralları açık ama henüz boş veri katmanı (RTDB kökü / hassas adlı Firestore koleksiyonu)
EMPTY_OPEN_SEVERITY = Severity.HIGH
EMPTY_RTDB_PROOF = "veritabanı şu an boş; kurallar kimliksiz okumaya izin veriyor"


async def fb_get(ctx: ActiveContext, url: str) -> ActiveResponse | None:
    try:
        return await ctx.client.get(url)
    except (ActiveRequestError, OutOfScopeError):
        return None


def _key_param(project: FirebaseProject) -> str:
    return f"key={quote(project.api_key)}" if project.api_key else ""


def rtdb_urls(ctx: ActiveContext, project: FirebaseProject) -> list[str]:
    """Projeye ait RTDB örnekleri. Yapılandırmadaki adres proje kimliğiyle başlamıyorsa (özel örnek
    ya da başka projenin DB'si) kapsam dışıdır ve denenmez."""
    candidates = []
    if project.database_url:
        candidates.append(project.database_url.rstrip("/"))
    candidates.append(f"https://{project.project_id}-default-rtdb.firebaseio.com")
    out = []
    for url in dict.fromkeys(candidates):
        host = urlsplit(url).hostname or ""
        if host.startswith(project.project_id) and ctx.scope.is_in_scope(url + "/.json"):
            out.append(url)
        elif url == candidates[0] and project.database_url:
            ctx.untested("rtdb_other_instance")
    return out


def buckets(project: FirebaseProject) -> list[str]:
    names = [project.storage_bucket] if project.storage_bucket else []
    names += [f"{project.project_id}.appspot.com", f"{project.project_id}.firebasestorage.app"]
    return [b for b in dict.fromkeys(names) if b and b.startswith(project.project_id + ".")]


def firestore_docs(project: FirebaseProject) -> str:
    return f"{FIRESTORE}/projects/{project.project_id}/databases/(default)/documents"


class FirebaseCheck(ActiveCheck):
    pack: ClassVar[str] = "firebase"
    category: ClassVar[Category] = Category.SECURITY
    requires_backend: ClassVar[str | None] = "firebase"  # type: ignore[assignment]

    def applies_when(self, ctx: ActiveContext) -> bool:
        return bool(ctx.discovery.firebase)

    @staticmethod
    def _evidence(
        project: FirebaseProject, response: ActiveResponse, **extra: Any
    ) -> dict[str, Any]:
        return {
            "project": project.project_id,
            **extra,
            **capture(response, proof=extra.get("proof")),
        }


@register_active
class RtdbReadUnauth(FirebaseCheck):
    """Realtime Database kimliksiz okunuyor mu. `?shallow=true`: yalnızca üst düzey anahtar ADLARI
    döner, veri değil (asgari prob)."""

    id: ClassVar[str] = "active.firebase.rtdb_read_unauth"
    default_severity: ClassVar[Severity] = Severity.CRITICAL

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings = []
        any_db = False
        for project in ctx.firebase:
            for db in rtdb_urls(ctx, project):
                response = await fb_get(ctx, f"{db}/.json?shallow=true")
                if response is None or response.status == 404:
                    continue
                any_db = True
                if response.status != 200:
                    continue  # kurallar kapalı: 401 "Permission denied"
                data = json_body(response)
                if isinstance(data, dict) and data:
                    findings.append(
                        self.finding(
                            self._evidence(
                                project,
                                response,
                                database=urlsplit(db).hostname,
                                top_level_keys=sorted(data)[:20],
                                proof="üst düzey anahtar adları (veri okunmadı)",
                            )
                        )
                    )
                elif data in (None, {}):
                    # Boş ama kurallar okumaya açık (kapalıysa 401 döner): ilk kayıt yazıldığı an
                    # herkese açık olur. Henüz veri sızmadığı için bir kademe düşük.
                    findings.append(
                        self.finding(
                            self._evidence(
                                project,
                                response,
                                database=urlsplit(db).hostname,
                                empty=True,
                                proof=EMPTY_RTDB_PROOF,
                            ),
                            severity=EMPTY_OPEN_SEVERITY,
                        )
                    )
        if not any_db:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return findings


@register_active
class RtdbWriteUnauth(FirebaseCheck):
    id: ClassVar[str] = "active.firebase.rtdb_write_unauth"
    default_severity: ClassVar[Severity] = Severity.CRITICAL
    mutates: ClassVar[bool] = True
    write_kind: ClassVar[str | None] = "baas"  # type: ignore[assignment]

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings = []
        tried = False
        for project in ctx.firebase:
            for db in rtdb_urls(ctx, project):
                tried = True
                record = await ctx.mutations.create(self._spec(db))
                if record is not None:
                    findings.append(
                        self.finding(
                            self._evidence(
                                project,
                                record.response,
                                database=urlsplit(db).hostname,
                                proof="sentinel kayıt yazıldı; ardından silindi",
                            )
                        )
                    )
        if not tried:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return findings

    @staticmethod
    def _spec(db: str) -> CreateSpec:
        def build(sentinel: str) -> WriteRequest:
            return WriteRequest("POST", f"{db}/{TEST_PATH}.json", json={"marker": sentinel})

        def compensate(response: ActiveResponse, sentinel: str) -> Compensation:
            key = str(json.loads(response.body)["name"])
            target = f"{db}/{TEST_PATH}/{quote(key)}.json"
            return Compensation(
                record_id=key,
                undo=WriteRequest("DELETE", target),
                check=WriteRequest("GET", target),
                gone=lambda r: r.status == 200 and r.body.strip() in (b"null", b""),
            )

        return CreateSpec("firebase.rtdb.push", build, compensate, kind="baas")


@register_active
class FirestoreReadUnauth(FirebaseCheck):
    """Koddaki Firestore koleksiyonları kimliksiz okunuyor mu (`pageSize=1`, yalnızca alan adları).
    Herkese açık olması normal koleksiyonlar (ürün, yazı) bulgu değildir."""

    id: ClassVar[str] = "active.firebase.firestore_read_unauth"
    default_severity: ClassVar[Severity] = Severity.CRITICAL

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings = []
        tried = False
        for project in ctx.firebase:
            exposed = []
            proof = None
            empty_open: list[str] = []
            empty_proof = None
            for collection in project.collections[:MAX_COLLECTIONS]:
                tried = True
                key = _key_param(project)
                url = f"{firestore_docs(project)}/{quote(collection)}?pageSize=1" + (
                    f"&{key}" if key else ""
                )
                response = await fb_get(ctx, url)
                data = (
                    json_body(response) if response is not None and response.status == 200 else None
                )
                docs = (data or {}).get("documents") if isinstance(data, dict) else None
                if not docs:
                    # 200 + boş liste: kurallar okumaya açık (kapalıysa 403). Yalnızca adı hassas
                    # koleksiyonlar; alan olmadığı için içerikten hassasiyet çıkarılamaz.
                    if isinstance(data, dict) and sensitive_table(collection):
                        empty_open.append(collection)
                        empty_proof = empty_proof or response
                    continue
                fields = dict((docs[0] or {}).get("fields") or {})
                sensitive = sensitive_fields(fields)
                if sensitive_table(collection) or sensitive:
                    exposed.append({"collection": collection, "fields": sorted(fields)[:20]})
                    proof = proof or response
            if exposed and proof is not None:
                findings.append(
                    self.finding(
                        self._evidence(
                            project,
                            proof,
                            collections=exposed,
                            proof="1 belge döndü (değerler gizlendi)",
                        )
                    )
                )
            elif empty_open and empty_proof is not None:
                findings.append(
                    self.finding(
                        self._evidence(
                            project,
                            empty_proof,
                            collections=[{"collection": c, "fields": []} for c in empty_open],
                            empty=True,
                            proof="koleksiyon şu an boş; kurallar kimliksiz okumaya izin veriyor",
                        ),
                        severity=EMPTY_OPEN_SEVERITY,
                    )
                )
        if not tried:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return findings


@register_active
class FirestoreWriteUnauth(FirebaseCheck):
    id: ClassVar[str] = "active.firebase.firestore_write_unauth"
    default_severity: ClassVar[Severity] = Severity.CRITICAL
    mutates: ClassVar[bool] = True
    write_kind: ClassVar[str | None] = "baas"  # type: ignore[assignment]

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings = []
        for project in ctx.firebase:
            record = await ctx.mutations.create(self._spec(project))
            if record is not None:
                findings.append(
                    self.finding(
                        self._evidence(
                            project,
                            record.response,
                            proof="sentinel belge yazıldı; ardından silindi",
                        )
                    )
                )
        return findings

    @staticmethod
    def _spec(project: FirebaseProject) -> CreateSpec:
        key = _key_param(project)
        suffix = f"?{key}" if key else ""

        def build(sentinel: str) -> WriteRequest:
            return WriteRequest(
                "POST",
                f"{firestore_docs(project)}/{TEST_PATH}{suffix}",
                json={"fields": {"marker": {"stringValue": sentinel}}},
            )

        def compensate(response: ActiveResponse, sentinel: str) -> Compensation:
            name = str(json.loads(response.body)["name"])
            target = f"{FIRESTORE}/{name}{suffix}"
            return Compensation(
                record_id=name,
                undo=WriteRequest("DELETE", target),
                check=WriteRequest("GET", target),
                gone=lambda r: r.status == 404,
            )

        return CreateSpec("firebase.firestore.create", build, compensate, kind="baas")


@register_active
class StorageRulesOpen(FirebaseCheck):
    """Storage kuralları kimliksiz listelemeye izin veriyor mu (`maxResults=1`). Dosya adları
    kişisel bilgi içerebileceği için kanıtta yalnızca sayı tutulur."""

    id: ClassVar[str] = "active.firebase.storage_rules_open"
    default_severity: ClassVar[Severity] = Severity.HIGH

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings = []
        for project in ctx.firebase:
            for bucket in buckets(project):
                response = await fb_get(ctx, f"{STORAGE}/{bucket}/o?maxResults=1")
                data = (
                    json_body(response) if response is not None and response.status == 200 else None
                )
                if isinstance(data, dict) and ("items" in data or "prefixes" in data):
                    findings.append(
                        self.finding(
                            self._evidence(
                                project,
                                response,  # type: ignore[arg-type]
                                bucket=bucket,
                                items_on_first_page=len(data.get("items") or []),
                                folders_on_first_page=len(data.get("prefixes") or []),
                                proof="liste döndü (dosya adları gizlendi)",
                            )
                        )
                    )
                    break
        return findings


@register_active
class ApikeyUnrestricted(FirebaseCheck):
    """API anahtarı web sitesi (referrer) kısıtlaması olmadan her yerden kullanılabiliyor mu.
    Yalnızca ÜCRETSİZ ve YAN ETKİSİZ `getProjectConfig` çağrılır (düzeltme 4): Maps gibi ücretli API
    ya da hesap oluşturan signup çağrılmaz. Yanıttaki proje kimliği bizim projemizle eşleşmeli."""

    id: ClassVar[str] = "active.firebase.apikey_unrestricted"
    default_severity: ClassVar[Severity] = Severity.MEDIUM

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings = []
        tried = False
        for project in ctx.firebase:
            if not project.api_key:
                continue
            tried = True
            response = await fb_get(ctx, f"{PROJECT_CONFIG}?key={quote(project.api_key)}")
            data = json_body(response) if response is not None and response.status == 200 else None
            if isinstance(data, dict) and data.get("projectId") == project.project_id:
                findings.append(
                    self.finding(
                        self._evidence(project, response, proof="proje yapılandırması döndü")
                    )  # type: ignore[arg-type]
                )
        if not tried:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return findings

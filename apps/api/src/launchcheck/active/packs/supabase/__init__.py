"""Supabase paketi (docs/PHASE3-ASAMA1.md §5; düzeltmeler 1-3, 7).

Her test yalnızca sahipliği ayrıca kanıtlanmış Supabase projesine istek atar (`requires_backend`).
Anon/publishable anahtar tarama başında siteden alınır, yalnızca bellekte tutulur.
"""

import json
import re
import uuid
from typing import Any, ClassVar
from urllib.parse import quote

from launchcheck.active.backends import supabase_headers
from launchcheck.active.context import ActiveContext
from launchcheck.active.discovery import SupabaseProject
from launchcheck.active.engine.client import ActiveResponse
from launchcheck.active.errors import ActiveRequestError, OutOfScopeError
from launchcheck.active.evidence import capture
from launchcheck.active.model import ActiveCheck, register_active
from launchcheck.active.mutation.guard import Compensation, CreateSpec, WriteRequest
from launchcheck.active.packs.generic._common import json_body, sensitive_fields
from launchcheck.active.results import NotApplicable, NotApplicableReason
from launchcheck.checks.base import Category, Finding, Severity
from launchcheck.checks.shared import keywords
from launchcheck.checks.shared.text import fold
from launchcheck.config import get_settings

SCHEMA_KEY = "supabase.schema:"
READS_KEY = "supabase.reads:"
PK_MARKER = "<pk/>"
# Şema gizliyken varsayılan birincil anahtar (Supabase tablo şablonu); varlığı GET ile doğrulanır
CODE_PK = "id"
SENSITIVE_BUCKET_RE = re.compile(
    r"invoice|document|private|kyc|passport|identity|id[-_]?card|contract|receipt|medical|"
    r"fatura|belge|kimlik|sozlesme|dekont|ozel|saglik",
    re.IGNORECASE,
)


def _name_words(name: str) -> str:
    return fold(re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name).replace("_", " ").replace("-", " "))


def sensitive_table(name: str) -> bool:
    return keywords.has("phase3.sensitive_tables", _name_words(name))


def submission_table(name: str) -> bool:
    return keywords.has("phase3.submission_tables", _name_words(name))


async def sb_get(ctx: ActiveContext, project: SupabaseProject, path: str) -> ActiveResponse | None:
    try:
        return await ctx.client.get(
            project.url + path, headers=supabase_headers(project.anon_key or "")
        )
    except (ActiveRequestError, OutOfScopeError):
        return None


async def schema(ctx: ActiveContext, project: SupabaseProject) -> dict[str, Any]:
    """PostgREST OpenAPI kökü (anon ile açıksa): tablolar, sütun tipleri, zorunlu alanlar."""
    key = SCHEMA_KEY + project.ref
    if key not in ctx.cache:
        response = await sb_get(ctx, project, "/rest/v1/")
        data = json_body(response) if response is not None and response.status == 200 else None
        ctx.cache[key] = data if isinstance(data, dict) else {}
    cached: dict[str, Any] = ctx.cache[key]
    return cached


async def tables(ctx: ActiveContext, project: SupabaseProject) -> list[str]:
    spec = await schema(ctx, project)
    names = list(project.tables)
    names += [t for t in (spec.get("definitions") or {}) if t not in names]
    return names[: get_settings().phase3_supabase_max_tables]


async def rpcs(ctx: ActiveContext, project: SupabaseProject) -> list[str]:
    spec = await schema(ctx, project)
    names = list(project.rpcs)
    for path in spec.get("paths") or {}:
        if path.startswith("/rpc/") and path[5:] not in names:
            names.append(path[5:])
    skip = get_settings().phase3_supabase_verify_function
    return [n for n in names if n != skip][: get_settings().phase3_supabase_max_rpcs]


async def readable_rows(
    ctx: ActiveContext, project: SupabaseProject
) -> dict[str, tuple[dict[str, Any], ActiveResponse]]:
    """Anon ile okunabilen tablolar: tablo → (ilk satır, yanıt). Yalnızca `limit=1`; değerler kanıta
    girmez. İki test (read_open, column_exposure) paylaşır."""
    key = READS_KEY + project.ref
    if key in ctx.cache:
        cached: dict[str, tuple[dict[str, Any], ActiveResponse]] = ctx.cache[key]
        return cached
    out: dict[str, tuple[dict[str, Any], ActiveResponse]] = {}
    for table in await tables(ctx, project):
        response = await sb_get(ctx, project, f"/rest/v1/{quote(table)}?select=*&limit=1")
        data = (
            json_body(response) if response is not None and response.status in (200, 206) else None
        )
        if isinstance(data, list) and data and isinstance(data[0], dict):
            out[table] = (data[0], response)  # type: ignore[assignment]
    ctx.cache[key] = out
    return out


class SupabaseCheck(ActiveCheck):
    pack: ClassVar[str] = "supabase"
    category: ClassVar[Category] = Category.SECURITY
    requires_backend: ClassVar[str | None] = "supabase"  # type: ignore[assignment]

    def applies_when(self, ctx: ActiveContext) -> bool:
        return bool(ctx.discovery.supabase)

    @staticmethod
    def _evidence(
        project: SupabaseProject, response: ActiveResponse, **extra: Any
    ) -> dict[str, Any]:
        headers = supabase_headers(project.anon_key or "")
        return {
            "project": project.ref,
            **extra,
            **capture(response, headers, proof=extra.get("proof")),
        }


@register_active
class RlsReadOpen(SupabaseCheck):
    """Hassas veri tutan tablolar anon anahtarla okunuyor mu (RLS kapalı ya da açık policy)."""

    id: ClassVar[str] = "active.supabase.rls_read_open"
    default_severity: ClassVar[Severity] = Severity.CRITICAL

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings = []
        for project in ctx.supabase:
            if not await tables(ctx, project):
                continue
            open_tables = []
            proof = None
            for table, (row, response) in (await readable_rows(ctx, project)).items():
                fields = sensitive_fields(row)
                if sensitive_table(table) or fields:
                    open_tables.append(
                        {"table": table, "columns": sorted(row)[:20], "fields": fields}
                    )
                    proof = proof or response
            if open_tables and proof is not None:
                findings.append(
                    self.finding(
                        self._evidence(
                            project,
                            proof,
                            tables=open_tables,
                            proof="1 satır döndü (değerler gizlendi)",
                        )
                    )
                )
        if not findings and not any([await tables(ctx, p) for p in ctx.supabase]):
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return findings


@register_active
class ColumnExposure(SupabaseCheck):
    """Herkese açık olması normal bir tabloda (ürün, yazı) parola özeti/token sütunu dönüyor."""

    id: ClassVar[str] = "active.supabase.column_exposure"
    default_severity: ClassVar[Severity] = Severity.HIGH

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings = []
        for project in ctx.supabase:
            exposed = []
            proof = None
            for table, (row, response) in (await readable_rows(ctx, project)).items():
                if sensitive_table(table):
                    continue  # tablonun tamamı açık: rls_read_open raporlar
                strong = [
                    k for k in row if keywords.has("phase3.sensitive_fields_strong", _name_words(k))
                ]
                if strong:
                    exposed.append({"table": table, "columns": strong})
                    proof = proof or response
            if exposed and proof is not None:
                findings.append(
                    self.finding(
                        self._evidence(project, proof, tables=exposed, proof="sütun adları")
                    )
                )
        return findings


@register_active
class RpcUnauth(SupabaseCheck):
    """RPC fonksiyonları kimliksiz çağrılıp HASSAS veri döndürüyor mu. YALNIZCA GET (düzeltme 3):
    PostgREST yazabilen (VOLATILE) fonksiyonlara GET'i reddeder (405) → yan etki imkânsız. Volatile
    olanlar "güvenlik gereği test edilmedi" (`untested: volatile_rpc`)."""

    id: ClassVar[str] = "active.supabase.rpc_unauth"
    default_severity: ClassVar[Severity] = Severity.HIGH

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings = []
        any_rpc = False
        for project in ctx.supabase:
            callable_fns = []
            proof = None
            for fn in await rpcs(ctx, project):
                any_rpc = True
                response = await sb_get(ctx, project, f"/rest/v1/rpc/{quote(fn)}")
                if response is None:
                    continue
                if response.status == 405:
                    ctx.untested("volatile_rpc")
                    continue
                data = json_body(response) if response.status == 200 else None
                if data in (None, [], {}, "", 0):
                    continue
                # Herkese açık istatistik/arama fonksiyonları kasıtlıdır (A1.10 canlı tur: sayaç
                # döndüren get_stats). Bulgu: adı hassas veri çağrıştırıyor ya da hassas alan
                # dönüyor.
                if sensitive_table(fn) or sensitive_fields(data):
                    callable_fns.append(fn)
                    proof = proof or response
            if callable_fns and proof is not None:
                findings.append(
                    self.finding(
                        self._evidence(project, proof, functions=callable_fns, proof="veri döndü")
                    )
                )
        if not any_rpc:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return findings


@register_active
class StorageListable(SupabaseCheck):
    """Bucket listesi anon ile görünüyor mu. Nesne listeleme POST ister → denenmez
    (`untested: storage_list_post`)."""

    id: ClassVar[str] = "active.supabase.storage_listable"
    default_severity: ClassVar[Severity] = Severity.MEDIUM

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        ctx.untested("storage_list_post")
        findings = []
        for project in ctx.supabase:
            response = await sb_get(ctx, project, "/storage/v1/bucket")
            data = json_body(response) if response is not None and response.status == 200 else None
            if isinstance(data, list) and data:
                names = [str(b.get("name") or b.get("id")) for b in data if isinstance(b, dict)]
                ctx.cache[f"supabase.buckets:{project.ref}"] = data
                findings.append(
                    self.finding(
                        self._evidence(project, response, buckets=names[:20], proof="bucket adları")
                    )  # type: ignore[arg-type]
                )
        return findings


async def public_object_probe(
    ctx: ActiveContext, project: SupabaseProject, bucket: str
) -> ActiveResponse | None:
    """Bucket bilgisi anon'a kapalıysa (RLS) herkese açıklığın yan etkisiz kanıtı: herkese açık
    nesne yolundan VAR OLMAYAN bir dosya istenir. Açık bucket `NoSuchKey` ("Object not found"),
    özel ya da olmayan bucket `NoSuchBucket` döner. Dosya içeriği okunmaz (adı rastgele)."""
    path = f"/storage/v1/object/public/{quote(bucket)}/launchcheck-{uuid.uuid4().hex}.txt"
    response = await sb_get(ctx, project, path)
    data = json_body(response) if response is not None else None
    if isinstance(data, dict) and (
        data.get("code") == "NoSuchKey" or data.get("message") == "Object not found"
    ):
        return response
    return None


@register_active
class StoragePublicBucket(SupabaseCheck):
    """Adı hassas içerik çağrıştıran (fatura, kimlik, belge, özel...) bir bucket herkese açık mı.
    Herkese açıklık: bucket bilgisi `public: true` ya da kodda `/object/public/<bucket>/` adresi."""

    id: ClassVar[str] = "active.supabase.storage_public_bucket"
    default_severity: ClassVar[Severity] = Severity.HIGH

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings = []
        seen_any = False
        for project in ctx.supabase:
            public: list[str] = []
            proof = None
            for bucket in project.buckets[:10]:
                seen_any = True
                if not SENSITIVE_BUCKET_RE.search(bucket):
                    continue  # avatar, logo gibi bucket'ların herkese açık olması normal
                response = await sb_get(ctx, project, f"/storage/v1/bucket/{quote(bucket)}")
                data = (
                    json_body(response) if response is not None and response.status == 200 else None
                )
                meta_public = isinstance(data, dict) and data.get("public") is True
                if meta_public or bucket in project.public_buckets:
                    public.append(bucket)
                    if meta_public:
                        proof = proof or response
                    continue
                probe = await public_object_probe(ctx, project, bucket)
                if probe is not None:
                    public.append(bucket)
                    proof = proof or probe
            if public:
                evidence: dict[str, Any] = {"project": project.ref, "buckets": public}
                if proof is not None:
                    how = (
                        "public: true"
                        if b'"public"' in proof.body
                        else "herkese açık yol: NoSuchKey"
                    )
                    evidence = self._evidence(project, proof, buckets=public, proof=how)
                findings.append(self.finding(evidence))
        if not seen_any:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return findings


@register_active
class AuthSignupOpen(SupabaseCheck):
    """Herkese açık `/auth/v1/settings` SALT OKUNUR (düzeltme 2): kayıt açık VE e-posta onayı
    kapalıysa herkes anında doğrulanmış hesap açabilir. Hesap OLUŞTURULMAZ."""

    id: ClassVar[str] = "active.supabase.auth_signup_open"
    default_severity: ClassVar[Severity] = Severity.MEDIUM

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings = []
        for project in ctx.supabase:
            response = await sb_get(ctx, project, "/auth/v1/settings")
            data = json_body(response) if response is not None and response.status == 200 else None
            if not isinstance(data, dict):
                continue
            if data.get("disable_signup") is False and data.get("mailer_autoconfirm") is True:
                findings.append(
                    self.finding(
                        self._evidence(
                            project,
                            response,  # type: ignore[arg-type]
                            disable_signup=False,
                            mailer_autoconfirm=True,
                            proof="ayarlar",
                        )
                    )
                )
        return findings


def _insert_plan(spec: dict[str, Any], table: str) -> tuple[list[str], str] | None:
    """(sentinel yazılacak metin sütunları, birincil anahtar). Deneme yapılmayan durumlar: şema yok,
    birincil anahtar bilinmiyor ya da varsayılansız (biz üretemeyiz), zorunlu sütunlardan biri metin
    değil (geçerli değer uyduramayız; uydurmak da veri kirletir)."""
    definition = (spec.get("definitions") or {}).get(table) or {}
    props: dict[str, Any] = definition.get("properties") or {}
    required: list[str] = list(definition.get("required") or [])
    pk = next((c for c, p in props.items() if PK_MARKER in str(p.get("description", ""))), None)
    if not props or pk is None or pk in required:
        return None

    def is_text(column: str) -> bool:
        p = props.get(column) or {}
        return p.get("type") == "string" and p.get("format") in (None, "text", "character varying")

    if any(not is_text(c) for c in required):
        return None
    columns = required or [c for c in props if c != pk and is_text(c)][:1]
    return (columns, pk) if columns else None


async def _code_insert_plan(
    ctx: ActiveContext, project: SupabaseProject, table: str
) -> tuple[list[str], str] | None:
    """Şema anon'a kapalıyken (yeni Supabase projeleri): sütunlar koddaki `.insert({...})`
    çağrısından. Birincil anahtar silme için şart; `id` sütununun varlığı önce yan etkisiz GET ile
    doğrulanır (`limit=0`: satır dönmez; sütun yoksa PostgREST 400 verir). Sütun tipi bilinmez:
    metin olmayan sütuna sentinel yazılamaz, istek 400 ile reddedilir (kayıt oluşmaz)."""
    columns = [c for c in project.insert_columns.get(table, []) if c != CODE_PK]
    if not columns:
        return None
    response = await sb_get(ctx, project, f"/rest/v1/{quote(table)}?select={CODE_PK}&limit=0")
    if response is None or response.status != 200:
        return None
    return columns, CODE_PK


@register_active
class RlsWriteOpen(SupabaseCheck):
    """Anon anahtarla tabloya satır eklenebiliyor mu. Guard üzerinden: sentinel satır eklenir, hemen
    silinir, silindiği doğrulanır (silinemezse yetim raporu). İletişim/bülten gibi herkesin yazması
    tasarım gereği olan tablolara dokunulmaz."""

    id: ClassVar[str] = "active.supabase.rls_write_open"
    default_severity: ClassVar[Severity] = Severity.CRITICAL
    mutates: ClassVar[bool] = True
    write_kind: ClassVar[str | None] = "baas"  # type: ignore[assignment]

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings = []
        tried = False
        for project in ctx.supabase:
            spec = await schema(ctx, project)
            if not spec:
                # Yalnızca koddaki insert çağrıları denenebilir; geri kalan tablolar test edilmedi
                ctx.untested("supabase_schema_hidden")
                if not project.insert_columns:
                    continue
            writable = []
            proof = None
            for table in (await tables(ctx, project))[:5]:
                if submission_table(table):
                    ctx.untested("submission_tables")
                    continue
                plan = (
                    _insert_plan(spec, table)
                    if spec
                    else await _code_insert_plan(ctx, project, table)
                )
                if plan is None:
                    continue
                tried = True
                record = await ctx.mutations.create(self._spec(project, table, *plan))
                if record is not None:
                    writable.append(table)
                    proof = proof or record.response
            if writable and proof is not None:
                findings.append(
                    self.finding(
                        self._evidence(
                            project,
                            proof,
                            tables=writable,
                            proof="sentinel satır eklendi; ardından silindi",
                        )
                    )
                )
        if not tried and not findings:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return findings

    @staticmethod
    def _spec(project: SupabaseProject, table: str, columns: list[str], pk: str) -> CreateSpec:
        headers = {**supabase_headers(project.anon_key or ""), "Prefer": "return=representation"}
        base = f"{project.url}/rest/v1/{quote(table)}"

        def build(sentinel: str) -> WriteRequest:
            return WriteRequest("POST", base, json={c: sentinel for c in columns}, headers=headers)

        def compensate(response: ActiveResponse, sentinel: str) -> Compensation:
            rows = json.loads(response.body)
            record_id = str((rows[0] if isinstance(rows, list) else rows)[pk])
            target = f"{base}?{pk}=eq.{quote(record_id)}"
            return Compensation(
                record_id=record_id,
                undo=WriteRequest("DELETE", target, headers=headers),
                check=WriteRequest("GET", f"{target}&select={pk}", headers=headers),
                gone=lambda r: r.status == 200 and json.loads(r.body or b"[]") == [],
            )

        return CreateSpec(f"supabase.insert.{table}", build, compensate, kind="baas")

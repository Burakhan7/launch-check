"""Tek yazma kapısı (§6). Faz 3'te hedefte bir şey değiştiren her istek buradan geçer.

Kurallar (koda gömülü, testli):
- İstemcinin tek yazma iznini (`WritePermit`) yalnızca bu guard tutar; `ActiveClient.request()`
  GET/HEAD/OPTIONS dışını zaten reddeder. Guard dışından yazma yolu yoktur.
- Guard yalnızca YENİ kayıt oluşturur (`POST`) ve gövdede benzersiz sentinel ister. Mevcut bir kaydı
  güncelleme/silme metodu yoktur.
- Silme yalnızca telafi olarak ve yalnızca guard'ın oluşturduğu kayıt için yapılır: telafinin
  `record_id`'si oluşturma yanıtında (ya da sentinel'in kendisi) olmalı ve silme isteği onu
  göstermeli.
- Telafi kaydı (`mutation_log`, durum `pending`) istek GÖNDERİLMEDEN önce yazılır. Yazılamazsa yazma
  hiç yapılmaz. Böylece süreç çökse bile oluşturulmuş olabilecek her kaydın izi kalır.
- Kuru modda hiçbir istek gitmez; yalnızca plan çıkar.
"""

import contextlib
import json
import logging
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import parse_qsl, unquote, urlsplit

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.audit import url_template
from launchcheck.active.engine.client import ActiveClient, ActiveResponse
from launchcheck.active.errors import MutationError
from launchcheck.active.mutation.dryrun import DryRunPlan, PlannedWrite
from launchcheck.active.mutation.probe import FakeIdentity, ProbeLimiter, ProbeSpec, send_probe
from launchcheck.active.mutation.sentinel import new_sentinel, payload_contains
from launchcheck.active.pgsafe import pg_text
from launchcheck.db.models import MutationLog, utcnow

logger = logging.getLogger(__name__)
# Çıkış yolu sinyalleri (session_not_invalidated); başka hiçbir yol end_session ile çağrılamaz
LOGOUT_WORDS = ("logout", "log-out", "signout", "sign-out", "sign_out", "cikis", "oturumu-kapat")
CREATE_METHOD = "POST"
MODIFY_METHOD = "PATCH"
MAX_MODIFY_FIELDS = 5
DELETE_METHODS = frozenset({"DELETE", "POST", "PATCH"})  # bazı API'ler silmeyi POST/PATCH ile yapar


@dataclass(frozen=True)
class WriteRequest:
    method: str
    url: str
    json: Any = None
    content: bytes | None = None
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Compensation:
    """Oluşturulan kaydı geri alma planı."""

    record_id: str  # oluşturma yanıtındaki kimlik (veya sentinel)
    undo: WriteRequest  # silme/iptal
    check: WriteRequest  # GET: kayıt hâlâ var mı?
    gone: Callable[[ActiveResponse], bool]


@dataclass(frozen=True)
class CreateSpec:
    label: str
    build: Callable[[str], WriteRequest]  # sentinel → oluşturma isteği
    compensate: Callable[[ActiveResponse, str], Compensation]  # (yanıt, sentinel) → telafi
    # "baas": Supabase/Firebase veri katmanı; "api": uygulamanın kendi API'si (ayrı onay)
    kind: str = "baas"
    # Yanıt gerçekten bir kayıt oluşturduğunu gösteriyor mu (varsayılan: 2xx). Kimlik dönmeyen
    # "200 ok" yanıtları (ör. bir eylem ucu) oluşturma sayılmaz; aksi hâlde sahte yetim raporlanır.
    created: Callable[[ActiveResponse], bool] | None = None


@dataclass(frozen=True)
class ModifySpec:
    """Seviye B yazma testleri (B2.5): VAR OLAN bir test hesabı kaydında alanları değiştir, kanıtla,
    eski değerlere geri yükle, doğrula. `original`: değişen alanların önceki değerleri (alan yoksa
    None). Değişikliği yapan oturum (`write_headers`) ile geri yükleyen/okuyan oturum (kaydın
    sahibi, `owner_headers`) farklı olabilir (idor_write)."""

    label: str
    url: str  # tekil kaydın adresi
    record_id: str
    id_field: str
    changes: dict[str, Any]
    original: dict[str, Any]
    write_headers: dict[str, str] = field(repr=False)
    owner_headers: dict[str, str] = field(repr=False)
    kind: str = "api"


@dataclass(frozen=True)
class ModifyResult:
    changed: bool  # değişiklik kaydın sahibinin okumasında görüldü
    response: ActiveResponse  # değişiklik isteğinin yanıtı (kanıt)
    restored: bool


@dataclass(frozen=True)
class CreatedRecord:
    sentinel: str
    target_ref: str
    response: ActiveResponse


@dataclass
class PendingUndo:
    log_id: uuid.UUID
    sentinel: str
    target_ref: str
    compensation: Compensation | None
    error: str | None = None


class MutationLogSink(Protocol):
    async def pending(self, sentinel: str, target_ref: str) -> uuid.UUID: ...
    async def finish(self, log_id: uuid.UUID, status: str) -> None: ...


class MemoryMutationLog:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, dict[str, str]] = {}

    async def pending(self, sentinel: str, target_ref: str) -> uuid.UUID:
        log_id = uuid.uuid4()
        self.rows[log_id] = {"sentinel": sentinel, "target_ref": target_ref, "status": "pending"}
        return log_id

    async def finish(self, log_id: uuid.UUID, status: str) -> None:
        self.rows[log_id]["status"] = status


class DbMutationLog:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], scan_id: uuid.UUID) -> None:
        self._sessionmaker = sessionmaker
        self._scan_id = scan_id

    async def pending(self, sentinel: str, target_ref: str) -> uuid.UUID:
        row = MutationLog(scan_id=self._scan_id, sentinel=sentinel, target_ref=pg_text(target_ref))
        async with self._sessionmaker() as session:
            session.add(row)
            await session.commit()
        return row.id

    async def finish(self, log_id: uuid.UUID, status: str) -> None:
        async with self._sessionmaker() as session:
            await session.execute(
                update(MutationLog)
                .where(MutationLog.id == log_id)
                .values(cleanup_status=status, cleaned_at=utcnow())
            )
            await session.commit()


def _json_scalars(body: bytes, depth: int = 3) -> set[str]:
    """Yanıt JSON'undaki tüm skaler değerler (metin olarak). Kimlik eşleşmesi alt dizi değil,
    birebir değer üzerinden yapılır ("1" kimliği sentinel'in içinde geçiyor diye sayılmaz)."""
    try:
        data = json.loads(body)
    except ValueError:
        return set()
    out: set[str] = set()

    def walk(value: Any, level: int) -> None:
        if isinstance(value, dict) and level < depth:
            for item in value.values():
                walk(item, level + 1)
        elif isinstance(value, list) and level < depth:
            for item in value:
                walk(item, level + 1)
        elif isinstance(value, str | int) and not isinstance(value, bool):
            out.add(str(value))

    walk(data, 0)
    return out


def _references(request: WriteRequest, value: str) -> bool:
    """Silme isteği kaydı birebir gösteriyor mu: tam yol parçası, sorgu değeri (PostgREST
    `id=eq.<id>` dahil) ya da gövdedeki bir JSON değeri olarak."""
    parts = urlsplit(request.url)
    segments = [unquote(seg) for seg in parts.path.split("/")]
    query = [v.removeprefix("eq.") for _, v in parse_qsl(parts.query, keep_blank_values=True)]
    body = request.content if request.content is not None else json.dumps(request.json).encode()
    path = unquote(parts.path)
    # RTDB: /yol/<id>.json ; Firestore: /v1/<tam kaynak adı> (projects/.../documents/<kol>/<id>)
    stripped = [seg.removesuffix(".json") for seg in segments]
    return (
        value in segments
        or value in stripped
        or request.url.split("?", 1)[0] == value  # yüklenen dosyanın tam adresi
        or (value.startswith("/") and path == value)
        or (value.count("/") >= 3 and path.endswith("/" + value))
        or value in query
        or value in _json_scalars(body)
    )


class MutationGuard:
    def __init__(
        self,
        client: ActiveClient,
        log: MutationLogSink,
        scan_id: str,
        *,
        allowed_kinds: frozenset[str],
        dry_run: bool,
    ) -> None:
        """`allowed_kinds`: onay verilen yazma türleri ("baas", "api"); boşsa hiç yazılmaz."""
        self._client = client
        self._permit = client.issue_write_permit()
        self._log = log
        self._scan_id = scan_id
        self.allowed_kinds = allowed_kinds
        self.dry_run = dry_run
        self.plan = DryRunPlan()
        self.pending: list[PendingUndo] = []
        self._probes = ProbeLimiter()
        self._logouts: set[str] = set()

    async def probe(self, spec: ProbeSpec) -> tuple[ActiveResponse | None, FakeIdentity]:
        """Kimlik denemesi probu (login / e-posta OTP): sahte kimlikle, tavanlı, kayıt oluşturmaz.
        Kurallar `mutation/probe.py`'de. Kuru modda yanıt None."""
        return await send_probe(
            self._client, self._permit, self._probes, self.plan, spec, self.dry_run
        )

    async def end_session(
        self, method: str, url: str, headers: Mapping[str, str]
    ) -> ActiveResponse | None:
        """Seviye B `session_not_invalidated`: test hesabının KENDİ oturumunu kapatır. Veri
        değiştirmez (yazma onayı gerekmez) ama durum değiştiren bir istektir, bu yüzden dar yol:
        yalnızca çıkış anlamlı yollar, gövdesiz, uç başına bir kez, kapsam içi. Kuru modda None."""
        method = method.upper()
        if method not in ("POST", "GET"):
            raise MutationError("çıkış isteği yalnızca POST/GET")
        path = urlsplit(url).path.lower()
        if not any(word in path for word in LOGOUT_WORDS):
            raise MutationError("yalnızca çıkış (logout) adresi")
        if not self._client.scope.is_in_scope(url):
            raise MutationError("kapsam dışı çıkış")
        key = url_template(url)
        if key in self._logouts:
            raise MutationError("çıkış uç başına bir kez")
        self._logouts.add(key)
        if self.dry_run:
            self.plan.add(PlannedWrite("session.logout", method, key))
            return None
        return await self._client.write(self._permit, method, url, headers=headers)

    async def modify(self, spec: ModifySpec) -> ModifyResult | None:
        """Yap → kanıtla → HEMEN geri al → doğrula. Geri yükleme tutmazsa tarama sonu temizliğine
        (run_cleanup) bırakılır; orada da tutmazsa yetim raporlanır. Kuru modda None."""
        if spec.kind not in self.allowed_kinds:
            raise MutationError(f"{spec.kind} yazma testleri için onay verilmedi")
        if not spec.changes or set(spec.changes) != set(spec.original):
            raise MutationError("değişen ve geri yüklenecek alanlar aynı olmalı")
        if len(spec.changes) > MAX_MODIFY_FIELDS:
            raise MutationError("tek seferde en fazla 5 alan")
        if not self._client.scope.is_in_scope(spec.url):
            raise MutationError("kapsam dışı yazma")
        if not _references(WriteRequest(MODIFY_METHOD, spec.url), spec.record_id):
            raise MutationError("değişiklik yalnızca hedef kaydın adresine")
        target_ref = url_template(spec.url)
        if self.dry_run:
            self.plan.add(PlannedWrite(spec.label, MODIFY_METHOD, target_ref))
            return None
        sentinel = new_sentinel(self._scan_id)
        try:
            log_id = await self._log.pending(sentinel, target_ref)
        except Exception as exc:
            raise MutationError("telafi kaydı yazılamadı; yazma yapılmadı") from exc
        response = await self._client.write(
            self._permit, MODIFY_METHOD, spec.url, json=spec.changes, headers=spec.write_headers
        )
        if not 200 <= response.status < 300:
            await self._log.finish(log_id, "done")  # reddedildi: geri alınacak bir şey yok
            return ModifyResult(False, response, True)
        changed = _has_values(await self._read(spec), spec.id_field, spec.record_id, spec.changes)
        restore = WriteRequest(
            MODIFY_METHOD, spec.url, json=dict(spec.original), headers=spec.owner_headers
        )
        check = WriteRequest("GET", spec.url, headers=spec.owner_headers)

        def restored(r: ActiveResponse) -> bool:
            return _has_values(r, spec.id_field, spec.record_id, spec.original)

        comp = Compensation(spec.record_id, restore, check, restored)
        done = False
        with contextlib.suppress(Exception):
            await self._client.write(
                self._permit,
                MODIFY_METHOD,
                spec.url,
                json=dict(spec.original),
                headers=spec.owner_headers,
                cleanup=True,
            )
            done = restored(await self._read(spec))
        if done:
            await self._log.finish(log_id, "done")
        else:
            self.pending.append(PendingUndo(log_id, sentinel, target_ref, comp))
        return ModifyResult(changed, response, done)

    async def _read(self, spec: ModifySpec) -> ActiveResponse:
        return await self._client.write(
            self._permit, "GET", spec.url, headers=spec.owner_headers, cleanup=True
        )

    async def create(self, spec: CreateSpec) -> CreatedRecord | None:
        """İşaretli yeni bir kayıt oluşturur. Kuru modda ya da oluşturma başarısızsa None."""
        if spec.kind not in ("baas", "api"):
            raise MutationError("bilinmeyen yazma türü")
        if spec.kind not in self.allowed_kinds:
            raise MutationError(f"{spec.kind} yazma testleri için onay verilmedi")
        sentinel = new_sentinel(self._scan_id)
        request = spec.build(sentinel)
        if request.method.upper() != CREATE_METHOD:
            raise MutationError("guard yalnızca yeni kayıt oluşturur (POST)")
        if not payload_contains(request.json or request.content, sentinel):
            raise MutationError("oluşturulan kayıt sentinel taşımalı")
        # Kapsam, istek göndermeden önce de doğrulanır (dry-run planına bile kapsam dışı girmesin)
        if not self._client.scope.is_in_scope(request.url):
            raise MutationError("kapsam dışı yazma")
        target_ref = url_template(request.url)
        if self.dry_run:
            self.plan.add(PlannedWrite(spec.label, CREATE_METHOD, target_ref))
            return None
        try:
            log_id = await self._log.pending(sentinel, target_ref)
        except Exception as exc:
            raise MutationError("telafi kaydı yazılamadı; yazma yapılmadı") from exc
        response = await self._client.write(
            self._permit,
            CREATE_METHOD,
            request.url,
            json=request.json,
            content=request.content,
            headers=request.headers,
        )
        made = spec.created(response) if spec.created else 200 <= response.status < 300
        if not made:
            await self._log.finish(log_id, "done")  # oluşmadı: temizlenecek bir şey yok
            return None
        undo = PendingUndo(log_id, sentinel, target_ref, None)
        try:
            undo.compensation = self._validated(
                spec.compensate(response, sentinel), response, sentinel
            )
        except Exception as exc:
            undo.error = type(exc).__name__
        self.pending.append(undo)
        return CreatedRecord(sentinel, target_ref, response)

    def _validated(
        self, comp: Compensation, response: ActiveResponse, sentinel: str
    ) -> Compensation:
        """Telafi yalnızca bu guard'ın oluşturduğu kaydı hedefleyebilir."""
        own = comp.record_id == sentinel or comp.record_id in _json_scalars(response.body)
        if not own:
            raise MutationError("telafi, oluşturulan kaydın kimliğine dayanmıyor")
        if comp.undo.method.upper() not in DELETE_METHODS or not _references(
            comp.undo, comp.record_id
        ):
            raise MutationError("silme isteği oluşturulan kaydı göstermiyor")
        if comp.check.method.upper() != "GET":
            raise MutationError("doğrulama isteği GET olmalı")
        for req in (comp.undo, comp.check):
            if not self._client.scope.is_in_scope(req.url):
                raise MutationError("kapsam dışı telafi")
        return comp

    @property
    def permit_holder(self) -> tuple[ActiveClient, Any]:
        """cleanup.py için: istemci + izin. Guard dışına başka bir yerde verilmez."""
        return self._client, self._permit

    @property
    def log(self) -> MutationLogSink:
        return self._log


def _record_in(response: ActiveResponse, id_field: str, record_id: str) -> dict[str, Any] | None:
    """Yanıttaki hedef kayıt: düz nesne, `{data: {...}}`, ya da liste (Supabase)."""
    try:
        data = json.loads(response.body)
    except ValueError:
        return None
    candidates: list[Any] = []
    if isinstance(data, list):
        candidates = data
    elif isinstance(data, dict):
        candidates = [data] + [v for v in data.values() if isinstance(v, dict)]
        candidates += [x for v in data.values() if isinstance(v, list) for x in v]
    return next(
        (c for c in candidates if isinstance(c, dict) and str(c.get(id_field)) == record_id), None
    )


def _has_values(
    response: ActiveResponse, id_field: str, record_id: str, values: dict[str, Any]
) -> bool:
    """Kayıt `values`'u taşıyor mu. Beklenen None: alan yok ya da null (eklenen alanın geri
    alınması)."""
    if not 200 <= response.status < 300:
        return False
    record = _record_in(response, id_field, record_id)
    if record is None:
        return False
    return all(
        record.get(k) == v if v is not None else record.get(k) is None for k, v in values.items()
    )

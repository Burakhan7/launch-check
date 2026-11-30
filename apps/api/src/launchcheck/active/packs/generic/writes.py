"""Jenerik paket: yazma gerektiren testler (A1.8, docs/PHASE3-ASAMA1.md §10).

- `webhook_no_signature`: SAHTE BAŞARI GÖNDERİLMEZ. İmzasız, boş bir `launchcheck.test` olayı
  gönderilir (guard'ın webhook prob kuralları ödeme/başarı anlamı taşıyan her gövdeyi reddeder).
  Reddediliyorsa güvenli; 2xx ile işleniyorsa imza doğrulaması yoktur.
- `mass_assignment_unauth` ve `upload_abuse`: uygulamanın kendi API'sine YAZAR → yalnızca "uygulama
  API'sine yazma" onayıyla (`write_kind="api"`), guard üzerinden, sentinel'li kayıtla. Hesap, ödeme,
  sipariş, e-posta/mesaj/davet uçlarına hiç dokunulmaz (geri alınamaz yan etki).
"""

import re
import secrets
from typing import Any, ClassVar
from urllib.parse import urljoin

from launchcheck.active.context import ActiveContext
from launchcheck.active.engine.client import ActiveResponse
from launchcheck.active.errors import ActiveRequestError, MutationError
from launchcheck.active.evidence import capture
from launchcheck.active.model import register_active
from launchcheck.active.mutation.guard import Compensation, CreateSpec, WriteRequest
from launchcheck.active.mutation.probe import ProbeRequest, ProbeSpec
from launchcheck.active.packs.generic._common import is_html, json_body, root, safe_get
from launchcheck.active.packs.generic.exposure import GenericCheck
from launchcheck.active.results import NotApplicable, NotApplicableReason
from launchcheck.checks.base import Finding, Severity

WEBHOOK_RE = re.compile(
    r"webhook|stripe|paddle|iyzico|lemon|ipn|payment[-_/]?callback|notify", re.I
)
WEBHOOK_PATHS = (
    "/api/webhook",
    "/api/webhooks",
    "/api/stripe/webhook",
    "/webhook",
    "/api/webhooks/stripe",
)
REJECTED = (400, 401, 403, 422)
# Yan etkisi geri alınamayan uçlar: hiç yazılmaz
SIDE_EFFECT_RE = re.compile(
    r"auth|login|signin|signup|register|user|account|password|session|token|pay|checkout|order|"
    r"invoice|billing|subscri|email|mail|sms|message|notif|invite|contact|newsletter|webhook|upload|"
    r"admin|kayit|uye|odeme|siparis|mesaj",
    re.I,
)
UPLOAD_RE = re.compile(r"upload|file|image|avatar|media|attachment|dosya|yukle", re.I)
LINK_KEYS = ("url", "location", "path", "fileUrl", "file_url", "src")
ELEVATED = {"isAdmin": True, "is_admin": True, "role": "admin", "admin": True, "verified": True}


def _site_endpoints(ctx: ActiveContext, pattern: re.Pattern[str]) -> list[str]:
    base = root(ctx)
    return [u for u in ctx.discovery.endpoints if pattern.search(u.removeprefix(base))]


@register_active
class WebhookNoSignature(GenericCheck):
    id: ClassVar[str] = "active.generic.webhook_no_signature"
    default_severity: ClassVar[Severity] = Severity.HIGH

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        base = root(ctx)
        urls = _site_endpoints(ctx, WEBHOOK_RE) + [base + p for p in WEBHOOK_PATHS]
        seen = False
        for url in list(dict.fromkeys(urls))[:6]:
            response = await self._probe(ctx, url)
            if response is None or response.status in (404, 405) or is_html(response):
                continue
            seen = True
            if 200 <= response.status < 300:
                return [
                    self.finding(
                        {
                            "path": url.removeprefix(base),
                            **capture(response, proof="imzasız boş olay kabul edildi"),
                        }
                    )
                ]
        if not seen:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return []

    @staticmethod
    async def _probe(ctx: ActiveContext, url: str) -> ActiveResponse | None:
        event = {
            "id": f"evt_launchcheck_{secrets.token_hex(6)}",
            "type": "launchcheck.test",
            "data": {},
        }
        spec = ProbeSpec(
            "generic.webhook_unsigned", "webhook_unsigned", lambda _: ProbeRequest(url, json=event)
        )
        try:
            response, _ = await ctx.mutations.probe(spec)
        except ActiveRequestError:
            return None
        return response


def _record_id(response: ActiveResponse) -> str | None:
    data = json_body(response)
    if isinstance(data, list) and data:
        data = data[0]
    if isinstance(data, dict):
        for key in ("id", "_id", "uuid"):
            if isinstance(data.get(key), str | int):
                return str(data[key])
        inner = data.get("data")
        if isinstance(inner, dict) and isinstance(inner.get("id"), str | int):
            return str(inner["id"])
    return None


def _created_with_id(response: ActiveResponse) -> bool:
    """Oluşturma sayılması için 2xx + yanıtta kaydın kimliği (bir eylem ucunun "200 ok"u değil)."""
    return 200 <= response.status < 300 and _record_id(response) is not None


def _undo(endpoint: str) -> Any:
    def compensate(response: ActiveResponse, sentinel: str) -> Compensation:
        record_id = _record_id(response)
        if record_id is None:
            raise MutationError("oluşturulan kaydın kimliği yanıtta yok")
        target = f"{endpoint.rstrip('/')}/{record_id}"
        return Compensation(
            record_id=record_id,
            undo=WriteRequest("DELETE", target),
            check=WriteRequest("GET", target),
            gone=lambda r: r.status in (404, 410),
        )

    return compensate


@register_active
class MassAssignmentUnauth(GenericCheck):
    """Kimliksiz oluşturmada fazladan yetki alanı (`isAdmin`, `role`) kayda yazılıyor mu."""

    id: ClassVar[str] = "active.generic.mass_assignment_unauth"
    default_severity: ClassVar[Severity] = Severity.HIGH
    mutates: ClassVar[bool] = True
    write_kind: ClassVar[str | None] = "api"  # type: ignore[assignment]

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        base = root(ctx)
        # Önce kodda POST ile çağrılan uçlar (gerçek oluşturma adayları), sonra diğerleri
        ordered = list(dict.fromkeys([*ctx.discovery.post_endpoints, *ctx.discovery.endpoints]))
        targets = [
            u
            for u in ordered
            if ctx.scope.is_in_scope(u) and not SIDE_EFFECT_RE.search(u.removeprefix(base))
        ][:3]
        if not targets:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        for url in targets:
            record = await ctx.mutations.create(
                CreateSpec(
                    "generic.mass_assignment",
                    lambda s, u=url: WriteRequest(
                        "POST", u, json={"title": s, "name": s, **ELEVATED}
                    ),
                    _undo(url),
                    kind="api",
                    created=_created_with_id,
                )
            )
            if record is None:
                continue
            data = json_body(record.response)
            row = data[0] if isinstance(data, list) and data else data
            accepted = [k for k, v in ELEVATED.items() if isinstance(row, dict) and row.get(k) == v]
            if accepted:
                return [
                    self.finding(
                        {
                            "path": url.removeprefix(base),
                            "accepted_fields": accepted,
                            **capture(record.response, proof="yetki alanı kayda yazıldı"),
                        }
                    )
                ]
        return []


@register_active
class UploadAbuse(GenericCheck):
    """Kimliksiz yüklemede HTML dosyası kabul edilip aynı sitede HTML olarak sunuluyor mu (kalıcı
    XSS ve oltalama zemini). Yüklenen dosya betik içermez; yalnızca sentinel metin. Yol gezinme
    (`../`) denenmez (`untested: upload_path_traversal`)."""

    id: ClassVar[str] = "active.generic.upload_abuse"
    default_severity: ClassVar[Severity] = Severity.HIGH
    mutates: ClassVar[bool] = True
    write_kind: ClassVar[str | None] = "api"  # type: ignore[assignment]

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        ctx.untested("upload_path_traversal")
        base = root(ctx)
        targets = _site_endpoints(ctx, UPLOAD_RE)[:2]
        if not targets:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        for url in targets:
            boundary = f"lc{secrets.token_hex(8)}"

            def build(sentinel: str, u: str = url, b: str = boundary) -> WriteRequest:
                body = (
                    f'--{b}\r\nContent-Disposition: form-data; name="file"; '
                    f'filename="{sentinel}.html"\r\nContent-Type: text/html\r\n\r\n'
                    f"<p>{sentinel}</p>\r\n--{b}--\r\n"
                ).encode()
                return WriteRequest(
                    "POST",
                    u,
                    content=body,
                    headers={"Content-Type": f"multipart/form-data; boundary={b}"},
                )

            record = await ctx.mutations.create(
                CreateSpec(
                    "generic.upload_html",
                    build,
                    self._undo(url),
                    kind="api",
                    created=lambda r: (
                        200 <= r.status < 300
                        and (_record_id(r) is not None or self._link_value(r) is not None)
                    ),
                )
            )
            if record is None:
                continue
            link = self._link(record.response, url)
            if link is None or not ctx.scope.is_in_scope(link):
                continue
            served = await safe_get(ctx, link)
            if served is not None and served.status == 200 and is_html(served):
                disposition = served.headers.get("content-disposition", "")
                if "attachment" not in disposition.lower() and record.sentinel in served.text():
                    return [
                        self.finding(
                            {
                                "path": url.removeprefix(base),
                                "served_as": served.headers.get("content-type", ""),
                                **capture(
                                    served, proof="yüklenen HTML aynı sitede sayfa olarak açıldı"
                                ),
                            }
                        )
                    ]
        return []

    @staticmethod
    def _link_value(response: ActiveResponse) -> str | None:
        """Yanıttaki dosya adresi alanının HAM değeri (göreli olabilir)."""
        data = json_body(response)
        candidates = [data] if isinstance(data, dict) else []
        if isinstance(data, dict) and isinstance(data.get("data"), dict):
            candidates.append(data["data"])
        for obj in candidates:
            for key in LINK_KEYS:
                value = obj.get(key)
                if isinstance(value, str) and value:
                    return value
        return None

    @classmethod
    def _link(cls, response: ActiveResponse, endpoint: str) -> str | None:
        value = cls._link_value(response)
        return urljoin(endpoint, value) if value else None

    @classmethod
    def _undo(cls, endpoint: str) -> Any:
        def compensate(response: ActiveResponse, sentinel: str) -> Compensation:
            record_id = _record_id(response)
            if record_id is not None:  # REST tarzı: DELETE <uç>/<id>
                target = f"{endpoint.rstrip('/')}/{record_id}"
            else:  # yalnızca dosya adresi dönüyorsa: DELETE <dosya adresi>
                value = cls._link_value(response)
                if value is None:
                    raise MutationError("yüklenen dosyanın adresi/kimliği yok")
                record_id, target = value, urljoin(endpoint, value)
            return Compensation(
                record_id=record_id,
                undo=WriteRequest("DELETE", target),
                check=WriteRequest("GET", target),
                gone=lambda r: r.status in (404, 410),
            )

        return compensate

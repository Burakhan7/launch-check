"""Seviye B `authz` yazma testleri (PHASE3-ASAMA2 §6.2-§6.3, B2.5).

Hepsi "uygulama API'ne yazma" onayına bağlıdır (`write_kind="api"`; yetki yükseltme admin
listesine düşme/bildirim gibi yan etki taşıyabilir). Hepsi guard.modify'dan geçer: değiştir →
kaydın sahibinin oturumuyla geri okuyup kanıtla → HEMEN eski değerlere geri yükle → doğrula.
Yalnızca iki test hesabının KENDİ kayıtları (§6.1); başarılı bir atlatmada elde edilen yetki
kullanılmaz (geri yüklemeden başka hiçbir istek atılmaz). Kanıtta değer yok; alan adları var.
"""

from typing import Any, ClassVar

from launchcheck.active.auth.discovery import OwnedResource, _json, records_of
from launchcheck.active.auth.vault import Account, origin_of
from launchcheck.active.context import ActiveContext
from launchcheck.active.errors import ActiveRequestError, MutationError, OutOfScopeError
from launchcheck.active.evidence import capture
from launchcheck.active.model import register_active
from launchcheck.active.mutation.guard import ModifySpec
from launchcheck.active.packs.authz import AuthzCheck, _path, authed_get
from launchcheck.active.results import NotApplicable, NotApplicableReason
from launchcheck.checks.base import Finding, Severity
from launchcheck.config import get_settings

# Sentinel yazılabilecek metin alanları: önce bunlar; diğer metin alanları da olur ama aşağıdaki
# parçaları taşıyanlar asla değiştirilmez (kimlik, iletişim, kimlik doğrulama, yetki, zaman)
PREFERRED_TEXT = (
    "title", "name", "body", "content", "note", "notes", "description", "text", "bio",
    "baslik", "ad", "icerik", "aciklama", "not",
)  # fmt: skip
NEVER_TOUCH = (
    "id", "mail", "password", "parola", "sifre", "token", "secret", "role", "admin", "plan",
    "tier", "status", "created", "updated", "date", "owner", "user", "phone", "telefon",
)  # fmt: skip
# Yetki alanı → yükseltilmiş değer (yalnızca kayıtta ZATEN olan alanlar; uyumlu türde)
ESCALATE_TEXT = {
    "role": "admin", "userrole": "admin", "usertype": "admin", "accounttype": "admin",
    "rol": "admin", "plan": "enterprise", "tier": "enterprise", "subscriptiontier": "enterprise",
}  # fmt: skip
ESCALATE_FLAG = ("isadmin", "admin", "issuperuser", "isstaff", "ispro", "ispremium", "premium")
ESCALATE_NUMBER = ("credits", "credit", "balance", "kredi", "bakiye", "tokens")
CREDIT_BUMP = 1_000_000
# Kayıtta OLMAYAN, sunucunun kabul etmemesi gereken alanlar (mass assignment)
HIDDEN_FIELDS: tuple[tuple[str, Any], ...] = (("is_admin", True), ("role", "admin"))


def _norm(name: str) -> str:
    return name.lower().replace("_", "").replace("-", "")


def text_field(record: dict[str, Any], owner_field: str | None) -> str | None:
    texts = [
        k
        for k, v in record.items()
        if isinstance(v, str) and k != owner_field and not any(w in _norm(k) for w in NEVER_TOUCH)
    ]
    preferred = [k for k in texts if _norm(k) in PREFERRED_TEXT]
    return (preferred or texts or [None])[0]


def escalations(record: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in record.items():
        name = _norm(key)
        if name in ESCALATE_TEXT and isinstance(value, str | None):
            out[key] = ESCALATE_TEXT[name]
        elif name in ESCALATE_FLAG and isinstance(value, bool | None) and value is not True:
            out[key] = True
        elif (
            name in ESCALATE_NUMBER
            and isinstance(value, int | float)
            and not isinstance(value, bool)
        ):
            out[key] = value + CREDIT_BUMP
    return dict(list(out.items())[:5])


class AuthzWriteCheck(AuthzCheck):
    mutates: ClassVar[bool] = True
    write_kind: ClassVar[str | None] = "api"  # type: ignore[assignment]

    async def _record(
        self, ctx: ActiveContext, account: Account, resource: OwnedResource
    ) -> dict[str, Any] | None:
        response = await authed_get(ctx.authed(account), resource.item_url, dict(resource.headers))
        if response is None or not 200 <= response.status < 300:
            return None
        return next(
            (
                r
                for r in records_of(_json(response))
                if str(r.get(resource.id_field)) == resource.resource_id
            ),
            None,
        )

    async def _modify(
        self,
        ctx: ActiveContext,
        resource: OwnedResource,
        writer: Account,
        owner: Account,
        changes: dict[str, Any],
        original: dict[str, Any],
    ) -> Any:
        extra = dict(resource.headers)
        try:
            return await ctx.mutations.modify(
                ModifySpec(
                    self.id,
                    resource.item_url,
                    resource.resource_id,
                    resource.id_field,
                    changes,
                    original,
                    ctx.authed(writer).headers_for(resource.item_url, extra),
                    ctx.authed(owner).headers_for(resource.item_url, extra),
                )
            )
        except (MutationError, ActiveRequestError, OutOfScopeError):
            return None

    def _evidence(self, resource: OwnedResource, result: Any, **extra: Any) -> dict[str, Any]:
        evidence = {
            "collection": _path(resource.collection),
            "fields_changed": sorted(extra.pop("fields")),
            "restored": result.restored,
            **extra,
            **capture(result.response, proof="değişiklik kaydın sahibinin okumasında görüldü"),
        }
        return evidence


@register_active
class IdorWrite(AuthzWriteCheck):
    """A, B'nin KENDİ kaydının bir metin alanını sentinel ile değiştirebiliyor mu (ve tersi).
    Değişiklik B'nin oturumuyla okunarak kanıtlanır ve B'nin oturumuyla geri yüklenir."""

    id: ClassVar[str] = "active.authz.idor_write"
    default_severity: ClassVar[Severity] = Severity.CRITICAL
    accounts: ClassVar[int] = 2

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings: list[Finding] = []
        tried = False
        for writer, owner in (("a", "b"), ("b", "a")):
            view = ctx.account_views.get(owner)  # type: ignore[call-overload]
            if view is None:
                continue
            writer_origins = ctx.authed(writer).origins  # type: ignore[arg-type]
            for resource in view.resources:
                if origin_of(resource.item_url) not in writer_origins:
                    continue
                record = await self._record(ctx, owner, resource)  # type: ignore[arg-type]
                field = text_field(record, resource.owner_field) if record else None
                if record is None or field is None:
                    continue
                tried = True
                marker = f"launchcheck-test-{ctx.scan_id[:8]}"
                result = await self._modify(
                    ctx,
                    resource,
                    writer,
                    owner,
                    {field: marker},
                    {field: record[field]},  # type: ignore[arg-type]
                )
                if result is not None and result.changed:
                    findings.append(
                        self.finding(
                            self._evidence(
                                resource, result, fields=[field], writer=writer, owner=owner
                            )
                        )
                    )
                    break  # bu yön için bir kanıt yeter
        if not tried:
            ctx.untested("no_text_field")
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return findings


@register_active
class PrivilegeEscalation(AuthzWriteCheck):
    """Hesap KENDİ kaydındaki yetki alanlarını (role, is_admin, plan, credits…) yükseltebiliyor mu.
    Yalnızca kayıtta zaten olan alanlar; değer hemen eski hâline döndürülür."""

    id: ClassVar[str] = "active.authz.privilege_escalation"
    default_severity: ClassVar[Severity] = Severity.CRITICAL
    accounts: ClassVar[int] = 1

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        tried = False
        for account in ctx.valid_accounts():
            view = ctx.account_views.get(account)
            for resource in view.resources if view else []:
                record = await self._record(ctx, account, resource)
                changes = escalations(record) if record else {}
                if not record or not changes:
                    continue
                tried = True
                original = {k: record.get(k) for k in changes}
                result = await self._modify(ctx, resource, account, account, changes, original)
                if result is not None and result.changed:
                    return [
                        self.finding(
                            self._evidence(resource, result, fields=list(changes), account=account)
                        )
                    ]
        if not tried:
            ctx.untested("no_privilege_fields")
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return []


@register_active
class MassAssignment(AuthzWriteCheck):
    """Hesap KENDİ kaydına, kayıtta OLMAYAN bir yetki alanı (is_admin, role) ekletebiliyor mu.
    Kabul edilirse alan null'a geri çekilir (yoksa-null eşdeğer sayılır)."""

    id: ClassVar[str] = "active.authz.mass_assignment"
    default_severity: ClassVar[Severity] = Severity.HIGH
    accounts: ClassVar[int] = 1

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        tried = False
        limit = get_settings().phase3_auth_discovery_max_items
        for account in ctx.valid_accounts():
            view = ctx.account_views.get(account)
            for resource in (view.resources if view else [])[:limit]:
                present = {_norm(f) for f in resource.fields}
                extra = next(((k, v) for k, v in HIDDEN_FIELDS if _norm(k) not in present), None)
                if extra is None:
                    continue
                tried = True
                key, value = extra
                result = await self._modify(
                    ctx, resource, account, account, {key: value}, {key: None}
                )
                if result is not None and result.changed:
                    return [
                        self.finding(
                            self._evidence(resource, result, fields=[key], account=account)
                        )
                    ]
        if not tried:
            ctx.untested("no_owned_resources")
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return []

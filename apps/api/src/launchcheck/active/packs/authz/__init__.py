"""Seviye B `authz` paketi (PHASE3-ASAMA2 §6): giriş yapmış kullanıcı olarak yetkilendirme.

Bu modüldeki testler yalnızca OKUR (B2.4). Hepsi iki test hesabının KENDİ kayıtları üzerinde
çalışır (§6.1): kayıtlar kimlik doğrulamalı keşiften (`ctx.account_views`) gelir; gerçek müşteri
kimliği tahmin edilmez/denenmez. Kanıtta kayıt değerleri yok; yalnızca alan adları ve kimin kimin
kaydına eriştiği.
"""

import base64
import contextlib
import json
import time
from typing import Any, ClassVar

from launchcheck.active.auth.client import AuthedClient
from launchcheck.active.auth.discovery import _json, records_of
from launchcheck.active.auth.user_url import fill_user, has_user_placeholder
from launchcheck.active.auth.vault import Account, origin_of
from launchcheck.active.context import ActiveContext, SessionState
from launchcheck.active.engine.client import ActiveResponse
from launchcheck.active.errors import ActiveRequestError, MutationError, OutOfScopeError
from launchcheck.active.evidence import capture
from launchcheck.active.model import ActiveCheck, register_active
from launchcheck.active.mutation.guard import LOGOUT_WORDS
from launchcheck.active.results import NotApplicable, NotApplicableReason
from launchcheck.checks.base import Category, Finding, Severity
from launchcheck.config import get_settings

# JWT bu sürede kendiliğinden düşüyorsa çıkış sonrası geçerlilik "düşük" önemde (kısa pencere)
SHORT_LIVED_JWT_S = 3600


class AuthzCheck(ActiveCheck):
    pack: ClassVar[str] = "authz"
    level: ClassVar[str] = "B"  # type: ignore[assignment]
    category: ClassVar[Category] = Category.SECURITY

    def applies_when(self, ctx: ActiveContext) -> bool:
        return True


async def authed_get(
    client: AuthedClient, url: str, headers: dict[str, str] | None = None
) -> ActiveResponse | None:
    try:
        return await client.get(url, headers=headers or {})
    except (ActiveRequestError, OutOfScopeError):
        return None


def _path(url: str) -> str:
    return url.split("?", 1)[0].removeprefix(origin_of(url)) or "/"


@register_active
class IdorRead(AuthzCheck):
    """A hesabı, B'nin KENDİ kaydını tekil adresinden okuyabiliyor mu (ve tersi). Koleksiyon başına
    bir bulgu; dönen yanıtta aynı kimlikli kayıt olmalı (API kimliği yok sayıp kendi kaydını
    döndürüyorsa açık değildir)."""

    id: ClassVar[str] = "active.authz.idor_read"
    default_severity: ClassVar[Severity] = Severity.CRITICAL
    accounts: ClassVar[int] = 2

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        findings, tried = await self._user_path(ctx)
        for reader, owner in (("a", "b"), ("b", "a")):
            view = ctx.account_views.get(owner)  # type: ignore[call-overload]
            if view is None or reader not in ctx.valid_accounts():
                continue
            client = ctx.authed(reader)  # type: ignore[arg-type]
            done: set[str] = set()
            for resource in view.resources:
                if (
                    resource.collection in done
                    or origin_of(resource.item_url) not in client.origins
                ):
                    continue
                tried = True
                response = await authed_get(client, resource.item_url, dict(resource.headers))
                if response is None or not 200 <= response.status < 300:
                    continue
                found = records_of(_json(response))
                if any(str(r.get(resource.id_field)) == resource.resource_id for r in found):
                    done.add(resource.collection)
                    findings.append(
                        self.finding(
                            {
                                "reader": reader,
                                "owner": owner,
                                "collection": _path(resource.collection),
                                "id_field": resource.id_field,
                                "fields": list(resource.fields)[:20],
                                **capture(
                                    response,
                                    proof=f"{owner.upper()} hesabının kaydı "
                                    f"{reader.upper()} hesabının oturumuyla döndü",
                                ),
                            }
                        )
                    )
        if not tried:
            ctx.untested("no_owned_resources")
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return findings

    async def _user_path(self, ctx: ActiveContext) -> tuple[list[Finding], bool]:
        """Kullanıcı kimliği yolda olan doğrulama adresi (`/wardrobe/items/{uid}`): okuyan hesap,
        sahibin adresini kendi oturumuyla açabiliyor mu. Açık sayılması için yanıt, sahibin kendi
        oturumuyla aldığı yanıtın AYNISI olmalı ve okuyanın kendi adresindeki yanıttan farklı
        olmalı (API yoldaki kimliği yok sayıp herkese kendi verisini döndürüyorsa açık değildir).
        Boş yanıt (veri yok) kanıt sayılmaz. Yalnızca GET; iki test hesabının kendi adresleri."""
        template = ctx.check_url
        valid = ctx.valid_accounts()
        if not has_user_placeholder(template) or len(valid) < 2:
            return [], False
        assert template is not None
        ids = {a: ctx.account_views[a].user_id for a in valid if a in ctx.account_views}
        ids = {a: i for a, i in ids.items() if i}
        if len(ids) < 2 or ids["a"] == ids["b"]:
            return [], False
        urls = {a: fill_user(template, i) for a, i in ids.items()}
        clients = {a: ctx.authed(a) for a in ids}  # type: ignore[arg-type]
        if any(origin_of(urls[a]) not in clients[a].origins for a in ids):
            return [], False
        own = {a: await authed_get(clients[a], urls[a]) for a in ids}  # type: ignore[index]
        findings: list[Finding] = []
        for reader, owner in (("a", "b"), ("b", "a")):
            mine, theirs = own.get(reader), own.get(owner)  # type: ignore[call-overload]
            if not (_has_data(theirs) and mine is not None and theirs is not None):
                continue
            cross = await authed_get(clients[reader], urls[owner])  # type: ignore[index]
            if cross is None or not 200 <= cross.status < 300:
                continue
            if cross.body == theirs.body and cross.body != mine.body:
                findings.append(
                    self.finding(
                        {
                            "reader": reader,
                            "owner": owner,
                            "collection": _path(template),
                            "id_field": "path",
                            "fields": _fields(theirs),
                            **capture(
                                cross,
                                proof=f"{owner.upper()} hesabının adresi "
                                f"{reader.upper()} hesabının oturumuyla aynı veriyi döndürdü",
                            ),
                        }
                    )
                )
        return findings, True


def _has_data(response: ActiveResponse | None) -> bool:
    """Yanıtta gerçekten veri var mı (boş liste/nesne kanıt sayılmaz)."""
    if response is None or not 200 <= response.status < 300:
        return False
    data = _json(response)
    if isinstance(data, dict) and len(data) == 1:
        data = next(iter(data.values()))
    return bool(data) if isinstance(data, list | dict) else bool(response.body.strip())


def _fields(response: ActiveResponse) -> list[str]:
    """Kanıt için yalnızca alan adları (değerler yok)."""
    rows = records_of(_json(response))
    names: list[str] = []
    for row in rows[:5]:
        for key in row:
            if key not in names:
                names.append(str(key))
    return names[:20]


def _matches(url: str, words: list[str]) -> bool:
    path = url.split("?", 1)[0].lower()
    return any(w in path for w in words)


@register_active
class PaywallBypass(AuthzCheck):
    """Ücretsiz plandaki hesap, ücretli özellik çağrıştıran bir API ucundan veri alabiliyor mu.
    Yalnızca GET (yan etkisiz; yazan premium eylemler B2.5'te API yazma onayıyla). Plan
    `/api/me` yanıtından açıkça "ücretsiz" okunamıyorsa test edilmez: ücretli bir hesabın premium
    veriye erişmesi açık değildir."""

    id: ClassVar[str] = "active.authz.paywall_bypass"
    default_severity: ClassVar[Severity] = Severity.HIGH
    accounts: ClassVar[int] = 1

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        s = get_settings()
        free = [
            a
            for a in ctx.valid_accounts()
            if (v := ctx.account_views.get(a)) is not None and v.free_plan is True
        ]
        if not free:
            ctx.untested("plan_unknown")
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        account: Account = free[0]
        client = ctx.authed(account)
        view = ctx.account_views[account]
        urls = [
            u
            for u in dict.fromkeys([*view.endpoints, *ctx.discovery.endpoints])
            if "{" not in u
            and _matches(u, s.phase3_premium_path_words)
            and origin_of(u) in client.origins
            and not _matches(u, s.phase3_auth_unsafe_path_words)
        ]
        if not urls:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        findings = []
        markers = [m.lower() for m in s.phase3_paywall_markers]
        for url in urls[: s.phase3_auth_discovery_max_endpoints]:
            response = await authed_get(client, url)
            if response is None or not 200 <= response.status < 300:
                continue  # 402/403: duvar çalışıyor
            data = _json(response)
            text = response.text().lower()
            if data in (None, [], {}) or any(m in text for m in markers):
                continue  # boş ya da "yükselt" yanıtı
            findings.append(
                self.finding(
                    {
                        "account": account,
                        "path": _path(url),
                        **capture(
                            response, proof="ücretsiz hesapla veri döndü (değerler gizlendi)"
                        ),
                    }
                )
            )
        return findings


def _jwt_expires_in(values: list[str]) -> int | None:
    for value in values:
        token = value.removeprefix("Bearer ").strip()
        parts = token.split(".")
        if len(parts) != 3:
            continue
        with contextlib.suppress(ValueError, json.JSONDecodeError):
            payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
            if isinstance(payload, dict) and isinstance(payload.get("exp"), int | float):
                return int(payload["exp"] - time.time())
    return None


@register_active
class SessionNotInvalidated(AuthzCheck):
    """Çıkış yapıldıktan sonra eski oturum hâlâ çalışıyor mu. Test hesabının KENDİ oturumu kapatılır
    (guard.end_session: yalnızca çıkış yolu, gövdesiz, bir kez); en SON çalışır, sonrasında o hesap
    "süresi doldu" sayılır. Kısa ömürlü JWT (≤ 1 saat) kendiliğinden düşeceği için düşük önemde."""

    id: ClassVar[str] = "active.authz.session_not_invalidated"
    default_severity: ClassVar[Severity] = Severity.MEDIUM
    accounts: ClassVar[int] = 1
    order: ClassVar[int] = 100

    def _logout_targets(self, ctx: ActiveContext, client: AuthedClient) -> list[tuple[str, str]]:
        """(yöntem, adres): koddaki POST çıkış uçları önce, sonra GET, sonra Supabase."""
        out: list[tuple[str, str]] = []
        for method, urls in (
            ("POST", ctx.discovery.post_endpoints),
            ("GET", ctx.discovery.endpoints),
        ):
            for url in urls:
                if _matches(url, list(LOGOUT_WORDS)) and origin_of(url) in client.origins:
                    out.append((method, url))
        for project in ctx.supabase:
            if project.url in client.origins:
                out.append(("POST", f"{project.url}/auth/v1/logout?scope=local"))
        return list(dict.fromkeys(out))

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        valid = ctx.valid_accounts()
        account: Account = "b" if "b" in valid else valid[0]
        client = ctx.authed(account)
        check_url = ctx.check_url_for(account)
        if not check_url or origin_of(check_url) not in client.origins:
            ctx.untested("check_url_missing")
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        targets = self._logout_targets(ctx, client)
        if not targets:
            ctx.untested("logout_not_found")
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        extra = self._public_headers(ctx, client)
        logged_out = False
        try:
            for method, url in targets:
                try:
                    response = await ctx.mutations.end_session(
                        method, url, client.headers_for(url, extra)
                    )
                except (MutationError, ActiveRequestError, OutOfScopeError):
                    continue
                if response is not None and response.status < 400:
                    logged_out = True
                    break
            if not logged_out:
                ctx.untested("logout_failed")
                raise NotApplicable(NotApplicableReason.NO_TARGET)
            after = await authed_get(client, check_url, extra)
        finally:
            if logged_out:
                # Bu oturum artık kapalı (ya da kapalı olmalı): sonraki hiçbir test kullanmaz
                ctx.session_state[account] = SessionState.EXPIRED
        if after is None or not 200 <= after.status < 300:
            return []
        expires_in = _jwt_expires_in(ctx.sessions[account].secret_values())
        short = expires_in is not None and expires_in <= SHORT_LIVED_JWT_S
        evidence: dict[str, Any] = {
            "account": account,
            **capture(after, proof="çıkıştan sonra eski oturumla giriş yapılmış yanıt döndü"),
        }
        if expires_in is not None:
            evidence["jwt_expires_in_s"] = max(expires_in, 0)
        return [self.finding(evidence, severity=Severity.LOW if short else None)]

    @staticmethod
    def _public_headers(ctx: ActiveContext, client: AuthedClient) -> dict[str, str]:
        """Supabase uçları `apikey` (herkese açık publishable anahtar) ister."""
        for project in ctx.supabase:
            if project.url in client.origins and project.anon_key:
                return {"apikey": project.anon_key}
        return {}

"""Seviye B `jwt` paketi (PHASE3-ASAMA2 §6.2): kimliği değiştirilmiş token kabul ediliyor mu.

A hesabının KENDİ JWT'sinde kullanıcı kimliği (`sub`, `user_id`, `uid`) B hesabınınkiyle
değiştirilir; imza ya aynen bırakılır (artık geçersiz) ya da `alg: none` ile silinir. Doğrulama
adresi (`/api/me` benzeri) bu token'la B'nin kimliğini döndürürse sunucu imzayı doğrulamıyor
demektir.
Yalnızca okuma; değiştirilmiş token yalnızca bu tek istekte bellekte yaşar, hiçbir yere yazılmaz.
Kimlik yalnızca İKİ TEST HESABI arasında değiştirilir; başka kullanıcı kimliği denenmez (§6.1).
"""

import base64
import json
from typing import Any, ClassVar

from launchcheck.active.auth.discovery import _json, json_user_id
from launchcheck.active.auth.user_url import fill_user, has_user_placeholder
from launchcheck.active.auth.vault import Account, origin_of
from launchcheck.active.context import ActiveContext
from launchcheck.active.errors import ActiveRequestError, OutOfScopeError
from launchcheck.active.evidence import capture
from launchcheck.active.model import ActiveCheck, register_active
from launchcheck.active.results import NotApplicable, NotApplicableReason
from launchcheck.checks.base import Category, Finding, Severity

ID_CLAIMS = ("sub", "user_id", "uid", "id")


def _b64(data: dict[str, Any]) -> str:
    return (
        base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode())
        .decode()
        .rstrip("=")
    )


def _decode(part: str) -> Any:
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


def tampered_tokens(token: str, new_id: str) -> list[tuple[str, str]]:
    """(çeşit, token): kimlik değişmiş + eski imza; kimlik değişmiş + alg none, imzasız."""
    parts = token.split(".")
    if len(parts) != 3:
        return []
    try:
        header, payload = _decode(parts[0]), _decode(parts[1])
    except (ValueError, json.JSONDecodeError):
        return []
    if not isinstance(header, dict) or not isinstance(payload, dict):
        return []
    claims = [c for c in ID_CLAIMS if c in payload]
    if not claims:
        return []
    swapped = {**payload, **{c: new_id for c in claims}}
    return [
        ("kept_signature", f"{_b64(header)}.{_b64(swapped)}.{parts[2]}"),
        ("alg_none", f"{_b64({**header, 'alg': 'none'})}.{_b64(swapped)}."),
    ]


@register_active
class TamperedIdentity(ActiveCheck):
    id: ClassVar[str] = "active.jwt.tampered_identity"
    pack: ClassVar[str] = "jwt"
    level: ClassVar[str] = "B"  # type: ignore[assignment]
    accounts: ClassVar[int] = 2
    category: ClassVar[Category] = Category.SECURITY
    default_severity: ClassVar[Severity] = Severity.CRITICAL

    def applies_when(self, ctx: ActiveContext) -> bool:
        return True

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        a: Account = "a"
        views = ctx.account_views
        own_id = views["a"].user_id if "a" in views else None
        target_id = views["b"].user_id if "b" in views else None
        session = ctx.sessions.get(a)
        url = ctx.check_url
        if not (own_id and target_id and own_id != target_id and session and url):
            ctx.untested("identities_unknown")
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        if has_user_placeholder(url):
            url = fill_user(url, target_id)  # B'nin kendi adresi; token B diye sahtelenir
        client = ctx.authed(a)
        if origin_of(url) not in client.origins:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        headers = client.headers_for(url)
        bearer = headers.get("Authorization", "")
        token = bearer.removeprefix("Bearer ").strip() if bearer.startswith("Bearer ") else ""
        variants = tampered_tokens(token, target_id)
        if not variants:
            ctx.untested("token_not_jwt")
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        for kind, forged in variants:
            # Oturumun diğer parçaları (ör. apikey) aynen; yalnızca Authorization değişir
            try:
                response = await ctx.client.get(
                    url, headers={**headers, "Authorization": f"Bearer {forged}"}
                )
            except (ActiveRequestError, OutOfScopeError):
                continue
            if 200 <= response.status < 300 and json_user_id(_json(response)) == target_id:
                return [
                    self.finding(
                        {
                            "variant": kind,
                            **capture(
                                response,
                                proof="kimliği B hesabıyla değiştirilmiş token kabul edildi; "
                                "yanıt B hesabı olarak döndü",
                            ),
                        }
                    )
                ]
        return []

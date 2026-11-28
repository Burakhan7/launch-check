"""DNS TXT meydan okuması (docs/PHASE3-ASAMA0.md §3.1).

Kullanıcıya gösterilen kayıt: `_launchcheck.<kayıtlı-alan-adı>` adına `TXT
launchcheck-verify=<token>`. Kök TXT yerine `_launchcheck` alt adı kullanılır (SPF vb. kayıtlarla
karışmasın). Aynı alan adındaki farklı origin'ler (siten.com, api.siten.com) aynı ada ayrı TXT
değerleri ekler; her doğrulama yalnızca kendi origin'ini kapsama alır.

Origin, Faz 1 ile aynı kurallarla normalize edilir ve SSRF kontrolünden geçer (iç ağa çözülen bir
alan adı için doğrulama hiç başlatılmaz). TXT sorgusu bağlantı kurmaz; ama sonraki her aktif istek
de egress proxy'nin SSRF kuralına tabidir (DNS'in sonradan iç IP'ye dönmesi = rebinding'e karşı).
"""

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from launchcheck.checks.shared.domains import is_shared_hosting, registered_domain
from launchcheck.db.models import OwnershipStatus, OwnershipVerification, utcnow
from launchcheck.security.ssrf import UrlGuard, parse_ip
from launchcheck.security.url import TargetValidationError, normalize_target_url

TOKEN_PREFIX = "lc_verify_"  # noqa: S105 (sır değil)
TOKEN_BYTES = 32  # token_urlsafe(32) → 43 karakter
RECORD_PREFIX = "_launchcheck."
VALUE_PREFIX = "launchcheck-verify="


class ChallengeError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class DnsRecord:
    host: str
    type: str
    value: str


def new_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(TOKEN_BYTES)


def record_host(registrable: str) -> str:
    return RECORD_PREFIX + registrable


def expected_value(token: str) -> str:
    return VALUE_PREFIX + token


def dns_record(verification: OwnershipVerification) -> DnsRecord:
    return DnsRecord(
        host=record_host(verification.registrable_domain),
        type="TXT",
        value=expected_value(verification.token),
    )


async def normalized_origin(raw: str, guard: UrlGuard) -> tuple[str, str]:
    """(origin, kayıtlı alan adı). Geçersiz/özel ağ/IP/ortak barındırma → ChallengeError."""
    try:
        target = normalize_target_url(raw)
    except TargetValidationError as exc:
        raise ChallengeError(exc.code) from exc
    if parse_ip(target.host) is not None:
        # IP adresinin DNS TXT kaydı olmaz: sahiplik kanıtlanamaz
        raise ChallengeError("ownership_ip_not_supported")
    if is_shared_hosting(target.host):
        # x.vercel.app, x.lovable.app: alan adının DNS'i platforma ait, kullanıcı TXT ekleyemez
        raise ChallengeError("ownership_shared_hosting")
    try:
        await guard.resolve_public(target.host, target.port)
    except TargetValidationError as exc:
        raise ChallengeError(exc.code) from exc
    return target.origin, registered_domain(target.host)


def new_verification(origin: str, registrable: str, ttl_h: int) -> OwnershipVerification:
    now = utcnow()
    return OwnershipVerification(
        origin=origin,
        registrable_domain=registrable,
        method="dns_txt",
        token=new_token(),
        status=OwnershipStatus.PENDING,
        created_at=now,
        expires_at=now + timedelta(hours=ttl_h),
    )


def aware(value: datetime) -> datetime:
    """SQLite saat dilimini saklamaz; karşılaştırmalar UTC'de yapılır."""
    return value if value.tzinfo is not None else value.replace(tzinfo=utcnow().tzinfo)

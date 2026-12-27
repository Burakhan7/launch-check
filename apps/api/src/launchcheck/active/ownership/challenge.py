"""Sahiplik meydan okuması: DNS TXT (docs/PHASE3-ASAMA0.md §3.1), dosya ve meta etiketi
(karar 2026-12-27, `http_proof.py`). Üç yöntem aynı token'ı kullanır; hangisi tutarsa o kaydedilir.

Kullanıcıya gösterilen kayıt: `_launchcheck.<kayıtlı-alan-adı>` adına `TXT
launchcheck-verify=<token>`. Kök TXT yerine `_launchcheck` alt adı kullanılır (SPF vb. kayıtlarla
karışmasın). Aynı alan adındaki farklı origin'ler (siten.com, api.siten.com) aynı ada ayrı TXT
değerleri ekler; her doğrulama yalnızca kendi origin'ini kapsama alır.

Origin, Faz 1 ile aynı kurallarla normalize edilir ve SSRF kontrolünden geçer (iç ağa çözülen bir
alan adı için doğrulama hiç başlatılmaz). TXT sorgusu bağlantı kurmaz; ama sonraki her aktif istek
de egress proxy'nin SSRF kuralına tabidir (DNS'in sonradan iç IP'ye dönmesi = rebinding'e karşı).
"""

import hashlib
import hmac
import ipaddress
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from launchcheck.active.ownership.http_proof import FILE_PATH, META_NAME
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


@dataclass(frozen=True)
class HttpFile:
    url: str
    path: str
    content: str


@dataclass(frozen=True)
class MetaTag:
    name: str
    content: str
    html: str


def dns_available(origin: str) -> bool:
    """Ortak barındırma (x.vercel.app, x.lovable.app) adreslerinin DNS'i platforma aittir:
    yalnızca dosya ve meta etiketi sunulur."""
    return not is_shared_hosting(urlsplit(origin).hostname or "")


def http_file(verification: OwnershipVerification) -> HttpFile:
    return HttpFile(
        url=verification.origin.rstrip("/") + FILE_PATH, path=FILE_PATH, content=verification.token
    )


def meta_tag(verification: OwnershipVerification) -> MetaTag:
    return MetaTag(
        name=META_NAME,
        content=verification.token,
        html=f'<meta name="{META_NAME}" content="{verification.token}">',
    )


async def normalized_origin(raw: str, guard: UrlGuard) -> tuple[str, str]:
    """(origin, kayıtlı alan adı). Geçersiz/özel ağ/IP → ChallengeError. Ortak barındırmada
    "kayıtlı alan adı" host'un kendisidir (alan adı platformun; kapsam yalnızca o host)."""
    try:
        target = normalize_target_url(raw)
    except TargetValidationError as exc:
        raise ChallengeError(exc.code) from exc
    if parse_ip(target.host) is not None:
        # IP adresinin DNS TXT kaydı olmaz: sahiplik kanıtlanamaz
        raise ChallengeError("ownership_ip_not_supported")
    try:
        await guard.resolve_public(target.host, target.port)
    except TargetValidationError as exc:
        raise ChallengeError(exc.code) from exc
    if is_shared_hosting(target.host):
        # x.vercel.app, x.lovable.app: DNS platformun; dosya ya da meta etiketiyle kanıtlanır
        return target.origin, target.host
    return target.origin, registered_domain(target.host)


NETWORK_V6_PREFIX = 64  # bir ev/ofis bağlantısı genelde bir /64 alır, adres içinde değişir


def network_hash(ip: str, salt: str) -> str | None:
    """Doğrulamayı başlatan ağın geri çözülemez özeti: aynı ağdan (başka tarayıcı ya da cihaz)
    aynı adresi giren sahip aynı token'ı alır, başka ağdan giren yeni token alır (sitede duran
    token'la başkasının sahipliği kanıtlamasın). IPv4'te adresin kendisi, IPv6'da /64 öneki.
    Onay kaydındaki IP özetiyle eşleşmesin diye ayrı bir ön ek kullanılır. Tuz ya da geçerli IP
    yoksa None: yalnızca tarayıcıdaki doğrulama kimliğiyle yeniden kullanılır."""
    if not salt:
        return None
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if isinstance(address, ipaddress.IPv6Address):
        key = str(ipaddress.ip_network(f"{address}/{NETWORK_V6_PREFIX}", strict=False))
    else:
        key = str(address)
    message = f"ownership-network:{key}".encode()
    return hmac.new(salt.encode(), message, hashlib.sha256).hexdigest()


def new_verification(origin: str, registrable: str, ttl_h: int) -> OwnershipVerification:
    now = utcnow()
    return OwnershipVerification(
        origin=origin,
        registrable_domain=registrable,
        method="dns_txt",  # doğrulanınca tutan yöntem yazılır
        token=new_token(),
        status=OwnershipStatus.PENDING,
        created_at=now,
        expires_at=now + timedelta(hours=ttl_h),
    )


def aware(value: datetime) -> datetime:
    """SQLite saat dilimini saklamaz; karşılaştırmalar UTC'de yapılır."""
    return value if value.tzinfo is not None else value.replace(tzinfo=utcnow().tzinfo)

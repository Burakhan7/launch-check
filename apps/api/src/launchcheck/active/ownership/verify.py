"""Sahiplik doğrulaması ve tarama başında/sırasında yeniden doğrulama (§3.2, §3.4).

Üç yöntem: DNS TXT, dosya, meta etiketi (`http_proof.py`). Önce HTTP yolları denenir (ucuz,
yayılma beklemesi yok), sonra DNS (ortak barındırmada DNS denenmez). Tutan yöntem kayda yazılır;
yeniden doğrulama yalnızca o yöntemle yapılır.

Doğrulama bir taramanın değil, origin'in sahipliğini kanıtlar; `LC_PHASE3_OWNERSHIP_TTL_H` boyunca
birden fazla tarama için kullanılabilir. Ama her tarama TXT'yi yeniden okur: kayıt silinmiş veya
değişmişse (alan adı el değiştirmiş olabilir) tarama başlamaz/durur.
"""

import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from launchcheck.active.errors import AbortReason
from launchcheck.active.ownership.challenge import (
    VALUE_PREFIX,
    aware,
    dns_available,
    expected_value,
    record_host,
)
from launchcheck.active.ownership.http_proof import (
    CHECKS,
    FILE_MISMATCH,
    FILE_NOT_FOUND,
    HTTP_METHODS,
    META_MISMATCH,
    METHOD_DNS,
    METHOD_FILE,
    REDIRECTED_OFFSITE,
    UNREACHABLE,
    ProofGet,
    check_http,
)
from launchcheck.db.models import OwnershipStatus, OwnershipVerification, utcnow
from launchcheck.deep.external.dns import DnsClient, DnsError

TXT_NOT_FOUND = "txt_not_found"
TOKEN_MISMATCH = "token_mismatch"  # noqa: S105 (sır değil)
DNS_TIMEOUT = "dns_timeout"
EXPIRED = "expired"
# Denetim logunda DNS sorgusunun sonucu HTTP benzeri kodla tutulur
DNS_AUDIT_STATUS = {None: 200, TXT_NOT_FOUND: 404, TOKEN_MISMATCH: 409, DNS_TIMEOUT: 504}


@dataclass(frozen=True)
class TxtResult:
    error: str | None  # None = doğru token bulundu
    duration_ms: int


class DnsAuditFn(Protocol):
    """Sahiplik sorgularını denetim loguna yazan çağrılabilir (audit.AuditLog.dns)."""

    async def __call__(self, name: str, status: int, duration_ms: int) -> None: ...


async def lookup_token(dns: DnsClient, registrable: str, token: str) -> TxtResult:
    started = time.monotonic()
    try:
        records = await dns.query(record_host(registrable), "TXT")
    except DnsError:
        return TxtResult(DNS_TIMEOUT, _ms(started))
    values = [r.strip().strip('"') for r in records or []]
    ours = [v for v in values if v.startswith(VALUE_PREFIX)]
    if expected_value(token) in ours:
        return TxtResult(None, _ms(started))
    return TxtResult(TOKEN_MISMATCH if ours else TXT_NOT_FOUND, _ms(started))


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


# Kullanıcı bir şey eklemiş ama yanlış: "bulunamadı"dan önce gösterilir
_SPECIFIC = (REDIRECTED_OFFSITE, FILE_MISMATCH, META_MISMATCH, TOKEN_MISMATCH)


def _primary(errors: dict[str, str]) -> str:
    for code in _SPECIFIC:
        if code in errors.values():
            return code
    return errors.get(METHOD_DNS) or next(iter(errors.values()), TXT_NOT_FOUND)


async def verify(
    verification: OwnershipVerification,
    dns: DnsClient,
    http_get: ProofGet | None = None,
    details: dict[str, str] | None = None,
    found: dict[str, str] | None = None,
) -> str | None:
    """Bekleyen doğrulamayı kontrol eder ve kaydı günceller. Hata kodu ya da None (doğrulandı).
    `details` verilirse yöntem → hata kodu ile doldurulur (arayüz her sekmede kendi hatasını
    gösterir). `found`: değer farklıysa sitede görülen değer (yöntem → değer). `http_get` yoksa
    yalnızca DNS denenir."""
    now = utcnow()
    if verification.status == OwnershipStatus.VERIFIED:
        return None
    if verification.status == OwnershipStatus.EXPIRED or aware(verification.expires_at) < now:
        verification.status = OwnershipStatus.EXPIRED
        return EXPIRED
    errors: dict[str, str] = {}
    method: str | None = None
    if http_get is not None:
        method, errors = await check_http(http_get, verification.origin, verification.token, found)
    if method is None and dns_available(verification.origin):
        result = await lookup_token(dns, verification.registrable_domain, verification.token)
        if result.error is None:
            method = METHOD_DNS
        else:
            errors[METHOD_DNS] = result.error
    if method is None and not errors:
        errors[METHOD_FILE] = FILE_NOT_FOUND  # ortak barındırma, HTTP denenemedi
    if details is not None:
        details.update(errors)
    if method is None:
        return _primary(errors)
    verification.status = OwnershipStatus.VERIFIED
    verification.verified_at = now
    verification.method = method
    return None


def renew(verification: OwnershipVerification, verify_ttl_h: int) -> None:
    """Aynı tarayıcı aynı adres için doğrulamayı yeniden başlatınca token değişmez: kullanıcı
    dosyayı/etiketi/kaydı her denemede güncellemek zorunda kalmaz. Kayıt yeniden "bekliyor"a
    döner. Doğrulama kimliği (sır, yalnızca o tarayıcıda) şarttır; herkese açık token yetmez,
    yoksa başkası sitedeki token'la kendi kaydını doğrulatabilirdi."""
    verification.status = OwnershipStatus.PENDING
    verification.verified_at = None
    verification.method = METHOD_DNS
    verification.expires_at = utcnow() + timedelta(hours=verify_ttl_h)


def ownership_expires_at(verification: OwnershipVerification, ttl_h: int) -> datetime | None:
    if verification.status != OwnershipStatus.VERIFIED or verification.verified_at is None:
        return None
    return aware(verification.verified_at) + timedelta(hours=ttl_h)


def is_ownership_valid(verification: OwnershipVerification | None, ttl_h: int) -> bool:
    if verification is None:
        return False
    expires = ownership_expires_at(verification, ttl_h)
    return expires is not None and utcnow() < expires


async def reverify(
    verification: OwnershipVerification | None,
    dns: DnsClient,
    ttl_h: int,
    audit: DnsAuditFn | None = None,
    http_get: ProofGet | None = None,
) -> AbortReason | None:
    """Taramanın ilk adımı ve uzun taramada periyodik kontrol. None = devam edilebilir.
    Doğrulamada tutan yöntemle tekrar bakılır: dosya/etiket kaldırıldıysa tarama durur."""
    if verification is None or verification.status != OwnershipStatus.VERIFIED:
        return AbortReason.OWNERSHIP_REVOKED
    if not is_ownership_valid(verification, ttl_h):
        return AbortReason.OWNERSHIP_EXPIRED
    if verification.method in HTTP_METHODS:
        if http_get is None:
            return AbortReason.OWNERSHIP_UNCONFIRMED
        error = await CHECKS[verification.method](http_get, verification.origin, verification.token)
        if error is None:
            return None
        if error == UNREACHABLE:
            return AbortReason.OWNERSHIP_UNCONFIRMED
        return AbortReason.OWNERSHIP_REVOKED
    result = await lookup_token(dns, verification.registrable_domain, verification.token)
    if audit is not None:
        await audit(
            record_host(verification.registrable_domain),
            DNS_AUDIT_STATUS[result.error],
            result.duration_ms,
        )
    if result.error is None:
        return None
    if result.error == DNS_TIMEOUT:
        return AbortReason.OWNERSHIP_UNCONFIRMED
    return AbortReason.OWNERSHIP_REVOKED

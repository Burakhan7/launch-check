"""Faz 3 test sonuçları (docs/PHASE3-ASAMA1.md §2): her test kesin bir durumla biter.

"Bakılmadı" ile "temiz" asla karışmaz:
- `safe`: test çalıştı, açık bulunmadı.
- `vulnerable`: test çalıştı, açık kanıtlandı (bulgu var).
- `not_applicable`: ilgili teknoloji/uç yok (ör. Supabase kullanılmıyor, GraphQL ucu yok).
- `skipped`: test çalışabilirdi ama bilinçli olarak çalıştırılmadı (onay yok, backend sahipliği
  kanıtlanmadı, güvenlik gereği). Nedeni raporda görünür; kullanıcı onay vererek açabilir.
- `error`: test beklenmedik biçimde yarıda kaldı (sonuç bilinmiyor; "güvenli" sayılmaz).
"""

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class CheckStatus(StrEnum):
    SAFE = "safe"
    VULNERABLE = "vulnerable"
    NOT_APPLICABLE = "not_applicable"
    SKIPPED = "skipped"
    ERROR = "error"


class SkipReason(StrEnum):
    LEVEL_B_NOT_ALLOWED = "level_b_not_allowed"
    BAAS_WRITE_CONSENT_MISSING = "baas_write_consent_missing"
    API_WRITE_CONSENT_MISSING = "api_write_consent_missing"
    BACKEND_OWNERSHIP_MISSING = "backend_ownership_missing"  # kanıt hiç verilmedi
    BACKEND_PROOF_FAILED = "backend_proof_failed"  # kanıt tarama başında tutmadı
    BACKEND_KEY_NOT_FOUND = "backend_key_not_found"  # sitede anon/publishable anahtar bulunamadı
    CANARY_NOT_CONFIGURED = "canary_not_configured"  # SSRF kanaryası kurulmamış
    SAFETY = "safety"  # güvenlik gereği atlandı (ör. SMS OTP, emin olunamayan numara)
    SCAN_STOPPED = "scan_stopped"  # tarama durduruldu, sıra gelmedi
    # Seviye B (PHASE3-ASAMA2 §2, §7.2): hiçbiri "güvenli" gibi okunmaz
    B_SKIPPED_BY_USER = "b_skipped_by_user"  # kurulumda "giriş testlerini atla" seçildi
    SESSION_NOT_VERIFIED = "session_not_verified"  # geçerli oturum yok
    SESSION_EXPIRED = "session_expired"  # oturum tarama sırasında düştü (yeniden sorulmaz)
    TWO_SESSIONS_REQUIRED = "two_sessions_required"  # çapraz test, tek geçerli oturum


class NotApplicableReason(StrEnum):
    TECH_NOT_DETECTED = "tech_not_detected"
    APPLIES_WHEN_ERROR = "applies_when_error"
    NO_TARGET = "no_target"  # teknoloji var ama test edilecek uç bulunamadı
    # Teknoloji bu sunucuda yok ama bağlı APK kullanıyor: projesi ayrıca doğrulanınca test edilir
    TECH_IN_APP_ONLY = "tech_in_app_only"


class CheckOutcomeSignal(Exception):
    """Test çalışırken durumunu bildirir (bulgu üretmeden)."""

    status: CheckStatus

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class NotApplicable(CheckOutcomeSignal):
    status = CheckStatus.NOT_APPLICABLE


class Skipped(CheckOutcomeSignal):
    status = CheckStatus.SKIPPED


@dataclass
class CheckResult:
    pack: str
    status: CheckStatus
    reason: str | None = None
    findings: int = 0
    # Testin güvenlik gereği bilinçli olarak yapmadığı alt kısımlar (ör. "volatile_rpc")
    untested: list[str] = field(default_factory=list)
    # Seviye B (B2.6): giriş yapmış tekrar turunda bulunan, oturumsuz turda olmayan bulgu sayısı
    authed_findings: int = 0

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        return {k: v for k, v in data.items() if v not in (None, [], 0) or k == "status"}


def group_results(results: dict[str, CheckResult]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {status.value: [] for status in CheckStatus}
    for check_id, result in sorted(results.items()):
        groups[result.status.value].append(check_id)
    return groups

"""Faz 3 hataları ve tarama durma nedenleri (`scans.abort_reason`)."""

from enum import StrEnum


class AbortReason(StrEnum):
    USER_ABORT = "user_abort"
    BUDGET_EXCEEDED = "budget_exceeded"
    TARGET_UNHEALTHY = "target_unhealthy"
    OWNERSHIP_REVOKED = "ownership_revoked"
    # Tarama başında/sırasında DNS yanıt vermedi: sahiplik kanıtlanamadı, güvenli taraf durmak
    OWNERSHIP_UNCONFIRMED = "ownership_unconfirmed"
    OWNERSHIP_EXPIRED = "ownership_expired"
    TOO_MANY_ERRORS = "too_many_errors"
    TIMEOUT = "timeout"
    ERROR = "error"


class ActiveError(Exception):
    """Faz 3 altyapı hatalarının tabanı."""


class ScanAborted(ActiveError):
    """Tarama durdurulmalı. `reason` sonuç kaydına (`abort_reason`) yazılır."""

    def __init__(self, reason: AbortReason) -> None:
        super().__init__(reason.value)
        self.reason = reason


class OutOfScopeError(ActiveError):
    """Kapsam dışı bir adrese istek denendi. İstek GÖNDERİLMEDİ."""

    def __init__(self, host: str) -> None:
        super().__init__(f"kapsam dışı: {host}")
        self.host = host


class UnsafeMethodError(ActiveError):
    """GET/HEAD/OPTIONS dışı bir istek mutation guard'ı atlayarak gönderilmek istendi."""


class ActiveRequestError(ActiveError):
    """İstek yanıt alamadı (bağlantı hatası, zaman aşımı, proxy engeli). `blocked` proxy'nin
    reddetme nedenidir (ör. private_address, out_of_scope)."""

    def __init__(self, kind: str, blocked: str | None = None) -> None:
        super().__init__(kind if blocked is None else f"{kind}: {blocked}")
        self.kind = kind
        self.blocked = blocked


class MutationError(ActiveError):
    """Yazma çerçevesi kuralı ihlal edildi (sentinel yok, telafi kaydı yazılamadı...)."""

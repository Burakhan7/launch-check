"""Hedef sağlığı (§5.3): müşterinin canlı sitesini bizim yüzümüzden yormamak.

Kayan pencerede yanıt süresi ve hata izlenir:
- Ardışık 5xx / 429 / bağlantı hatası, eşiğin yarısına ulaşınca → geri çekil (hız yarıya iner).
- Son yanıtların ortanca süresi, ilk yanıtların ortancasının `latency_factor` katını aşarsa → geri
  çekil.
- Ardışık hata eşiğe ulaşırsa → dur (`target_unhealthy`). Geri çekilme, art arda her istekte değil,
  aralarında en az `window` istek olacak şekilde uygulanır.
"""

import statistics
from collections import deque
from dataclasses import dataclass, field
from enum import StrEnum

BASELINE_SAMPLES = 5
RECENT_SAMPLES = 5
TOO_MANY_REQUESTS = 429
SERVER_ERROR = 500


class HealthAction(StrEnum):
    OK = "ok"
    BACKOFF = "backoff"
    STOP = "stop"


@dataclass
class TargetHealth:
    streak_limit: int
    latency_factor: float
    window: int = 10
    streak: int = 0
    backoffs: int = 0
    _baseline: list[float] = field(default_factory=list)
    _recent: deque[float] = field(default_factory=lambda: deque(maxlen=RECENT_SAMPLES))
    _since_backoff: int = 10**9

    @staticmethod
    def is_failure(status: int | None) -> bool:
        return status is None or status == TOO_MANY_REQUESTS or status >= SERVER_ERROR

    def record(self, status: int | None, latency_s: float) -> HealthAction:
        """`status=None`: yanıt yok (bağlantı hatası, zaman aşımı)."""
        self._since_backoff += 1
        if self.is_failure(status):
            self.streak += 1
        else:
            self.streak = 0
            if len(self._baseline) < BASELINE_SAMPLES:
                self._baseline.append(latency_s)
            self._recent.append(latency_s)
        if self.streak >= self.streak_limit:
            return HealthAction.STOP
        if self._since_backoff < self.window:
            return HealthAction.OK
        if self.streak >= max(1, (self.streak_limit + 1) // 2) or self._slow():
            self._since_backoff = 0
            self.backoffs += 1
            return HealthAction.BACKOFF
        return HealthAction.OK

    def _slow(self) -> bool:
        if len(self._baseline) < BASELINE_SAMPLES or len(self._recent) < RECENT_SAMPLES:
            return False
        baseline = max(statistics.median(self._baseline), 0.05)
        return statistics.median(self._recent) > baseline * self.latency_factor

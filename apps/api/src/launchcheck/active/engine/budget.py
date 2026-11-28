"""Tarama başına bütçe (§5.2): toplam istek, toplam süre, hedeften okunan toplam bayt.

Aşılırsa `ScanAborted(budget_exceeded)`; o ana kadarki bulgular kısmi sonuç olarak raporlanır.
Temizlik istekleri (mutation/cleanup) bütçeye takılmaz: telafi her durumda çalışmalı.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from launchcheck.active.errors import AbortReason, ScanAborted


@dataclass
class Budget:
    max_requests: int
    max_bytes: int
    timeout_s: float
    clock: Callable[[], float] = time.monotonic
    requests: int = 0
    bytes: int = 0
    started: float = field(default=0.0)

    def __post_init__(self) -> None:
        self.started = self.clock()

    @property
    def deadline(self) -> float:
        return self.started + self.timeout_s

    def remaining_s(self) -> float:
        return max(0.0, self.deadline - self.clock())

    def remaining_bytes(self) -> int:
        return max(0, self.max_bytes - self.bytes)

    def reserve_request(self) -> None:
        """İstek göndermeden ÖNCE çağrılır; bütçe yoksa istek hiç gitmez."""
        if self.requests >= self.max_requests or self.bytes >= self.max_bytes:
            raise ScanAborted(AbortReason.BUDGET_EXCEEDED)
        if self.clock() >= self.deadline:
            raise ScanAborted(AbortReason.TIMEOUT)
        self.requests += 1

    def add_bytes(self, count: int) -> None:
        self.bytes += count

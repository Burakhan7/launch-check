"""Faz 3 skoru (docs/PHASE3-ASAMA1.md §12).

Faz 3 bulguları kanıtlanmış, sömürülebilir açıklardır; raporun başlığı puan değil SAYIDIR ("3
kritik, sömürülebilir açık"). Skor yalnızca yeniden tarama farkı içindir: 100'den bulgu başına ceza
düşülür (`LC_PHASE3_SCORE_PENALTIES`), en az bir critical varsa skor en fazla
`LC_PHASE3_SCORE_CRITICAL_CAP`. Faz 1/2 skoruyla harmanlanmaz: Faz 3 taraması kendi satırında, kendi
skoruyla durur.
"""

from collections import Counter
from collections.abc import Iterable
from typing import Any

from launchcheck.checks.base import Severity

ORDER = [s.value for s in Severity]


def summarize(
    severities: Iterable[Severity], penalties: dict[str, int], critical_cap: int
) -> dict[str, Any]:
    counts = Counter(s.value for s in severities)
    score = 100 - sum(penalties.get(sev, 0) * n for sev, n in counts.items())
    score = max(0, score)
    if counts.get(Severity.CRITICAL.value):
        score = min(score, critical_cap)
    return {
        "findings": sum(counts.values()),
        "by_severity": {sev: counts.get(sev, 0) for sev in ORDER},
        "score": score,
    }

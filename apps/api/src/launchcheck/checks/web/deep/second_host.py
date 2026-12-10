"""Platformun ikinci adresi (İş 3). Check şeritte çalışmaz: sinyaller tarama bitince birleşir.

Bulgu `finalize` içinde üretilir. Bu sınıf metni ve önemini taşır; `run` boş döner çünkü
render ve crt.sh şeritleri paralel biter, ikisi birden burada hazır değildir.
"""

from typing import Any, ClassVar

from launchcheck.checks.base import (
    Category,
    Check,
    Finding,
    FragmentFn,
    ScanContext,
    Severity,
    TargetType,
)
from launchcheck.checks.registry import register


@register
class SecondHost(Check):
    id: ClassVar[str] = "web.infra.second_host"
    target: ClassVar[TargetType] = TargetType.WEB
    phase: ClassVar[int] = 2
    category: ClassVar[Category] = Category.SECURITY
    default_severity: ClassVar[Severity] = Severity.MEDIUM
    module: ClassVar[str | None] = None

    async def run(self, ctx: ScanContext) -> list[Finding]:
        del ctx
        return []

    def text_params(self, evidence: dict[str, Any], fragment: FragmentFn) -> dict[str, str]:
        alive = evidence.get("alive") is True
        return {
            "site": str(evidence.get("site") or ""),
            "host": str(evidence.get("host") or ""),
            "alive_clause": fragment("alive" if alive else "unseen"),
        }

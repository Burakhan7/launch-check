"""Kuru mod (§6.1): hiçbir şey yazılmaz, yapılacak yazmaların planı çıkar."""

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class PlannedWrite:
    label: str  # ör. "supabase.insert" (Aşama 1)
    method: str
    target_ref: str  # maskeli URL şablonu


class DryRunPlan:
    def __init__(self) -> None:
        self.writes: list[PlannedWrite] = []

    def add(self, write: PlannedWrite) -> None:
        self.writes.append(write)

    def to_json(self) -> list[dict[str, Any]]:
        return [asdict(w) for w in self.writes]

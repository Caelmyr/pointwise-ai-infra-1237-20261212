"""Public moments contracts."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class MomentSummary:
    evaporator_id: str
    phase: str
    count: int
    mean_mm: Decimal | None
    deviation_mm: Decimal | None
    minimum_mm: Decimal | None
    maximum_mm: Decimal | None
    stable: bool
    reason: str

    def as_dict(self) -> dict[str, Any]:
        def text(value: Decimal | None) -> str | None:
            return None if value is None else str(value)

        return {
            "evaporator_id": self.evaporator_id,
            "phase": self.phase,
            "count": self.count,
            "mean_mm": text(self.mean_mm),
            "deviation_mm": text(self.deviation_mm),
            "minimum_mm": text(self.minimum_mm),
            "maximum_mm": text(self.maximum_mm),
            "stable": self.stable,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class MomentsResult:
    summaries: tuple[MomentSummary, ...]
    digest: str

    def find(self, evaporator_id: str, phase: str) -> MomentSummary | None:
        for item in self.summaries:
            if item.evaporator_id == evaporator_id and item.phase == phase:
                return item
        return None


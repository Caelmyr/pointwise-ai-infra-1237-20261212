"""Public paired-reference contracts."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class BridgeEstimate:
    evaporator_id: str
    zone_id: str
    circuit_id: str
    sensor_id: str
    sensor_generation: int
    complete: bool
    baseline_reference_mm: Decimal | None
    current_reference_mm: Decimal | None
    baseline_offset_mm: Decimal | None
    current_offset_mm: Decimal | None
    drift_delta_mm: Decimal | None
    corrected_growth_mm: Decimal | None
    pair_count: int
    reason: str

    def as_dict(self) -> dict[str, Any]:
        def text(value: Decimal | None) -> str | None:
            return None if value is None else str(value)

        return {
            "evaporator_id": self.evaporator_id,
            "zone_id": self.zone_id,
            "circuit_id": self.circuit_id,
            "sensor_id": self.sensor_id,
            "sensor_generation": self.sensor_generation,
            "complete": self.complete,
            "baseline_reference_mm": text(self.baseline_reference_mm),
            "current_reference_mm": text(self.current_reference_mm),
            "baseline_offset_mm": text(self.baseline_offset_mm),
            "current_offset_mm": text(self.current_offset_mm),
            "drift_delta_mm": text(self.drift_delta_mm),
            "corrected_growth_mm": text(self.corrected_growth_mm),
            "pair_count": self.pair_count,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class BridgeResult:
    estimates: tuple[BridgeEstimate, ...]
    digest: str

    def complete(self) -> tuple[BridgeEstimate, ...]:
        return tuple(item for item in self.estimates if item.complete)

    def waiting(self) -> tuple[BridgeEstimate, ...]:
        return tuple(item for item in self.estimates if not item.complete)


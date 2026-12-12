"""Public drift diagnosis contracts."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class DiagnosisLimits:
    growth_mm: Decimal = Decimal("2.25")
    sensor_drift_mm: Decimal = Decimal("1.50")

    def __post_init__(self) -> None:
        if self.growth_mm <= 0 or self.sensor_drift_mm <= 0:
            raise ValueError("diagnosis limits must be positive")


@dataclass(frozen=True, slots=True)
class DiagnosisRow:
    evaporator_id: str
    zone_id: str
    circuit_id: str
    observed_change_mm: Decimal | None
    corrected_growth_mm: Decimal | None
    sensor_drift_mm: Decimal | None
    classification: str
    candidate: bool
    evidence_state: str
    evidence_generation: int

    def as_dict(self) -> dict[str, Any]:
        def text(value: Decimal | None) -> str | None:
            return None if value is None else str(value)

        return {
            "evaporator_id": self.evaporator_id,
            "zone_id": self.zone_id,
            "circuit_id": self.circuit_id,
            "observed_change_mm": text(self.observed_change_mm),
            "corrected_growth_mm": text(self.corrected_growth_mm),
            "sensor_drift_mm": text(self.sensor_drift_mm),
            "classification": self.classification,
            "candidate": self.candidate,
            "evidence_state": self.evidence_state,
            "evidence_generation": self.evidence_generation,
        }


@dataclass(frozen=True, slots=True)
class DiagnosisReport:
    version: int
    intake_digest: str
    bridge_digest: str
    moments_digest: str
    limits: DiagnosisLimits
    rows: tuple[DiagnosisRow, ...]
    digest: str
    created_at: str

    @property
    def candidates(self) -> tuple[DiagnosisRow, ...]:
        ranked = sorted(
            (row for row in self.rows if row.candidate),
            key=lambda row: (-(row.corrected_growth_mm or Decimal("0")), row.evaporator_id),
        )
        return tuple(ranked)

    @property
    def candidate_ids(self) -> tuple[str, ...]:
        return tuple(row.evaporator_id for row in self.candidates)

    @property
    def waiting(self) -> tuple[DiagnosisRow, ...]:
        return tuple(row for row in self.rows if row.evidence_state != "complete")

    def find(self, evaporator_id: str) -> DiagnosisRow | None:
        for row in self.rows:
            if row.evaporator_id == evaporator_id:
                return row
        return None

    def canonical(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "intake_digest": self.intake_digest,
            "bridge_digest": self.bridge_digest,
            "moments_digest": self.moments_digest,
            "limits": {
                "growth_mm": str(self.limits.growth_mm),
                "sensor_drift_mm": str(self.limits.sensor_drift_mm),
            },
            "rows": [row.as_dict() for row in self.rows],
            "candidates": list(self.candidate_ids),
            "waiting": [row.evaporator_id for row in self.waiting],
        }


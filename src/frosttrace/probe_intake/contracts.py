"""Public contracts for frost probe intake."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


MISSING_REFERENCE = frozenset({"", "-", "na", "n/a", "null", "none", "未知", "缺测"})
VALID_PHASES = frozenset({"baseline", "current", "post_defrost"})


@dataclass(frozen=True, slots=True)
class ProbeReading:
    reading_id: str
    evaporator_id: str
    zone_id: str
    circuit_id: str
    sensor_id: str
    sensor_generation: int
    phase: str
    observed_mm: Decimal
    reference_mm: Decimal | None
    observed_at: str
    revision: int
    source: str

    @property
    def business_key(self) -> tuple[str, str, str, int, str]:
        return (
            self.reading_id,
            self.evaporator_id,
            self.phase,
            self.sensor_generation,
            self.sensor_id,
        )

    def canonical(self) -> dict[str, Any]:
        return {
            "reading_id": self.reading_id,
            "evaporator_id": self.evaporator_id,
            "zone_id": self.zone_id,
            "circuit_id": self.circuit_id,
            "sensor_id": self.sensor_id,
            "sensor_generation": self.sensor_generation,
            "phase": self.phase,
            "observed_mm": str(self.observed_mm),
            "reference_mm": None if self.reference_mm is None else str(self.reference_mm),
            "observed_at": self.observed_at,
            "revision": self.revision,
            "source": self.source,
        }


@dataclass(frozen=True, slots=True)
class IntakeIssue:
    reading_id: str
    code: str
    detail: str

    def as_dict(self) -> dict[str, str]:
        return {"reading_id": self.reading_id, "code": self.code, "detail": self.detail}


@dataclass(frozen=True, slots=True)
class IntakeResult:
    readings: tuple[ProbeReading, ...]
    issues: tuple[IntakeIssue, ...]
    received: int
    digest: str

    @property
    def accepted(self) -> int:
        return len(self.readings)

    @property
    def invalid(self) -> int:
        return len(self.issues)

    def by_evaporator(self) -> dict[str, tuple[ProbeReading, ...]]:
        grouped: dict[str, list[ProbeReading]] = {}
        for reading in self.readings:
            grouped.setdefault(reading.evaporator_id, []).append(reading)
        return {key: tuple(rows) for key, rows in sorted(grouped.items())}


class IntakeConflict(ValueError):
    """Raised when the same probe revision carries different content."""


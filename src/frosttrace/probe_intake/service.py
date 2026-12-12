"""Intake service facade."""

from __future__ import annotations

from typing import Any, Mapping

from .contracts import IntakeResult
from .intake import normalize


class IntakeService:
    def ingest(self, payload: Mapping[str, Any]) -> IntakeResult:
        readings = payload.get("readings")
        if not isinstance(readings, list):
            raise ValueError("readings must be a list")
        return normalize(row for row in readings if isinstance(row, Mapping))

    def summary(self, result: IntakeResult) -> dict[str, Any]:
        return {
            "received": result.received,
            "accepted": result.accepted,
            "invalid": result.invalid,
            "digest": result.digest,
            "evaporators": sorted(result.by_evaporator()),
        }


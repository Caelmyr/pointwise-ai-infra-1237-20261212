"""Moments service facade."""

from __future__ import annotations

from typing import Any

from frosttrace.probe_intake import IntakeResult

from .contracts import MomentsResult
from .moments import center_shift, spread_ratio, summarize


class MomentsService:
    def summarize(self, intake: IntakeResult) -> MomentsResult:
        return summarize(intake.readings)

    def compare(
        self, result: MomentsResult, evaporator_id: str
    ) -> dict[str, Any]:
        baseline = result.find(evaporator_id, "baseline")
        current = result.find(evaporator_id, "current")
        if baseline is None or current is None:
            return {
                "evaporator_id": evaporator_id,
                "available": False,
                "reason": "missing_phase",
            }
        shift = center_shift(baseline, current)
        ratio = spread_ratio(baseline, current)
        return {
            "evaporator_id": evaporator_id,
            "available": shift is not None,
            "center_shift_mm": None if shift is None else str(shift),
            "spread_ratio": None if ratio is None else str(ratio),
            "baseline": baseline.as_dict(),
            "current": current.as_dict(),
        }


"""Paired bridge service facade."""

from __future__ import annotations

from typing import Any, Mapping

from frosttrace.probe_intake import IntakeResult

from .bridge import build_bridges
from .contracts import BridgeResult


class BridgeService:
    def calibrate(self, intake: IntakeResult) -> BridgeResult:
        return build_bridges(intake.readings)

    def summary(self, result: BridgeResult) -> dict[str, Any]:
        return {
            "complete": len(result.complete()),
            "waiting": len(result.waiting()),
            "digest": result.digest,
            "estimates": [item.as_dict() for item in result.estimates],
        }

    def require_pair(
        self, result: BridgeResult, evaporator_id: str
    ) -> Mapping[str, Any]:
        for item in result.estimates:
            if item.evaporator_id == evaporator_id and item.complete:
                return item.as_dict()
        raise ValueError(f"paired evidence unavailable for {evaporator_id}")


"""Public release desk contracts."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class ReleaseAssessment:
    task_id: str
    policy: str
    required_ids: tuple[str, ...]
    accepted_ids: tuple[str, ...]
    outstanding_ids: tuple[str, ...]
    can_issue_release: bool
    state: str
    reason: str
    after_limit_mm: Decimal
    held_circuit_ids: tuple[str, ...] = ()
    held_zone_ids: tuple[str, ...] = ()
    local_results: tuple[dict[str, Any], ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "policy": self.policy,
            "required_ids": list(self.required_ids),
            "accepted_ids": list(self.accepted_ids),
            "outstanding_ids": list(self.outstanding_ids),
            "can_issue_release": self.can_issue_release,
            "state": self.state,
            "reason": self.reason,
            "after_limit_mm": str(self.after_limit_mm),
            "held_circuit_ids": list(self.held_circuit_ids),
            "held_zone_ids": list(self.held_zone_ids),
            "local_results": [dict(item) for item in self.local_results],
        }


@dataclass(frozen=True, slots=True)
class ReleaseCertificate:
    certificate_id: str
    task_id: str
    policy: str
    circuit_ids: tuple[str, ...]
    evaporator_ids: tuple[str, ...]
    zone_ids: tuple[str, ...]
    released_at: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "certificate_id": self.certificate_id,
            "task_id": self.task_id,
            "policy": self.policy,
            "circuit_ids": list(self.circuit_ids),
            "evaporator_ids": list(self.evaporator_ids),
            "zone_ids": list(self.zone_ids),
            "released_at": self.released_at,
        }


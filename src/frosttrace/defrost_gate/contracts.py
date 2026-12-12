"""Public defrost gate contracts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class PolicyPreview:
    policy: str
    report_version: int
    report_digest: str
    evaporator_ids: tuple[str, ...]
    circuits: tuple[str, ...]
    slots: int
    watch_ids: tuple[str, ...]
    allowed: bool
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "policy": self.policy,
            "report_version": self.report_version,
            "report_digest": self.report_digest,
            "evaporator_ids": list(self.evaporator_ids),
            "circuits": list(self.circuits),
            "slots": self.slots,
            "watch_ids": list(self.watch_ids),
            "allowed": self.allowed,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class GateAssessment:
    report_version: int
    report_digest: str
    capacity: int
    candidate_ids: tuple[str, ...]
    affected_circuits: tuple[str, ...]
    circuit_members: tuple[tuple[str, tuple[str, ...]], ...]
    waiting_ids: tuple[str, ...]
    previews: tuple[PolicyPreview, ...]
    automatic_policy: str | None

    def preview(self, policy: str) -> PolicyPreview:
        for item in self.previews:
            if item.policy == policy:
                return item
        raise ValueError(f"unsupported policy: {policy}")

    def as_dict(self) -> dict[str, Any]:
        return {
            "report_version": self.report_version,
            "report_digest": self.report_digest,
            "capacity": self.capacity,
            "candidate_ids": list(self.candidate_ids),
            "affected_circuits": list(self.affected_circuits),
            "circuit_members": [
                {"circuit_id": circuit, "evaporator_ids": list(members)}
                for circuit, members in self.circuit_members
            ],
            "waiting_ids": list(self.waiting_ids),
            "automatic_policy": self.automatic_policy,
            "previews": [item.as_dict() for item in self.previews],
        }


class PolicyNotConfigured(RuntimeError):
    """The site has not selected a fixed automatic release policy."""


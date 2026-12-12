"""Public permit ledger contracts."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class DeferredDevice:
    """An evaporator intentionally kept out of an issued task, with its reason."""

    evaporator_id: str
    zone_id: str
    circuit_id: str
    reason: str
    detail: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "evaporator_id": self.evaporator_id,
            "zone_id": self.zone_id,
            "circuit_id": self.circuit_id,
            "reason": self.reason,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class TaskDraft:
    task_id: str
    report_version: int
    report_digest: str
    policy: str
    circuit_ids: tuple[str, ...]
    evaporator_ids: tuple[str, ...]
    zone_ids: tuple[str, ...]
    slots: int
    deferred: tuple[DeferredDevice, ...] = ()

    def __post_init__(self) -> None:
        if self.report_version <= 0:
            raise ValueError("report version must be positive")
        if self.policy not in {"coil", "circuit_pair"}:
            raise ValueError("unsupported policy")
        if not self.evaporator_ids:
            raise ValueError("task must include evaporators")
        if self.slots <= 0:
            raise ValueError("task must occupy at least one slot")
        deferred_ids = {item.evaporator_id for item in self.deferred}
        overlap = deferred_ids.intersection(self.evaporator_ids)
        if overlap:
            raise ValueError(f"deferred device is also tasked: {sorted(overlap)}")


@dataclass(frozen=True, slots=True)
class ClaimReceipt:
    task_id: str
    claim_id: str
    claimed_at: str
    replayed: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "claim_id": self.claim_id,
            "claimed_at": self.claimed_at,
            "replayed": self.replayed,
        }


@dataclass(frozen=True, slots=True)
class AfterCheck:
    task_id: str
    evaporator_id: str
    observed_mm: Decimal
    reference_mm: Decimal | None
    evidence_id: str
    accepted: bool
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "evaporator_id": self.evaporator_id,
            "observed_mm": str(self.observed_mm),
            "reference_mm": None if self.reference_mm is None else str(self.reference_mm),
            "evidence_id": self.evidence_id,
            "accepted": self.accepted,
            "reason": self.reason,
        }


class LedgerConflict(RuntimeError):
    """A persistent task or claim conflicts with an existing record."""


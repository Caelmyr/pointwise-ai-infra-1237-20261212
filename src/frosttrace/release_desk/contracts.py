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
        }


class ReleasePolicyRequired(RuntimeError):
    """The persistent release action is not configured in the baseline."""


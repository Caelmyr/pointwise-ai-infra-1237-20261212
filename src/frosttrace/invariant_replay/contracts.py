"""Public replay contracts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ReplaySignature:
    intake_digest: str
    bridge_digest: str
    moments_digest: str
    report_digest: str
    candidate_ids: tuple[str, ...]
    rows: tuple[tuple[str, str, str], ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "intake_digest": self.intake_digest,
            "bridge_digest": self.bridge_digest,
            "moments_digest": self.moments_digest,
            "report_digest": self.report_digest,
            "candidate_ids": list(self.candidate_ids),
            "rows": [list(row) for row in self.rows],
        }


@dataclass(frozen=True, slots=True)
class FuzzResult:
    passed: bool
    trials: int
    partitions: int
    baseline: ReplaySignature
    failures: tuple[int, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "trials": self.trials,
            "partitions": self.partitions,
            "baseline": self.baseline.as_dict(),
            "failures": list(self.failures),
        }


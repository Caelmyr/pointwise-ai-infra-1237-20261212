"""Evaluate defrost after-checks and determine release readiness."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

from .contracts import ReleaseAssessment


def _decimal(value: object, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{field} must be decimal") from exc
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


def validate_after_check(
    task: Mapping[str, Any],
    *,
    evaporator_id: str,
    observed_mm: object,
    reference_mm: object | None,
    evidence_id: str,
    limit_mm: Decimal = Decimal("0.50"),
) -> tuple[Decimal, Decimal | None]:
    if evaporator_id not in task["evaporator_ids"]:
        raise ValueError("after-check evaporator is outside the task")
    if not evidence_id.strip():
        raise ValueError("evidence id is required")
    observed = _decimal(observed_mm, "observed_mm")
    reference = None if reference_mm is None else _decimal(reference_mm, "reference_mm")
    if observed < Decimal("0") or (reference is not None and reference < Decimal("0")):
        raise ValueError("frost thickness cannot be negative")
    if observed > limit_mm:
        raise ValueError("post-defrost observation is above the release limit")
    if reference is not None and abs(observed - reference) > limit_mm:
        raise ValueError("post-defrost shop and reference readings disagree")
    return observed, reference


def accepted_by_evaporator(task: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    accepted: dict[str, dict[str, Any]] = {}
    for check in task.get("after_checks", []):
        if not check.get("accepted"):
            continue
        prior = accepted.get(check["evaporator_id"])
        if prior is None or check["evidence_id"] > prior["evidence_id"]:
            accepted[check["evaporator_id"]] = check
    return accepted


def assess_release(
    task: Mapping[str, Any],
    *,
    limit_mm: Decimal = Decimal("0.50"),
) -> ReleaseAssessment:
    required = tuple(sorted(task["evaporator_ids"]))
    accepted = accepted_by_evaporator(task)
    accepted_ids = tuple(item for item in required if item in accepted)
    outstanding = tuple(item for item in required if item not in accepted)
    if task.get("release") is not None:
        return ReleaseAssessment(
            task["task_id"],
            task["policy"],
            required,
            accepted_ids,
            (),
            False,
            "released",
            "release already recorded",
            limit_mm,
        )
    if not accepted_ids:
        state = "awaiting_after_check"
        reason = "no accepted after-check"
    elif outstanding:
        state = "held_after_defrost"
        reason = "task members still lack accepted after-checks"
    else:
        state = "ready_to_release"
        reason = "all task after-checks accepted"
    return ReleaseAssessment(
        task["task_id"],
        task["policy"],
        required,
        accepted_ids,
        outstanding,
        not outstanding,
        state,
        reason,
        limit_mm,
    )


def release_zones(task: Mapping[str, Any], assessment: ReleaseAssessment) -> tuple[str, ...]:
    if not assessment.can_issue_release:
        raise ValueError("release cannot be issued while after-checks are incomplete")
    zones = tuple(sorted(set(task["zone_ids"])))
    if not zones:
        raise ValueError("task has no release zones")
    return zones


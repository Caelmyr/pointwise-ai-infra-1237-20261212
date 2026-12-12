"""Release desk facade."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from frosttrace.permit_ledger import AfterCheck, PermitLedgerService

from .contracts import ReleaseAssessment, ReleasePolicyRequired
from .desk import assess_release, release_zones, validate_after_check


class ReleaseDeskService:
    def __init__(self, ledger: PermitLedgerService) -> None:
        self.ledger = ledger

    def confirm_after_defrost(
        self,
        task_id: str,
        *,
        evaporator_id: str,
        observed_mm: object,
        reference_mm: object | None,
        evidence_id: str,
        limit_mm: Decimal = Decimal("0.50"),
    ) -> dict[str, Any]:
        task = self.ledger.task(task_id)
        observed, reference = validate_after_check(
            task,
            evaporator_id=evaporator_id,
            observed_mm=observed_mm,
            reference_mm=reference_mm,
            evidence_id=evidence_id,
            limit_mm=limit_mm,
        )
        check = AfterCheck(
            task_id,
            evaporator_id,
            observed,
            reference,
            evidence_id,
            True,
            "within_after_defrost_limit",
        )
        return self.ledger.after_check(check)

    def inspect(
        self,
        task_id: str,
        *,
        limit_mm: Decimal = Decimal("0.50"),
    ) -> ReleaseAssessment:
        return assess_release(self.ledger.task(task_id), limit_mm=limit_mm)

    def release(self, task_id: str) -> dict[str, Any]:
        assessment = self.inspect(task_id)
        release_zones(self.ledger.task(task_id), assessment)
        raise ReleasePolicyRequired(
            "automatic zone release has not been configured for the selected site policy"
        )

    def pending(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for task in self.ledger.pending():
            rows.append(
                {
                    "task_id": task["task_id"],
                    "assessment": self.inspect(task["task_id"]).as_dict(),
                }
            )
        return rows


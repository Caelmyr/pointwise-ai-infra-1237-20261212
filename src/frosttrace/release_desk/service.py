"""Release desk facade."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from frosttrace.permit_ledger import AfterCheck, PermitLedgerService

from .contracts import ReleaseAssessment, ReleaseCertificate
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
        """Issue the persistent cold-room release certificate when ready.

        Replaying the release after it has been issued returns the same
        certificate. A task whose members are still outstanding stays held.
        """
        task = self.ledger.task(task_id)
        if task.get("release") is not None:
            record = task["release"]
            certificate = ReleaseCertificate(
                certificate_id=record["certificate_id"],
                task_id=task_id,
                policy=record["policy"],
                circuit_ids=tuple(record["circuit_ids"]),
                evaporator_ids=tuple(record["evaporator_ids"]),
                zone_ids=tuple(record["zone_ids"]),
                released_at=record["released_at"],
            )
            return {
                "certificate": certificate.as_dict(),
                "assessment": self.inspect(task_id).as_dict(),
                "task": task,
            }
        assessment = self.inspect(task_id)
        zones = release_zones(task, assessment)
        certificate_id = f"release-{task_id}"
        stored = self.ledger.record_certificate(
            task_id,
            certificate_id=certificate_id,
            policy=task["policy"],
            circuit_ids=tuple(task["circuit_ids"]),
            evaporator_ids=tuple(task["evaporator_ids"]),
            zone_ids=zones,
        )
        record = stored["release"]
        certificate = ReleaseCertificate(
            certificate_id=record["certificate_id"],
            task_id=task_id,
            policy=record["policy"],
            circuit_ids=tuple(record["circuit_ids"]),
            evaporator_ids=tuple(record["evaporator_ids"]),
            zone_ids=tuple(record["zone_ids"]),
            released_at=record["released_at"],
        )
        return {
            "certificate": certificate.as_dict(),
            "assessment": self.inspect(task_id).as_dict(),
            "task": stored,
        }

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


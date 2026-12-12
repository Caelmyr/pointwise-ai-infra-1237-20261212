"""Application composition for the frost diagnostic workbench."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping

from frosttrace.defrost_gate import AUTOMATIC_POLICY, DefrostGateService
from frosttrace.drift_diagnosis import (
    DiagnosisLimits,
    DiagnosisReport,
    DiagnosisRow,
    DiagnosisService,
)
from frosttrace.frost_moments import MomentsService
from frosttrace.invariant_replay import replay_rows
from frosttrace.paired_bridge import BridgeService
from frosttrace.permit_ledger import (
    DeferredDevice,
    PermitLedgerService,
    PermitStore,
    TaskDraft,
)
from frosttrace.probe_intake import IntakeResult, IntakeService
from frosttrace.release_desk import ReleaseDeskService


def sample_payload() -> dict[str, Any]:
    return {"readings": [dict(row) for row in replay_rows()]}


def report_from_canonical(payload: Mapping[str, Any]) -> DiagnosisReport:
    rows = tuple(
        DiagnosisRow(
            evaporator_id=item["evaporator_id"],
            zone_id=item["zone_id"],
            circuit_id=item["circuit_id"],
            observed_change_mm=(
                None
                if item["observed_change_mm"] is None
                else Decimal(item["observed_change_mm"])
            ),
            corrected_growth_mm=(
                None
                if item["corrected_growth_mm"] is None
                else Decimal(item["corrected_growth_mm"])
            ),
            sensor_drift_mm=(
                None
                if item["sensor_drift_mm"] is None
                else Decimal(item["sensor_drift_mm"])
            ),
            classification=item["classification"],
            candidate=bool(item["candidate"]),
            evidence_state=item["evidence_state"],
            evidence_generation=int(item["evidence_generation"]),
        )
        for item in payload["rows"]
    )
    limits = DiagnosisLimits(
        Decimal(payload["limits"]["growth_mm"]),
        Decimal(payload["limits"]["sensor_drift_mm"]),
    )
    return DiagnosisReport(
        version=int(payload["version"]),
        intake_digest=payload["intake_digest"],
        bridge_digest=payload["bridge_digest"],
        moments_digest=payload["moments_digest"],
        limits=limits,
        rows=rows,
        digest=payload["digest"],
        created_at=payload["created_at"],
    )


class FrosttraceApp:
    def __init__(self, database: str | Path) -> None:
        self.store = PermitStore(database)
        self.intake = IntakeService()
        self.bridges = BridgeService()
        self.moments = MomentsService()
        self.diagnosis = DiagnosisService()
        self.gates = DefrostGateService()
        self.ledger = PermitLedgerService(self.store)
        self.desk = ReleaseDeskService(self.ledger)

    def close(self) -> None:
        self.store.close()

    def analyze(
        self,
        payload: Mapping[str, Any],
        *,
        version: int,
    ) -> tuple[IntakeResult, DiagnosisReport, dict[str, Any]]:
        intake = self.intake.ingest(payload)
        bridges = self.bridges.calibrate(intake)
        moments = self.moments.summarize(intake)
        report = self.diagnosis.evaluate(intake, bridges, moments, version=version)
        self.ledger.save_report(report)
        assessment = self.gates.inspect(
            report, capacity=2, automatic_policy=AUTOMATIC_POLICY
        )
        return intake, report, self.gates.summary(assessment)

    def diagnose(
        self,
        payload: Mapping[str, Any],
        *,
        version: int,
    ) -> dict[str, Any]:
        intake, report, assessment = self.analyze(payload, version=version)
        report_payload = report.canonical()
        report_payload["digest"] = report.digest
        return {
            "intake": self.intake.summary(intake),
            "report": report_payload,
            "assessment": assessment,
        }

    def preview_policy(
        self,
        *,
        report_version: int,
        policy: str,
        capacity: int = 2,
    ) -> dict[str, Any]:
        """Return a policy preview without persisting any task."""
        report = report_from_canonical(self.ledger.report(report_version))
        assessment = self.gates.inspect(
            report, capacity=capacity, automatic_policy=AUTOMATIC_POLICY
        )
        return assessment.preview(policy).as_dict()

    @staticmethod
    def _defer_reason(row: DiagnosisRow) -> tuple[str, str]:
        if row.evidence_state != "complete":
            return (
                "waiting_evidence",
                f"{row.evidence_state}: evidence cannot support a task yet",
            )
        if row.candidate:
            return ("not_selected", "candidate outside this policy wave")
        return (
            "under_watch",
            f"corrected frost {row.corrected_growth_mm} mm stays under the 2.25 mm threshold",
        )

    def _deferred_devices(
        self,
        report: DiagnosisReport,
        selected: tuple[str, ...],
    ) -> tuple[DeferredDevice, ...]:
        chosen = frozenset(selected)
        deferred: list[DeferredDevice] = []
        for row in report.rows:
            if row.evaporator_id in chosen:
                continue
            reason, detail = self._defer_reason(row)
            deferred.append(
                DeferredDevice(
                    evaporator_id=row.evaporator_id,
                    zone_id=row.zone_id,
                    circuit_id=row.circuit_id,
                    reason=reason,
                    detail=detail,
                )
            )
        return tuple(deferred)

    def issue_task(
        self,
        *,
        report_version: int,
        policy: str | None = None,
        capacity: int = 2,
        task_id: str | None = None,
    ) -> dict[str, Any]:
        """Issue a real, persistent task.

        Without an explicit policy the site's fixed automatic policy
        (``circuit_pair``) forms the task from the normal entry. Explicit
        policies remain accepted for operator-driven waves, while previews
        stay available through :meth:`preview_policy`.
        """
        chosen_policy = policy or AUTOMATIC_POLICY
        report = report_from_canonical(self.ledger.report(report_version))
        assessment = self.gates.inspect(
            report, capacity=capacity, automatic_policy=AUTOMATIC_POLICY
        )
        preview = assessment.preview(chosen_policy)
        if not preview.allowed:
            raise ValueError(f"cannot issue selected policy: {preview.reason}")
        zones = tuple(
            sorted(
                {
                    report.find(evaporator_id).zone_id
                    for evaporator_id in preview.evaporator_ids
                    if report.find(evaporator_id) is not None
                }
            )
        )
        chosen_id = task_id or (
            f"defrost-v{report.version}-{chosen_policy}-"
            + "-".join(preview.evaporator_ids)
        )
        draft = TaskDraft(
            task_id=chosen_id,
            report_version=report.version,
            report_digest=report.digest,
            policy=chosen_policy,
            circuit_ids=preview.circuits,
            evaporator_ids=preview.evaporator_ids,
            zone_ids=zones,
            slots=preview.slots,
            deferred=self._deferred_devices(report, preview.evaporator_ids),
        )
        return self.ledger.issue(draft)

    def claim(self, task_id: str, claim_id: str) -> dict[str, Any]:
        return self.ledger.claim(task_id, claim_id).as_dict()

    def task(self, task_id: str) -> dict[str, Any]:
        return self.ledger.task(task_id)

    def tasks(self) -> list[dict[str, Any]]:
        return [self.ledger.task(item["task_id"]) for item in self.ledger.pending()]

    def after_check(
        self,
        task_id: str,
        *,
        evaporator_id: str,
        observed_mm: object,
        reference_mm: object | None,
        evidence_id: str,
    ) -> dict[str, Any]:
        result = self.desk.confirm_after_defrost(
            task_id,
            evaporator_id=evaporator_id,
            observed_mm=observed_mm,
            reference_mm=reference_mm,
            evidence_id=evidence_id,
        )
        result["release_state"] = self.desk.inspect(task_id).as_dict()
        return result

    def release(self, task_id: str) -> dict[str, Any]:
        return self.desk.release(task_id)

    def release_state(self, task_id: str) -> dict[str, Any]:
        return self.desk.inspect(task_id).as_dict()

    def health(self) -> dict[str, Any]:
        report = self.store.connection.execute("SELECT COUNT(*) AS n FROM reports").fetchone()
        tasks = self.store.connection.execute("SELECT COUNT(*) AS n FROM tasks").fetchone()
        return {"status": "ok", "reports": report["n"], "tasks": tasks["n"]}


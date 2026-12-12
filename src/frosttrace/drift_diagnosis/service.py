"""Diagnosis service facade."""

from __future__ import annotations

from typing import Any, Mapping

from frosttrace.frost_moments import MomentsResult
from frosttrace.paired_bridge import BridgeResult
from frosttrace.probe_intake import IntakeResult

from .contracts import DiagnosisLimits, DiagnosisReport
from .diagnosis import diagnose, validate_report


class DiagnosisService:
    def evaluate(
        self,
        intake: IntakeResult,
        bridge: BridgeResult,
        moments: MomentsResult,
        *,
        version: int = 1,
        limits: DiagnosisLimits | None = None,
    ) -> DiagnosisReport:
        report = diagnose(
            bridge,
            moments,
            version=version,
            intake_digest=intake.digest,
            limits=limits,
        )
        problems = validate_report(report)
        if problems:
            raise ValueError("; ".join(problems))
        return report

    def summary(self, report: DiagnosisReport) -> dict[str, Any]:
        return {
            "version": report.version,
            "digest": report.digest,
            "candidates": list(report.candidate_ids),
            "waiting": [row.evaporator_id for row in report.waiting],
            "rows": [row.as_dict() for row in report.rows],
        }

    def explain(self, report: DiagnosisReport, evaporator_id: str) -> Mapping[str, Any]:
        row = report.find(evaporator_id)
        if row is None:
            raise KeyError(evaporator_id)
        return row.as_dict()


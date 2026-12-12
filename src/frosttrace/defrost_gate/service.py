"""Defrost gate facade."""

from __future__ import annotations

from typing import Any

from frosttrace.drift_diagnosis import DiagnosisReport

from .contracts import GateAssessment, PolicyPreview
from .gate import assess, consequences, required_policy, selected_preview


class DefrostGateService:
    def inspect(
        self,
        report: DiagnosisReport,
        *,
        capacity: int = 2,
        automatic_policy: str | None = None,
    ) -> GateAssessment:
        return assess(
            report,
            capacity=capacity,
            automatic_policy=automatic_policy,
        )

    def summary(self, assessment: GateAssessment) -> dict[str, Any]:
        return {
            **assessment.as_dict(),
            "consequences": list(consequences(assessment)),
        }

    def preview(self, assessment: GateAssessment, policy: str) -> PolicyPreview:
        return assessment.preview(policy)

    def configured_preview(self, assessment: GateAssessment) -> PolicyPreview:
        return selected_preview(assessment)

    def policy_name(self, assessment: GateAssessment) -> str:
        return required_policy(assessment)


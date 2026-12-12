"""Assess candidate coils and expose policy consequences without committing."""

from __future__ import annotations

from frosttrace.drift_diagnosis import DiagnosisReport

from .contracts import GateAssessment, PolicyNotConfigured, PolicyPreview


SUPPORTED_POLICIES = ("coil", "circuit_pair")

# Fixed site policy selected for this cold-room wave. The normal task entry
# issues work through this policy automatically; explicit previews for both
# policies remain available so the duty team can still inspect the trade-off.
AUTOMATIC_POLICY = "circuit_pair"


def _circuit_members(report: DiagnosisReport) -> tuple[tuple[str, tuple[str, ...]], ...]:
    grouped: dict[str, list[str]] = {}
    for row in report.rows:
        grouped.setdefault(row.circuit_id, []).append(row.evaporator_id)
    return tuple(
        (circuit, tuple(sorted(members))) for circuit, members in sorted(grouped.items())
    )


def _preview(
    report: DiagnosisReport,
    policy: str,
    capacity: int,
    members: tuple[tuple[str, tuple[str, ...]], ...],
) -> PolicyPreview:
    if policy not in SUPPORTED_POLICIES:
        raise ValueError(f"unsupported policy: {policy}")
    candidate_ids = set(report.candidate_ids)
    if policy == "coil":
        selected = tuple(report.candidate_ids)
        circuits = tuple(
            sorted(
                {
                    row.circuit_id
                    for row in report.candidates
                }
            )
        )
    else:
        affected = {row.circuit_id for row in report.candidates}
        member_map = dict(members)
        selected = tuple(
            sorted(
                evaporator_id
                for circuit in affected
                for evaporator_id in member_map.get(circuit, ())
            )
        )
        circuits = tuple(sorted(affected))
    watch_ids = tuple(
        row.evaporator_id
        for row in report.rows
        if row.circuit_id in circuits and row.evaporator_id not in selected
    )
    incomplete_peer = any(
        row.evaporator_id in selected and row.evidence_state != "complete"
        for row in report.rows
    )
    allowed = bool(selected) and len(selected) <= capacity and not incomplete_peer
    if not candidate_ids:
        reason = "no_candidates"
    elif len(selected) > capacity:
        reason = "capacity_exceeded"
    elif incomplete_peer:
        reason = "peer_evidence_incomplete"
    else:
        reason = "ready"
    return PolicyPreview(
        policy=policy,
        report_version=report.version,
        report_digest=report.digest,
        evaporator_ids=selected,
        circuits=circuits,
        slots=len(selected),
        watch_ids=watch_ids,
        allowed=allowed,
        reason=reason,
    )


def assess(
    report: DiagnosisReport,
    *,
    capacity: int = 2,
    automatic_policy: str | None = None,
) -> GateAssessment:
    if capacity <= 0:
        raise ValueError("capacity must be positive")
    if automatic_policy is not None and automatic_policy not in SUPPORTED_POLICIES:
        raise ValueError(f"unsupported policy: {automatic_policy}")
    members = _circuit_members(report)
    previews = tuple(
        _preview(report, policy, capacity, members) for policy in SUPPORTED_POLICIES
    )
    affected = tuple(sorted({row.circuit_id for row in report.candidates}))
    return GateAssessment(
        report_version=report.version,
        report_digest=report.digest,
        capacity=capacity,
        candidate_ids=report.candidate_ids,
        affected_circuits=affected,
        circuit_members=members,
        waiting_ids=tuple(row.evaporator_id for row in report.waiting),
        previews=previews,
        automatic_policy=automatic_policy,
    )


def required_policy(assessment: GateAssessment) -> str:
    if assessment.automatic_policy is None:
        raise PolicyNotConfigured(
            "the site must select coil or circuit_pair before issuing defrost work"
        )
    return assessment.automatic_policy


def selected_preview(assessment: GateAssessment) -> PolicyPreview:
    policy = required_policy(assessment)
    preview = assessment.preview(policy)
    if not preview.allowed:
        raise ValueError(f"policy preview is not issuable: {preview.reason}")
    return preview


def consequences(assessment: GateAssessment) -> tuple[dict[str, object], ...]:
    rows: list[dict[str, object]] = []
    for preview in assessment.previews:
        rows.append(
            {
                "policy": preview.policy,
                "coil_count": len(preview.evaporator_ids),
                "slot_count": preview.slots,
                "watch_ids": list(preview.watch_ids),
                "extra_runtime_minutes": 0 if preview.policy == "coil" else 30,
                "preserves": (
                    "urgent airflow restoration"
                    if preview.policy == "coil"
                    else "paired circuit heat exchange"
                ),
            }
        )
    return tuple(rows)


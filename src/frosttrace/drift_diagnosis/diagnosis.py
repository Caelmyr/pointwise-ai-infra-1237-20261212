"""Combine paired references and stable moments into frost findings."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Iterable

from frosttrace.frost_moments import MomentsResult, center_shift
from frosttrace.paired_bridge import BridgeResult

from .contracts import DiagnosisLimits, DiagnosisReport, DiagnosisRow


def _digest(payload: object) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _row(
    estimate: object,
    moments: MomentsResult,
    limits: DiagnosisLimits,
) -> DiagnosisRow:
    evaporator_id = getattr(estimate, "evaporator_id")
    baseline = moments.find(evaporator_id, "baseline")
    current = moments.find(evaporator_id, "current")
    if baseline is None or current is None:
        return DiagnosisRow(
            evaporator_id,
            getattr(estimate, "zone_id"),
            getattr(estimate, "circuit_id"),
            None,
            None,
            None,
            "waiting",
            False,
            "missing_observation",
            getattr(estimate, "sensor_generation"),
        )
    observed_change = center_shift(baseline, current)
    if not getattr(estimate, "complete") or observed_change is None:
        return DiagnosisRow(
            evaporator_id,
            getattr(estimate, "zone_id"),
            getattr(estimate, "circuit_id"),
            observed_change,
            None,
            None,
            "waiting",
            False,
            getattr(estimate, "reason"),
            getattr(estimate, "sensor_generation"),
        )
    growth = getattr(estimate, "corrected_growth_mm")
    if growth is None:
        growth = Decimal("0")
    drift = observed_change - growth
    if growth > limits.growth_mm:
        classification = "frost_growth"
        candidate = True
    elif abs(drift) > limits.sensor_drift_mm:
        classification = "sensor_drift"
        candidate = False
    elif growth > limits.growth_mm * Decimal("0.80"):
        classification = "watch"
        candidate = False
    else:
        classification = "normal"
        candidate = False
    return DiagnosisRow(
        evaporator_id,
        getattr(estimate, "zone_id"),
        getattr(estimate, "circuit_id"),
        observed_change,
        growth,
        drift,
        classification,
        candidate,
        "complete",
        getattr(estimate, "sensor_generation"),
    )


def diagnose(
    bridge: BridgeResult,
    moments: MomentsResult,
    *,
    version: int,
    intake_digest: str,
    limits: DiagnosisLimits | None = None,
    created_at: str | None = None,
) -> DiagnosisReport:
    if version <= 0:
        raise ValueError("report version must be positive")
    chosen_limits = limits or DiagnosisLimits()
    rows = tuple(
        sorted(
            (_row(estimate, moments, chosen_limits) for estimate in bridge.estimates),
            key=lambda item: item.evaporator_id,
        )
    )
    timestamp = created_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload = {
        "version": version,
        "intake_digest": intake_digest,
        "bridge_digest": bridge.digest,
        "moments_digest": moments.digest,
        "limits": {
            "growth_mm": str(chosen_limits.growth_mm),
            "sensor_drift_mm": str(chosen_limits.sensor_drift_mm),
        },
        "rows": [row.as_dict() for row in rows],
    }
    return DiagnosisReport(
        version=version,
        intake_digest=intake_digest,
        bridge_digest=bridge.digest,
        moments_digest=moments.digest,
        limits=chosen_limits,
        rows=rows,
        digest=_digest(payload),
        created_at=timestamp,
    )


def validate_report(report: DiagnosisReport) -> tuple[str, ...]:
    problems: list[str] = []
    ids = [row.evaporator_id for row in report.rows]
    if len(ids) != len(set(ids)):
        problems.append("duplicate_evaporator")
    for row in report.rows:
        if row.candidate and row.evidence_state != "complete":
            problems.append(f"incomplete_candidate:{row.evaporator_id}")
        if row.corrected_growth_mm is not None and row.corrected_growth_mm.is_nan():
            problems.append(f"nan_growth:{row.evaporator_id}")
    if report.version <= 0:
        problems.append("invalid_version")
    return tuple(problems)


def filter_rows(rows: Iterable[DiagnosisRow], classification: str) -> tuple[DiagnosisRow, ...]:
    return tuple(sorted(
        (row for row in rows if row.classification == classification),
        key=lambda item: item.evaporator_id,
    ))


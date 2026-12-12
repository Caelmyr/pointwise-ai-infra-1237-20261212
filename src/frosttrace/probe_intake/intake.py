"""Strict frost probe parsing and revision selection."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping

from .contracts import (
    MISSING_REFERENCE,
    VALID_PHASES,
    IntakeConflict,
    IntakeIssue,
    IntakeResult,
    ProbeReading,
)


def _required_text(row: Mapping[str, Any], key: str) -> str:
    value = str(row.get(key, "")).strip()
    if not value:
        raise ValueError(f"{key} is required")
    return value


def _positive_int(row: Mapping[str, Any], key: str) -> int:
    try:
        value = int(row.get(key))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{key} must be an integer") from exc
    if value <= 0:
        raise ValueError(f"{key} must be positive")
    return value


def _decimal(row: Mapping[str, Any], key: str, *, optional: bool = False) -> Decimal | None:
    raw = row.get(key)
    text = str(raw).strip().lower() if raw is not None else ""
    if optional and text in MISSING_REFERENCE:
        return None
    if text in MISSING_REFERENCE:
        raise ValueError(f"{key} is required")
    try:
        value = Decimal(text)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{key} is not a decimal") from exc
    if not value.is_finite():
        raise ValueError(f"{key} must be finite")
    return value


def parse_reading(row: Mapping[str, Any]) -> ProbeReading:
    phase = _required_text(row, "phase").lower()
    if phase not in VALID_PHASES:
        raise ValueError(f"unsupported phase: {phase}")
    observed_at = _required_text(row, "observed_at")
    if "T" not in observed_at:
        raise ValueError("observed_at must be an ISO timestamp")
    return ProbeReading(
        reading_id=_required_text(row, "reading_id"),
        evaporator_id=_required_text(row, "evaporator_id"),
        zone_id=_required_text(row, "zone_id"),
        circuit_id=_required_text(row, "circuit_id"),
        sensor_id=_required_text(row, "sensor_id"),
        sensor_generation=_positive_int(row, "sensor_generation"),
        phase=phase,
        observed_mm=_decimal(row, "observed_mm"),
        reference_mm=_decimal(row, "reference_mm", optional=True),
        observed_at=observed_at,
        revision=_positive_int(row, "revision"),
        source=str(row.get("source", "shop")).strip() or "shop",
    )


def _resolve(
    candidates: dict[tuple[str, str, str, int, str], ProbeReading],
    issues: list[IntakeIssue],
    reading: ProbeReading,
) -> None:
    prior = candidates.get(reading.business_key)
    if prior is None:
        candidates[reading.business_key] = reading
        return
    if reading.revision < prior.revision:
        return
    if reading.revision > prior.revision:
        candidates[reading.business_key] = reading
        return
    if reading == prior:
        return
    issues.append(
        IntakeIssue(
            reading_id=reading.reading_id,
            code="same_revision_conflict",
            detail=f"revision {reading.revision} has different content",
        )
    )
    raise IntakeConflict(f"conflicting revision for {reading.reading_id}")


def digest_readings(readings: Iterable[ProbeReading]) -> str:
    payload = [reading.canonical() for reading in sorted(readings, key=lambda item: item.business_key)]
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def normalize(payload: Iterable[Mapping[str, Any]]) -> IntakeResult:
    rows = list(payload)
    candidates: dict[tuple[str, str, str, int, str], ProbeReading] = {}
    issues: list[IntakeIssue] = []
    for index, row in enumerate(rows):
        reading_id = str(row.get("reading_id", f"row-{index}"))
        try:
            reading = parse_reading(row)
        except (TypeError, ValueError) as exc:
            issues.append(IntakeIssue(reading_id, "invalid_reading", str(exc)))
            continue
        _resolve(candidates, issues, reading)
    accepted = tuple(sorted(candidates.values(), key=lambda item: item.business_key))
    return IntakeResult(
        readings=accepted,
        issues=tuple(issues),
        received=len(rows),
        digest=digest_readings(accepted),
    )


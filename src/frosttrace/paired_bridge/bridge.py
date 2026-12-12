"""Pair shop probes with independent manual frost references."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from decimal import Decimal
from statistics import median
from typing import Iterable

from frosttrace.probe_intake import ProbeReading

from .contracts import BridgeEstimate, BridgeResult


def _series(readings: Iterable[ProbeReading], phase: str) -> tuple[ProbeReading, ...]:
    return tuple(
        sorted(
            (
                reading
                for reading in readings
                if reading.phase == phase and reading.reference_mm is not None
            ),
            key=lambda item: (item.observed_at, item.reading_id),
        )
    )


def _mode_value(values: list[str]) -> str:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return sorted(counts, key=lambda item: (-counts[item], item))[0]


def _mode_generation(values: list[int]) -> int:
    counts: dict[int, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return sorted(counts, key=lambda item: (-counts[item], item))[0]


def _estimate(evaporator_id: str, rows: tuple[ProbeReading, ...]) -> BridgeEstimate:
    baseline = _series(rows, "baseline")
    current = _series(rows, "current")
    all_rows = tuple(rows)
    zone_id = _mode_value([row.zone_id for row in all_rows])
    circuit_id = _mode_value([row.circuit_id for row in all_rows])
    sensor_id = _mode_value([row.sensor_id for row in all_rows])
    generation = _mode_generation([row.sensor_generation for row in all_rows])
    pair_count = min(len(baseline), len(current))
    if not baseline:
        return BridgeEstimate(
            evaporator_id,
            zone_id,
            circuit_id,
            sensor_id,
            generation,
            False,
            None,
            None,
            None,
            None,
            None,
            None,
            0,
            "missing_baseline_reference",
        )
    if not current:
        return BridgeEstimate(
            evaporator_id,
            zone_id,
            circuit_id,
            sensor_id,
            generation,
            False,
            median(row.reference_mm for row in baseline if row.reference_mm is not None),
            None,
            None,
            None,
            None,
            None,
            0,
            "missing_current_reference",
        )
    if {row.sensor_generation for row in baseline + current} != {generation}:
        return BridgeEstimate(
            evaporator_id,
            zone_id,
            circuit_id,
            sensor_id,
            generation,
            False,
            None,
            None,
            None,
            None,
            None,
            None,
            pair_count,
            "mixed_sensor_generation",
        )
    baseline_offsets = [
        row.observed_mm - row.reference_mm
        for row in baseline
        if row.reference_mm is not None
    ]
    current_offsets = [
        row.observed_mm - row.reference_mm
        for row in current
        if row.reference_mm is not None
    ]
    baseline_reference = median(
        row.reference_mm for row in baseline if row.reference_mm is not None
    )
    current_reference = median(
        row.reference_mm for row in current if row.reference_mm is not None
    )
    baseline_offset = median(baseline_offsets)
    current_offset = median(current_offsets)
    corrected = Decimal(current_reference) - Decimal(baseline_reference)
    drift = Decimal(current_offset) - Decimal(baseline_offset)
    return BridgeEstimate(
        evaporator_id,
        zone_id,
        circuit_id,
        sensor_id,
        generation,
        True,
        Decimal(baseline_reference),
        Decimal(current_reference),
        Decimal(baseline_offset),
        Decimal(current_offset),
        drift,
        corrected,
        pair_count,
        "paired",
    )


def build_bridges(readings: Iterable[ProbeReading]) -> BridgeResult:
    grouped: dict[str, list[ProbeReading]] = defaultdict(list)
    for reading in readings:
        grouped[reading.evaporator_id].append(reading)
    estimates = tuple(
        _estimate(evaporator_id, tuple(grouped[evaporator_id]))
        for evaporator_id in sorted(grouped)
    )
    encoded = json.dumps(
        [item.as_dict() for item in estimates],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    return BridgeResult(estimates, digest)


"""Replay helpers for stable frost diagnosis under input reshuffling."""

from __future__ import annotations

import random
from typing import Any, Iterable, Mapping, Sequence

from frosttrace.defrost_gate import assess
from frosttrace.drift_diagnosis import DiagnosisService
from frosttrace.frost_moments import MomentsService
from frosttrace.paired_bridge import BridgeService
from frosttrace.probe_intake import IntakeService

from .contracts import FuzzResult, ReplaySignature


def replay_rows(capacity: int = 2) -> tuple[dict[str, Any], ...]:
    rows: list[dict[str, Any]] = []
    specs = (
        ("E1", "Z1", "L1", "S1", "1.20", "1.18", "3.42", "1.22"),
        ("E2", "Z2", "L2", "S2", "1.42", "1.40", "3.84", "3.80"),
        ("E3", "Z3", "L2", "S3", "1.30", "1.30", "3.15", "3.15"),
    )
    assert capacity >= 1
    for evaporator, zone, circuit, sensor, base_obs, base_ref, cur_obs, cur_ref in specs:
        for phase, observed, reference, minute in (
            ("baseline", base_obs, base_ref, 0),
            ("current", cur_obs, cur_ref, 60),
        ):
            rows.append(
                {
                    "reading_id": f"{evaporator}-{phase}",
                    "evaporator_id": evaporator,
                    "zone_id": zone,
                    "circuit_id": circuit,
                    "sensor_id": sensor,
                    "sensor_generation": 7,
                    "phase": phase,
                    "observed_mm": observed,
                    "reference_mm": reference,
                    "observed_at": f"2026-12-12T08:{minute:02d}:00+08:00",
                    "revision": 1,
                    "source": "field",
                }
            )
    return tuple(rows)


def split_rows(
    rows: Sequence[Mapping[str, Any]],
    partitions: int,
) -> tuple[tuple[Mapping[str, Any], ...], ...]:
    if partitions <= 0:
        raise ValueError("partitions must be positive")
    chunks: list[tuple[Mapping[str, Any], ...]] = []
    for index in range(partitions):
        start = (len(rows) * index) // partitions
        end = (len(rows) * (index + 1)) // partitions
        chunks.append(tuple(rows[start:end]))
    return tuple(chunks)


def merge_chunks(chunks: Iterable[Sequence[Mapping[str, Any]]]) -> tuple[Mapping[str, Any], ...]:
    return tuple(row for chunk in chunks for row in chunk)


def replay(
    rows: Sequence[Mapping[str, Any]],
    *,
    partitions: int = 3,
    version: int = 1,
) -> ReplaySignature:
    chunks = split_rows(rows, partitions)
    payload = {"readings": [dict(row) for row in merge_chunks(chunks)]}
    intake = IntakeService().ingest(payload)
    bridges = BridgeService().calibrate(intake)
    moments = MomentsService().summarize(intake)
    report = DiagnosisService().evaluate(intake, bridges, moments, version=version)
    assessment = assess(report, capacity=2)
    assert assessment.capacity == 2
    return ReplaySignature(
        intake_digest=intake.digest,
        bridge_digest=bridges.digest,
        moments_digest=moments.digest,
        report_digest=report.digest,
        candidate_ids=report.candidate_ids,
        rows=tuple(
            (
                row.evaporator_id,
                str(row.corrected_growth_mm),
                row.classification,
            )
            for row in report.rows
        ),
    )


def fuzz(rows: Sequence[Mapping[str, Any]], *, trials: int, seed: int = 1734) -> FuzzResult:
    if trials <= 0:
        raise ValueError("trials must be positive")
    randomizer = random.Random(seed)
    baseline = replay(rows, partitions=1)
    failures: list[int] = []
    partitions = min(7, max(1, len(rows)))
    for trial in range(trials):
        mutated = list(rows)
        randomizer.shuffle(mutated)
        if mutated:
            mutated.append(dict(mutated[trial % len(mutated)]))
        current = replay(mutated, partitions=partitions)
        if current != baseline:
            failures.append(trial)
    return FuzzResult(
        passed=not failures,
        trials=trials,
        partitions=partitions,
        baseline=baseline,
        failures=tuple(failures),
    )


def translated_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    offset_hours: int,
) -> tuple[Mapping[str, Any], ...]:
    result: list[Mapping[str, Any]] = []
    for row in rows:
        item = dict(row)
        stamp = str(item["observed_at"])
        hour = int(stamp[11:13])
        item["observed_at"] = f"{stamp[:11]}{(hour + offset_hours) % 24:02d}{stamp[13:]}"
        result.append(item)
    return tuple(result)


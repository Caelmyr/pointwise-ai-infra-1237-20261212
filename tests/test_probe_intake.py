from __future__ import annotations

import random
import unittest
from typing import Any

from frosttrace.drift_diagnosis import DiagnosisReport, DiagnosisService
from frosttrace.frost_moments import MomentsService
from frosttrace.paired_bridge import BridgeService
from frosttrace.permit_ledger import TaskDraft
from frosttrace.probe_intake import IntakeConflict, IntakeService


def reading(
    reading_id: str,
    evaporator_id: str,
    *,
    phase: str = "current",
    observed_mm: str = "3.00",
    reference_mm: str | None = "2.90",
    revision: int = 1,
    generation: int = 7,
    zone_id: str | None = None,
    circuit_id: str = "L1",
    observed_at: str = "2026-12-12T08:00:00+08:00",
) -> dict[str, Any]:
    return {
        "reading_id": reading_id,
        "evaporator_id": evaporator_id,
        "zone_id": zone_id or f"Z-{evaporator_id}",
        "circuit_id": circuit_id,
        "sensor_id": f"S-{evaporator_id}",
        "sensor_generation": generation,
        "phase": phase,
        "observed_mm": observed_mm,
        "reference_mm": reference_mm,
        "observed_at": observed_at,
        "revision": revision,
        "source": "test",
    }


def sample_rows() -> list[dict[str, Any]]:
    return [
        reading("E1-b", "E1", phase="baseline", observed_mm="1.20", reference_mm="1.18", circuit_id="L1"),
        reading("E1-c", "E1", observed_mm="3.42", reference_mm="1.22", circuit_id="L1"),
        reading("E2-b", "E2", phase="baseline", observed_mm="1.42", reference_mm="1.40", circuit_id="L2"),
        reading("E2-c", "E2", observed_mm="3.84", reference_mm="3.80", circuit_id="L2"),
        reading("E3-b", "E3", phase="baseline", observed_mm="1.30", reference_mm="1.30", circuit_id="L2"),
        reading("E3-c", "E3", observed_mm="3.15", reference_mm="3.15", circuit_id="L2"),
    ]


def pipeline(
    rows: list[dict[str, Any]] | None = None,
    version: int = 1,
) -> tuple[Any, Any, Any, DiagnosisReport]:
    intake = IntakeService().ingest({"readings": rows or sample_rows()})
    bridge = BridgeService().calibrate(intake)
    moments = MomentsService().summarize(intake)
    report = DiagnosisService().evaluate(intake, bridge, moments, version=version)
    return intake, bridge, moments, report


def task_draft(policy: str = "coil") -> TaskDraft:
    _, _, _, report = pipeline()
    if policy == "coil":
        evaporators = ("E2",)
        circuits = ("L2",)
        zones = ("Z-E2",)
    else:
        evaporators = ("E2", "E3")
        circuits = ("L2",)
        zones = ("Z-E2", "Z-E3")
    return TaskDraft(
        task_id=f"task-{policy}",
        report_version=report.version,
        report_digest=report.digest,
        policy=policy,
        circuit_ids=circuits,
        evaporator_ids=evaporators,
        zone_ids=zones,
        slots=len(evaporators),
    )


class TestProbeIntake(unittest.TestCase):
    def setUp(self) -> None:
        self.service = IntakeService()

    def test_sample_summary(self) -> None:
        result = self.service.ingest({"readings": sample_rows()})
        self.assertEqual(result.received, 6)
        self.assertEqual(result.accepted, 6)
        self.assertEqual(result.invalid, 0)
        self.assertEqual(sorted(result.by_evaporator()), ["E1", "E2", "E3"])

    def test_latest_revision_wins(self) -> None:
        old = reading("same", "E1", observed_mm="2.00", revision=1)
        new = reading("same", "E1", observed_mm="2.40", revision=2)
        result = self.service.ingest({"readings": [old, new]})
        self.assertEqual(result.accepted, 1)
        self.assertEqual(str(result.readings[0].observed_mm), "2.40")

    def test_exact_redelivery_collapses(self) -> None:
        row = reading("same", "E1")
        result = self.service.ingest({"readings": [row, dict(row)]})
        self.assertEqual(result.accepted, 1)

    def test_same_revision_conflict_rejects(self) -> None:
        with self.assertRaises(IntakeConflict):
            self.service.ingest(
                {
                    "readings": [
                        reading("same", "E1", observed_mm="2.00"),
                        reading("same", "E1", observed_mm="2.10"),
                    ]
                }
            )

    def test_invalid_row_isolated(self) -> None:
        bad = reading("bad", "E9")
        bad["phase"] = "unknown"
        result = self.service.ingest({"readings": sample_rows()[:2] + [bad]})
        self.assertEqual(result.accepted, 2)
        self.assertEqual(result.invalid, 1)
        self.assertEqual(result.issues[0].code, "invalid_reading")

    def test_missing_reference_is_explicit(self) -> None:
        result = self.service.ingest(
            {"readings": [reading("missing", "E1", reference_mm=None)]}
        )
        self.assertIsNone(result.readings[0].reference_mm)

    def test_permutation_has_same_digest(self) -> None:
        rows = sample_rows()
        shuffled = list(rows)
        random.Random(7).shuffle(shuffled)
        left = self.service.ingest({"readings": rows})
        right = self.service.ingest({"readings": shuffled})
        self.assertEqual(left.digest, right.digest)


if __name__ == "__main__":
    unittest.main()


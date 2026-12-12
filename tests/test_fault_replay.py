"""Fault-replay guarantees: evidence variants must not move the diagnosis."""

from __future__ import annotations

import unittest
from typing import Any

from frosttrace.app import FrosttraceApp
from frosttrace.drift_diagnosis import DiagnosisService
from frosttrace.frost_moments import MomentsService
from frosttrace.invariant_replay import replay_rows, translated_rows
from frosttrace.paired_bridge import BridgeService
from frosttrace.probe_intake import IntakeConflict, IntakeService


def _diagnose(rows: list[dict[str, Any]], *, version: int = 1):
    intake = IntakeService().ingest({"readings": rows})
    bridge = BridgeService().calibrate(intake)
    moments = MomentsService().summarize(intake)
    report = DiagnosisService().evaluate(intake, bridge, moments, version=version)
    return intake, report


def _signature(report) -> tuple[Any, ...]:
    return (
        tuple(
            (
                row.evaporator_id,
                str(row.corrected_growth_mm),
                str(row.sensor_drift_mm),
                row.classification,
                row.candidate,
                row.evidence_state,
                row.evidence_generation,
            )
            for row in report.rows
        ),
        report.candidate_ids,
        report.digest,
    )


class TestFaultReplay(unittest.TestCase):
    def setUp(self) -> None:
        self.base = [dict(row) for row in replay_rows()]

    def test_exact_redelivery_counts_once_and_keeps_digest(self) -> None:
        intake_left, report_left = _diagnose(self.base)
        redelivered = self.base + [dict(row) for row in self.base]
        intake_right, report_right = _diagnose(redelivered)
        self.assertEqual(intake_left.accepted, intake_right.accepted)
        self.assertEqual(intake_left.digest, intake_right.digest)
        self.assertEqual(_signature(report_left), _signature(report_right))
        self.assertEqual(report_right.candidate_ids, ("E2",))

    def test_stale_revision_is_ignored(self) -> None:
        stale = []
        for row in self.base:
            old = dict(row)
            old["revision"] = 1
            stale.append(old)
        # Add an older revision carrying a deliberately wrong value.
        tampered = dict(self.base[0])
        tampered["revision"] = 0
        tampered["observed_mm"] = "9.99"
        _, report = _diagnose(stale + [tampered])
        e1 = report.find("E1")
        self.assertEqual(str(e1.corrected_growth_mm), "0.04")
        self.assertEqual(str(e1.sensor_drift_mm), "2.18")
        self.assertEqual(report.candidate_ids, ("E2",))

    def test_same_revision_conflict_rejects_whole_input(self) -> None:
        conflict = dict(self.base[0])
        conflict["observed_mm"] = "3.99"
        with self.assertRaises(IntakeConflict):
            _diagnose(self.base + [conflict])

    def test_invalid_reference_placeholder_waits_not_normal(self) -> None:
        rows = []
        for placeholder in (None, "-", "N/A", "null"):
            evaporator = f"E-{placeholder is None}"
            rows.extend(
                [
                    {
                        "reading_id": f"{evaporator}-b",
                        "evaporator_id": evaporator,
                        "zone_id": "Z9",
                        "circuit_id": "L9",
                        "sensor_id": "S9",
                        "sensor_generation": 7,
                        "phase": "baseline",
                        "observed_mm": "1.00",
                        "reference_mm": "1.00",
                        "observed_at": "2026-12-12T08:00:00+08:00",
                        "revision": 1,
                        "source": "field",
                    },
                    {
                        "reading_id": f"{evaporator}-c",
                        "evaporator_id": evaporator,
                        "zone_id": "Z9",
                        "circuit_id": "L9",
                        "sensor_id": "S9",
                        "sensor_generation": 7,
                        "phase": "current",
                        "observed_mm": "3.00",
                        "reference_mm": placeholder,
                        "observed_at": "2026-12-12T09:00:00+08:00",
                        "revision": 1,
                        "source": "field",
                    },
                ]
            )
        _, report = _diagnose(rows)
        self.assertEqual(len(report.rows), 2)
        for row in report.rows:
            self.assertEqual(row.classification, "waiting")
            self.assertFalse(row.candidate)
            self.assertNotEqual(row.evidence_state, "complete")

    def test_mixed_generation_waits(self) -> None:
        mixed = [dict(row) for row in self.base]
        for row in mixed:
            if row["evaporator_id"] == "E3" and row["phase"] == "current":
                row["sensor_generation"] = 8
        _, report = _diagnose(mixed)
        e3 = report.find("E3")
        self.assertEqual(e3.classification, "waiting")
        self.assertEqual(e3.evidence_state, "mixed_sensor_generation")
        self.assertFalse(e3.candidate)
        # Other devices stay clean and E2 remains the only candidate.
        self.assertEqual(report.candidate_ids, ("E2",))

    def test_batching_and_order_preserve_outcome(self) -> None:
        _, first = _diagnose(self.base)
        chunks = [self.base[:2], self.base[2:4], self.base[4:]]
        rebuilt = [row for chunk in chunks for row in chunk]
        _, second = _diagnose(rebuilt)
        reversed_rows = list(reversed(self.base))
        _, third = _diagnose(reversed_rows)
        signature = _signature(first)
        self.assertEqual(_signature(second), signature)
        self.assertEqual(_signature(third), signature)

    def test_timestamp_translation_keeps_classification(self) -> None:
        _, baseline = _diagnose(self.base)
        shifted_rows = [dict(row) for row in translated_rows(self.base, offset_hours=5)]
        _, shifted = _diagnose(shifted_rows)
        self.assertEqual(
            [(r.evaporator_id, r.classification, r.candidate) for r in shifted.rows],
            [(r.evaporator_id, r.classification, r.candidate) for r in baseline.rows],
        )
        self.assertEqual(shifted.candidate_ids, baseline.candidate_ids)
        for left, right in zip(baseline.rows, shifted.rows):
            self.assertEqual(str(left.corrected_growth_mm), str(right.corrected_growth_mm))

    def test_constant_and_large_offset_remain_finite(self) -> None:
        rows = [
            {
                "reading_id": f"E5-{phase}",
                "evaporator_id": "E5",
                "zone_id": "Z5",
                "circuit_id": "L5",
                "sensor_id": "S5",
                "sensor_generation": 7,
                "phase": phase,
                "observed_mm": value,
                "reference_mm": ref,
                "observed_at": f"2026-12-12T0{hour}:00:00+08:00",
                "revision": 1,
                "source": "field",
            }
            for phase, value, ref, hour in (
                ("baseline", "1000000.000", "1000000.000", 8),
                ("current", "1000000.000", "1000000.000", 9),
            )
        ]
        _, report = _diagnose(rows)
        e5 = report.find("E5")
        self.assertEqual(e5.corrected_growth_mm, 0)
        self.assertTrue(e5.corrected_growth_mm.is_finite())
        self.assertEqual(e5.classification, "normal")

    def test_variants_do_not_pollute_other_devices(self) -> None:
        # A waiting E4 mixed-generation device must not alter E1/E2/E3 figures.
        extra = [
            {
                "reading_id": "E4-b",
                "evaporator_id": "E4",
                "zone_id": "Z4",
                "circuit_id": "L4",
                "sensor_id": "S4",
                "sensor_generation": 6,
                "phase": "baseline",
                "observed_mm": "1.00",
                "reference_mm": "1.00",
                "observed_at": "2026-12-12T08:00:00+08:00",
                "revision": 1,
                "source": "field",
            },
            {
                "reading_id": "E4-c",
                "evaporator_id": "E4",
                "zone_id": "Z4",
                "circuit_id": "L4",
                "sensor_id": "S4",
                "sensor_generation": 7,
                "phase": "current",
                "observed_mm": "5.00",
                "reference_mm": "5.00",
                "observed_at": "2026-12-12T09:00:00+08:00",
                "revision": 1,
                "source": "field",
            },
        ]
        _, clean = _diagnose(self.base)
        _, polluted = _diagnose(self.base + extra)
        clean_map = {r.evaporator_id: r for r in clean.rows}
        for row in polluted.rows:
            if row.evaporator_id == "E4":
                self.assertEqual(row.classification, "waiting")
                continue
            other = clean_map[row.evaporator_id]
            self.assertEqual(str(row.corrected_growth_mm), str(other.corrected_growth_mm))
            self.assertEqual(row.classification, other.classification)
        self.assertEqual(polluted.candidate_ids, ("E2",))

    def test_app_redelivery_keeps_report_immutable(self) -> None:
        import tempfile

        temp = tempfile.TemporaryDirectory()
        try:
            app = FrosttraceApp(f"{temp.name}/fault.sqlite3")
            app.diagnose({"readings": self.base}, version=1)
            first = app.ledger.report(1)["digest"]
            app.diagnose({"readings": self.base + [dict(r) for r in self.base]}, version=1)
            second = app.ledger.report(1)["digest"]
            self.assertEqual(first, second)
            app.close()
        finally:
            temp.cleanup()


if __name__ == "__main__":
    unittest.main()

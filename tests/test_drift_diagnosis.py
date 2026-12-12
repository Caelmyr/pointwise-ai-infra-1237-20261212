from __future__ import annotations

import unittest
from decimal import Decimal

from frosttrace.drift_diagnosis import DiagnosisLimits, DiagnosisService, filter_rows

from test_probe_intake import pipeline, reading


class TestDriftDiagnosis(unittest.TestCase):
    def test_sample_classifications(self) -> None:
        _, _, _, report = pipeline()
        self.assertEqual(report.find("E1").classification, "sensor_drift")
        self.assertEqual(report.find("E2").classification, "frost_growth")
        self.assertEqual(report.find("E3").classification, "watch")

    def test_only_e2_is_candidate(self) -> None:
        _, _, _, report = pipeline()
        self.assertEqual(report.candidate_ids, ("E2",))
        self.assertEqual(report.find("E2").corrected_growth_mm, Decimal("2.40"))

    def test_missing_reference_waits(self) -> None:
        rows = [
            reading("b", "E8", phase="baseline"),
            reading("c", "E8", reference_mm=None),
        ]
        _, _, _, report = pipeline(rows)
        self.assertEqual(report.find("E8").classification, "waiting")
        self.assertFalse(report.find("E8").candidate)

    def test_report_digest_is_order_stable(self) -> None:
        _, _, _, left = pipeline()
        _, _, _, right = pipeline(list(reversed([
            reading("E1-b", "E1", phase="baseline", observed_mm="1.20", reference_mm="1.18", circuit_id="L1"),
            reading("E1-c", "E1", observed_mm="3.42", reference_mm="1.22", circuit_id="L1"),
            reading("E2-b", "E2", phase="baseline", observed_mm="1.42", reference_mm="1.40", circuit_id="L2"),
            reading("E2-c", "E2", observed_mm="3.84", reference_mm="3.80", circuit_id="L2"),
            reading("E3-b", "E3", phase="baseline", observed_mm="1.30", reference_mm="1.30", circuit_id="L2"),
            reading("E3-c", "E3", observed_mm="3.15", reference_mm="3.15", circuit_id="L2"),
        ])))
        self.assertEqual(left.digest, right.digest)

    def test_invalid_version_rejected(self) -> None:
        with self.assertRaises(ValueError):
            pipeline(version=0)

    def test_filter_rows(self) -> None:
        _, _, _, report = pipeline()
        self.assertEqual(
            [row.evaporator_id for row in filter_rows(report.rows, "sensor_drift")],
            ["E1"],
        )


if __name__ == "__main__":
    unittest.main()


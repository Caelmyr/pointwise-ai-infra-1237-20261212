from __future__ import annotations

import unittest

from frosttrace.paired_bridge import BridgeService
from frosttrace.probe_intake import IntakeService

from test_probe_intake import reading, sample_rows


def bridge_for(rows: list[dict]) -> object:
    intake = IntakeService().ingest({"readings": rows})
    return BridgeService().calibrate(intake)


class TestPairedBridge(unittest.TestCase):
    def test_sample_corrections(self) -> None:
        result = bridge_for(sample_rows())
        e1 = next(item for item in result.estimates if item.evaporator_id == "E1")
        e2 = next(item for item in result.estimates if item.evaporator_id == "E2")
        self.assertEqual(str(e1.corrected_growth_mm), "0.04")
        self.assertEqual(str(e1.drift_delta_mm), "2.18")
        self.assertEqual(str(e2.corrected_growth_mm), "2.40")

    def test_missing_baseline_reference_waits(self) -> None:
        result = bridge_for([reading("c", "E8"), reading("b", "E8", phase="baseline", reference_mm=None)])
        self.assertFalse(result.estimates[0].complete)
        self.assertEqual(result.estimates[0].reason, "missing_baseline_reference")

    def test_missing_current_reference_waits(self) -> None:
        rows = [reading("b", "E8", phase="baseline"), reading("c", "E8", reference_mm=None)]
        result = bridge_for(rows)
        self.assertEqual(result.waiting()[0].reason, "missing_current_reference")

    def test_mixed_sensor_generation_waits(self) -> None:
        rows = [
            reading("b", "E8", phase="baseline", generation=6),
            reading("c", "E8", generation=7),
        ]
        result = bridge_for(rows)
        self.assertEqual(result.waiting()[0].reason, "mixed_sensor_generation")

    def test_median_resists_one_extra_offset(self) -> None:
        rows = [
            reading("b1", "E8", phase="baseline", observed_mm="1.00", reference_mm="1.00"),
            reading("b2", "E8", phase="baseline", observed_mm="1.10", reference_mm="1.00"),
            reading("c1", "E8", observed_mm="3.00", reference_mm="2.90"),
            reading("c2", "E8", observed_mm="9.00", reference_mm="2.90"),
            reading("c3", "E8", observed_mm="3.20", reference_mm="3.10"),
        ]
        result = bridge_for(rows)
        self.assertEqual(str(result.estimates[0].current_offset_mm), "0.10")

    def test_order_does_not_change_digest(self) -> None:
        left = bridge_for(sample_rows())
        right = bridge_for(list(reversed(sample_rows())))
        self.assertEqual(left.digest, right.digest)


if __name__ == "__main__":
    unittest.main()


from __future__ import annotations

import unittest
from decimal import Decimal

from frosttrace.frost_moments import MomentsService, OnlineMoments
from frosttrace.probe_intake import IntakeService

from test_probe_intake import reading


class TestFrostMoments(unittest.TestCase):
    def setUp(self) -> None:
        self.service = MomentsService()

    def test_mean_and_count(self) -> None:
        moments = OnlineMoments()
        for value in ("1.0", "2.0", "3.0"):
            moments.update(Decimal(value))
        self.assertEqual(moments.count, 3)
        self.assertEqual(moments.mean, Decimal("2.0"))

    def test_sample_deviation(self) -> None:
        moments = OnlineMoments()
        for value in ("1.0", "2.0", "3.0"):
            moments.update(Decimal(value))
        self.assertEqual(moments.variance, Decimal("1.0"))
        self.assertEqual(moments.deviation, Decimal("1"))

    def test_constant_column_has_zero_spread(self) -> None:
        moments = OnlineMoments()
        for _ in range(5):
            moments.update(Decimal("2.5"))
        self.assertEqual(moments.variance, Decimal("0"))
        self.assertEqual(moments.deviation, Decimal("0"))

    def test_large_offset_remains_finite(self) -> None:
        moments = OnlineMoments()
        for value in ("1000000.001", "1000000.002", "1000000.003"):
            moments.update(Decimal(value))
        self.assertTrue(moments.deviation.is_finite())
        self.assertGreater(moments.deviation, Decimal("0"))

    def test_order_independent_summary(self) -> None:
        rows = [
            reading("a", "E1", observed_mm="1.20"),
            reading("b", "E1", observed_mm="1.40"),
            reading("c", "E1", observed_mm="1.60"),
        ]
        left = self.service.summarize(IntakeService().ingest({"readings": rows}))
        right = self.service.summarize(
            IntakeService().ingest({"readings": list(reversed(rows))})
        )
        self.assertEqual(left.digest, right.digest)

    def test_phase_comparison(self) -> None:
        rows = [
            reading("b", "E1", phase="baseline", observed_mm="1.00"),
            reading("c", "E1", observed_mm="2.00"),
        ]
        intake = IntakeService().ingest({"readings": rows})
        result = self.service.summarize(intake)
        comparison = self.service.compare(result, "E1")
        self.assertTrue(comparison["available"])
        self.assertEqual(comparison["center_shift_mm"], "1.00")


if __name__ == "__main__":
    unittest.main()


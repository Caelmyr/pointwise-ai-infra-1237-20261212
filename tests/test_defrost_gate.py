from __future__ import annotations

import unittest

from frosttrace.defrost_gate import (
    AUTOMATIC_POLICY,
    DefrostGateService,
    PolicyNotConfigured,
    assess,
    selected_preview,
)

from test_probe_intake import pipeline


class TestDefrostGate(unittest.TestCase):
    def setUp(self) -> None:
        _, _, _, self.report = pipeline()
        self.assessment = assess(self.report, capacity=2)

    def test_candidate_and_circuit(self) -> None:
        self.assertEqual(self.assessment.candidate_ids, ("E2",))
        self.assertEqual(self.assessment.affected_circuits, ("L2",))

    def test_coil_preview(self) -> None:
        preview = self.assessment.preview("coil")
        self.assertEqual(preview.evaporator_ids, ("E2",))
        self.assertEqual(preview.watch_ids, ("E3",))
        self.assertTrue(preview.allowed)

    def test_pair_preview(self) -> None:
        preview = self.assessment.preview("circuit_pair")
        self.assertEqual(preview.evaporator_ids, ("E2", "E3"))
        self.assertEqual(preview.slots, 2)

    def test_pair_exceeds_single_slot(self) -> None:
        assessment = assess(self.report, capacity=1)
        self.assertFalse(assessment.preview("circuit_pair").allowed)
        self.assertEqual(assessment.preview("circuit_pair").reason, "capacity_exceeded")

    def test_policy_not_automatic(self) -> None:
        service = DefrostGateService()
        with self.assertRaises(PolicyNotConfigured):
            service.policy_name(self.assessment)

    def test_unknown_policy_rejected(self) -> None:
        with self.assertRaises(ValueError):
            assess(self.report, automatic_policy="nearest")

    def test_configured_preview(self) -> None:
        configured = assess(self.report, automatic_policy="circuit_pair")
        selected = DefrostGateService().configured_preview(configured)
        self.assertEqual(selected.evaporator_ids, ("E2", "E3"))

    def test_fixed_site_policy_is_circuit_pair(self) -> None:
        self.assertEqual(AUTOMATIC_POLICY, "circuit_pair")
        configured = assess(self.report, automatic_policy=AUTOMATIC_POLICY)
        self.assertEqual(
            DefrostGateService().policy_name(configured), "circuit_pair"
        )
        preview = selected_preview(configured)
        self.assertEqual(preview.evaporator_ids, ("E2", "E3"))
        self.assertEqual(preview.slots, 2)
        # The spare coil slot must not be backfilled to the watch partner.
        self.assertEqual(
            assess(self.report, automatic_policy="coil").preview("coil").evaporator_ids,
            ("E2",),
        )


if __name__ == "__main__":
    unittest.main()


from __future__ import annotations

import unittest

from frosttrace.permit_ledger import PermitLedgerService, PermitStore
from frosttrace.release_desk import ReleaseDeskService, ReleasePolicyRequired

from test_probe_intake import pipeline, task_draft


class TestReleaseDesk(unittest.TestCase):
    def setUp(self) -> None:
        self.store = PermitStore(":memory:")
        self.ledger = PermitLedgerService(self.store)
        _, _, _, self.report = pipeline()
        self.ledger.save_report(self.report)
        self.desk = ReleaseDeskService(self.ledger)

    def tearDown(self) -> None:
        self.store.close()

    def _pair(self) -> None:
        self.ledger.issue(task_draft("circuit_pair"))

    def test_after_check_is_accepted(self) -> None:
        self.ledger.issue(task_draft())
        self.desk.confirm_after_defrost(
            "task-coil",
            evaporator_id="E2",
            observed_mm="0.35",
            reference_mm="0.34",
            evidence_id="after-1",
        )
        self.assertTrue(self.desk.inspect("task-coil").can_issue_release)

    def test_above_limit_rejected(self) -> None:
        self.ledger.issue(task_draft())
        with self.assertRaises(ValueError):
            self.desk.confirm_after_defrost(
                "task-coil",
                evaporator_id="E2",
                observed_mm="0.70",
                reference_mm="0.68",
                evidence_id="after-1",
            )

    def test_outside_evaporator_rejected(self) -> None:
        self.ledger.issue(task_draft())
        with self.assertRaises(ValueError):
            self.desk.confirm_after_defrost(
                "task-coil",
                evaporator_id="E3",
                observed_mm="0.20",
                reference_mm="0.20",
                evidence_id="after-1",
            )

    def test_partial_pair_remains_held(self) -> None:
        self._pair()
        self.desk.confirm_after_defrost(
            "task-circuit_pair",
            evaporator_id="E2",
            observed_mm="0.35",
            reference_mm="0.34",
            evidence_id="after-e2",
        )
        state = self.desk.inspect("task-circuit_pair")
        self.assertEqual(state.state, "held_after_defrost")
        self.assertEqual(state.outstanding_ids, ("E3",))

    def test_complete_pair_is_ready(self) -> None:
        self._pair()
        for evaporator in ("E2", "E3"):
            self.desk.confirm_after_defrost(
                "task-circuit_pair",
                evaporator_id=evaporator,
                observed_mm="0.30",
                reference_mm="0.30",
                evidence_id=f"after-{evaporator}",
            )
        state = self.desk.inspect("task-circuit_pair")
        self.assertTrue(state.can_issue_release)
        self.assertEqual(state.outstanding_ids, ())

    def test_baseline_release_action_not_configured(self) -> None:
        self.ledger.issue(task_draft())
        self.desk.confirm_after_defrost(
            "task-coil",
            evaporator_id="E2",
            observed_mm="0.30",
            reference_mm="0.30",
            evidence_id="after-1",
        )
        with self.assertRaises(ReleasePolicyRequired):
            self.desk.release("task-coil")

    def test_pending_lists_unreleased_task(self) -> None:
        self.ledger.issue(task_draft())
        self.assertEqual(self.desk.pending()[0]["task_id"], "task-coil")


if __name__ == "__main__":
    unittest.main()


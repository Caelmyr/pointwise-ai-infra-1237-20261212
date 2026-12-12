from __future__ import annotations

import tempfile
import unittest

from frosttrace.permit_ledger import PermitLedgerService, PermitStore
from frosttrace.release_desk import ReleaseDeskService

from test_probe_intake import pipeline, task_draft


class TestReleaseDesk(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = PermitStore(f"{self.temp.name}/desk.sqlite3")
        self.ledger = PermitLedgerService(self.store)
        _, _, _, self.report = pipeline()
        self.ledger.save_report(self.report)
        self.desk = ReleaseDeskService(self.ledger)

    def tearDown(self) -> None:
        self.store.close()
        self.temp.cleanup()

    def _pair(self) -> None:
        self.ledger.issue(task_draft("circuit_pair"))

    def _coil(self) -> None:
        self.ledger.issue(task_draft())

    def test_after_check_is_accepted(self) -> None:
        self._coil()
        self.desk.confirm_after_defrost(
            "task-coil",
            evaporator_id="E2",
            observed_mm="0.35",
            reference_mm="0.34",
            evidence_id="after-1",
        )
        self.assertTrue(self.desk.inspect("task-coil").can_issue_release)

    def test_above_limit_rejected(self) -> None:
        self._coil()
        with self.assertRaises(ValueError):
            self.desk.confirm_after_defrost(
                "task-coil",
                evaporator_id="E2",
                observed_mm="0.70",
                reference_mm="0.68",
                evidence_id="after-1",
            )

    def test_shop_reference_disagreement_rejected(self) -> None:
        self._coil()
        with self.assertRaises(ValueError):
            self.desk.confirm_after_defrost(
                "task-coil",
                evaporator_id="E2",
                observed_mm="0.40",
                reference_mm="0.95",
                evidence_id="after-1",
            )

    def test_outside_evaporator_rejected(self) -> None:
        self._coil()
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
        # The whole L2 circuit and both member zones stay on hold while the
        # partner is unfinished, even though E2's local result is readable.
        self.assertEqual(state.held_circuit_ids, ("L2",))
        self.assertEqual(state.held_zone_ids, ("Z-E2", "Z-E3"))
        self.assertEqual(
            [item["evaporator_id"] for item in state.local_results],
            ["E2"],
        )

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
        self.assertEqual(state.held_circuit_ids, ())

    def test_release_certificate_issued_and_replayed(self) -> None:
        self._coil()
        self.desk.confirm_after_defrost(
            "task-coil",
            evaporator_id="E2",
            observed_mm="0.30",
            reference_mm="0.30",
            evidence_id="after-1",
        )
        first = self.desk.release("task-coil")
        second = self.desk.release("task-coil")
        self.assertEqual(
            first["certificate"]["certificate_id"],
            second["certificate"]["certificate_id"],
        )
        self.assertEqual(
            first["certificate"]["released_at"],
            second["certificate"]["released_at"],
        )
        self.assertEqual(first["certificate"]["zone_ids"], ["Z-E2"])
        self.assertEqual(self.desk.inspect("task-coil").state, "released")

    def test_release_refused_while_pair_incomplete(self) -> None:
        self._pair()
        self.desk.confirm_after_defrost(
            "task-circuit_pair",
            evaporator_id="E2",
            observed_mm="0.30",
            reference_mm="0.30",
            evidence_id="after-e2",
        )
        with self.assertRaises(ValueError):
            self.desk.release("task-circuit_pair")

    def test_over_limit_after_check_cannot_clear_hold(self) -> None:
        self._pair()
        self.desk.confirm_after_defrost(
            "task-circuit_pair",
            evaporator_id="E2",
            observed_mm="0.30",
            reference_mm="0.30",
            evidence_id="after-e2",
        )
        with self.assertRaises(ValueError):
            self.desk.confirm_after_defrost(
                "task-circuit_pair",
                evaporator_id="E3",
                observed_mm="0.60",
                reference_mm="0.59",
                evidence_id="after-e3-bad",
            )
        state = self.desk.inspect("task-circuit_pair")
        self.assertEqual(state.state, "held_after_defrost")
        self.assertEqual(state.outstanding_ids, ("E3",))
        with self.assertRaises(ValueError):
            self.desk.release("task-circuit_pair")

    def test_pending_lists_unreleased_task(self) -> None:
        self._coil()
        self.assertEqual(self.desk.pending()[0]["task_id"], "task-coil")

    def test_held_state_survives_restart(self) -> None:
        self._pair()
        self.desk.confirm_after_defrost(
            "task-circuit_pair",
            evaporator_id="E2",
            observed_mm="0.35",
            reference_mm="0.34",
            evidence_id="after-e2",
        )
        path = self.store.path
        self.store.close()
        reopened = PermitStore(path)
        try:
            desk = ReleaseDeskService(PermitLedgerService(reopened))
            state = desk.inspect("task-circuit_pair")
            self.assertEqual(state.state, "held_after_defrost")
            self.assertEqual(state.outstanding_ids, ("E3",))
            self.assertEqual(state.held_circuit_ids, ("L2",))
        finally:
            reopened.close()


if __name__ == "__main__":
    unittest.main()

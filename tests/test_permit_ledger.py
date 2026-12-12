from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace

from frosttrace.permit_ledger import DeferredDevice, LedgerConflict, PermitStore

from test_probe_intake import pipeline, task_draft


class TestPermitLedger(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = PermitStore(f"{self.temp.name}/ledger.sqlite3")
        _, _, _, self.report = pipeline()
        self.store.save_report(self.report)

    def tearDown(self) -> None:
        self.store.close()
        self.temp.cleanup()

    def test_report_insert_is_idempotent(self) -> None:
        self.assertFalse(self.store.save_report(self.report))
        self.assertEqual(self.store.report(1)["digest"], self.report.digest)

    def test_report_version_conflict_rejected(self) -> None:
        conflict = replace(self.report, digest="different")
        with self.assertRaises(LedgerConflict):
            self.store.save_report(conflict)

    def test_task_requires_saved_report(self) -> None:
        missing = replace(task_draft(), report_version=99)
        with self.assertRaises(LedgerConflict):
            self.store.create_task(missing)

    def test_task_is_persisted(self) -> None:
        draft = task_draft()
        task = self.store.create_task(draft)
        self.assertEqual(task["evaporator_ids"], ["E2"])
        self.assertIsNone(task["claim"])

    def test_same_claim_replays(self) -> None:
        self.store.create_task(task_draft())
        first = self.store.claim("task-coil", "claim-1")
        second = self.store.claim("task-coil", "claim-1")
        self.assertFalse(first.replayed)
        self.assertTrue(second.replayed)

    def test_different_claim_rejected(self) -> None:
        self.store.create_task(task_draft())
        self.store.claim("task-coil", "claim-1")
        with self.assertRaises(LedgerConflict):
            self.store.claim("task-coil", "claim-2")

    def test_reopen_reads_claim(self) -> None:
        self.store.create_task(task_draft())
        self.store.claim("task-coil", "claim-1")
        path = self.store.path
        self.store.close()
        reopened = PermitStore(path)
        try:
            self.assertEqual(reopened.task("task-coil")["claim"]["claim_id"], "claim-1")
        finally:
            reopened.close()
        self.store = PermitStore(":memory:")

    def test_deferred_devices_persist_with_reasons(self) -> None:
        draft = replace(
            task_draft("circuit_pair"),
            deferred=(
                DeferredDevice("E1", "Z-E1", "L1", "under_watch", "0.04 mm under threshold"),
            ),
        )
        task = self.store.create_task(draft)
        self.assertEqual(task["deferred"][0]["evaporator_id"], "E1")
        self.assertEqual(task["deferred"][0]["reason"], "under_watch")
        path = self.store.path
        self.store.close()
        reopened = PermitStore(path)
        try:
            self.assertEqual(
                reopened.task(draft.task_id)["deferred"][0]["detail"],
                "0.04 mm under threshold",
            )
        finally:
            reopened.close()
        self.store = PermitStore(":memory:")

    def test_deferred_member_cannot_overlap_task(self) -> None:
        with self.assertRaises(ValueError):
            replace(
                task_draft(),
                deferred=(
                    DeferredDevice("E2", "Z-E2", "L2", "under_watch", "overlap"),
                ),
            )

    def test_certificate_is_persisted_and_idempotent(self) -> None:
        self.store.create_task(task_draft())
        first = self.store.record_certificate(
            "task-coil",
            certificate_id="release-task-coil",
            policy="coil",
            circuit_ids=("L2",),
            evaporator_ids=("E2",),
            zone_ids=("Z-E2",),
        )
        stamp = first["release"]["released_at"]
        second = self.store.record_certificate(
            "task-coil",
            certificate_id="release-task-coil",
            policy="coil",
            circuit_ids=("L2",),
            evaporator_ids=("E2",),
            zone_ids=("Z-E2",),
        )
        self.assertEqual(second["release"]["released_at"], stamp)
        self.assertEqual(second["release"]["certificate_id"], "release-task-coil")
        self.assertEqual(second["release"]["evaporator_ids"], ["E2"])

    def test_certificate_rejects_wrong_zones(self) -> None:
        self.store.create_task(task_draft())
        with self.assertRaises(LedgerConflict):
            self.store.record_certificate(
                "task-coil",
                certificate_id="release-task-coil",
                policy="coil",
                circuit_ids=("L2",),
                evaporator_ids=("E2",),
                zone_ids=("Z-OTHER",),
            )


if __name__ == "__main__":
    unittest.main()


from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace

from frosttrace.permit_ledger import LedgerConflict, PermitStore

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


if __name__ == "__main__":
    unittest.main()


from __future__ import annotations

import tempfile
import unittest

from frosttrace.app import FrosttraceApp, sample_payload
from frosttrace.defrost_gate import AUTOMATIC_POLICY
from frosttrace.permit_ledger import LedgerConflict
from frosttrace.release_desk import ReleaseDeskService


class TestAppWorkflow(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = f"{self.temp.name}/workflow.sqlite3"
        self.app = FrosttraceApp(self.db)
        self.app.diagnose(sample_payload(), version=1)

    def tearDown(self) -> None:
        self.app.close()
        self.temp.cleanup()

    def test_diagnosis_pins_sample_values(self) -> None:
        report = self.app.ledger.report(1)
        rows = {row["evaporator_id"]: row for row in report["rows"]}
        self.assertEqual(rows["E1"]["corrected_growth_mm"], "0.04")
        self.assertEqual(rows["E1"]["sensor_drift_mm"], "2.18")
        self.assertEqual(rows["E1"]["classification"], "sensor_drift")
        self.assertEqual(rows["E2"]["corrected_growth_mm"], "2.40")
        self.assertEqual(rows["E2"]["classification"], "frost_growth")
        self.assertEqual(rows["E3"]["corrected_growth_mm"], "1.85")
        self.assertEqual(rows["E3"]["classification"], "watch")
        self.assertEqual(report["candidates"], ["E2"])
        for row in report["rows"]:
            self.assertEqual(row["evidence_generation"], 7)

    def test_normal_entry_uses_fixed_pair_policy(self) -> None:
        self.assertEqual(AUTOMATIC_POLICY, "circuit_pair")
        task = self.app.issue_task(report_version=1)
        self.assertEqual(task["task_id"], "defrost-v1-circuit_pair-E2-E3")
        self.assertEqual(task["policy"], "circuit_pair")
        self.assertEqual(task["evaporator_ids"], ["E2", "E3"])
        self.assertEqual(task["circuit_ids"], ["L2"])
        self.assertEqual(task["zone_ids"], ["Z2", "Z3"])
        self.assertEqual(task["slots"], 2)
        deferred = {item["evaporator_id"]: item for item in task["deferred"]}
        self.assertEqual(deferred["E1"]["reason"], "under_watch")
        self.assertNotIn("E3", deferred)

    def test_explicit_policy_preview_does_not_persist(self) -> None:
        preview = self.app.preview_policy(report_version=1, policy="coil")
        self.assertEqual(preview["evaporator_ids"], ["E2"])
        self.assertEqual(preview["watch_ids"], ["E3"])
        self.assertEqual(self.app.tasks(), [])

    def test_explicit_coil_task_keeps_partner_out(self) -> None:
        task = self.app.issue_task(report_version=1, policy="coil")
        self.assertEqual(task["evaporator_ids"], ["E2"])
        self.assertEqual(task["slots"], 1)
        deferred = {item["evaporator_id"]: item for item in task["deferred"]}
        # The spare slot must not be reassigned to the watch partner.
        self.assertEqual(deferred["E3"]["reason"], "under_watch")

    def test_claim_replay_and_uniqueness(self) -> None:
        task = self.app.issue_task(report_version=1)
        task_id = task["task_id"]
        first = self.app.claim(task_id, "shift-1")
        second = self.app.claim(task_id, "shift-1")
        self.assertFalse(first["replayed"])
        self.assertTrue(second["replayed"])
        self.assertEqual(first["claimed_at"], second["claimed_at"])
        with self.assertRaises(LedgerConflict):
            self.app.claim(task_id, "shift-2")

    def test_partner_credential_cannot_jump_queue(self) -> None:
        pair = self.app.issue_task(report_version=1)
        coil = self.app.issue_task(report_version=1, policy="coil")
        self.app.claim(pair["task_id"], "pair-crew")
        self.app.claim(coil["task_id"], "coil-crew")
        # E3 is not part of the coil task and cannot sign against it.
        with self.assertRaises((ValueError, RuntimeError)):
            self.app.after_check(
                coil["task_id"],
                evaporator_id="E3",
                observed_mm="0.20",
                reference_mm="0.20",
                evidence_id="jump-e3",
            )

    def test_pair_hold_then_release_and_restart(self) -> None:
        task = self.app.issue_task(report_version=1)
        task_id = task["task_id"]
        self.app.claim(task_id, "shift-1")
        self.app.after_check(
            task_id,
            evaporator_id="E2",
            observed_mm="0.35",
            reference_mm="0.34",
            evidence_id="after-e2",
        )
        held = self.app.release_state(task_id)
        self.assertEqual(held["state"], "held_after_defrost")
        self.assertEqual(held["held_circuit_ids"], ["L2"])
        self.assertEqual(held["held_zone_ids"], ["Z2", "Z3"])
        with self.assertRaises(ValueError):
            self.app.release(task_id)
        self.app.after_check(
            task_id,
            evaporator_id="E3",
            observed_mm="0.30",
            reference_mm="0.30",
            evidence_id="after-e3",
        )
        released = self.app.release(task_id)
        cert = released["certificate"]
        self.assertEqual(cert["zone_ids"], ["Z2", "Z3"])
        self.assertEqual(cert["circuit_ids"], ["L2"])
        # Reopen the process: obligations and the certificate must survive.
        self.app.close()
        reopened = FrosttraceApp(self.db)
        try:
            stored = reopened.task(task_id)
            self.assertEqual(stored["evaporator_ids"], ["E2", "E3"])
            self.assertEqual(stored["claim"]["claim_id"], "shift-1")
            self.assertEqual(
                sorted(item["evaporator_id"] for item in stored["after_checks"]),
                ["E2", "E3"],
            )
            self.assertEqual(stored["release"]["certificate_id"], cert["certificate_id"])
            self.assertEqual(reopened.release_state(task_id)["state"], "released")
            # Replaying the release after restart returns the same certificate.
            again = reopened.release(task_id)
            self.assertEqual(
                again["certificate"]["released_at"], cert["released_at"]
            )
        finally:
            reopened.close()

    def test_coil_releases_while_partner_remains_undone(self) -> None:
        task = self.app.issue_task(report_version=1, policy="coil")
        task_id = task["task_id"]
        self.app.claim(task_id, "coil-crew")
        self.app.after_check(
            task_id,
            evaporator_id="E2",
            observed_mm="0.30",
            reference_mm="0.30",
            evidence_id="after-e2",
        )
        cert = self.app.release(task_id)["certificate"]
        self.assertEqual(cert["evaporator_ids"], ["E2"])
        self.assertEqual(cert["zone_ids"], ["Z2"])
        deferred = {item["evaporator_id"]: item for item in self.app.task(task_id)["deferred"]}
        self.assertEqual(deferred["E3"]["reason"], "under_watch")

    def test_issue_is_idempotent_and_scope_fixed(self) -> None:
        first = self.app.issue_task(report_version=1)
        second = self.app.issue_task(report_version=1)
        self.assertEqual(first["task_id"], second["task_id"])
        self.assertEqual(first["evaporator_ids"], second["evaporator_ids"])
        self.assertEqual(first["slots"], second["slots"])
        self.assertEqual(first["deferred"], second["deferred"])

    def test_waiting_evidence_devices_are_deferred_with_reason(self) -> None:
        rows = sample_payload()["readings"]
        # E4 lacks a current reference and mixes generations: it must wait.
        rows = rows + [
            {
                "reading_id": "E4-baseline",
                "evaporator_id": "E4",
                "zone_id": "Z4",
                "circuit_id": "L9",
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
                "reading_id": "E4-current",
                "evaporator_id": "E4",
                "zone_id": "Z4",
                "circuit_id": "L9",
                "sensor_id": "S4",
                "sensor_generation": 7,
                "phase": "current",
                "observed_mm": "3.00",
                "reference_mm": None,
                "observed_at": "2026-12-12T09:00:00+08:00",
                "revision": 1,
                "source": "field",
            },
        ]
        self.app.diagnose({"readings": rows}, version=2)
        task = self.app.issue_task(report_version=2)
        deferred = {item["evaporator_id"]: item for item in task["deferred"]}
        self.assertEqual(deferred["E4"]["reason"], "waiting_evidence")
        self.assertNotIn("E4", task["evaporator_ids"])


if __name__ == "__main__":
    unittest.main()

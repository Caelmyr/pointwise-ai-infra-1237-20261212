from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from typing import Any

from frosttrace.app import FrosttraceApp, sample_payload
from frosttrace.http_api import make_server


class TestHttpApi(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = f"{self.temp.name}/http.sqlite3"
        self.app = FrosttraceApp(self.db)
        self.server = make_server(self.app, "127.0.0.1", 24691)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:24691"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.app.close()
        self.temp.cleanup()

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            f"{self.base}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))

    def _get(self, path: str) -> dict[str, Any]:
        with urllib.request.urlopen(f"{self.base}{path}", timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))

    def test_diagnose_task_claim_hold_release_chain(self) -> None:
        result = self._post(
            "/api/diagnose", {"version": 1, "payload": sample_payload()}
        )
        self.assertEqual(result["report"]["candidates"], ["E2"])
        self.assertEqual(
            result["assessment"]["automatic_policy"], "circuit_pair"
        )

        # Normal entry without a policy argument applies the fixed policy.
        task = self._post("/api/tasks", {"report_version": 1})
        self.assertEqual(task["evaporator_ids"], ["E2", "E3"])
        self.assertEqual(task["slots"], 2)
        task_id = task["task_id"]

        # Explicit preview persists nothing and stays available.
        preview = self._post(
            f"/api/tasks/{task_id}/preview",
            {"report_version": 1, "policy": "coil"},
        )
        self.assertEqual(preview["evaporator_ids"], ["E2"])

        claim = self._post(f"/api/tasks/{task_id}/claim", {"claim_id": "s1"})
        self.assertFalse(claim["replayed"])
        replay = self._post(f"/api/tasks/{task_id}/claim", {"claim_id": "s1"})
        self.assertTrue(replay["replayed"])

        self._post(
            f"/api/tasks/{task_id}/after-check",
            {
                "evaporator_id": "E2",
                "observed_mm": "0.35",
                "reference_mm": "0.34",
                "evidence_id": "ae2",
            },
        )
        held = self._get(f"/api/tasks/{task_id}/release")
        self.assertEqual(held["state"], "held_after_defrost")
        self.assertEqual(held["held_circuit_ids"], ["L2"])

        # Different claim id cannot re-occupy the task.
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self._post(f"/api/tasks/{task_id}/claim", {"claim_id": "s2"})
        self.assertEqual(caught.exception.code, 409)

        self._post(
            f"/api/tasks/{task_id}/after-check",
            {
                "evaporator_id": "E3",
                "observed_mm": "0.30",
                "reference_mm": "0.30",
                "evidence_id": "ae3",
            },
        )
        released = self._post(f"/api/tasks/{task_id}/release", {})
        self.assertEqual(
            released["certificate"]["zone_ids"], ["Z2", "Z3"]
        )

    def test_outside_evaporator_returns_conflict(self) -> None:
        self._post("/api/diagnose", {"version": 1, "payload": sample_payload()})
        coil = self._post(
            "/api/tasks", {"report_version": 1, "policy": "coil"}
        )
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self._post(
                f"/api/tasks/{coil['task_id']}/after-check",
                {
                    "evaporator_id": "E3",
                    "observed_mm": "0.20",
                    "reference_mm": "0.20",
                    "evidence_id": "jump",
                },
            )
        self.assertEqual(caught.exception.code, 409)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Reproducible acceptance runs for the frost workbench.

Acceptance 1: the same probe data replayed through the CLI and the HTTP API
pins E1/E2/E3 diagnostics, the unique candidate E2, sensor generation and the
evidence digests.

Acceptance 2: the fixed automatic policy (circuit_pair) forms a real task at
the normal entry; claim and restart keep it readable; partial after-checks
hold the whole L2 circuit and both member zones, and only the complete pair
receives a release certificate. The explicit coil policy is exercised in
parallel to show E2 releasing alone while E3 stays un-defrosted.

Pure standard library. Run with:
    PYTHONPATH=src python3 scripts/acceptance.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
SAMPLE = ROOT / "sample_data" / "probes.json"
FAULTS = ROOT / "sample_data" / "probes_with_faults.json"
TASK_ID = "defrost-v1-circuit_pair-E2-E3"
COIL_TASK_ID = "defrost-v1-coil-E2"

EXPECTED_ROWS = {
    "E1": ("2.22", "0.04", "2.18", "sensor_drift", False, "complete", 7),
    "E2": ("2.42", "2.40", "0.02", "frost_growth", True, "complete", 7),
    "E3": ("1.85", "1.85", "0.00", "watch", False, "complete", 7),
}


def run_cli(db: Path, *args: str) -> dict:
    env = dict(os.environ, PYTHONPATH=str(SRC))
    proc = subprocess.run(
        [sys.executable, "-m", "frosttrace", "--db", str(db), *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def http_post(url: str, body: dict) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def http_get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def check(label: str, condition: bool, detail: str = "") -> None:
    if not condition:
        raise AssertionError(f"FAILED: {label} {detail}")
    print(f"  [ok] {label} {detail}".rstrip())


def assert_report(report: dict, *, channel: str) -> tuple[str, str, str]:
    rows = {row["evaporator_id"]: row for row in report["rows"]}
    for evaporator, expected in EXPECTED_ROWS.items():
        change, growth, drift, classification, candidate, evidence, generation = expected
        actual = rows[evaporator]
        check(
            f"{channel} {evaporator} corrected growth",
            actual["corrected_growth_mm"] == growth,
            f"got {actual['corrected_growth_mm']}",
        )
        check(
            f"{channel} {evaporator} sensor drift",
            actual["sensor_drift_mm"] == drift,
        )
        check(
            f"{channel} {evaporator} classification",
            actual["classification"] == classification,
        )
        check(f"{channel} {evaporator} candidate", actual["candidate"] is candidate)
        check(f"{channel} {evaporator} generation", actual["evidence_generation"] == generation)
        check(f"{channel} {evaporator} evidence", actual["evidence_state"] == evidence)
        check(f"{channel} {evaporator} observed change", actual["observed_change_mm"] == change)
    check(f"{channel} unique candidate", report["candidates"] == ["E2"])
    return report["digest"], report["intake_digest"], report["bridge_digest"]


def acceptance_one(cli_db: Path, http_base: str) -> None:
    print("Acceptance 1: CLI and HTTP replay pin the same diagnosis")
    cli = run_cli(cli_db, "ingest", "--input", str(SAMPLE), "--version", "1")
    cli_digest, cli_intake, cli_bridge = assert_report(cli["report"], channel="CLI")

    payload = json.loads(SAMPLE.read_text(encoding="utf-8"))
    http_result = http_post(
        f"{http_base}/api/diagnose", {"version": 1, "payload": payload}
    )
    http_digest, http_intake, http_bridge = assert_report(
        http_result["report"], channel="HTTP"
    )
    check("report digest identical across entries", cli_digest == http_digest)
    check("intake digest identical across entries", cli_intake == http_intake)
    check("bridge digest identical across entries", cli_bridge == http_bridge)
    check(
        "fixed automatic policy advertised",
        http_result["assessment"]["automatic_policy"] == "circuit_pair",
    )

    # Fault variants must leave E1/E2/E3 untouched and keep evidence-poor
    # devices in waiting rather than treating them as normal.
    fault = run_cli(cli_db, "ingest", "--input", str(FAULTS), "--version", "2")
    rows = {row["evaporator_id"]: row for row in fault["report"]["rows"]}
    for evaporator in ("E1", "E2", "E3"):
        expected = EXPECTED_ROWS[evaporator]
        check(
            f"fault batch keeps {evaporator} growth",
            rows[evaporator]["corrected_growth_mm"] == expected[1],
        )
    check("missing-reference E4 waits", rows["E4"]["classification"] == "waiting")
    check("mixed-generation E5 waits", rows["E5"]["classification"] == "waiting")
    check("large-offset E6 stays finite", rows["E6"]["corrected_growth_mm"] is not None)
    check("candidate still only E2", fault["report"]["candidates"] == ["E2"])


def acceptance_two(cli_db: Path, http_base: str) -> None:
    print("Acceptance 2: fixed pair policy task, claim, hold and release")
    task = run_cli(cli_db, "settle", "--report-version", "1")
    check("automatic task id", task["task_id"] == TASK_ID)
    check("task policy fixed", task["policy"] == "circuit_pair")
    check("task scope E2+E3", task["evaporator_ids"] == ["E2", "E3"])
    check("task slots occupied", task["slots"] == 2)
    check("task circuits", task["circuit_ids"] == ["L2"])
    check("task zones", task["zone_ids"] == ["Z2", "Z3"])
    check(
        "E1 deferred with reason",
        [d["evaporator_id"] for d in task["deferred"]] == ["E1"],
    )

    # Explicit coil preview remains available but creates nothing.
    preview = http_post(
        f"{http_base}/api/tasks/{COIL_TASK_ID}/preview",
        {"report_version": 1, "policy": "coil"},
    )
    check("coil preview scope", preview["evaporator_ids"] == ["E2"])
    check("coil preview watch partner", preview["watch_ids"] == ["E3"])

    first = run_cli(cli_db, "claim", "--task-id", TASK_ID, "--claim-id", "shift-1")
    replay = run_cli(cli_db, "claim", "--task-id", TASK_ID, "--claim-id", "shift-1")
    check("claim recorded once", first["replayed"] is False)
    check("same claim id replays receipt", replay["replayed"] is True)
    check("replay keeps timestamp", replay["claimed_at"] == first["claimed_at"])

    # Restart: a brand new process must read back the claimed task.
    reopened = run_cli(cli_db, "tasks")
    persisted = next(item for item in reopened["tasks"] if item["task_id"] == TASK_ID)
    check("restart reads scope", persisted["evaporator_ids"] == ["E2", "E3"])
    check("restart reads claim", persisted["claim"]["claim_id"] == "shift-1")

    # E2 finishes first: local result readable but L2 and both zones held.
    run_cli(
        cli_db, "after-check", "--task-id", TASK_ID,
        "--evaporator-id", "E2", "--observed", "0.35", "--reference", "0.34",
        "--evidence-id", "after-e2",
    )
    held = http_get(f"{http_base}/api/tasks/{TASK_ID}/release")
    check("partial pair held", held["state"] == "held_after_defrost")
    check("outstanding partner", held["outstanding_ids"] == ["E3"])
    check("L2 circuit held", held["held_circuit_ids"] == ["L2"])
    check("both zones held", held["held_zone_ids"] == ["Z2", "Z3"])
    check(
        "E2 local result readable",
        [r["evaporator_id"] for r in held["local_results"]] == ["E2"],
    )

    # Over-limit E3 after-check is rejected and cannot clear the hold.
    try:
        http_post(
            f"{http_base}/api/tasks/{TASK_ID}/after-check",
            {
                "evaporator_id": "E3",
                "observed_mm": "0.60",
                "reference_mm": "0.59",
                "evidence_id": "after-e3-bad",
            },
        )
        raise AssertionError("over-limit after-check was accepted")
    except urllib.error.HTTPError as exc:
        check("over-limit after-check rejected", exc.code == 409)
    still_held = http_get(f"{http_base}/api/tasks/{TASK_ID}/release")
    check("hold survives rejected check", still_held["state"] == "held_after_defrost")

    # Valid E3 after-check completes the pair and the certificate forms.
    run_cli(
        cli_db, "after-check", "--task-id", TASK_ID,
        "--evaporator-id", "E3", "--observed", "0.30", "--reference", "0.30",
        "--evidence-id", "after-e3",
    )
    released = http_post(f"{http_base}/api/tasks/{TASK_ID}/release", {})
    cert = released["certificate"]
    check("certificate id", cert["certificate_id"] == f"release-{TASK_ID}")
    check("certificate zones", cert["zone_ids"] == ["Z2", "Z3"])
    check("certificate circuits", cert["circuit_ids"] == ["L2"])
    check("certificate members", cert["evaporator_ids"] == ["E2", "E3"])
    again = http_post(f"{http_base}/api/tasks/{TASK_ID}/release", {})
    check(
        "release replay idempotent",
        again["certificate"]["released_at"] == cert["released_at"],
    )

    # Explicit coil policy on a separate wave: E2 releases alone, E3 undone.
    coil = run_cli(cli_db, "settle", "--report-version", "1", "--policy", "coil")
    check("coil task scope", coil["evaporator_ids"] == ["E2"])
    check("coil leaves one slot unused", coil["slots"] == 1)
    deferred = {d["evaporator_id"]: d for d in coil["deferred"]}
    check("coil keeps E3 un-defrosted", deferred["E3"]["reason"] == "under_watch")
    run_cli(cli_db, "claim", "--task-id", COIL_TASK_ID, "--claim-id", "coil-crew")
    run_cli(
        cli_db, "after-check", "--task-id", COIL_TASK_ID,
        "--evaporator-id", "E2", "--observed", "0.30", "--reference", "0.30",
        "--evidence-id", "coil-e2",
    )
    coil_release = run_cli(cli_db, "release", "--task-id", COIL_TASK_ID)
    check(
        "coil releases Z2 only",
        coil_release["certificate"]["zone_ids"] == ["Z2"],
    )


def main() -> int:
    temp = tempfile.TemporaryDirectory()
    cli_db = Path(temp.name) / "acceptance.sqlite3"
    env = dict(os.environ, PYTHONPATH=str(SRC))
    server = subprocess.Popen(
        [
            sys.executable, "-m", "frosttrace",
            "--db", str(cli_db),
            "serve", "--host", "127.0.0.1", "--port", "24690",
        ],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    base = "http://127.0.0.1:24690"
    try:
        for _ in range(50):
            try:
                http_get(f"{base}/healthz")
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("HTTP server did not start")
        # The HTTP wave needs its own report before task work begins.
        http_post(
            f"{base}/api/diagnose",
            {"version": 1, "payload": json.loads(SAMPLE.read_text(encoding="utf-8"))},
        )
        acceptance_one(cli_db, base)
        acceptance_two(cli_db, base)
    finally:
        server.terminate()
        server.wait(timeout=10)
        temp.cleanup()
    print("\nALL ACCEPTANCE CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

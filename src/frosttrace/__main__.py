"""Command-line entry point for the cold-room frost workbench."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any, Sequence

from .app import FrosttraceApp, sample_payload
from .http_api import serve
from .invariant_replay import ReplayService, replay_rows
from .permit_ledger import PermitStore


def _print(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def _demo(database: str) -> None:
    app = FrosttraceApp(database)
    try:
        payload = sample_payload()
        result = app.diagnose(payload, version=1)
        result["observed"] = {
            "candidate_ids": result["report"]["candidates"],
            "automatic_policy": result["assessment"]["automatic_policy"],
        }
        _print(result)
    finally:
        app.close()


def _ingest(database: str, input_path: str, version: int) -> None:
    payload = json.loads(Path(input_path).read_text(encoding="utf-8"))
    app = FrosttraceApp(database)
    try:
        _print(app.diagnose(payload, version=version))
    finally:
        app.close()


def _settle(
    database: str,
    report_version: int,
    policy: str | None,
    capacity: int,
) -> None:
    app = FrosttraceApp(database)
    try:
        _print(app.issue_task(report_version=report_version, policy=policy, capacity=capacity))
    finally:
        app.close()


def _preview(
    database: str,
    report_version: int,
    policy: str,
    capacity: int,
) -> None:
    app = FrosttraceApp(database)
    try:
        _print(app.preview_policy(report_version=report_version, policy=policy, capacity=capacity))
    finally:
        app.close()


def _tasks(database: str) -> None:
    app = FrosttraceApp(database)
    try:
        _print({"tasks": app.tasks()})
    finally:
        app.close()


def _release(database: str, task_id: str) -> None:
    app = FrosttraceApp(database)
    try:
        _print(app.release(task_id))
    finally:
        app.close()


def _claim(database: str, task_id: str, claim_id: str) -> None:
    app = FrosttraceApp(database)
    try:
        _print(app.claim(task_id, claim_id))
    finally:
        app.close()


def _after(
    database: str,
    task_id: str,
    evaporator_id: str,
    observed: str,
    reference: str | None,
    evidence_id: str,
) -> None:
    app = FrosttraceApp(database)
    try:
        _print(
            app.after_check(
                task_id,
                evaporator_id=evaporator_id,
                observed_mm=observed,
                reference_mm=reference,
                evidence_id=evidence_id,
            )
        )
    finally:
        app.close()


def _fuzz(trials: int) -> None:
    _print(ReplayService().verify(trials=trials))


def _bench(readings: int) -> None:
    _print(ReplayService().bench(readings))


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="Cold-room evaporator frost diagnostics")
    root.add_argument("--db", default="frosttrace.sqlite3")
    commands = root.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo")
    demo.add_argument("--db", dest="sub_db")
    ingest = commands.add_parser("ingest")
    ingest.add_argument("--input", required=True)
    ingest.add_argument("--version", type=int, default=1)
    settle = commands.add_parser("settle")
    settle.add_argument("--report-version", type=int, required=True)
    settle.add_argument("--policy", choices=("coil", "circuit_pair"), default=None)
    settle.add_argument("--capacity", type=int, default=2)
    preview = commands.add_parser("preview")
    preview.add_argument("--report-version", type=int, required=True)
    preview.add_argument("--policy", choices=("coil", "circuit_pair"), required=True)
    preview.add_argument("--capacity", type=int, default=2)
    tasks = commands.add_parser("tasks")
    claim = commands.add_parser("claim")
    claim.add_argument("--task-id", required=True)
    claim.add_argument("--claim-id", required=True)
    after = commands.add_parser("after-check")
    after.add_argument("--task-id", required=True)
    after.add_argument("--evaporator-id", required=True)
    after.add_argument("--observed", required=True)
    after.add_argument("--reference")
    after.add_argument("--evidence-id", required=True)
    release = commands.add_parser("release")
    release.add_argument("--task-id", required=True)
    fuzz = commands.add_parser("fuzz")
    fuzz.add_argument("--trials", type=int, default=100)
    bench = commands.add_parser("bench")
    bench.add_argument("--readings", type=int, default=2000)
    server = commands.add_parser("serve")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=24632)
    return root


def run(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    database = getattr(args, "sub_db", None) or args.db
    if args.command == "demo":
        _demo(database)
    elif args.command == "ingest":
        _ingest(database, args.input, args.version)
    elif args.command == "settle":
        _settle(database, args.report_version, args.policy, args.capacity)
    elif args.command == "preview":
        _preview(database, args.report_version, args.policy, args.capacity)
    elif args.command == "tasks":
        _tasks(database)
    elif args.command == "claim":
        _claim(database, args.task_id, args.claim_id)
    elif args.command == "after-check":
        _after(
            database,
            args.task_id,
            args.evaporator_id,
            args.observed,
            args.reference,
            args.evidence_id,
        )
    elif args.command == "release":
        _release(database, args.task_id)
    elif args.command == "fuzz":
        _fuzz(args.trials)
    elif args.command == "bench":
        _bench(args.readings)
    elif args.command == "serve":
        app = FrosttraceApp(database)
        try:
            serve(app, args.host, args.port)
        finally:
            app.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(run())

"""SQLite ledger for reports, defrost tasks, claims and after-checks."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from functools import wraps
from pathlib import Path
from threading import RLock
from typing import Any

from frosttrace.drift_diagnosis import DiagnosisReport

from .contracts import AfterCheck, ClaimReceipt, LedgerConflict, TaskDraft


SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    version INTEGER PRIMARY KEY,
    digest TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    report_version INTEGER NOT NULL,
    report_digest TEXT NOT NULL,
    policy TEXT NOT NULL,
    circuit_ids TEXT NOT NULL,
    evaporator_ids TEXT NOT NULL,
    zone_ids TEXT NOT NULL,
    slots INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(report_version) REFERENCES reports(version)
);
CREATE TABLE IF NOT EXISTS task_deferred (
    task_id TEXT NOT NULL,
    evaporator_id TEXT NOT NULL,
    zone_id TEXT NOT NULL,
    circuit_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    detail TEXT NOT NULL,
    position INTEGER NOT NULL,
    PRIMARY KEY(task_id, evaporator_id),
    FOREIGN KEY(task_id) REFERENCES tasks(task_id)
);
CREATE TABLE IF NOT EXISTS claims (
    claim_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL UNIQUE,
    claimed_at TEXT NOT NULL,
    FOREIGN KEY(task_id) REFERENCES tasks(task_id)
);
CREATE TABLE IF NOT EXISTS after_checks (
    task_id TEXT NOT NULL,
    evaporator_id TEXT NOT NULL,
    observed_mm TEXT NOT NULL,
    reference_mm TEXT,
    evidence_id TEXT NOT NULL,
    accepted INTEGER NOT NULL,
    reason TEXT NOT NULL,
    PRIMARY KEY(task_id, evidence_id),
    FOREIGN KEY(task_id) REFERENCES tasks(task_id)
);
CREATE TABLE IF NOT EXISTS releases (
    task_id TEXT PRIMARY KEY,
    certificate_id TEXT,
    policy TEXT,
    circuit_ids TEXT,
    evaporator_ids TEXT,
    zone_ids TEXT NOT NULL,
    released_at TEXT NOT NULL,
    FOREIGN KEY(task_id) REFERENCES tasks(task_id)
);
"""


def _column_names(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in connection.execute(f"PRAGMA table_info({table})").fetchall()}


def _migrate(connection: sqlite3.Connection) -> None:
    """Upgrade databases created by earlier workbench versions in place."""
    if _column_names(connection, "releases") != {
        "task_id",
        "certificate_id",
        "policy",
        "circuit_ids",
        "evaporator_ids",
        "zone_ids",
        "released_at",
    }:
        connection.execute("ALTER TABLE releases RENAME TO releases_legacy")
        connection.execute(
            """
            CREATE TABLE releases (
                task_id TEXT PRIMARY KEY,
                certificate_id TEXT,
                policy TEXT,
                circuit_ids TEXT,
                evaporator_ids TEXT,
                zone_ids TEXT NOT NULL,
                released_at TEXT NOT NULL,
                FOREIGN KEY(task_id) REFERENCES tasks(task_id)
            )
            """
        )
        connection.execute(
            """
            INSERT INTO releases(
                task_id, certificate_id, policy, circuit_ids,
                evaporator_ids, zone_ids, released_at
            )
            SELECT task_id, NULL, NULL, NULL, NULL, zone_ids, released_at
            FROM releases_legacy
            """
        )
        connection.execute("DROP TABLE releases_legacy")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _locked(method):
    @wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper


class PermitStore:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._lock = RLock()
        self.connection = sqlite3.connect(self.path, timeout=5, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        if self.path != ":memory:":
            self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA foreign_keys=ON")
        self.connection.executescript(SCHEMA)
        with self.connection:
            _migrate(self.connection)
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    @_locked
    def save_report(self, report: DiagnosisReport) -> bool:
        payload = json.dumps(report.canonical(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        with self.connection:
            prior = self.connection.execute("SELECT digest FROM reports WHERE version = ?", (report.version,)).fetchone()
            if prior is not None:
                if prior["digest"] != report.digest:
                    raise LedgerConflict(f"report version {report.version} already differs")
                return False
            self.connection.execute(
                "INSERT INTO reports(version, digest, payload, created_at) VALUES (?, ?, ?, ?)",
                (report.version, report.digest, payload, report.created_at),
            )
        return True

    @_locked
    def report(self, version: int) -> dict[str, Any] | None:
        row = self.connection.execute("SELECT version, digest, payload, created_at FROM reports WHERE version = ?", (version,)).fetchone()
        if row is None:
            return None
        payload = json.loads(row["payload"])
        payload["digest"] = row["digest"]
        payload["created_at"] = row["created_at"]
        return payload

    @_locked
    def create_task(self, draft: TaskDraft) -> dict[str, Any]:
        report = self.connection.execute("SELECT digest FROM reports WHERE version = ?", (draft.report_version,)).fetchone()
        if report is None:
            raise LedgerConflict("report must be stored before a task is issued")
        if report["digest"] != draft.report_digest:
            raise LedgerConflict("task report digest does not match stored report")
        with self.connection:
            prior = self.connection.execute("SELECT * FROM tasks WHERE task_id = ?", (draft.task_id,)).fetchone()
            if prior is not None:
                same = (
                    prior["report_digest"] == draft.report_digest
                    and prior["policy"] == draft.policy
                    and json.loads(prior["evaporator_ids"]) == list(draft.evaporator_ids)
                    and json.loads(prior["circuit_ids"]) == list(draft.circuit_ids)
                    and json.loads(prior["zone_ids"]) == list(draft.zone_ids)
                    and prior["slots"] == draft.slots
                )
                if not same:
                    raise LedgerConflict("task id already names another obligation")
                return self.task(draft.task_id)
            self.connection.execute(
                """
                INSERT INTO tasks(
                    task_id, report_version, report_digest, policy,
                    circuit_ids, evaporator_ids, zone_ids, slots, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    draft.task_id,
                    draft.report_version,
                    draft.report_digest,
                    draft.policy,
                    json.dumps(draft.circuit_ids),
                    json.dumps(draft.evaporator_ids),
                    json.dumps(draft.zone_ids),
                    draft.slots,
                    _now(),
                ),
            )
            for position, item in enumerate(draft.deferred):
                self.connection.execute(
                    """
                    INSERT INTO task_deferred(
                        task_id, evaporator_id, zone_id, circuit_id,
                        reason, detail, position
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        draft.task_id,
                        item.evaporator_id,
                        item.zone_id,
                        item.circuit_id,
                        item.reason,
                        item.detail,
                        position,
                    ),
                )
        return self.task(draft.task_id)

    @_locked
    def deferred(self, task_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT evaporator_id, zone_id, circuit_id, reason, detail
            FROM task_deferred WHERE task_id = ? ORDER BY position
            """,
            (task_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    @_locked
    def task(self, task_id: str) -> dict[str, Any]:
        row = self.connection.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
        if row is None:
            raise KeyError(task_id)
        task = dict(row)
        for key in ("circuit_ids", "evaporator_ids", "zone_ids"):
            task[key] = json.loads(task[key])
        claim = self.connection.execute("SELECT claim_id, claimed_at FROM claims WHERE task_id = ?", (task_id,)).fetchone()
        task["claim"] = None if claim is None else dict(claim)
        task["after_checks"] = self.after_checks(task_id)
        task["deferred"] = self.deferred(task_id)
        release = self.connection.execute(
            """
            SELECT certificate_id, policy, circuit_ids, evaporator_ids,
                   zone_ids, released_at
            FROM releases WHERE task_id = ?
            """,
            (task_id,),
        ).fetchone()
        task["release"] = None if release is None else {
            "certificate_id": release["certificate_id"],
            "policy": release["policy"],
            "circuit_ids": json.loads(release["circuit_ids"]) if release["circuit_ids"] else [],
            "evaporator_ids": json.loads(release["evaporator_ids"]) if release["evaporator_ids"] else [],
            "zone_ids": json.loads(release["zone_ids"]),
            "released_at": release["released_at"],
        }
        return task

    @_locked
    def claim(self, task_id: str, claim_id: str) -> ClaimReceipt:
        if not claim_id:
            raise ValueError("claim id is required")
        with self.connection:
            task = self.connection.execute("SELECT task_id FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
            if task is None:
                raise KeyError(task_id)
            prior = self.connection.execute("SELECT claim_id, claimed_at FROM claims WHERE task_id = ?", (task_id,)).fetchone()
            if prior is not None:
                if prior["claim_id"] != claim_id:
                    raise LedgerConflict("task has already been claimed")
                return ClaimReceipt(task_id, claim_id, prior["claimed_at"], True)
            stamp = _now()
            self.connection.execute(
                "INSERT INTO claims(claim_id, task_id, claimed_at) VALUES (?, ?, ?)",
                (claim_id, task_id, stamp),
            )
        return ClaimReceipt(task_id, claim_id, stamp, False)

    @_locked
    def add_after_check(self, check: AfterCheck) -> bool:
        with self.connection:
            task = self.connection.execute("SELECT evaporator_ids FROM tasks WHERE task_id = ?", (check.task_id,)).fetchone()
            if task is None:
                raise KeyError(check.task_id)
            members = set(json.loads(task["evaporator_ids"]))
            if check.evaporator_id not in members:
                raise LedgerConflict("after-check evaporator is outside the task")
            prior = self.connection.execute("SELECT * FROM after_checks WHERE task_id = ? AND evidence_id = ?", (check.task_id, check.evidence_id)).fetchone()
            if prior is not None:
                same = (
                    prior["evaporator_id"] == check.evaporator_id
                    and prior["observed_mm"] == str(check.observed_mm)
                    and prior["accepted"] == int(check.accepted)
                )
                if not same:
                    raise LedgerConflict("after-check evidence id already differs")
                return False
            self.connection.execute(
                """
                INSERT INTO after_checks(
                    task_id, evaporator_id, observed_mm, reference_mm,
                    evidence_id, accepted, reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    check.task_id,
                    check.evaporator_id,
                    str(check.observed_mm),
                    None if check.reference_mm is None else str(check.reference_mm),
                    check.evidence_id,
                    int(check.accepted),
                    check.reason,
                ),
            )
        return True

    @_locked
    def after_checks(self, task_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute("SELECT * FROM after_checks WHERE task_id = ? ORDER BY evaporator_id, evidence_id", (task_id,)).fetchall()
        return [
            {
                "evaporator_id": row["evaporator_id"],
                "observed_mm": row["observed_mm"],
                "reference_mm": row["reference_mm"],
                "evidence_id": row["evidence_id"],
                "accepted": bool(row["accepted"]),
                "reason": row["reason"],
            }
            for row in rows
        ]

    @_locked
    def record_certificate(
        self,
        task_id: str,
        *,
        certificate_id: str,
        policy: str,
        circuit_ids: tuple[str, ...],
        evaporator_ids: tuple[str, ...],
        zone_ids: tuple[str, ...],
    ) -> dict[str, Any]:
        with self.connection:
            task = self.connection.execute(
                "SELECT zone_ids FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            if task is None:
                raise KeyError(task_id)
            expected = tuple(json.loads(task["zone_ids"]))
            if tuple(zone_ids) != expected:
                raise LedgerConflict("release zones do not match task")
            stamp = _now()
            self.connection.execute(
                """
                INSERT OR IGNORE INTO releases(
                    task_id, certificate_id, policy, circuit_ids,
                    evaporator_ids, zone_ids, released_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    certificate_id,
                    policy,
                    json.dumps(circuit_ids),
                    json.dumps(evaporator_ids),
                    json.dumps(zone_ids),
                    stamp,
                ),
            )
        return self.task(task_id)

    @_locked
    def pending_tasks(self) -> list[dict[str, Any]]:
        rows = self.connection.execute("SELECT t.task_id FROM tasks t LEFT JOIN releases r ON r.task_id = t.task_id WHERE r.task_id IS NULL ORDER BY t.task_id").fetchall()
        return [self.task(row["task_id"]) for row in rows]


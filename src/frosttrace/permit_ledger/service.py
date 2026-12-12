"""Permit ledger service facade."""

from __future__ import annotations

from typing import Any

from frosttrace.drift_diagnosis import DiagnosisReport

from .contracts import AfterCheck, ClaimReceipt, TaskDraft
from .store import PermitStore


class PermitLedgerService:
    def __init__(self, store: PermitStore) -> None:
        self.store = store

    def save_report(self, report: DiagnosisReport) -> dict[str, Any]:
        inserted = self.store.save_report(report)
        return {"inserted": inserted, "version": report.version, "digest": report.digest}

    def issue(self, draft: TaskDraft) -> dict[str, Any]:
        return self.store.create_task(draft)

    def claim(self, task_id: str, claim_id: str) -> ClaimReceipt:
        return self.store.claim(task_id, claim_id)

    def after_check(self, check: AfterCheck) -> dict[str, Any]:
        inserted = self.store.add_after_check(check)
        return {"inserted": inserted, "task": self.store.task(check.task_id)}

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
        return self.store.record_certificate(
            task_id,
            certificate_id=certificate_id,
            policy=policy,
            circuit_ids=circuit_ids,
            evaporator_ids=evaporator_ids,
            zone_ids=zone_ids,
        )
    def deferred(self, task_id: str) -> list[dict[str, Any]]:
        return self.store.deferred(task_id)

    def task(self, task_id: str) -> dict[str, Any]:
        return self.store.task(task_id)

    def pending(self) -> list[dict[str, Any]]:
        return self.store.pending_tasks()

    def report(self, version: int) -> dict[str, Any]:
        payload = self.store.report(version)
        if payload is None:
            raise KeyError(version)
        return payload


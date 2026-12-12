"""Replay and benchmark service facade."""

from __future__ import annotations

import statistics
import time
import tracemalloc
from typing import Any, Mapping, Sequence

from .replay import fuzz, replay, replay_rows, translated_rows


class ReplayService:
    def verify(
        self,
        rows: Sequence[Mapping[str, Any]] | None = None,
        *,
        trials: int = 20,
        seed: int = 1734,
    ) -> dict[str, Any]:
        selected = tuple(rows or replay_rows())
        result = fuzz(selected, trials=trials, seed=seed)
        shifted = replay(translated_rows(selected, offset_hours=3), partitions=5)
        return {
            **result.as_dict(),
            "timestamp_translation_stable": (
                shifted.candidate_ids,
                shifted.rows,
            )
            == (
                result.baseline.candidate_ids,
                result.baseline.rows,
            ),
        }

    def bench(self, readings: int = 2000) -> dict[str, Any]:
        if readings <= 0:
            raise ValueError("readings must be positive")
        base = replay_rows()
        workload = list(base)
        while len(workload) < readings:
            source = base[len(workload) % len(base)]
            item = dict(source)
            item["reading_id"] = f"{source['reading_id']}-{len(workload)}"
            workload.append(item)
        workload = workload[:readings]
        samples: list[float] = []
        tracemalloc.start()
        started = time.perf_counter()
        for _ in range(5):
            call_started = time.perf_counter()
            replay(workload, partitions=7)
            samples.append((time.perf_counter() - call_started) * 1000)
        elapsed = (time.perf_counter() - started) * 1000
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        ordered = sorted(samples)
        p95 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]
        return {
            "readings": len(workload),
            "elapsed_ms": round(elapsed, 3),
            "p95_ms": round(p95, 3),
            "mean_ms": round(statistics.fmean(samples), 3),
            "peak_kib": round(peak / 1024, 1),
            "throughput": round(len(workload) * 5 / (elapsed / 1000), 2),
        }


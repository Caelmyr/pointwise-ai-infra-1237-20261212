"""Numerically stable one-pass summaries for frost observations."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from decimal import Decimal
from typing import Iterable

from frosttrace.probe_intake import ProbeReading

from .contracts import MomentSummary, MomentsResult


class OnlineMoments:
    """Keep count, center and centered spread without retraining prior values."""

    def __init__(self) -> None:
        self.count = 0
        self.mean = Decimal("0")
        self._m2 = Decimal("0")
        self.minimum: Decimal | None = None
        self.maximum: Decimal | None = None

    def update(self, value: Decimal) -> None:
        if not value.is_finite():
            raise ValueError("moment input must be finite")
        self.count += 1
        if self.minimum is None or value < self.minimum:
            self.minimum = value
        if self.maximum is None or value > self.maximum:
            self.maximum = value
        delta = value - self.mean
        self.mean += delta / Decimal(self.count)
        self._m2 += delta * (value - self.mean)

    @property
    def variance(self) -> Decimal:
        if self.count < 2:
            return Decimal("0")
        value = self._m2 / Decimal(self.count - 1)
        return value if value > 0 else Decimal("0")

    @property
    def deviation(self) -> Decimal:
        return self.variance.sqrt()

    def reset(self) -> None:
        self.__init__()


def _summary(
    evaporator_id: str,
    phase: str,
    values: tuple[Decimal, ...],
) -> MomentSummary:
    moments = OnlineMoments()
    for value in values:
        moments.update(value)
    if not values:
        return MomentSummary(
            evaporator_id,
            phase,
            0,
            None,
            None,
            None,
            None,
            False,
            "empty_phase",
        )
    return MomentSummary(
        evaporator_id=evaporator_id,
        phase=phase,
        count=len(values),
        mean_mm=moments.mean,
        deviation_mm=moments.deviation,
        minimum_mm=moments.minimum,
        maximum_mm=moments.maximum,
        stable=moments.mean.is_finite() and moments.deviation.is_finite(),
        reason="stable" if moments.deviation.is_finite() else "non_finite",
    )


def summarize(readings: Iterable[ProbeReading]) -> MomentsResult:
    grouped: dict[tuple[str, str], list[Decimal]] = defaultdict(list)
    for reading in readings:
        grouped[(reading.evaporator_id, reading.phase)].append(reading.observed_mm)
    summaries = tuple(
        _summary(evaporator_id, phase, tuple(grouped[(evaporator_id, phase)]))
        for evaporator_id, phase in sorted(grouped)
    )
    payload = [item.as_dict() for item in summaries]
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    return MomentsResult(summaries, digest)


def spread_ratio(
    baseline: MomentSummary,
    current: MomentSummary,
    floor: Decimal = Decimal("0.001"),
) -> Decimal | None:
    """Return a bounded comparison only when both groups have usable spread."""
    if (
        baseline.deviation_mm is None
        or current.deviation_mm is None
        or not baseline.stable
        or not current.stable
    ):
        return None
    left = max(baseline.deviation_mm, floor)
    right = max(current.deviation_mm, floor)
    ratio = current.deviation_mm / left
    inverse = baseline.deviation_mm / right
    if not ratio.is_finite() or not inverse.is_finite():
        return None
    return ratio


def center_shift(baseline: MomentSummary, current: MomentSummary) -> Decimal | None:
    if baseline.mean_mm is None or current.mean_mm is None:
        return None
    value = current.mean_mm - baseline.mean_mm
    return value if value.is_finite() else None


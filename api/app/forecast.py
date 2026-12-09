"""Demand forecast: a small model trained on SIMULATED usage history.

The simple rule assumes a ward keeps using stock at its current rate. Real wards don't: usage is
lower at night, and a surge usually eases off over a few hours. The model learns both from
simulated history, so judges can compare it with the simple rule on the dashboard. The history is
made up; say so whenever the numbers are shown.

Inputs per prediction: hours ahead, hour of day of that future hour, the ward's current rate
(last few hours) and its typical rate. Output: expected sets used in that future hour.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

HORIZON_HOURS = 24
HISTORY_DAYS = 42
TEST_DAYS = 7
SEED = 7


def daily_profile(hour: float) -> float:
    """Typical-day multiplier: busiest early afternoon, quietest around 3-4 AM (mean 1)."""
    return 1 + 0.35 * math.cos(2 * math.pi * (hour - 14) / 24)


def _simulate_ward(rng: np.random.Generator, typical: float, hours: int) -> tuple[np.ndarray, np.ndarray]:
    """Hourly usage for one ward (daily pattern, surges that hold then ease off, random noise),
    plus the rate staff would measure each hour (shelf counts and scans: the true rate within ~10%)."""
    usage = np.zeros(hours)
    measured = np.zeros(hours)
    surge, hold = 1.0, 0
    for t in range(hours):
        if hold > 0:
            hold -= 1  # a surge holds for a while (a busy shift, a run of admissions)...
        elif surge > 1.05:
            surge = 1 + (surge - 1) * 0.8  # ...then eases off by ~20% an hour
        elif rng.random() < 0.02:
            surge, hold = rng.uniform(2, 6), int(rng.integers(6, 19))
        expected = typical * daily_profile(t % 24) * surge
        usage[t] = rng.poisson(expected)
        measured[t] = expected * rng.normal(1, 0.1)
    return usage, np.maximum(measured, 0)


def _features(hours_ahead: np.ndarray, target_hour: np.ndarray, recent: np.ndarray, typical: np.ndarray) -> np.ndarray:
    angle = 2 * np.pi * target_hour / 24
    return np.column_stack(
        [hours_ahead, np.sin(angle), np.cos(angle), recent, typical, recent / np.maximum(typical, 0.01)]
    )


def _samples(usage: np.ndarray, measured: np.ndarray, typical: float, start: int, end: int):
    """(features, target, simple-rule guess) for every hour t in [start, end) and 1..HORIZON hours ahead."""
    rows, targets, simple = [], [], []
    for t in range(max(start, 1), min(end, len(usage) - HORIZON_HOURS)):
        recent = measured[t - 1]  # the rate staff measured in the last hour
        for k in range(1, HORIZON_HOURS + 1):
            rows.append((k, (t + k - 1) % 24, recent, typical))
            targets.append(usage[t + k - 1])
            simple.append(recent)
    r = np.array(rows, dtype=float)
    return _features(r[:, 0], r[:, 1], r[:, 2], r[:, 3]), np.array(targets), np.array(simple)


@dataclass(frozen=True)
class Metrics:
    model_mae: float  # average error in sets per hour on held-out simulated days
    simple_mae: float
    train_rows: int


class Forecaster:
    def __init__(self) -> None:
        rng = np.random.default_rng(SEED)
        hours = HISTORY_DAYS * 24
        split = (HISTORY_DAYS - TEST_DAYS) * 24
        typicals = [0.1, 0.5, 1, 2, 3, 4, 6, 8, 11, 15]  # a spread of ward sizes
        train_x, train_y, test_x, test_y, test_simple = [], [], [], [], []
        for typical in typicals:
            usage, measured = _simulate_ward(rng, typical, hours)
            x, y, _ = _samples(usage, measured, typical, 0, split)
            train_x.append(x)
            train_y.append(y)
            x, y, s = _samples(usage, measured, typical, split, hours)
            test_x.append(x)
            test_y.append(y)
            test_simple.append(s)
        x, y = np.vstack(train_x), np.concatenate(train_y)
        self.model = HistGradientBoostingRegressor(max_iter=150, learning_rate=0.1, random_state=SEED)
        self.model.fit(x, y)

        tx, ty, ts = np.vstack(test_x), np.concatenate(test_y), np.concatenate(test_simple)
        self.metrics = Metrics(
            model_mae=float(np.abs(self.model.predict(tx) - ty).mean()),
            simple_mae=float(np.abs(ts - ty).mean()),
            train_rows=len(y),
        )

    def curve(self, now_hour: float, recent: float, typical: float, hours: int = HORIZON_HOURS) -> list[float]:
        """Expected usage for each of the next `hours` hours, starting now."""
        k = np.arange(1, hours + 1, dtype=float)
        target_hour = (now_hour + k - 1) % 24
        x = _features(k, target_hour, np.full(hours, recent), np.full(hours, typical))
        return [max(0.0, float(v)) for v in self.model.predict(x)]


@lru_cache(maxsize=1)
def get() -> Forecaster:
    """Trained once per process (a couple of seconds), then reused."""
    return Forecaster()

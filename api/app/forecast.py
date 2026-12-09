"""Daily demand forecast per location and item, from usage history.

History = the simulated 90 days in usage_daily plus every "use" recorded in the ledger since. The
model (gradient boosting) predicts each of the next 7 days from: recent averages (7 and 28 days),
yesterday, the location's typical use, day of week and how far ahead. The simple rule it is
compared with assumes the last 7 days' average continues.

Accuracy is measured honestly: the model is also trained without the last 14 days, and both are
scored on those held-out days. The history is simulated, and the screens say so.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sqlalchemy import Date, cast, func, literal_column, select
from sqlalchemy.orm import Session

from app import clock
from app.models import Movement, ParLevel, UsageDaily

HORIZON = 7
WARMUP = 28  # days of history needed before a day can be used for training
TEST_DAYS = 14


def daily_history(session: Session, days: int = 90) -> tuple[date, dict[tuple[int, int], np.ndarray], dict[tuple[int, int], float]]:
    """(first day, {(location, item): daily use up to yesterday}, {(location, item): typical daily use})."""
    today = clock.today()
    start = today - timedelta(days=days)
    n = days
    typical = {(p.location_id, p.item_id): float(p.typical_daily_use) for p in session.scalars(select(ParLevel))}
    series: dict[tuple[int, int], np.ndarray] = defaultdict(lambda: np.zeros(n))
    for key in typical:
        series[key] = np.zeros(n)

    for u in session.scalars(select(UsageDaily).where(UsageDaily.day >= start, UsageDaily.day < today)):
        series[(u.location_id, u.item_id)][(u.day - start).days] += u.qty

    # Use recorded in the ledger, by Malaysia date.
    # A literal, not a bound parameter: GROUP BY must match the selected expression exactly.
    local_day = cast(func.timezone(literal_column("'Asia/Kuala_Lumpur'"), Movement.occurred_at), Date)
    rows = session.execute(
        select(Movement.from_location_id, Movement.item_id, local_day, func.sum(Movement.qty))
        .where(Movement.kind == "use", local_day >= start, local_day < today)
        .group_by(Movement.from_location_id, Movement.item_id, local_day)
    )
    for loc, item, day, q in rows:
        series[(loc, item)][(day - start).days] += q
    return start, dict(series), typical


def _features(avg7, avg28, last1, typical, dow, k) -> np.ndarray:
    return np.column_stack([avg7, avg28, last1, typical, np.sin(2 * np.pi * dow / 7), np.cos(2 * np.pi * dow / 7), k])


def _samples(start: date, series: dict, typical: dict, until: int):
    """Training rows from every series, using days before index `until` only."""
    X, y = [], []
    for key, s in series.items():
        typ = typical.get(key, float(s.mean()))
        for t in range(WARMUP, until - HORIZON + 1):
            avg7, avg28, last1 = s[t - 7 : t].mean(), s[t - 28 : t].mean(), s[t - 1]
            for k in range(1, HORIZON + 1):
                dow = (start + timedelta(days=t + k - 1)).weekday()
                X.append((avg7, avg28, last1, typ, dow, k))
                y.append(s[t + k - 1])
    a = np.array(X, dtype=float)
    return _features(*a.T), np.array(y, dtype=float)


@dataclass
class Metrics:
    model_mae: float  # average error, units per day, on the held-out days
    simple_mae: float
    series: int
    train_rows: int
    test_days: int
    history_days: int


class Forecaster:
    def __init__(self, session: Session) -> None:
        self.start, self.series, self.typical = daily_history(session)
        n = len(next(iter(self.series.values()))) if self.series else 0
        self.n = n
        self.model = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.08, random_state=7)
        self.metrics = self._evaluate(n)
        X, y = _samples(self.start, self.series, self.typical, n)
        self.model.fit(X, y)
        self.metrics.train_rows = len(y)
        self.trained_on = clock.today()

    def _evaluate(self, n: int) -> Metrics:
        """Train without the last TEST_DAYS, score both methods on them."""
        cut = n - TEST_DAYS
        X, y = _samples(self.start, self.series, self.typical, cut)
        held = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.08, random_state=7).fit(X, y)
        errs_model, errs_simple = [], []
        for key, s in self.series.items():
            typ = self.typical.get(key, float(s.mean()))
            for t in range(cut, n - HORIZON + 1):
                avg7, avg28, last1 = s[t - 7 : t].mean(), s[t - 28 : t].mean(), s[t - 1]
                ks = np.arange(1, HORIZON + 1)
                dows = np.array([(self.start + timedelta(days=int(t + k - 1))).weekday() for k in ks])
                pred = held.predict(_features(np.full(HORIZON, avg7), np.full(HORIZON, avg28), np.full(HORIZON, last1),
                                              np.full(HORIZON, typ), dows, ks))
                actual = s[t : t + HORIZON]
                errs_model.extend(np.abs(pred - actual))
                errs_simple.extend(np.abs(avg7 - actual))
        return Metrics(float(np.mean(errs_model)), float(np.mean(errs_simple)), len(self.series), 0, TEST_DAYS, n)

    def recent(self, key: tuple[int, int]) -> tuple[float, float, float]:
        s = self.series.get(key)
        if s is None or len(s) < 28:
            return 0.0, 0.0, 0.0
        return float(s[-7:].mean()), float(s[-28:].mean()), float(s[-1])

    def daily(self, keys: list[tuple[int, int]]) -> dict[tuple[int, int], np.ndarray]:
        """Expected use for today and the next 6 days, per key (one model call for all)."""
        if not keys:
            return {}
        today = clock.today()
        rows = []
        for key in keys:
            avg7, avg28, last1 = self.recent(key)
            typ = self.typical.get(key, avg28)
            for k in range(1, HORIZON + 1):
                rows.append((avg7, avg28, last1, typ, (today + timedelta(days=k - 1)).weekday(), k))
        a = np.array(rows, dtype=float)
        pred = np.maximum(self.model.predict(_features(*a.T)), 0)
        return {key: pred[i * HORIZON : (i + 1) * HORIZON] for i, key in enumerate(keys)}


_cached: Forecaster | None = None


def get(session: Session) -> Forecaster:
    """Trained once a day (a few seconds), then reused."""
    global _cached
    if _cached is None or _cached.trained_on != clock.today():
        _cached = Forecaster(session)
    return _cached


def reset() -> None:
    """Forget the trained model (after reseeding the database)."""
    global _cached
    _cached = None

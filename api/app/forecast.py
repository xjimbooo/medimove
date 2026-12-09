"""Daily demand forecast per location and item, from usage history.

History = the simulated 90 days in usage_daily plus every "use" recorded in the ledger since. The
model (gradient boosting) predicts each of the next 7 days from: recent averages (7 and 28 days),
yesterday, the location's typical use, day of week and how far ahead. Everything is relative to the
typical use (items range from under 1 to 80 a day), and the Poisson loss predicts the average use,
which is what stock planning needs. The simple rule it is compared with assumes the last 7 days'
average continues.

Accuracy is measured honestly, and over several windows so one unusual fortnight doesn't decide it:
for each of the last 3 two-week windows, a model trained only on the days before it is scored on it.
The history is simulated, and the screens say so.
"""

from __future__ import annotations

import threading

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
FOLDS = 3  # scored windows of TEST_DAYS each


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


def _scale(typical) -> np.ndarray:
    return np.maximum(np.asarray(typical, dtype=float), 0.1)


def _features(avg7, avg28, last1, typical, dow, k) -> np.ndarray:
    """Recent use relative to the typical use, so one model fits slow and busy items alike."""
    typ = _scale(typical)
    return np.column_stack([avg7 / typ, avg28 / typ, last1 / typ, np.log(typ), dow >= 5, dow, k])


def _model() -> HistGradientBoostingRegressor:
    # Poisson loss: predicts the average of a count, never negative.
    return HistGradientBoostingRegressor(loss="poisson", max_iter=200, learning_rate=0.08, random_state=7)


def _rows(start: date, series: dict, typical: dict, lo: int, hi: int, test: bool = False):
    """(raw inputs, actual use). Training: origins lo..hi whose 7 days all fall before hi.
    Test: every origin in [lo, hi), with the days ahead that exist."""
    X, y = [], []
    for key, s in series.items():
        typ = typical.get(key, float(s.mean()))
        origins = range(max(WARMUP, lo), hi) if test else range(max(WARMUP, lo), hi - HORIZON + 1)
        for t in origins:
            avg7, avg28, last1 = s[t - 7 : t].mean(), s[t - 28 : t].mean(), s[t - 1]
            for k in range(1, HORIZON + 1):
                if t + k - 1 >= len(s):
                    break
                dow = (start + timedelta(days=t + k - 1)).weekday()
                X.append((avg7, avg28, last1, typ, dow, k))
                y.append(s[t + k - 1])
    return np.array(X, dtype=float).reshape(-1, 6), np.array(y, dtype=float)


def _fit(start: date, series: dict, typical: dict, until: int) -> HistGradientBoostingRegressor:
    """A model trained on days before index `until` only (target relative to typical use)."""
    X, y = _rows(start, series, typical, 0, until)
    return _model().fit(_features(*X.T), y / _scale(X[:, 3]))


def _predict(model: HistGradientBoostingRegressor, X: np.ndarray) -> np.ndarray:
    return np.maximum(model.predict(_features(*X.T)) * _scale(X[:, 3]), 0)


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
        self.metrics = self._evaluate(n)
        self.model = _fit(self.start, self.series, self.typical, n)
        self.metrics.train_rows = len(_rows(self.start, self.series, self.typical, 0, n)[1])
        self.trained_on = clock.today()

    def _evaluate(self, n: int) -> Metrics:
        """For each of the last FOLDS windows: train on the days before it, score both methods on it."""
        errs_model, errs_simple = [], []
        for fold in range(FOLDS):
            cut = n - TEST_DAYS * (fold + 1)
            held = _fit(self.start, self.series, self.typical, cut)
            X, actual = _rows(self.start, self.series, self.typical, cut, cut + TEST_DAYS, test=True)
            errs_model.extend(np.abs(_predict(held, X) - actual))
            errs_simple.extend(np.abs(X[:, 0] - actual))  # the simple rule: last 7 days' average
        return Metrics(float(np.mean(errs_model)), float(np.mean(errs_simple)), len(self.series), 0,
                       TEST_DAYS * FOLDS, n)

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
        pred = _predict(self.model, np.array(rows, dtype=float))
        return {key: pred[i * HORIZON : (i + 1) * HORIZON] for i, key in enumerate(keys)}


_cached: Forecaster | None = None
# One training at a time: when the day changes, every request arriving at once would otherwise
# train its own copy and starve the CPU. The others wait, then reuse the fresh model.
_training = threading.Lock()


def get(session: Session) -> Forecaster:
    """Trained once a day (a few seconds), then reused."""
    global _cached
    if _cached is not None and _cached.trained_on == clock.today():
        return _cached
    with _training:
        if _cached is None or _cached.trained_on != clock.today():
            _cached = Forecaster(session)
        return _cached


def reset() -> None:
    """Forget the trained model (after reseeding the database)."""
    global _cached
    _cached = None

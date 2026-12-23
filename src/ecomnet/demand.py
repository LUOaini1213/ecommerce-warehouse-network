"""Weekly orders per state: four forecasting methods and a fair way to compare them.

Every method gets a table of past weeks (rows) by state (columns) and returns a forecast for the
next `horizon` weeks. A forecast made in week t may only use weeks before t.
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

YEAR = 52


def weekly_table(frame, states, first_week, last_week):
    """Turn (week, state, orders) rows into a weeks x states table without gaps."""
    weeks = pd.date_range(first_week, last_week, freq="W-MON")
    table = frame.assign(week=pd.to_datetime(frame.week)).pivot_table(
        index="week", columns="state", values="orders", aggfunc="sum")
    return table.reindex(index=weeks, columns=states).fillna(0.0)


def same_week_last_year(past, horizon):
    if len(past) < YEAR:
        return None
    values = past.to_numpy()
    return np.stack([values[len(values) - YEAR + h] for h in range(horizon)])


def recent_average(past, horizon, weeks=4):
    return np.tile(past.to_numpy()[-weeks:].mean(axis=0), (horizon, 1))


def smooth(values, alpha):
    """Exponential smoothing. Returns the level before each week and the level after the last one."""
    level = values[0].astype(float)
    before = np.empty_like(values, dtype=float)
    for t, row in enumerate(values):
        before[t] = level
        level = alpha * row + (1 - alpha) * level
    return before, level


def best_alpha(values, warm_up=8, choices=(0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8)):
    """Pick the smoothing weight with the smallest one-week-ahead error in the past."""
    def past_error(alpha):
        before, _ = smooth(values, alpha)
        return np.abs(values[warm_up:] - before[warm_up:]).sum()
    return min(choices, key=past_error)


def exponential_smoothing(past, horizon):
    values = past.to_numpy()
    _, level = smooth(values, best_alpha(values))
    return np.tile(level, (horizon, 1))


def _features(values, t, horizon_step, state_index):
    recent = values[:t]
    base = recent[-8:].mean(axis=0) + 0.5
    return np.column_stack([
        recent[-1] / base, recent[-2:].mean(axis=0) / base, recent[-4:].mean(axis=0) / base,
        recent[-12:].mean(axis=0) / base, np.full(values.shape[1], horizon_step),
        state_index, np.log(base),
    ]), base


def boosted_trees(past, horizon, seed=7):
    """One model for all states. It learns next weeks as a multiple of the last 8-week average."""
    values = past.to_numpy()
    index = np.arange(values.shape[1])
    rows, targets, weights = [], [], []
    for t in range(12, len(values)):
        for h in range(horizon):
            if t + h >= len(values):
                break
            features, base = _features(values, t, h, index)
            rows.append(features)
            targets.append(values[t + h] / base)
            weights.append(base)
    model = HistGradientBoostingRegressor(max_iter=120, learning_rate=0.05, min_samples_leaf=40, random_state=seed)
    model.fit(np.concatenate(rows), np.concatenate(targets), sample_weight=np.concatenate(weights))
    out = []
    for h in range(horizon):
        features, base = _features(values, len(values), h, index)
        out.append(np.maximum(model.predict(features) * base, 0.0))
    return np.stack(out)


METHODS = {
    "去年同一周": same_week_last_year,
    "最近 4 周平均": recent_average,
    "指数平滑": exponential_smoothing,
    "梯度提升树（机器学习）": boosted_trees,
}


def start_weeks(table, first, horizon=8):
    """Every week from `first` on that still has `horizon` weeks of orders after it.

    A few hand-picked start weeks would make the error depend on luck: neighbouring starts differ by a factor of six."""
    last = table.index[len(table) - horizon]
    return [week for week in table.index if pd.Timestamp(first) <= week <= last]


def backtest(table, starts, horizon=8, methods=METHODS):
    """Forecast from several start weeks, each time using only the weeks before the start."""
    out = []
    for start in starts:
        t = table.index.get_loc(pd.Timestamp(start))
        actual = table.to_numpy()[t:t + horizon]
        if len(actual) < horizon:
            raise ValueError(f"not enough weeks after {start}")
        for name, method in methods.items():
            guess = method(table.iloc[:t], horizon)
            if guess is None:
                continue
            out.append({
                "start": str(pd.Timestamp(start).date()), "method": name,
                "week_error": float(np.abs(guess - actual).sum() / actual.sum()),
                "total_error": float(np.abs(guess.sum(axis=0) - actual.sum(axis=0)).sum() / actual.sum()),
                "country_bias": float(guess.sum() / actual.sum() - 1),
            })
    return pd.DataFrame(out)


def weekly_swings(table, window=8):
    """Real week-to-week swings: national orders divided by the average of the 8 weeks before.

    Weeks without eight weeks of orders before them are left out."""
    national = table.sum(axis=1).to_numpy()
    before = {t: national[t - window:t] for t in range(window, len(national))}
    return np.array([national[t] / past.mean() for t, past in before.items() if (past > 0).all()])

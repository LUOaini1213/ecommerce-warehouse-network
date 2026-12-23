"""Forecasts: hand-checked values, and no method may look at the weeks it has to predict."""
import numpy as np
import pandas as pd
import pytest

from ecomnet import demand


def table(values, first="2017-01-02"):
    values = np.asarray(values, dtype=float)
    return pd.DataFrame(values, index=pd.date_range(first, periods=len(values), freq="W-MON"), columns=[f"S{i}" for i in range(values.shape[1])])


@pytest.fixture(scope="module")
def history():
    rng = np.random.default_rng(1)
    return table(rng.poisson([[40, 15, 5]], (80, 3)))


def test_weekly_table_fills_gaps_with_zero():
    rows = pd.DataFrame({"week": ["2017-01-02", "2017-01-16"], "state": ["A", "B"], "orders": [3, 4]})
    out = demand.weekly_table(rows, ["A", "B", "C"], "2017-01-02", "2017-01-16")
    assert out.to_numpy().tolist() == [[3, 0, 0], [0, 0, 0], [0, 4, 0]]


def test_recent_average_uses_the_last_four_weeks():
    out = demand.recent_average(table([[100], [1], [2], [3], [6]]), 2)
    assert out.tolist() == [[3.0], [3.0]]


def test_same_week_last_year():
    past = table([[i] for i in range(60)])
    assert demand.same_week_last_year(past, 3)[:, 0].tolist() == [8, 9, 10]       # week 60 minus 52 is week 8
    assert demand.same_week_last_year(past.iloc[:51], 3) is None


def test_smoothing_by_hand():
    before, level = demand.smooth(np.array([[10.0], [20.0], [0.0]]), 0.5)
    assert before[:, 0].tolist() == [10.0, 10.0, 15.0]
    assert level[0] == 7.5


def test_best_alpha_follows_the_kind_of_series():
    rng = np.random.default_rng(0)
    steady = rng.poisson(50, (60, 1)).astype(float)
    jumping = np.cumsum(rng.normal(0, 10, (60, 1)), axis=0) + 500
    assert demand.best_alpha(steady) < demand.best_alpha(jumping)


def test_every_week_is_a_start_week():
    """No start week is skipped, and each one still has the whole horizon after it."""
    data = table([[week] for week in range(20)])
    starts = demand.start_weeks(data, data.index[3], horizon=8)
    assert starts == list(data.index[3:13])


@pytest.mark.parametrize("name", list(demand.METHODS))
def test_no_method_sees_the_future(history, name):
    """Change every week from the start on: the forecast must stay the same."""
    start = history.index[60]
    other = history.copy()
    other.iloc[60:] = 9999
    results = []
    for data in (history, other):
        seen = {}
        def spy(past, horizon):
            seen["guess"] = demand.METHODS[name](past, horizon)
            seen["last_week"] = past.index[-1]
            return seen["guess"]
        demand.backtest(data, [start], 4, {name: spy})
        assert seen["last_week"] < start
        results.append(seen["guess"])
    assert np.array_equal(results[0], results[1])
    assert results[0].shape == (4, 3) and (results[0] >= 0).all()


def test_backtest_errors_by_hand():
    data = table([[10, 10]] * 4 + [[10, 30], [30, 10]])
    out = demand.backtest(data, [data.index[4]], 2, {"mean": demand.recent_average}).iloc[0]
    assert out.week_error == pytest.approx(40 / 80)
    assert out.total_error == pytest.approx(40 / 80)
    assert out.country_bias == pytest.approx(40 / 80 - 1)


def test_backtest_refuses_an_incomplete_horizon(history):
    with pytest.raises(ValueError):
        demand.backtest(history, [history.index[-2]], 8, {"mean": demand.recent_average})


def test_boosted_trees_stay_near_a_flat_series():
    flat = table(np.full((60, 2), [40.0, 10.0]))
    out = demand.boosted_trees(flat, 3)
    assert out == pytest.approx(np.tile([40.0, 10.0], (3, 1)), rel=0.1)


def test_weekly_swings_by_hand():
    data = table([[10]] * 8 + [[25]])
    assert demand.weekly_swings(data).tolist() == [2.5]


def test_swings_need_eight_weeks_with_orders():
    data = table([[0]] * 3 + [[10]] * 8 + [[30]])
    assert demand.weekly_swings(data).tolist() == [3.0]

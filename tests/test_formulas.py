"""Formulas: they recover a known truth, and the checks around them measure what they claim."""
import numpy as np
import pandas as pd
import pytest

import make_fixture
from ecomnet import formulas


def test_freight_formula_recovers_the_truth(learned):
    freight, _ = learned
    for name, truth in make_fixture.TRUE_FREIGHT.items():
        assert getattr(freight, name) == pytest.approx(truth, abs=0.25), name


def test_days_formula_recovers_the_truth(learned):
    _, days = learned
    assert days.power == pytest.approx(make_fixture.TRUE_POWER, abs=0.04)
    assert days.same_state == pytest.approx(make_fixture.TRUE_SAME_STATE, abs=0.08)
    assert set(days.zone_level) == set(make_fixture.TRUE_LEVEL)


def test_days_formula_predicts_the_average_not_too_low(orders, learned):
    _, days = learned
    guess = days.predict(orders.km, orders.same_state, orders.zone)
    assert guess.mean() == pytest.approx(orders.transit_days.mean(), rel=1e-6)


def test_weights_count_orders_several_times(orders):
    """Used to redraw the learning weeks: weight 2 must be the same as having the order twice."""
    twice = orders.prep_days > 2
    weighted = formulas.fit_days(orders, weight=np.where(twice, 2.0, 1.0))
    doubled = formulas.fit_days(pd.concat([orders, orders[twice]], ignore_index=True))
    assert (weighted.power, weighted.same_state) == pytest.approx((doubled.power, doubled.same_state), rel=1e-5)
    assert weighted.power != pytest.approx(formulas.fit_days(orders).power, rel=1e-5)


def test_freight_by_hand():
    f = formulas.FreightFormula(start=10, per_1000km=5, per_kg=2, per_kg_1000km=1, per_extra_item=7, same_state=-3)
    assert f.predict(2000, False, 3, 1) == pytest.approx(10 + 10 + 6 + 6)
    assert f.predict(500, True, 1, 3) == pytest.approx(10 + 2.5 + 2 + 0.5 + 14 - 3)


def test_days_shape_by_hand():
    d = formulas.DaysFormula(power=0.5, same_state=0.8, zone_level={"a": 2.0})
    assert d.shape(90, False) == pytest.approx(10.0)
    assert d.shape(90, True) == pytest.approx(8.0)
    assert d.predict([90], [False], ["a"])[0] == pytest.approx(20.0)


def test_shorter_distance_is_never_slower_or_dearer(learned):
    freight, days = learned
    km = np.linspace(0, 3000, 50)
    assert (np.diff(days.shape(km, False)) > 0).all()
    assert (np.diff(freight.predict(km, False, 1.0, 1)) > 0).all()


def test_route_median_and_its_fallbacks():
    learn = pd.DataFrame({"from_state": ["A"] * 10 + ["B"], "to_state": ["X"] * 10 + ["X"], "v": [1.0] * 5 + [3.0] * 5 + [100.0]})
    ask = pd.DataFrame({"from_state": ["A", "B", "A"], "to_state": ["X", "X", "Z"]})
    assert formulas.route_median(learn, ask, "v").tolist() == [2.0, 3.0, 3.0]    # route, destination, everything


def test_errors_by_hand():
    e = formulas.errors([10, 20], [12, 15])
    assert e == {"average_error": 3.5, "average_error_share": round(7 / 30, 4), "bias": -1.5, "bias_share": -0.1}


def test_same_level_keeps_the_ratios():
    out = formulas.same_level([2, 4], [10, 30])
    assert out.mean() == pytest.approx(3.0) and out[1] / out[0] == pytest.approx(3.0)


def test_route_average_error_ignores_small_routes_and_luck():
    orders = pd.DataFrame({"from_state": ["A"] * 40 + ["B"] * 5, "to_state": ["X"] * 45})
    actual = np.r_[np.tile([8.0, 12.0], 20), np.full(5, 99.0)]
    guess = np.r_[np.full(40, 11.0), np.zeros(5)]
    assert formulas.route_average_error(orders, actual, guess) == (1.0, 1)


def make_places(rng, near_factor):
    """One state with local and far orders whose days follow the formula, times a factor for local ones."""
    formula = formulas.DaysFormula(power=0.3, same_state=0.8)
    far = pd.DataFrame({"km": rng.uniform(800, 2500, 4000), "same_state": False})
    near = pd.DataFrame({"km": rng.uniform(10, 250, 4000), "same_state": True})
    table = pd.concat([far, near], ignore_index=True)
    table["to_state"] = "X"
    luck = rng.lognormal(-0.02, 0.2, len(table))
    table["transit_days"] = formula.shape(table.km, table.same_state) * luck * np.where(table.same_state, near_factor, 1.0)
    return table, formula


def test_local_check_agrees_when_the_formula_is_right():
    table, formula = make_places(np.random.default_rng(0), 1.0)
    row = formulas.local_check(table, formula).iloc[0]
    assert row.formula_avg_days == pytest.approx(row.real_avg_days, rel=0.03)
    assert row.formula_within_7 == pytest.approx(row.real_within_7, abs=0.02)


def test_local_check_notices_a_formula_that_promises_too_much():
    table, formula = make_places(np.random.default_rng(0), 1.5)
    row = formulas.local_check(table, formula).iloc[0]
    assert row.real_avg_days > 1.4 * row.formula_avg_days
    assert row.formula_within_5 > row.real_within_5


def test_origin_check_by_hand():
    """Two states; parcels from N need half the days of parcels from U, the formula expects 80%."""
    formula = formulas.DaysFormula(power=1.0, same_state=1.0, zone_level={"z": 1.0})
    rows = [(origin, state, km, days) for state, factor in (("A", 1), ("B", 3)) for origin, km, days in (("N", 70, 5 * factor), ("U", 90, 10 * factor))]
    table = pd.DataFrame([r for r in rows for _ in range(12)], columns=["from_state", "to_state", "km", "transit_days"])
    few = pd.DataFrame({"from_state": ["N"] * 5 + ["U"] * 30, "to_state": "C", "km": 70, "transit_days": [99.0] * 5 + [1.0] * 30})
    table = pd.concat([table, few])                                    # five parcels are too few to judge
    table["same_state"], table["zone"] = False, "z"
    assert formulas.origin_check(table, formula, "N", "U") == {"states": 2, "parcels": 24, "real_ratio": 0.5, "formula_ratio": 0.8}


def test_weighted_summary_by_hand():
    table = pd.DataFrame({"place": ["a", "b"], "local_orders": [1, 3], "real_avg_days": [4.0, 8.0], "formula_avg_days": [2.0, 6.0]})
    assert formulas.weighted_summary(table) == {"local_orders": 4, "real_avg_days": 7.0, "formula_avg_days": 5.0}


def test_labels(orders):
    row = orders[orders.to_state == "RJ"].iloc[0]
    assert (row.zone, row.region) == ("里约热内卢州", "东南部")
    assert (orders.same_state == (orders.from_state == orders.to_state)).all()

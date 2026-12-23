"""Re-routing and replay: real values stay real, luck is kept, and shares are weighted correctly."""
import numpy as np
import pandas as pd
import pytest

from ecomnet import reroute, replay


def test_same_origin_changes_nothing(orders, learned):
    """An order that leaves from exactly where it left before must keep its freight and transport days."""
    freight, days = learned
    one = orders.iloc[[5]]
    place = {"state": one.from_state.iloc[0], "lat": one.from_lat.iloc[0], "lng": one.from_lng.iloc[0]}
    moved = reroute.ship_from(one, place, freight, days)
    assert moved["freight"][0] == pytest.approx(one.freight.iloc[0])
    assert moved["transit"][0] == pytest.approx(one.transit_days.iloc[0])
    assert moved["seller_km"][0] == pytest.approx(0.0, abs=1e-6)


def test_moving_keeps_the_luck_of_each_order(orders, learned, capitals):
    freight, days = learned
    place = next(c for c in capitals if c["state"] == "PE")
    moved = reroute.ship_from(orders, place, freight, days)
    luck_before = orders.transit_days / days.shape(orders.km, orders.same_state)
    luck_after = moved["transit"] / days.shape(moved["km"], orders.to_state == "PE")
    assert np.allclose(luck_before, luck_after)
    real_ratio = orders.freight / freight.predict(orders.km, orders.same_state, orders.kg, orders["items"])
    new_ratio = moved["freight"] / freight.predict(moved["km"], orders.to_state == "PE", orders.kg, orders["items"])
    assert np.allclose(real_ratio, new_ratio)


def test_a_near_warehouse_helps_its_own_customers(orders, learned, capitals):
    freight, days = learned
    place = next(c for c in capitals if c["state"] == "BA")
    far = orders[(orders.to_state == "BA") & (orders.km > 1000)]
    moved = reroute.ship_from(far, place, freight, days)
    assert (moved["transit"] < far.transit_days).all() and (moved["freight"] < far.freight).all()


def test_all_places_equal_one_at_a_time(orders, learned, capitals):
    freight, days = learned
    part = orders.head(50)
    everything = reroute.ship_from_all(part, capitals, freight, days)
    for w in (0, 13, 26):
        single = reroute.ship_from(part, capitals[w], freight, days)
        for key in ("freight", "transit", "seller_km", "km"):
            assert np.allclose(everything[key][:, w], single[key], rtol=1e-5)


def test_linehaul_by_hand(orders, assume):
    part = orders.head(3)
    cost = reroute.linehaul_cost(part, np.array([1000.0, 0.0, 500.0]), {**assume, "linehaul_per_tonne_km": 0.5})
    assert cost == pytest.approx(part.kg.to_numpy() / 1000 * np.array([1000, 0, 500]) * 0.5)


def test_warehouse_days_replace_only_the_preparation(orders, assume):
    a = {**assume, "warehouse_dispatch_days": 1.5}
    total = reroute.warehouse_days(orders, orders.transit_days.to_numpy(), a)
    assert np.allclose(total, orders.pay_days + 1.5 + orders.transit_days)


def test_fast_sellers_never_get_slower(orders):
    fast = reroute.fast_seller_days(orders)
    assert (fast <= orders.total_days + 1e-9).all()
    quick = orders.prep_days <= 1
    assert np.allclose(fast[quick], orders.total_days[quick])
    assert np.allclose(fast[~quick], orders.total_days[~quick] - orders.prep_days[~quick] + 1)


def test_routes_use_the_warehouse_of_each_state(orders, learned, capitals, assume):
    freight, days = learned
    serve = {c["state"]: "SP" if c["state"] in ("SP", "PR", "SC", "RS") else "BA" for c in capitals}
    out = replay.routes(orders, serve, capitals, freight, days, assume)
    assert (out["warehouse"] == orders.to_state.map(serve).to_numpy()).all()
    place = next(c for c in capitals if c["state"] == "BA")
    mask = (out["warehouse"] == "BA")
    alone = reroute.ship_from(orders[mask], place, freight, days)
    assert np.allclose(out["freight"][mask], alone["freight"])
    assert np.allclose(out["days"][mask], orders.pay_days[mask] + assume["warehouse_dispatch_days"] + alone["transit"])


def test_without_warehouses_the_replay_is_the_real_past(orders, assume):
    real = orders.total_days.to_numpy()
    out = replay.blend(orders, real, 0.0, None, assume)
    assert np.allclose(out.days, real)
    assert np.allclose(out.parcel_freight, orders.freight) and (out.handling == 0).all() and (out.linehaul == 0).all()
    assert out.in_time.mean() == pytest.approx((real <= assume["service_days"]).mean())
    assert (out.promise_kept.to_numpy() == orders.on_time.to_numpy()).all()       # same as the SQL answer


def test_blend_weighs_both_routes(orders, assume):
    part = orders.head(2).reset_index(drop=True)
    route = {"days": np.array([2.0, 9.0]), "freight": np.array([5.0, 6.0]), "linehaul": np.array([1.0, 1.0]), "km": np.array([10.0, 20.0])}
    out = replay.blend(part, np.array([10.0, 5.0]), np.array([0.75, 0.0]), route, {**assume, "handling_per_order": 4.0, "service_days": 7})
    assert out.days.tolist() == [0.75 * 2 + 0.25 * 10, 5.0]
    assert out.in_time.tolist() == [0.75, 1.0]
    assert out.handling.tolist() == [3.0, 0.0] and out.linehaul.tolist() == [0.75, 0.0]


def test_promise_counts_the_whole_promised_day():
    orders = pd.DataFrame({"bought_at": pd.to_datetime(["2018-05-01 18:00"] * 3), "promised_days": [2, 2, 2]})
    # promised for 3 May: 2.2 days after 18:00 is still 3 May, 2.3 days is already 4 May
    assert replay.delivered_by_promise(orders, np.array([0.1, 2.2, 2.3])).tolist() == [True, True, False]


def test_overloaded_warehouse_serves_only_what_it_can():
    weekly = pd.DataFrame({"A": [100, 300], "B": [100, 100]}, index=[1, 2])
    load, served = replay.served_share(weekly, {"A": "X", "B": "X"}, {"X": 200}, reaching=1.0)
    assert load["X"].tolist() == [200, 400]
    assert served["X"].tolist() == [1.0, 0.5]
    half, all_served = replay.served_share(weekly, {"A": "X", "B": "X"}, {"X": 200}, reaching=0.5)
    assert half["X"].tolist() == [100, 200] and all_served["X"].tolist() == [1.0, 1.0]


def test_weighted_quantile():
    values = np.array([5.0, 1.0, 3.0])
    assert replay.weighted_quantile(values, np.array([1.0, 1.0, 1.0]), 0.5) == 3.0
    assert replay.weighted_quantile(values, np.array([0.0, 1.0, 1.0]), 0.9) == 3.0
    assert replay.weighted_quantile(values, np.array([8.0, 1.0, 1.0]), 0.5) == 5.0


def test_summary_parts_add_up(orders, assume):
    real = orders.total_days.to_numpy()
    route = {"days": real - 1, "freight": orders.freight.to_numpy() * 0.9, "linehaul": np.ones(len(orders)), "km": orders.km.to_numpy()}
    result = replay.blend(orders, real, 0.95, route, assume)
    s = replay.summary(orders, result, real, 0.95, route, 1000.0, 500.0, 250.0)
    assert s["cost_parts"]["building"] == 4.0 and s["cost_parts"]["safety_stock"] == 2.0
    assert sum(s["cost_parts"].values()) == pytest.approx(s["cost_per_order"], abs=0.003)
    assert s["avg_days"] == pytest.approx(real.mean() - 0.95, abs=0.001)


def test_interval_redraws_whole_weeks():
    """All variation is between weeks here, so the interval must be wide; within weeks nothing varies."""
    week = np.repeat(np.arange(10), 100)
    difference = np.repeat(np.arange(10) - 4.5, 100)
    out = replay.paired_interval(week, difference)
    assert out["average"] == 0.0 and out["low"] < -1.2 and out["high"] > 1.2
    flat = replay.paired_interval(week, np.full(1000, 2.0))
    assert (flat["low"], flat["high"]) == (2.0, 2.0)

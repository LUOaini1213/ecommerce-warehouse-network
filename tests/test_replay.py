"""Re-routing and judging a plan: real values stay real, luck is kept, weekends count."""
import numpy as np
import pandas as pd
import pytest

from ecomnet import replay, reroute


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


WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def paid_every_day_at_three():
    """One order bought every day of a week at 14:00 and paid an hour later. 7 May 2018 is a Monday."""
    bought = pd.to_datetime([f"2018-05-{7 + d:02d} 14:00" for d in range(7)])
    return pd.DataFrame({"bought_at": bought, "pay_days": 1 / 24, "prep_days": 2.5, "transit_days": 4.0}, index=WEEK)


@pytest.mark.parametrize("ready, pickup, expected", [
    (1.0, 5, [1, 1, 1, 1, 3, 2, 1]),       # paid on Friday: ready on Saturday, handed over on Monday
    (1.0, 6, [1, 1, 1, 1, 1, 2, 1]),       # the carrier also comes on Saturday
    (1.0, 7, [1, 1, 1, 1, 1, 1, 1]),
    (0.5, 5, [0.5, 0.5, 0.5, 0.5, 2.5, 1.5, 0.5]),   # paid on Friday at 15:00: ready on Saturday at 3:00
])
def test_parcels_wait_for_the_next_working_day(ready, pickup, expected):
    orders = paid_every_day_at_three()
    assert reroute.wait_for_carrier(orders, ready, pickup).tolist() == expected
    handed = orders.bought_at + pd.to_timedelta(orders.pay_days + expected, unit="D")
    assert (handed.dt.day_of_week < pickup).all()


def test_waiting_starts_with_the_payment_not_with_the_purchase():
    """Bought on Thursday, paid on Friday: ready on Saturday, handed over on Monday. Without the late
    payment it would have left on Friday."""
    orders = pd.DataFrame({"bought_at": [pd.Timestamp("2018-05-10 14:00")] * 2, "pay_days": [1.0, 0.0]})
    assert reroute.wait_for_carrier(orders, 1.0, 5).tolist() == [3.0, 1.0]


def test_warehouse_days_are_payment_wait_and_transport(assume):
    orders = paid_every_day_at_three()
    a = {**assume, "warehouse_dispatch_days": 1.0, "pickup_days_per_week": 5}
    road = np.full(7, 2.0)
    expected = 1 / 24 + np.array([1, 1, 1, 1, 3, 2, 1]) + 2.0
    assert reroute.warehouse_days(orders, road, a) == pytest.approx(expected)
    assert reroute.warehouse_days(orders, np.column_stack([road, road + 1]), a)[:, 1] == pytest.approx(expected + 1)


def test_quick_sellers_hand_over_by_the_next_working_day(assume):
    """Today every seller needs 2.5 days. Only the order paid on Friday stays as it is."""
    orders = paid_every_day_at_three()
    assert reroute.quick_wait(orders, {**assume, "pickup_days_per_week": 5}).tolist() == [1, 1, 1, 1, 2.5, 2, 1]


def test_quick_sellers_never_get_slower(orders, assume):
    quick = reroute.quick_seller_days(orders, assume)
    assert (quick <= orders.total_days + 1e-9).all() and quick.mean() < orders.total_days.mean()
    already = orders.prep_days.to_numpy() <= reroute.quick_wait(orders, assume)
    assert np.allclose(quick[already], orders.total_days[already])
    assert np.allclose(quick - orders.pay_days - orders.transit_days, reroute.quick_wait(orders, assume))


# ---------- judging a plan ----------

def test_orders_leave_from_the_warehouse_of_their_state(orders, learned, capitals, assume):
    """The South uses Sao Paulo, Bahia its own warehouse, everybody else has none and gets no values."""
    freight, days = learned
    serve = {c["state"]: {"PR": "SP", "SC": "SP", "RS": "SP", "BA": "BA"}.get(c["state"]) for c in capitals}
    out = replay.from_warehouses(orders, serve, capitals, freight, days, assume)
    nowhere = orders.to_state.map(serve).isna().to_numpy()
    assert nowhere.any() and all(np.isnan(out[key][nowhere]).all() for key in ("freight", "days", "km"))
    for w, states in (("SP", ["PR", "SC", "RS"]), ("BA", ["BA"])):
        mask = orders.to_state.isin(states).to_numpy()
        alone = reroute.ship_from(orders[mask], next(c for c in capitals if c["state"] == w), freight, days)
        for key in ("freight", "km"):
            assert np.allclose(out[key][mask], alone[key])
        assert np.allclose(out["days"][mask], orders.pay_days[mask] + reroute.warehouse_wait(orders, assume)[mask] + alone["transit"])


def test_outcome_by_hand():
    """The first order leaves from the warehouse, the second is shipped by its seller, the third has no warehouse.
    Only the first one costs the fee of the warehouse."""
    orders = pd.DataFrame({"freight": [20.0, 30.0, 40.0]})
    route = {"days": np.array([4.0, 5.0, np.nan]), "freight": np.array([15.0, 22.0, np.nan])}
    out = replay.outcome(orders, np.array([9.0, 8.0, 7.0]), np.array([True, False, False]), route, fee=12.0)
    assert out.days.tolist() == [4.0, 8.0, 7.0] and out.parcels.tolist() == [15.0, 30.0, 40.0] and out.fee.tolist() == [12.0, 0.0, 0.0]
    s = replay.summary(out, 7, trucks=2.0, stock=1.0)
    assert (s["avg_days"], s["share_in_time"], s["p90_days"]) == pytest.approx((19 / 3, 2 / 3, 7.8))
    assert s["cost_parts"] == pytest.approx({"parcels": 85 / 3, "fee": 4.0, "trucks": 2.0, "stock": 1.0}) and s["cost_per_order"] == pytest.approx(85 / 3 + 7)


def test_moving_goods_in_is_paid_by_weight_and_distance():
    """Two kilograms from about 1,112 km north (10 degrees) at 3 reais per tonne and kilometre; sellers next door cost nothing."""
    goods = pd.DataFrame({"kg": [2.0, 5.0], "lat": [-10.0, -20.0], "lng": [-40.0, -40.0]})
    assert reroute.moving_in(goods, {"lat": -20.0, "lng": -40.0}, {"shared_truck_tonne_km": 3.0}) == pytest.approx([0.002 * 1111.95 * 3, 0.0], abs=1e-3)


def test_whole_weeks_are_drawn_again():
    """All variation is between weeks here, so the range must be wide; within weeks nothing varies."""
    week = np.repeat(np.arange(10), 100)
    values = np.column_stack([np.repeat(np.arange(10) - 4.5, 100), np.full(1000, 2.0)])
    draws = replay.redraw_weeks(week, values)
    assert draws.shape == (2000, 2) and (draws[:, 1] == 2.0).all()
    out = replay.middle_95(draws[:, 0])
    assert out["low"] < -1.2 and out["high"] > 1.2 and abs(draws[:, 0].mean()) < 0.1


def test_weeks_count_with_their_orders():
    """Nine orders of one week and one of another: a draw of both weeks once averages ten orders, not two weeks."""
    draws = replay.redraw_weeks(np.r_[np.zeros(9), 1], np.r_[np.zeros(9), 10.0][:, None])
    assert set(np.round(np.unique(draws), 6)) == {0.0, 1.0, 10.0}


def test_slow_factor_uses_the_right_band():
    assert replay.slow_factor(np.array([0, 299, 300, 5000]), [0, 300], [1.0, 2.0]).tolist() == [1, 1, 2, 2]

"""The functions of the scripts on small cases by hand: lists of goods, shelves of a whole plan, tables, prices."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import common
import step4_network as step4
import step5_replay as step5
import step6_stress as step6
from ecomnet import data, replay, reroute, stock
from ecomnet import network as net
from test_network import DIRECT, TWO, problem

ASSUME = {"popular_min_units": 3, "in_stock_rate": 0.95, "replenish_weeks": 2.0, "monthly_fee": 100.0, "fee_per_parcel": 20.0, "holding_rate_year": 0.24,
          "shared_truck_tonne_km": 3.0, "handling_per_unit": 1.5, "service_days": 7, "warehouse_dispatch_days": 1.0, "pickup_days_per_week": 5}
CAPITALS = [{"state": "A", "lat": -20.0, "lng": -40.0}, {"state": "C", "lat": -10.0, "lng": -40.0}, {"state": "B", "lat": 0.0, "lng": 0.0}, {"state": "D", "lat": 0.0, "lng": 0.0}]
TRUCK = 0.002 * 1111.95 * 3          # 2 kg over 10 degrees of latitude at 3 reais per tonne and kilometre


# ---------- one decision day ----------

def test_the_rule_for_other_decision_days_gives_the_periods_of_the_project(config):
    periods, ours = common.Case.periods_for("2018-04-02"), config["periods"]
    assert (str(periods["learn_from"].date()), str(periods["learn_until"].date())) == (ours["learn_from"], ours["learn_until"])
    january = common.Case.periods_for("2018-01-01")
    assert (str(january["learn_from"].date()), str(january["learn_until"].date())) == ("2016-12-01", "2017-12-01")


# ---------- the list of one warehouse ----------

@pytest.fixture()
def world(con, capitals):
    """The real look-ups on the invented orders."""
    made = object.__new__(common.World)
    made.con, made.places, made.kept = con, [c["state"] for c in capitals], {}
    return made


@pytest.mark.parametrize("weeks, fixed", [(2.0, "2018-04-17"), (4.0, "2018-04-03")])
def test_a_list_uses_the_sales_known_when_it_is_fixed_and_leaves_out_near_sellers(world, weeks, fixed):
    """The list of 1 May is fixed two (or four) weeks earlier, so that new goods are there on 1 May."""
    everything = data.query(world.con, "10_product_sales.sql", day=fixed)
    assert (everything.units >= 3).sum() < len(everything) and {"SP", "PR"} < set(everything.seller_state) and "AC" not in set(everything.seller_state)
    for units in (1, 3):
        sold = everything[everything.units >= units]
        for place in ("SP", "PR", "AC"):                                    # Acre has no sellers: nothing is left out
            goods, shelves = world.list_of("2018-05-01", {**ASSUME, "replenish_weeks": weeks, "popular_min_units": units}, place)
            assert set(goods.product_id) == set(sold.product_id[sold.seller_state != place]) and len(shelves.per_week) == len(goods) and shelves.weeks == weeks


def test_an_order_is_stocked_only_in_other_states_than_its_sellers(world, orders):
    """Recomputed with pandas from the list of every month. Every invented order has one seller."""
    stocked, places = world.stocked(orders, ASSUME), np.array(world.places)
    raw = world.con.execute("SELECT i.order_id, i.product_id, i.seller_id, s.state, o.bought_at FROM raw_items i JOIN raw_orders o USING (order_id) JOIN raw_sellers s USING (seller_id)").df()
    lines = raw.groupby("order_id").product_id.agg(set)
    for i in range(0, len(orders), 97):
        fixed = orders.bought_at[i].to_period("M").start_time - pd.Timedelta(days=14)
        past = raw[(raw.bought_at < fixed) & (raw.bought_at >= fixed - pd.Timedelta(days=90))]
        sold, state = past.product_id.value_counts(), past.groupby("product_id").state.agg(lambda s: sorted(s.value_counts().items(), key=lambda pair: (-pair[1], pair[0]))[0][0])
        wanted = lines[orders.order_id[i]]
        listed = all(sold.get(p, 0) >= 3 for p in wanted)
        assert stocked[i].tolist() == [listed and all(state[p] != place for p in wanted) for place in places]
    assert 0 < stocked.mean() < 0.9


# ---------- the shelves of a plan ----------

class SmallWorld:
    """o sells until March, p in April, q from May on. All cost 10 reais; o weighs 5 kg, the others 2 kg; their
    sellers are next to warehouse A."""
    capitals = CAPITALS

    def __init__(self):
        self.asked = []

    def list_of(self, day, assume, place):
        self.asked.append((str(day)[:10], place))
        product = {1: "o", 2: "o", 3: "o", 4: "p"}.get(pd.Timestamp(day).month, "q")
        goods = pd.DataFrame({"product_id": [product], "price": 10.0, "kg": 5.0 if product == "o" else 2.0, "lat": -20.0, "lng": -40.0, "seller_id": "x"})
        return goods, stock.Shelves([90.0], goods.price, assume["in_stock_rate"], assume["replenish_weeks"])


SERVE, SHARE = {"A": "A", "B": "A", "C": "C", "D": None}, {"A": 0.3, "B": 0.2, "C": 0.1, "D": 0.4}


def shop(**changes):
    return common.Shop(SmallWorld(), ASSUME, SERVE, SHARE, "2018-04-02", "2018-06-11", **changes)


def test_a_new_list_on_the_opening_day_and_every_first_of_a_month():
    """Later lists are fixed two weeks before they start. Every warehouse has its own."""
    s = shop()
    assert s.world.asked == [(day, w) for day in ("2018-04-02", "2018-05-01", "2018-06-01") for w in "AC"] and s.days == 70 and s.lead == 14
    assert [(fixed, first, list(levels)) for fixed, first, levels in s.lists["A"]] == [(0, 0, ["p"]), (15, 29, ["q"]), (46, 60, ["q"])]
    assert s.leaving_the_list() == 0.5                                  # p left in May, nothing left in June


def test_the_size_of_a_warehouse_is_the_share_of_its_states():
    s, larger = shop(), shop(times=1.3)
    assert s.sizes == pytest.approx({"A": 0.5, "C": 0.1}) and larger.sizes == pytest.approx({"A": 0.65, "C": 0.13})
    shelves = stock.Shelves([90.0], [10.0], 0.95, 2.0)
    assert s.lists["A"][0][2] == {"p": shelves.cheapest_levels(0.5)[0]} and s.lists["C"][0][2] == {"p": shelves.cheapest_levels(0.1)[0]}
    assert shop(slower=1.5).lead == 21


def test_orders_go_to_the_shelves_of_their_own_warehouse():
    """D has no warehouse. C keeps few units of p; q is not stocked before May."""
    s = shop()
    few = s.lists["C"][0][2]["p"]
    orders = [(1.0, {"p": few}), (2.0, {"p": 1}), (3.0, {"p": 1}), (4.0, {"p": 1}), (5.0, {"q": 1})]
    found, listed, goods = s.play(np.array(["C", "C", "A", "D", "B"]), orders)
    assert found.tolist() == [True, False, True, False, False] and listed.tolist() == [True, True, True, False, False]
    assert (goods["C"]["units_sold"], goods["A"]["units_sold"]) == (few, 1)


def test_only_the_closed_warehouse_stops():
    s = shop()
    orders = [(8.0, {"p": 1}), (8.5, {"p": 1})]
    assert s.play(np.array(["A", "C"]), orders, closed=("A", 7, 35))[0].tolist() == [False, True]
    assert s.play(np.array(["A", "C"]), orders)[0].tolist() == [True, True]


def test_goods_that_nobody_buys_cost_money_as_well():
    """p stays on the shelf for 29 days and goes back on 1 May. q arrives on that day and stays for 41. The goods of
    the opening day are counted apart. Warehouse C is 1,112 km from the seller, warehouse A next to him."""
    s = shop()
    p, q = s.lists["C"][0][2]["p"], s.lists["C"][1][2]["q"]
    goods = s.play(np.array([]), [])[2]
    assert goods["C"] == pytest.approx({
        "value": 10 * (p * 29 + q * 41) / 70, "value_on_the_last_day": 10 * q, "units_opening": p, "units_moved_in": q, "units_sent_back": p, "units_sold": 0, "units_left": q,
        "kg_moved_in": 2 * q, "trucks": q * TRUCK, "sending_back": p * (TRUCK + 1.5), "pick_ups": 1, "opening": p * (TRUCK + 1.5)}, abs=1e-3)
    assert goods["A"]["trucks"] == 0 and goods["A"]["sending_back"] == pytest.approx(1.5 * s.lists["A"][0][2]["p"])


def test_costs_can_be_counted_from_a_later_day_on():
    """The last 40 of the 70 days: only q lies there, nothing is moved."""
    s = shop(since="2018-05-02")
    q = s.lists["C"][1][2]["q"]
    goods = s.play(np.array([]), [])[2]["C"]
    assert goods["value"] == pytest.approx(10 * q) and goods["units_moved_in"] == goods["units_sent_back"] == goods["trucks"] == 0
    assert s.costs({"C": goods}, 1000.0)["stock"] == pytest.approx(10 * q * 0.02 / 1000)
    assert s.costs({"C": {**goods, "trucks": 800.0}}, 1000.0)["trucks"] == pytest.approx(800 / (40 / 7 / (52 / 12)) / 1000)


def test_what_the_warehouses_cost_per_order():
    """70 days are 2.3 months. 1,000 orders a month pay for everything."""
    goods = {"A": {"trucks": 0.0, "units_moved_in": 30, "sending_back": 50.0, "value": 5000.0}, "C": {"trucks": 700.0, "units_moved_in": 10, "sending_back": 30.0, "value": 1000.0}}
    months = 10 / (52 / 12)
    assert shop().costs(goods, 1000.0) == pytest.approx({
        "trucks": 700 / months / 1000, "handling": 40 * 1.5 / months / 1000, "sending_back": 80 / months / 1000, "stock": 6000 * 0.02 / 1000, "monthly_fee": 2 * 100 / 1000})


def test_a_seller_is_visited_once_a_week():
    """Goods of x and y arrive on day 24, more of y on day 26 (the same week) and on day 34 (a later week)."""
    s = shop()
    s.goods = pd.DataFrame({"price": 1.0, "kg": 1.0, "seller_id": ["x", "y", "y"]}, index=["p", "q", "r"])
    s.lists = {"A": [(0, 0, {}), (10, 10, {"p": 1, "q": 1, "r": 2}), (12, 12, {"p": 1, "q": 2, "r": 2}), (20, 20, {"q": 3})]}
    s.truck, s.sizes = {"A": dict.fromkeys("pqr", 0.0)}, {"A": 1.0}
    goods = s.play(np.array([]), [])[2]["A"]
    assert goods["pick_ups"] == 3 and goods["units_moved_in"] == 6


def test_goods_that_come_and_go_with_the_list_are_paid_every_month():
    """On 2 May q is new on the list and p has just left it (o left a month earlier). The plan pays for filling the shelf
    of q once a month and for sending back what usually lies there of p, at the prices of the place."""
    case = object.__new__(common.Case)
    case.world, case.day, case.capitals, case.kept = SmallWorld(), pd.Timestamp("2018-05-02"), CAPITALS, {}
    curve, (fixed, growing, error) = case.goods(ASSUME)
    shelves = stock.Shelves([90.0], [10.0], 0.95, 2.0)
    held, units, left = shelves.value(0.5) * 0.02, shelves.cheapest_levels(0.5)[0], shelves.on_the_shelf(0.5)[0]
    assert units > left + 1 and curve(0.5)[:2] == pytest.approx([held + (units + left) * 1.5, held + (units + left) * (1.5 + TRUCK)], abs=1e-3)
    assert len(fixed) == len(growing) == 4 and fixed[1] + growing[1] > fixed[0] + growing[0] and error < 0.5
    case.day = pd.Timestamp("2018-07-02")                                  # q was already listed in June
    case.kept = {}
    assert case.goods(ASSUME)[0](0.5) == pytest.approx([held] * 4)


# ---------- step 4 ----------

def test_the_description_of_a_ladder_by_hand():
    """The two-state case of test_network: 200 orders a month, 100 reais per warehouse, 20 more for the goods."""
    p = problem(**TWO, goods_curve=lambda size: np.array([20.0, 20.0]))
    one, two = step4.describe(p, net.ladder(p, 10, 2))
    assert (one["name"], one["serve_by_state"], two["name"]) == ("w0", {"s0": "w0", "s1": None}, "w0+w1")
    numbers = lambda row, *keys: [row[key] for key in keys]
    assert numbers(one, "worth_it_from_price", "extra_cost", "days_saved", "reais_per_day", "days_saved_per_parcel") == pytest.approx([1.0, 1.1, 1.0, 1.1, 2.0])     # 0.5 parcels, 0.5 monthly fee, 0.1 goods
    assert one["extra_cost_with_the_straight_line"] == pytest.approx(1.0) and one["planned_orders_week"] == {"w0": pytest.approx(300 / 13)}
    assert numbers(two, "extra_cost", "days_saved", "reais_per_day_last_step") == pytest.approx([2.2, 1.5, 2.2])


def test_cities_stand_in_the_order_in_which_they_come_in():
    p = problem(np.ones((3, 3)), np.ones((3, 3)), [10, 30, 20])
    steps = [(1.0, net.Plan((DIRECT, DIRECT, 2))), (2.0, net.Plan((0, 1, 2))), (3.0, net.Plan((0, 0, 0)))]
    assert [names for _, _, names in step4.with_cities(p, steps)] == [["w2"], ["w2", "w1", "w0"], ["w0"]]


def test_the_second_warehouse_next_to_a_given_first_one():
    """Warehouse 1 is worth it from 2 reais per day, warehouse 2 needs 3."""
    p = problem([[1.0, 9, 9], [9, 1.0, 1.0]], [[2.0, 0, 0], [0, 1.0, 2 / 3]])
    about = pytest.approx
    assert [(r["warehouses"], r["worth_it_from_price"]) for r in step4.opening_second(p, "w0")] == [(["w0", "w1"], about(2.0)), (["w0", "w2"], about(3.0))]
    assert [(r["city"], r["price"], r["states"]) for r in step4.opening_alone(p)] == [("w0", about(1.0), ["s0"]), ("w1", about(2.0), ["s1"]), ("w2", about(3.0), ["s1"])]


def test_the_price_of_a_longer_list(monkeypatch):
    """With the short list the first warehouse saves 1 day per order of its state, with the long one 2 days. That costs
    3 reais instead of 1, so the extra day costs 2. A warehouse costs 0.5 reais per order of the country in both cases."""
    monkeypatch.setattr(step4, "THRESHOLDS", (10, 3))
    long_list = {10: problem([[1.0], [0.0]], [[1.0], [0.0]]), 3: problem([[3.0], [0.0]], [[2.0], [0.0]])}
    case = SimpleNamespace(problem=lambda popular_min_units: long_list[popular_min_units])
    out = step4.longer_lists(case, {"serve_by_state": {"s0": "w0", "s1": None}})
    assert [r["min_units"] for r in out] == [10, 3] and [(r["reais_per_day"], r["reais_per_day_last_step"]) for r in out] == [pytest.approx((2.0, 2.0)), pytest.approx((2.0, 2.0))]


def test_all_assumptions_are_drawn_at_the_same_time(config):
    ranges = config["assumptions"]
    draws = [step4.draw_assumptions(np.random.default_rng(seed), ranges) for seed in range(300)]
    assert all(set(draw) == set(ranges) for draw in draws)
    for key, item in ranges.items():
        values = [draw[key] for draw in draws]
        lowest = 3 if key == "popular_min_units" else item["low"]
        assert lowest <= min(values) < max(values) <= item["high"] and max(values) - min(values) > 0.9 * (item["high"] - lowest)


def test_counting_the_random_mixes():
    row = lambda city, price, same, loss, n: {"first": city, "price": price, "same_cities": same, "loss": loss, "warehouses": n}
    out = step4.count_mixes([row("A", 5.0, True, 0.0, 3), row("B", 9.0, False, 0.2, 7), row("A", 6.0, True, 0.0, 1)])
    assert out["first_cities"] == {"A": 2, "B": 1} and (out["cases"], out["greedy_same_cities"], out["greedy_largest_loss"], out["most_warehouses"]) == (3, 2, 0.2, 7)
    assert 5.0 < out["first_price"]["low"] < 6.0 < out["first_price"]["high"] < 9.0


def test_counting_the_cities_of_the_redrawn_weeks():
    draws = [[{"price": 9.0, "warehouses": ["B"]}, {"price": 12.0, "warehouses": ["B", "A"]}], [{"price": 11.0, "warehouses": ["B"]}, {"price": 13.0, "warehouses": ["B", "C", "A"]}]]
    out = step4.count_cities(draws)
    assert (out["cities_1"], out["cities_2"], out["cities_3"]) == ({"B": 2}, {"A+B": 1, "–": 1}, {"–": 1, "A+B+C": 1})
    assert out["draws"] == 2 and 9.0 < out["first_price"]["low"] < out["first_price"]["high"] < 11.0


# ---------- step 5 ----------

@pytest.fixture()
def three_weeks():
    """Warehouse A opens on 2 April and keeps p. Five orders of its state on the next days: p is found, q is not on the
    list, as much p as there is, no p is left, q again. One order from D ships directly. Order 4 cannot be used to
    measure days. The weekly table counts 10 orders a week before and 1,040 in the 20 weeks after the decision day."""
    many = shop().lists["A"][0][2]["p"]
    orders = [(1.0, {"p": 1}), (2.0, {"q": 1}), (3.0, {"p": many - 1}), (4.0, {"p": 1}), (5.0, {"q": 1}), (6.0, {"p": 1})]
    ids, states = np.array([f"o{i}" for i in range(6)]), np.array(["A", "A", "A", "A", "B", "D"])
    usable = [0, 1, 2, 3, 5]
    test = pd.DataFrame({"order_id": ids[usable], "to_state": states[usable], "from_state": "B", "same_state": False, "bought_at": pd.Timestamp("2018-04-03 12:00"), "freight": 20.0, "price": [50.0, 60.0, 70.0, 80.0, 90.0],
                         "pay_days": 0.0, "prep_days": 3.0, "transit_days": 9.0, "total_days": 12.0, "to_lat": -20.0, "to_lng": -40.0, "from_lat": 0.0, "from_lng": 0.0, "km": 5000.0, "kg": 1.0, "items": 1})
    weeks = pd.date_range("2018-03-19", periods=22, freq="W-MON")
    small = SmallWorld()
    small.config = {"periods": {"decision_day": "2018-04-02", "test_until": "2018-08-20"}}
    small.weekly = pd.DataFrame({"A": [10] * 2 + [30] * 20, "D": [0] * 2 + [22] * 20}, index=weeks)
    small.order_list = lambda first, end: (ids, states, [(day + (pd.Timestamp("2018-04-02") - pd.Timestamp(first)).days, wanted) for day, wanted in orders])
    from ecomnet.formulas import DaysFormula, FreightFormula
    return SimpleNamespace(world=small, assume=ASSUME, test=test, day=pd.Timestamp("2018-04-02"), capitals=CAPITALS, share=SHARE,
                           freight=FreightFormula(20.0, 0, 0, 0, 0, 0), days=DaysFormula(0.0, 0.5, {}))


STEP = {"name": "A", "count": 1, "warehouses": ["A"], "serve_by_state": {"A": "A", "B": "A", "C": None, "D": None}}


def test_costs_are_spread_over_all_orders_of_the_platform(three_weeks):
    """52 orders a week after the decision day are 225.3 a month, also those that cannot be used to measure days."""
    held = step5.HeldOut(three_weeks)
    assert held.monthly_orders == pytest.approx(52 * 52 / 12) and len(held.test) == 5
    assert held.play(STEP)["costs"]["monthly_fee"] == pytest.approx(100 / (52 * 52 / 12))


def test_goods_are_missing_only_if_they_are_on_the_list(three_weeks):
    """Three orders of A and B are for p, and two of them found it. The two orders for q do not count as missing."""
    held = step5.HeldOut(three_weeks)
    played = held.play(STEP)
    assert played["found"].tolist() == [True, False, True, False, False, False]
    assert (played["in_stock"], played["on_the_list"], played["found_share"]) == pytest.approx((2 / 3, 3 / 5, 2 / 6))
    row = held.report(STEP, played)
    assert (row["in_stock"], row["through_warehouse"], row["price_of_the_goods_per_parcel"]) == pytest.approx((2 / 3, 0.4, 60.0))


def test_a_plan_is_judged_order_by_order(three_weeks):
    """From the warehouse a parcel needs 1 day and half of the 9 days on the road, 4.5 days less than from a quick
    seller. The freight stays the same, the fee is 20 reais. Two of the five usable orders leave from there."""
    held = step5.HeldOut(three_weeks)
    played = held.play(STEP)
    row, monthly = held.report(STEP, played), sum(played["costs"].values())
    assert held.step_one.tolist() == [10.0] * 5 and played["result"].days.tolist() == [5.5, 10.0, 5.5, 10.0, 10.0]
    assert [row[k] for k in ("days_saved", "days_saved_per_parcel", "extra_cost", "reais_per_day", "extra_cost_per_parcel")] == pytest.approx([1.8, 4.5, 8 + monthly, (8 + monthly) / 1.8, (8 + monthly) / 0.4])
    assert row["cost_parts"]["fee"] == pytest.approx(8.0)
    month, = step5.by_month(held, [played], [row])
    assert month["orders"] == 5 and month["steps"]["1"] == pytest.approx({"days_saved": 1.8, "reais_per_day": row["reais_per_day"]})


def test_a_warehouse_that_opened_earlier_is_judged_in_the_same_weeks(three_weeks):
    """Opened in February, it kept o until 1 April and has kept p since then. What happened before the decision day must
    not cost anything, so the numbers are the same as for a warehouse that opens on that day."""
    now, earlier = (step5.HeldOut(three_weeks, opened) for opened in (None, "2018-02-05"))
    fresh, old = now.play(STEP), earlier.play(STEP)
    assert earlier.day.tolist() == now.day.tolist() == [1, 2, 3, 4, 5, 6] and old["found"].tolist() == fresh["found"].tolist()
    assert old["costs"] == pytest.approx(fresh["costs"]) and old["costs"]["sending_back"] > 0 and old["in_stock"] == fresh["in_stock"]


def test_the_product_that_is_missing_most_often(three_weeks):
    """p was wanted `many` + 1 times by A and B while it was on the list, and one of these orders found nothing. The plan
    expected 1 unit a day in the whole country, so half a unit a day for these two states until the end of April."""
    held = step5.HeldOut(three_weeks)
    many = held.play(STEP)["shop"].lists["A"][0][2]["p"]
    out = step5.missing_goods(held, held.play(STEP))
    assert out == {"orders_on_the_list": 3, "missing": 1, "share_of_one_product": 1.0, "its_units_wanted": many + 1, "its_units_planned": pytest.approx(0.5 * 29)}


def test_candidates_for_the_second_warehouse_are_compared_with_the_first():
    """The first warehouse costs 2 reais for 0.2 days. B adds 4 reais for 0.1 days, C 3 reais for 0.2 days."""
    result = {"B": {"extra_cost": 6.0, "days_saved": 0.3}, "C": {"extra_cost": 5.0, "days_saved": 0.4}}
    held = SimpleNamespace(play=lambda step: step["warehouses"][-1], report=lambda step, played: result[played])
    out = step5.second_cities(held, {"extra_cost": 2.0, "days_saved": 0.2}, [{"warehouses": ["A", "B"], "worth_it_from_price": 7.0}, {"warehouses": ["A", "C"], "worth_it_from_price": 9.0}])
    assert [(r["city"], r["planned_from_price"], r["reais_per_day_last_step"]) for r in out] == [("B", 7.0, pytest.approx(40.0)), ("C", 9.0, pytest.approx(15.0))]
    assert step5.last_step({"extra_cost": 2.0, "days_saved": 0.2}) == pytest.approx(10.0)


def test_other_contracts_by_hand():
    """5% of the orders leave from the warehouse. The fee of 20 reais is 1 real per order of the country, everything else
    costs 0.6, and 0.2 days are saved. A site of our own for 2,500 reais a month costs 2.5 per order, or 50 per parcel."""
    first = {"cost_parts": {"fee": 1.0, "handling": 0.1}, "through_warehouse": 0.05, "extra_cost": 1.6, "days_saved": 0.2}
    out = step5.contracts(first, 1000.0, 2500)
    assert [(r["fee"], r["extra_cost"], r["reais_per_day"], r["extra_cost_per_parcel"]) for r in out["by_fee"]] == [pytest.approx(row) for row in ((10, 1.1, 5.5, 22.0), (20, 1.6, 8.0, 32.0), (30, 2.1, 10.5, 42.0), (40, 2.6, 13.0, 52.0))]
    assert out["own_site"] == pytest.approx({"month": 2500, "site_per_parcel": 50.0, "extra_cost": 3.1, "reais_per_day": 15.5, "extra_cost_per_parcel": 62.0})
    assert out["reais_per_day_if_1000_more_a_month"] == pytest.approx(5.0)


def test_pick_ups_by_hand():
    """600 stops in 20 weeks are 130 a month. At 10 reais they cost 1.30 per order of 1,000 a month, or 6.50 per day saved."""
    assert step5.pick_ups({"goods": {"A": {"pick_ups": 600}}, "days_saved": 0.2}, 1000.0) == pytest.approx({"stops_per_month": 130, "extra_reais_per_day_if_a_stop_costs_10": 6.5})


def test_missing_goods_are_added_up_from_the_opening_on(monkeypatch):
    """Ten orders for p a week. Goods are missing for 1, 1, 1, 1, 6, 0, 0 and 0 of them: 10% after four weeks, 20% after
    five, 12.5% after all eight."""
    gone = [1, 1, 1, 1, 6, 0, 0, 0]
    orders = [(7 * week + i / 10, {"p": 1}) for week in range(8) for i in range(10)]
    found = np.array([i >= gone[week] for week in range(8) for i in range(10)])
    monkeypatch.setattr(step5, "PILOT_DAYS", ("2018-04-02",))
    monkeypatch.setattr(step5, "Shop", lambda *args: SimpleNamespace(play=lambda states, orders: (found, np.ones(80, dtype=bool), {})))
    case = SimpleNamespace(world=SimpleNamespace(order_list=lambda first, end: (None, None, orders)), assume=ASSUME, share=SHARE)
    row, = step5.first_weeks(case, STEP)
    assert (row.pop("opened"), row.pop("orders_on_the_list")) == ("2018-04-02", 80) and row == pytest.approx({"first_four_weeks": 0.1, "all_weeks": 0.125, "highest_running_total": 0.2})


# ---------- step 6 ----------

def test_averages_and_ranges_of_repeated_cases():
    row = lambda now, then, cost: {"step_one_days": now, "step_one_in_time": 0.5, "avg_days": then, "share_in_time": 0.6, "extra_cost": cost}
    out = step6.shorten({"once": [row(9.0, 8.0, 3.0)], "twice": [row(9.0, 8.0, 3.0), row(10.0, 8.5, 5.0)]})
    assert out["once"]["days_saved"] == 1.0 and "days_saved_lowest" not in out["once"]
    assert [out["twice"][k] for k in ("days_saved", "days_saved_lowest", "days_saved_highest", "extra_cost")] == pytest.approx([1.25, 1.0, 1.5, 4.0])
    assert out["twice"]["step_one"]["avg_days"] == 9.5 and out["twice"]["with_warehouses"]["avg_days"] == 8.25


def test_repeated_orders_stay_in_their_week():
    """2,000 orders in 20 weeks, more of them in the later ones. About 30% come a second time, in the same week."""
    rng = np.random.default_rng(2)
    day = np.sort(140 * np.sqrt(rng.random(2000)))
    when, number = step6.repeat_some(day, rng)
    assert (np.diff(when) >= 0).all() and 0.25 < len(when) / 2000 - 1 < 0.35
    first = np.isin(when, day)
    assert sorted(number[first]) == list(range(2000)) and np.array_equal(day[number[first]], when[first])
    again = ~first
    assert (when[again] // 7 == day[number[again]] // 7).all() and np.abs(when[again] - day[number[again]]).max() > 3
    assert len(set(number[again])) == again.sum()                         # no order comes three times


def test_an_order_can_count_twice_in_a_stress_case():
    """Order 0 is played twice: once from the warehouse, once directly."""
    held = SimpleNamespace(test=pd.DataFrame({"freight": [20.0, 30.0]}), assume={"service_days": 7, "fee_per_parcel": 6.0})
    route = {"days": np.array([3.0, 4.0]), "freight": np.array([10.0, 10.0]), "km": np.array([1.0, 1.0])}
    out = step6.judge(held, route, np.array([0, 1, 0]), np.array([True, False, False]), np.array([9.0, 6.0]), {"trucks": 0.5, "stock": 0.25})
    assert out["step_one_days"] == 8.0 and out["avg_days"] == 6.0 and out["share_in_time"] == pytest.approx(2 / 3)
    assert out["extra_cost"] == pytest.approx((10 + 6 - 20) / 3 + 0.75)


@pytest.fixture()
def held(orders, capitals, learned, assume, config, monkeypatch):
    """The invented orders of the 20 weeks. Every order is for one of 12 products that all sell equally
    fast; three states use a warehouse in Sao Paulo."""
    monkeypatch.setattr(step6, "REPEATS", 2)
    test = data.split_periods(orders, config["periods"])[1]
    sold = pd.DataFrame({"product_id": [f"p{i}" for i in range(12)], "price": 20.0, "kg": 1.0, "lat": -23.5, "lng": -46.6, "seller_id": "x"})
    world = SimpleNamespace(capitals=capitals, list_of=lambda day, a, place: (sold, stock.Shelves(np.full(12, 12.0), sold.price, a["in_stock_rate"], a["replenish_weeks"])))
    first = pd.Timestamp(config["periods"]["decision_day"])
    days = (test.bought_at - first).dt.total_seconds() / 86400
    case = SimpleNamespace(world=world, capitals=capitals, freight=learned[0], days=learned[1], share=test.to_state.value_counts(normalize=True).to_dict())
    step = {"serve_by_state": {**dict.fromkeys(case.share), "SP": "SP", "RJ": "SP", "MG": "SP"}, "planned_orders_week": {"SP": 9.0}}
    return SimpleNamespace(case=case, test=test, assume={**assume, "monthly_fee": 500.0}, first=first, end=config["periods"]["test_until"], step=step, monthly_orders=100.0, ids=test.order_id.to_numpy(),
                           states=test.to_state.to_numpy(), orders=[(day, {f"p{i % 12}": 1}) for i, day in enumerate(days)], place=np.arange(len(test)),
                           step_one=reroute.quick_seller_days(test, assume))


def trouble(held, times, slower):
    cases, busiest, in_stock = step6.run(held, held.step, pd.DataFrame({"km_from": [0, 400], "times": times}), slower)
    assert busiest == "SP"
    return cases["平常"][0], cases["长途运输变慢"][0], in_stock


def test_a_slowdown_of_one_changes_nothing(held):
    calm, slow, _ = trouble(held, [1.0, 1.0], 1.0)
    assert slow == pytest.approx(calm) and calm["avg_days"] < calm["step_one_days"]


def test_slow_transport_hits_direct_parcels_and_parcels_from_the_warehouse(held):
    """From 400 km on, transport takes twice as long: for the sellers' parcels by their distance, for
    parcels from the warehouse by the distance between warehouse and customer. Waiting takes as long as before."""
    _, slow, _ = trouble(held, [1.0, 2.0], 1.0)
    t, a, case = held.test, held.assume, held.case
    found = common.Shop(case.world, a, held.step["serve_by_state"], case.share, held.first, held.end).play(held.states, held.orders)[0]
    route = replay.from_warehouses(t, held.step["serve_by_state"], case.capitals, case.freight, case.days, a)
    direct = held.step_one + np.where(t.km >= 400, t.transit_days, 0)
    waiting = t.pay_days.to_numpy() + reroute.warehouse_wait(t, a)
    house = route["days"] + np.where(route["km"] >= 400, route["days"] - waiting, 0)
    assert 0.05 < found.mean() < 0.9 and (route["km"][found] >= 400).any() and (route["km"][found] < 400).any()
    assert slow["step_one_days"] == pytest.approx(direct.mean()) and slow["avg_days"] == pytest.approx(np.where(found, house, direct).mean())


def test_late_new_stock_leaves_gaps_on_the_shelves(held):
    _, slow, in_stock = trouble(held, [1.0, 1.0], 1.0)
    _, later, gaps = trouble(held, [1.0, 1.0], 4.0)
    assert gaps < in_stock - 0.1 and later["avg_days"] > slow["avg_days"]


def test_more_orders_share_the_monthly_fee_and_a_closed_warehouse_ships_nothing(held):
    cases, _, _ = step6.run(held, held.step, pd.DataFrame({"km_from": [0], "times": [1.0]}), 1.0)
    calm, more, closed = cases["平常"][0], cases["需求涨三成"], cases["最忙的仓停四周（只看这四周）"]
    assert len(more) == 2 and more[0]["avg_days"] != more[1]["avg_days"] and all(m["extra_cost"] < calm["extra_cost"] for m in more)
    assert len(closed) == 17 and all(c["avg_days"] == pytest.approx(c["step_one_days"]) for c in closed)

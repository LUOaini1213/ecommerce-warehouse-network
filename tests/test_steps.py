"""The functions of the scripts on small cases by hand: shelves of a whole plan, tables, prices."""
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

ASSUME = {"popular_min_units": 3, "in_stock_rate": 0.95, "replenish_weeks": 2.0, "site_fee_month": 100.0, "block_rent_month": 10.0, "holding_rate_year": 0.24}


# ---------- one decision day ----------

def test_the_rule_for_other_decision_days_gives_the_periods_of_the_project(config):
    periods, ours = common.Case.periods_for("2018-04-02"), config["periods"]
    assert (str(periods["learn_from"].date()), str(periods["learn_until"].date())) == (ours["learn_from"], ours["learn_until"])
    january = common.Case.periods_for("2018-01-01")
    assert (str(january["learn_from"].date()), str(january["learn_until"].date())) == ("2016-12-01", "2017-12-01")


# ---------- the shelves of a plan ----------

class SmallWorld:
    """p sells well until May, q from May on. Both cost 10 reais."""
    def __init__(self):
        self.asked = []

    def list_of(self, day, assume):
        self.asked.append(str(day))
        products = ["p"] if day.month < 5 else ["q"]
        return pd.DataFrame({"product_id": products, "price": [10.0]}), stock.Shelves([90.0], [10.0], assume["in_stock_rate"], assume["replenish_weeks"])


SERVE, SHARE = {"A": "A", "B": "A", "C": "C", "D": None}, {"A": 0.3, "B": 0.2, "C": 0.1, "D": 0.4}


def shop(**changes):
    return common.Shop(SmallWorld(), ASSUME, SERVE, SHARE, "2018-04-02", "2018-06-11", **changes)


def test_a_new_list_on_the_opening_day_and_every_first_of_a_month():
    s = shop()
    assert s.world.asked == ["2018-04-02", "2018-05-01", "2018-06-01"] and s.days == 70 and s.lead == 14
    assert [(day, list(levels)) for day, levels in s.lists["A"]] == [(0, ["p"]), (29, ["q"]), (60, ["q"])]
    assert s.leaving_the_list() == 0.5                                  # p left in May, nothing left in June


def test_the_size_of_a_warehouse_is_the_share_of_its_states():
    s, larger = shop(), shop(times=1.3)
    assert s.sizes == pytest.approx({"A": 0.5, "C": 0.1}) and larger.sizes == pytest.approx({"A": 0.65, "C": 0.13})
    shelves = stock.Shelves([90.0], [10.0], 0.95, 2.0)
    assert s.lists["A"][0][1] == {"p": shelves.cheapest_levels(0.5)[0]} and s.lists["C"][0][1] == {"p": shelves.cheapest_levels(0.1)[0]}
    assert shop(slower=1.5).lead == 21


def test_orders_go_to_the_shelves_of_their_own_warehouse():
    """D has no warehouse. C keeps few units of p; q is not stocked before May."""
    s = shop()
    few = s.lists["C"][0][1]["p"]
    orders = [(1.0, {"p": few}), (2.0, {"p": 1}), (3.0, {"p": 1}), (4.0, {"p": 1}), (5.0, {"q": 1})]
    found, listed, value = s.play(np.array(["C", "C", "A", "D", "B"]), orders)
    assert found.tolist() == [True, False, True, False, False] and listed.tolist() == [True, True, True, False, False]
    assert set(value) == {"A", "C"} and value["A"]["last_day"] > value["A"]["not_on_the_list"] > 0


def test_only_the_closed_warehouse_stops():
    s = shop()
    orders = [(8.0, {"p": 1}), (8.5, {"p": 1})]
    assert s.play(np.array(["A", "C"]), orders, closed=("A", 7, 35))[0].tolist() == [False, True]
    assert s.play(np.array(["A", "C"]), orders)[0].tolist() == [True, True]


def test_the_value_of_the_stock_by_hand():
    """Nobody buys anything. p stays on the shelf for all 70 days, q arrives 14 days after 1 May and stays for 27."""
    s = shop()
    p, q = s.lists["C"][0][1]["p"], s.lists["C"][1][1]["q"]
    value = s.play(np.array([]), [])[2]["C"]
    assert value == pytest.approx({"average": 10 * (p * 70 + q * 27) / 70, "last_day": 10 * (p + q), "not_on_the_list": 10 * p})
    assert s.monthly_stock({"C": value}) == pytest.approx(0.02 * value["average"])
    assert s.monthly_building({"A": 1.5, "C": 1.0}) == 2 * 100 + 2.5 * 10


# ---------- step 4 ----------

def test_the_description_of_a_ladder_by_hand():
    """The two-state case of test_network: 200 orders a month, 100 reais per warehouse."""
    p = problem(**TWO, stock_curve=lambda size: 20.0)
    one, two = step4.describe(p, net.ladder(p, 10, 2))
    assert (one["name"], one["serve_by_state"], one["worth_it_from_price"]) == ("w0", {"s0": "w0", "s1": None}, 1.0)
    assert (one["extra_cost"], one["days_saved"], one["reais_per_day"]) == (1.1, 1.0, 1.1)              # 0.5 parcels, 0.5 building, 0.1 stock
    assert one["extra_cost_with_the_straight_line"] == 1.0 and one["planned_orders_week"] == {"w0": pytest.approx(23.1)}
    assert (two["name"], two["extra_cost"], two["days_saved"], two["reais_per_day_last_step"]) == ("w0+w1", 2.2, 1.5, 2.2)


def test_cities_stand_in_the_order_in_which_they_come_in():
    p = problem(np.ones((3, 3)), np.ones((3, 3)), [10, 30, 20])
    steps = [(1.0, net.Plan((DIRECT, DIRECT, 2))), (2.0, net.Plan((0, 1, 2))), (3.0, net.Plan((0, 0, 0)))]
    assert [names for _, _, names in step4.with_cities(p, steps)] == [["w2"], ["w2", "w1", "w0"], ["w0"]]


def test_the_second_warehouse_next_to_a_given_first_one():
    """Warehouse 1 is worth it from 2 reais per day, warehouse 2 needs 3."""
    p = problem([[1.0, 9, 9], [9, 1.0, 1.0]], [[2.0, 0, 0], [0, 1.0, 2 / 3]])
    assert [(r["warehouses"], r["worth_it_from_price"]) for r in step4.opening_second(p, "w0")] == [(["w0", "w1"], 2.0), (["w0", "w2"], 3.0)]
    assert [(r["city"], r["price"], r["states"]) for r in step4.opening_alone(p)] == [("w0", 1.0, ["s0"]), ("w1", 2.0, ["s1"]), ("w2", 3.0, ["s1"])]


def test_counting_the_cities_of_the_redrawn_weeks():
    draws = [[{"price": 9.0, "warehouses": ["B"]}, {"price": 12.0, "warehouses": ["B", "A"]}], [{"price": 11.0, "warehouses": ["B"]}, {"price": 13.0, "warehouses": ["B", "C", "A"]}]]
    out = step4.count_cities(draws)
    assert (out["cities_1"], out["cities_2"], out["cities_3"]) == ({"B": 2}, {"A+B": 1, "–": 1}, {"–": 1, "A+B+C": 1})
    assert out["draws"] == 2 and 9.0 < out["first_price"]["low"] < out["first_price"]["high"] < 11.0


# ---------- step 5 ----------

def report(name, cost, saved):
    return {"name": name, "count": len(name), "warehouses": list(name), "extra_cost": cost, "days_saved": saved, "reais_per_day": cost / saved}


def test_one_row_for_every_number_of_warehouses():
    """AC costs less per day than AB. The third plan was frozen as A, B, C, but C comes in before B now."""
    reports = [report("A", 2.0, 0.2), report("AB", 6.0, 0.3), report("ABC", 9.0, 0.6), report("AC", 5.0, 0.4)]
    rows = step5.one_row_per_count(reports)
    assert [(r["name"], r["warehouses"], r["reais_per_day_last_step"]) for r in rows] == [("A", ["A"], 10.0), ("AC", ["A", "C"], 15.0), ("ABC", ["A", "C", "B"], 20.0)]
    plans = {r["name"]: {"worth_it_from_price": 7.0 + r["count"]} for r in reports}
    assert [(c["city"], c["planned_from_price"], c["reais_per_day_last_step"]) for c in step5.second_choices(plans, reports, rows[0])] == [("B", 9.0, 40.0), ("C", 9.0, 15.0)]


def test_a_third_party_by_hand():
    """5% of the orders leave from the warehouse. Own building and handling cost 2.5 per order of the country,
    or 50 per parcel. Everything else costs 1 more, and 0.2 days are saved."""
    first = {"cost_parts": {"building": 2.4, "handling": 0.1}, "through_warehouse": 0.05, "extra_cost": 3.5, "days_saved": 0.2}
    out = step5.third_party(first)
    assert out["own_building_per_parcel"] == 50.0
    assert [(r["fee"], r["extra_cost"], r["reais_per_day"]) for r in out["by_fee"]] == [(10, 1.5, 7.5), (20, 2.0, 10.0), (30, 2.5, 12.5), (40, 3.0, 15.0)]


def test_pick_ups_by_hand():
    """Four orders leave from the warehouse: seller x twice in week 1 and once in week 2, seller y once. Three
    stops in 20 weeks. Orders that ship directly need no stop, and one of ten orders could not be measured."""
    test = pd.DataFrame({"to_state": ["A"] * 6, "seller_id": list("xxyxzz"), "x": 0})
    leaves = np.array([True, True, True, True, False, False])
    held = SimpleNamespace(test=test, week=np.array([1, 1, 1, 2, 1, 2]), ids=range(12), monthly_orders=100.0)
    out = step5.pick_ups(held, {"serve_by_state": {"A": "W"}}, {"leaves": leaves}, {"days_saved": 0.1})
    month = 3 / 20 * 52 / 12 * 12 / 6
    assert out == {"stops_per_month": round(month), "extra_reais_per_day_if_a_stop_costs_10": round(10 * month / 100 / 0.1, 2)}


def test_the_heaviest_lane_by_hand():
    """A sends 3 kg to warehouse W for two customer states, B 2 kg. The heavy parcel to D is shipped directly,
    the one that found an empty shelf as well. One of six orders could not be measured."""
    test = pd.DataFrame({"from_state": ["A", "A", "B", "A", "A"], "to_state": ["C", "E", "C", "D", "C"], "kg": [1000.0, 2000.0, 2000.0, 9000.0, 9000.0]})
    held = SimpleNamespace(test=test, ids=range(6))
    assert step5.heaviest_lane(held, {"serve_by_state": {"C": "W", "E": "W", "D": None}}, np.array([True, True, True, False, False])) == round(3 / 20 * 6 / 5, 3)


# ---------- step 6 ----------

def test_averages_and_ranges_of_repeated_cases():
    row = lambda now, then, cost: {"step_one_days": now, "step_one_in_time": 0.5, "avg_days": then, "share_in_time": 0.6, "extra_cost": cost}
    out = step6.shorten({"once": [row(9.0, 8.0, 3.0)], "twice": [row(9.0, 8.0, 3.0), row(10.0, 8.5, 5.0)]})
    assert out["once"]["days_saved"] == 1.0 and "days_saved_lowest" not in out["once"]
    assert (out["twice"]["days_saved"], out["twice"]["days_saved_lowest"], out["twice"]["days_saved_highest"], out["twice"]["extra_cost"]) == (1.25, 1.0, 1.5, 4.0)
    assert out["twice"]["step_one"]["avg_days"] == 9.5 and out["twice"]["with_warehouses"]["avg_days"] == 8.25


def test_an_order_can_count_twice_in_a_stress_case():
    """Order 0 is played twice: once from the warehouse, once directly."""
    test = pd.DataFrame({"kg": [1000.0, 1.0], "freight": [20.0, 30.0]})
    held = SimpleNamespace(test=test, assume={"service_days": 7, "shared_truck_tonne_km": 2.0, "handling_per_order": 1.0})
    route = {"days": np.array([3.0, 4.0]), "freight": np.array([10.0, 10.0]), "seller_km": np.array([1.0, 1.0]), "km": np.array([1.0, 1.0])}
    out = step6.judge(held, None, route, np.array([0, 1, 0]), np.array([True, False, False]), np.array([9.0, 6.0]), 0.5, 0.25)
    assert out["step_one_days"] == 8.0 and out["avg_days"] == 6.0 and out["share_in_time"] == pytest.approx(2 / 3)
    assert out["extra_cost"] == pytest.approx((10 - 20 + 2 + 1) / 3 + 0.75)


STEP = {"serve_by_state": {"SP": "SP", "RJ": "SP", "MG": "SP"}, "blocks": {"SP": 1.0}, "planned_orders_week": {"SP": 9.0}}


@pytest.fixture()
def held(orders, capitals, learned, assume, config, monkeypatch):
    """The invented orders of the 20 weeks. Every order is for one of 12 products that all sell equally
    fast; three states use a warehouse in Sao Paulo."""
    monkeypatch.setattr(step6, "REPEATS", 2)
    test = data.split_periods(orders, config["periods"])[1]
    sold = pd.DataFrame({"product_id": [f"p{i}" for i in range(12)], "price": 20.0})
    world = SimpleNamespace(list_of=lambda day, a: (sold, stock.Shelves(np.full(12, 40.0), sold.price, a["in_stock_rate"], a["replenish_weeks"])))
    first = pd.Timestamp(config["periods"]["decision_day"])
    days = (test.bought_at - first).dt.total_seconds() / 86400
    case = SimpleNamespace(world=world, capitals=capitals, freight=learned[0], days=learned[1], share=test.to_state.value_counts(normalize=True).to_dict())
    step = {**STEP, "serve_by_state": {**dict.fromkeys(case.share), **STEP["serve_by_state"]}}
    return SimpleNamespace(case=case, test=test, assume=assume, first=first, end=config["periods"]["test_until"], step=step, monthly_orders=100.0, ids=test.order_id.to_numpy(),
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


def test_more_orders_share_the_building_and_a_closed_warehouse_ships_nothing(held):
    cases, _, _ = step6.run(held, held.step, pd.DataFrame({"km_from": [0], "times": [1.0]}), 1.0)
    calm, more, closed = cases["平常"][0], cases["需求涨三成"], cases["最忙的仓停四周（只看这四周）"]
    assert len(more) == 2 and more[0]["avg_days"] != more[1]["avg_days"] and all(m["extra_cost"] < calm["extra_cost"] for m in more)
    assert len(closed) == 17 and all(c["avg_days"] == pytest.approx(c["step_one_days"]) for c in closed)

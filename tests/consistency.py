"""Do the results of one run belong together?

The same checks are used twice: for the committed results of the real data (test_results.py) and
for a small run of the real scripts on invented data (test_whole_run.py).
"""
import json
from datetime import date, timedelta

import pytest

from ecomnet.settings import base_values, load_config


class Run:
    """The results folder and the web data of one run, and the assumptions it used."""

    def __init__(self, home):
        self.home, self.files = home, {}
        self.config = load_config(home / "config" / "assumptions.json")
        self.assume = base_values(self.config)

    def __getattr__(self, name):
        if name not in self.files:
            self.files[name] = json.loads((self.home / "results" / f"{name}.json").read_text(encoding="utf-8"))
        return self.files[name]

    @property
    def page(self):
        text = (self.home / "web" / "data.js").read_text(encoding="utf-8")
        return json.loads(text[text.index("{"):text.rindex(";")])

    @property
    def frozen(self):
        return {step["name"]: step for step in self.plan["ladder"] + self.plan["close_calls"]}


near = lambda value, tolerance: pytest.approx(value, abs=tolerance)


# ---------- the decision day ----------

def the_ladder_rises(run):
    """More warehouses, higher prices, more days saved; every number of a plan follows from its parts."""
    steps, before = run.plan["ladder"], {"count": 0, "worth_it_from_price": 0, "extra_cost": 0, "days_saved": 0}
    for step in steps:
        assert step["count"] == len(step["warehouses"]) > before["count"] and step["worth_it_from_price"] >= before["worth_it_from_price"]
        assert step["days_saved"] > before["days_saved"] and set(step["serve_by_state"].values()) - {None} == set(step["warehouses"])
        assert sum(step["extra_cost_parts"].values()) == near(step["extra_cost"], 3e-4)
        assert step["reais_per_day"] == pytest.approx(step["extra_cost"] / step["days_saved"], rel=2e-3)
        assert step["reais_per_day_last_step"] == pytest.approx((step["extra_cost"] - before["extra_cost"]) / (step["days_saved"] - before["days_saved"]), rel=6e-3)
        assert step["days_saved_per_parcel"] == pytest.approx(step["days_saved"] / (sum(step["planned_orders_week"].values()) * 52 / 12 / run.network["monthly_orders_forecast"]), rel=0.03)
        before = step


def every_state_may_ship_directly(run):
    """The first warehouse does not serve the whole country."""
    assert None in run.plan["ladder"][0]["serve_by_state"].values()


def buildings_are_paid_by_the_block(run):
    a, orders = run.assume, run.network["monthly_orders_forecast"]
    for step in run.plan["ladder"]:
        month = sum(a["site_fee_month"] + blocks * a["block_rent_month"] for blocks in step["blocks"].values())
        assert step["extra_cost_parts"]["building"] == pytest.approx(month / orders, rel=2e-3)
        for w, blocks in step["blocks"].items():
            assert blocks == near(max(1.0, step["planned_orders_week"][w] * a["capacity_headroom"] / a["block_orders_week"]), 2e-3)


def the_straight_line_for_the_stock_is_close(run):
    """Its error is stated, and the plans cost nearly the same with the line and with the curve."""
    assert 0 < run.network["stock_line_largest_error"] < 0.15
    for step in run.plan["ladder"]:
        assert abs(step["extra_cost"] - step["extra_cost_with_the_straight_line"]) <= 1.01 * run.network["stock_line_largest_error"] * step["extra_cost_parts"]["stock"] + 2e-4


def the_planner_uses_the_forecast_of_the_decision_day(run):
    """No week after the decision day may enter. A state without any forecast order counts with 0.1."""
    forecast = run.demand["forecast_per_week"]
    assert run.network["monthly_orders_forecast"] == near(sum(max(v, 0.1) for v in forecast.values()) * 52 / 12, 0.2)
    assert run.network["monthly_orders_forecast"] == near(run.demand["forecast_total_per_week"] * 52 / 12, 0.02 * run.network["monthly_orders_forecast"] + 5)


def base_cases_repeat_the_plan(run):
    """The first row of every table about other conditions is the plan itself."""
    network, plan = run.network, run.plan["ladder"]
    expected = [(step["warehouses"], near(step["worth_it_from_price"], 0.006)) for step in plan if step["count"] <= 3]
    same = lambda steps: [(s["warehouses"], s["price"]) for s in steps] == expected
    assert same(network["one_at_a_time"][0]["steps"])
    assert same(next(r for r in network["thresholds"] if r["min_units"] == run.assume["popular_min_units"])["steps"])
    assert same(next(r for r in network["decision_days"] if r["day"] == run.plan["decision_day"])["steps"])
    assert all(r["value"] != run.assume.get(r["key"]) for r in network["one_at_a_time"][1:])
    assert network["opening_alone"][0] == {"city": plan[0]["warehouses"][0], "price": near(plan[0]["worth_it_from_price"], 0.006), "states": sorted(s for s, w in plan[0]["serve_by_state"].items() if w)}
    prices = [r["price"] for r in network["all_prices"]]
    assert prices == sorted(prices) and prices[-1] <= run.config["price_of_speed"]["highest"]


def the_close_calls_are_the_next_best_second_cities(run):
    first, second = run.plan["ladder"][0], run.network["opening_second"]
    assert [r["price"] for r in second] == sorted(r["price"] for r in second)
    pairs = [step for step in run.frozen.values() if step["count"] == 2]
    assert {tuple(step["warehouses"]) for step in pairs} >= {(first["warehouses"][0], r["city"]) for r in second[:3]}
    for step in run.plan["close_calls"]:
        assert step["count"] == 2 and step["warehouses"][0] == first["warehouses"][0] and step["name"] not in {s["name"] for s in run.plan["ladder"]}


def the_trial_uses_what_was_known(run):
    """The shelves were tried out before the decision day; planning with that rate makes every price higher or lower as it should."""
    trial, base = run.network["one_at_a_time"][-1], run.network["one_at_a_time"][0]
    assert trial["key"] == "trial" and trial["value"] == run.network["trial_of_the_shelves"]["in_stock"] < 1
    if trial["value"] < run.assume["in_stock_rate"]:
        assert trial["steps"][0]["price"] > base["steps"][0]["price"]


def solver_checks_passed(run):
    check, rules = run.network["solver_check"], run.network["greedy_under_random_assumptions"]
    assert check["largest_gap"] < 1e-6 and 0 < check["prices_compared"] <= check["prices"] and check["greedy_same_cities"] <= check["prices"]
    assert rules["largest_loss"] >= 0 and rules["same_cities"] <= rules["cases"] and rules["most_warehouses"] >= 1


def redrawn_weeks_differ(run):
    redrawn = run.network["redrawn_weeks"]
    assert redrawn["first_price"]["low"] < redrawn["first_price"]["high"]
    assert all(sum(redrawn[f"cities_{n}"].values()) == redrawn["draws"] for n in (1, 2, 3))


def forecasts_are_split_by_the_decision_day(run):
    """A start week counts as known only if all eight weeks after it were over on the decision day."""
    day, demand = date.fromisoformat(run.config["periods"]["decision_day"]), run.demand
    over = [date.fromisoformat(s) + timedelta(weeks=demand["horizon_weeks"]) <= day for s in demand["starts"]]
    count = lambda rows: next(r["starts"] for r in rows if r["method"] == "最近 4 周平均")
    assert count(demand["result_known_on_decision_day"]) == sum(over)
    assert count(demand["result_known_only_later"]) == len(over) - sum(over)
    errors = {r["method"]: r["total_error"] for r in demand["result_known_on_decision_day"]}
    assert errors[demand["chosen_method"]] <= min(errors.values()) + 0.0101


# ---------- the held-out weeks ----------

def step_one_comes_first(run):
    """Everything later is compared with step one, which is faster than today at the same freight."""
    r = run.replay
    assert r["step_one"]["avg_days"] < r["today"]["avg_days"] - 0.1 and r["step_one"]["share_in_time"] > r["today"]["share_in_time"]
    assert r["step_one"]["cost_per_order"] == r["today"]["cost_per_order"] == r["today"]["cost_parts"]["parcels"]
    half = r["step_one_if_half_of_the_late_orders_comply"]
    for key in ("avg_days", "share_in_time"):
        assert half[key] == near((r["today"][key] + r["step_one"][key]) / 2, 1e-4)
    assert r["step_one"]["p90_days"] < half["p90_days"] < r["today"]["p90_days"]


def replayed_plans_add_up(run):
    r, before = run.replay, {"extra_cost": 0.0, "days_saved": 0.0}
    for row in r["steps"]:
        assert row["name"] in run.frozen and sorted(row["warehouses"]) == sorted(run.frozen[row["name"]]["warehouses"])
        assert sum(row["cost_parts"].values()) == near(row["cost_per_order"], 5e-4)
        assert row["extra_cost"] == near(row["cost_per_order"] - r["step_one"]["cost_per_order"], 5e-4)
        assert row["days_saved"] == near(r["step_one"]["avg_days"] - row["avg_days"], 3e-4)
        assert row["reais_per_day"] == pytest.approx(row["extra_cost"] / row["days_saved"], rel=2e-3)
        assert row["reais_per_day_last_step"] == pytest.approx((row["extra_cost"] - before["extra_cost"]) / (row["days_saved"] - before["days_saved"]), rel=6e-3)
        assert row["days_saved_95"]["low"] <= row["days_saved"] <= row["days_saved_95"]["high"]
        assert row["reais_per_day_95"]["low"] <= row["reais_per_day"] <= row["reais_per_day_95"]["high"]
        before = row


def parcels_from_the_warehouse_carry_their_costs(run):
    """Handling is paid for the parcels that really left from a warehouse, buildings for every block, stock for what really lay there."""
    a, r = run.assume, run.replay
    for row in r["steps"]:
        blocks = run.frozen[row["name"]]["blocks"]
        assert row["cost_parts"]["handling"] == near(row["through_warehouse"] * a["handling_per_order"], 3e-4)
        assert row["cost_parts"]["building"] == pytest.approx(sum(a["site_fee_month"] + b * a["block_rent_month"] for b in blocks.values()) / r["all_orders_per_month"], rel=1e-3)
        value = sum(v["average"] for v in row["stock_value"].values())
        assert row["cost_parts"]["stock"] == pytest.approx(value * a["holding_rate_year"] / 12 / r["all_orders_per_month"], rel=2e-3)
        assert row["days_saved_per_parcel"] == pytest.approx(row["days_saved"] / row["through_warehouse"], rel=5e-3)
        assert row["parcels_per_month"] == pytest.approx(row["through_warehouse"] * r["all_orders_per_month"], rel=0.1)
        assert max(row["busiest_week"].values()) < 1                # no warehouse was ever too small
        assert 0.5 < row["in_stock"] < 1 and all(0 <= v["not_on_the_list"] <= v["last_day"] for v in row["stock_value"].values())


def the_second_city_is_chosen_openly(run):
    """All frozen candidates are listed, and the table of results shows the one with the lowest price of a day."""
    r = run.replay
    choices, row = r["choices_for_the_second"], next((s for s in r["steps"] if s["count"] == 2), None)
    assert len(choices) == sum(step["count"] == 2 for step in run.frozen.values())
    if row:
        assert min(c["reais_per_day_last_step"] for c in choices) == row["reais_per_day_last_step"]
        assert next(c["city"] for c in choices if c["reais_per_day_last_step"] == row["reais_per_day_last_step"]) in row["warehouses"]


def best_plan_for_every_price(run):
    """Try every price: the plan named for it must have the lowest cost minus price times days saved."""
    r = run.replay
    plans = {0: (0.0, 0.0), **{s["count"]: (s["extra_cost"], s["days_saved"]) for s in r["steps"]}}
    for price in [x / 4 for x in range(0, 240)]:
        if any(abs(price - row["from"]) < 0.05 for row in r["best_by_price"]):
            continue
        named = [row["count"] for row in r["best_by_price"] if row["from"] <= price][-1]
        assert named == min(plans, key=lambda n: plans[n][0] - price * plans[n][1]), price


def customers_and_months_add_up(run):
    r = run.replay
    for row in r["steps"]:
        groups = r["customers"][str(row["count"])]
        gain = lambda g: g["share_of_all_orders"] * (g["step_one"]["avg_days"] - g["with_warehouse"]["avg_days"])
        assert set(groups) == set(row["warehouses"])
        assert sum(gain(g["served_states"]) for g in groups.values()) == near(row["days_saved"], 2e-3)
        assert sum(gain(g["parcels_from_the_warehouse"]) for g in groups.values()) == near(row["days_saved"], 2e-3)
        assert sum(g["parcels_from_the_warehouse"]["share_of_all_orders"] for g in groups.values()) == near(row["through_warehouse"], 3e-4)
        months = [(m["orders"], m["steps"][str(row["count"])]["days_saved"]) for m in r["by_month"]]
        assert sum(n for n, _ in months) == r["orders"] and sum(n * d for n, d in months) / r["orders"] == near(row["days_saved"], 2e-4)
        for w, group in groups.items():                         # the same customers, once per warehouse and once per state
            for now, column in (("today", "today"), ("step_one", "step_one"), ("with_warehouse", str(row["count"]))):
                assert r["by_state"][w][column] == [near(group["home_state"][now]["avg_days"], 0.006), near(group["home_state"][now]["share_in_time"], 6e-4)]
    for m in r["by_month"]:
        for row in r["steps"]:
            assert m["steps"][str(row["count"])]["reais_per_day"] * m["steps"][str(row["count"])]["days_saved"] == near(row["extra_cost"], 0.25 * row["extra_cost"])


def one_list_for_speed_cost_and_stock(run):
    """The table about the threshold contains the first warehouse itself. A longer list serves more orders and needs more stock."""
    lists, first = run.replay["lists_for_the_first_warehouse"], run.replay["steps"][0]
    ours = next(r for r in lists if r["min_units"] == run.assume["popular_min_units"])
    if first["name"] == run.plan["ladder"][0]["name"]:
        assert all(ours[k] == first[k] for k in ("on_the_list", "in_stock", "through_warehouse", "avg_days", "extra_cost", "reais_per_day"))
    products, listed = [r["products"] for r in lists], [r["on_the_list"] for r in lists]
    assert products == sorted(products, reverse=True) and listed == sorted(listed, reverse=True) and products[0] > products[-1]


def third_party_prices(run):
    """With a fee as high as the own costs per parcel, the third party is as dear as the own building."""
    r = run.replay
    first, fees, own = r["steps"][0], r["third_party"]["by_fee"], r["third_party"]["own_building_per_parcel"]
    slope = (fees[1]["reais_per_day"] - fees[0]["reais_per_day"]) / (fees[1]["fee"] - fees[0]["fee"])
    assert fees[0]["reais_per_day"] + slope * (own - fees[0]["fee"]) == near(first["reais_per_day"], 0.03 * first["reais_per_day"])
    assert all(row["reais_per_day"] == pytest.approx(row["extra_cost"] / first["days_saved"], rel=2e-3) for row in fees)


def nothing_beats_full_shelves(run):
    for row in run.replay["steps"]:
        bound = run.replay["upper_bound"][str(row["count"])]
        assert bound["avg_days"] < row["avg_days"] and bound["share_in_time"] > row["share_in_time"]


# ---------- trouble ----------

def normal_weeks_are_the_replay(run):
    for row in run.replay["steps"]:
        calm = run.stress["results"][str(row["count"])]["平常"]
        assert calm["with_warehouses"]["avg_days"] == near(row["avg_days"], 1e-3) and calm["extra_cost"] == near(row["extra_cost"], 2e-4)
        assert calm["step_one"]["avg_days"] == near(run.replay["step_one"]["avg_days"], 1e-3)


def trouble_changes_what_it_should(run):
    results = run.stress["results"]
    for row in run.replay["steps"]:
        calm, more, closed, slow = results[str(row["count"])].values()
        # more orders share the same buildings, and the shelves are planned for them
        assert more["extra_cost"] < calm["extra_cost"] and more["days_saved"] > 0.7 * calm["days_saved"]
        assert more["days_saved_lowest"] < more["days_saved"] < more["days_saved_highest"]
        # a closed warehouse saves no days, but its rent is still paid
        assert closed["days_saved"] < 0.85 * calm["days_saved"] and closed["extra_cost"] > 0.8 * calm["extra_cost"]
        assert closed["days_saved_lowest"] >= 0
        if row["count"] == 1:
            assert closed["days_saved"] == 0 and closed["step_one"] == closed["with_warehouses"]
        # slow transport changes both sides
        assert slow["step_one"]["avg_days"] != calm["step_one"]["avg_days"]
    slower = run.stress["new_stock_slower"]
    assert abs(slower - 1) > 0.02 and len({r["times"] for r in run.stress["slower_by_distance"]}) > 1


def late_new_stock_means_emptier_shelves(run):
    """In the invented data the "slow" months are faster, so new stock arrives earlier there."""
    slower = run.stress["new_stock_slower"]
    for row in run.replay["steps"]:
        late = run.stress["in_stock_when_new_stock_is_late"][str(row["count"])]
        assert late < row["in_stock"] - 0.005 if slower > 1.2 else late >= row["in_stock"] - 0.005


# ---------- the web page ----------

def page_shows_the_results(run):
    page, r = run.page, run.replay
    nobody, *plans = page["plans"]
    assert nobody["count"] == 0 and nobody["avg_days"] == r["step_one"]["avg_days"] and not any(nobody["serve"].values())
    assert page["today"]["avg_days"] == r["today"]["avg_days"] and page["by_price"] == r["best_by_price"] and page["half"]["avg_days"] == r["step_one_if_half_of_the_late_orders_comply"]["avg_days"]
    for shown, row in zip(plans, r["steps"], strict=True):
        assert all(shown[k] == row[k] for k in ("count", "warehouses", "avg_days", "share_in_time", "cost_per_order", "extra_cost", "days_saved", "reais_per_day"))
        assert shown["serve"] == run.frozen[row["name"]]["serve_by_state"]
        for w, group in shown["customers"].items():
            assert group["with_warehouse"] == r["customers"][str(row["count"])][w]["served_states"]["with_warehouse"] and 0 < group["through"] < 1
        for case, result in page["stress"][str(row["count"])].items():
            assert result["with_warehouses"] == run.stress["results"][str(row["count"])][case]["with_warehouses"]
    assert page["by_state"] == r["by_state"] and page["first_warehouse"]["parcels_per_month"] == r["steps"][0]["parcels_per_month"]


CHECKS = [the_ladder_rises, every_state_may_ship_directly, buildings_are_paid_by_the_block, the_straight_line_for_the_stock_is_close,
          the_planner_uses_the_forecast_of_the_decision_day, base_cases_repeat_the_plan,
          the_close_calls_are_the_next_best_second_cities, the_trial_uses_what_was_known, solver_checks_passed, redrawn_weeks_differ, forecasts_are_split_by_the_decision_day,
          step_one_comes_first, replayed_plans_add_up, parcels_from_the_warehouse_carry_their_costs, the_second_city_is_chosen_openly, best_plan_for_every_price,
          customers_and_months_add_up, one_list_for_speed_cost_and_stock, third_party_prices, nothing_beats_full_shelves, normal_weeks_are_the_replay,
          trouble_changes_what_it_should, late_new_stock_means_emptier_shelves, page_shows_the_results]

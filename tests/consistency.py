"""Do the results of one run belong together?

The same checks are used twice: for the committed results of the real data (test_results.py) and
for a small run of the real scripts on invented data (test_whole_run.py).
"""
import json
from datetime import date, timedelta

import pytest

from ecomnet.settings import base_values, load_config

TODAY, QUICK = "今天（真实）", "今天 + 卖家下一个工作日交货"
PLAN, POPULAR = "推荐方案（全部商品入仓）", "推荐方案（只有畅销品入仓）"
BOTH = "推荐方案（只有畅销品入仓）+ 其余下一个工作日交货"
BASE = base_values()


class Run:
    """The results folder and the web data of one run."""

    def __init__(self, home):
        self.home, self.files = home, {}

    def __getattr__(self, name):
        if name not in self.files:
            self.files[name] = json.loads((self.home / "results" / f"{name}.json").read_text(encoding="utf-8"))
        return self.files[name]

    @property
    def page(self):
        text = (self.home / "web" / "data.js").read_text(encoding="utf-8")
        return json.loads(text[text.index("{"):text.rindex(";")])


def plan_is_the_same_everywhere(run):
    chosen, network = run.plan["recommended"], run.network
    count = chosen["count"]
    same = next(p for p in network["plans"] if p["count"] == count)
    assert chosen["warehouses"] == same["warehouses"] == run.replay["by_count"][str(count)]["warehouses"]
    assert chosen["serve_by_state"] == same["serve_by_state"] == run.plan["by_count"][str(count)]
    assert network["methods"]["整数规划"]["warehouses"] == chosen["warehouses"]


def plan_meets_the_target_and_nothing_cheaper_does(run):
    """The target is exactly the chosen multiple of today's share in the learning months."""
    network, chosen = run.network, run.plan["recommended"]
    assert network["target_share_in_time"] == pytest.approx(BASE["service_multiple"] * network["today"]["share_in_time"], abs=2e-4)
    assert chosen["share_in_time"] >= network["target_share_in_time"] - 1e-4
    for p in network["plans"]:
        assert p["meets_target"] == (p["share_in_time"] >= network["target_share_in_time"] - 1e-4), p["count"]
        assert not p["meets_target"] or p["cost_per_order"] >= chosen["cost_per_order"]


def choice_is_tested(run):
    """Margin, other targets, redrawn weeks and the base row of the sweep tell the same story."""
    network, chosen = run.network, run.plan["recommended"]
    sets = {s["count"]: s for s in network["fastest_sets"]}
    assert max(sets) == chosen["count"]
    assert sets[chosen["count"]]["fastest"]["share_in_time"] >= chosen["share_in_time"] - 1e-4
    for s in sets.values():
        assert s["fastest"]["share_in_time"] >= s["second_fastest"]["share_in_time"]
        assert (s["sets_that_reach_the_target"] > 0) == (s["fastest"]["share_in_time"] >= network["target_share_in_time"] - 1e-4)
    base, *changed = network["one_at_a_time"]
    assert base["key"] == "base" and base["cost_per_order"] == chosen["cost_per_order"] and base["warehouses"] == chosen["warehouses"]
    assert changed and all(r["value"] != BASE[r["key"]] for r in changed)
    ours = [t for t in network["targets"] if t["is_ours"]]
    assert len(ours) == 1 and ours[0]["warehouses"] == chosen["warehouses"]
    again = [h for h in network["hand_over"] if (h["ready_days"], h["pickup_days_per_week"]) == (BASE["warehouse_dispatch_days"], BASE["pickup_days_per_week"])]
    assert len(again) == 1 and again[0]["warehouses"] == chosen["warehouses"]
    for h in network["hand_over"]:                          # the weekend makes the average wait longer
        extra = h["average_wait_days"] - h["ready_days"]
        assert extra == pytest.approx(0, abs=0.006) if h["pickup_days_per_week"] == 7 else 0.2 < extra < 0.7
    redrawn = network["redraw_learning_weeks"]
    assert redrawn["recommended"]["cities"] == chosen["warehouses"]
    assert redrawn["recommended"]["low"] < redrawn["recommended"]["average"] < redrawn["recommended"]["high"]
    assert redrawn["recommended"]["average"] == pytest.approx(chosen["share_in_time"] / network["today"]["share_in_time"], rel=0.1)


def moved_states_keep_the_target(run):
    """States that the documents call interchangeable must not break the speed target when all of them move."""
    network, chosen = run.network, run.plan["recommended"]
    movable = [r for r in network["borderline_states"] if r["keeps_target"]]
    lost = sum(r["order_share"] * r["change_in_time_share"] for r in movable)
    assert chosen["share_in_time"] + lost >= network["target_share_in_time"] - 3e-4


def stock_is_compared_fairly(run):
    """The cheapest stock, the stricter promise and the square-root rule all describe the recommended plan."""
    check, chosen = run.network["stock_check"], run.plan["recommended"]
    assert check["plan"] == pytest.approx(chosen["cost_parts"]["stock"], abs=0.002)
    assert check["one_warehouse"] == pytest.approx(run.network["plans"][0]["cost_parts"]["stock"], abs=0.002)
    assert check["times_one_warehouse"] == pytest.approx(check["plan"] / check["one_warehouse"], abs=0.02)
    assert check["times_by_the_square_root_rule"] == pytest.approx(sum(s ** 0.5 for s in chosen["order_share"].values()), abs=0.002)
    assert check["plan_if_every_product_reaches_the_rate"] > 1.02 * check["plan"]
    assert list(check["share_of_products_kept"]) == chosen["warehouses"]
    networks = run.replay["networks"]
    assert networks[POPULAR]["cost_parts"]["stock"] < networks[PLAN]["cost_parts"]["stock"]
    assert networks[POPULAR]["cost_parts"]["stock"] == networks[BOTH]["cost_parts"]["stock"]


def step_one_helps_every_network(run):
    """Quick sellers make today's network and the one with popular products only faster, at no extra cost."""
    networks = run.replay["networks"]
    for slow, quick in ((TODAY, QUICK), (POPULAR, BOTH)):
        assert networks[quick]["avg_days"] < networks[slow]["avg_days"] - 0.1
        assert networks[quick]["share_in_time"] > networks[slow]["share_in_time"]
        assert networks[quick]["cost_per_order"] == networks[slow]["cost_per_order"]


def hindsight_uses_the_later_months(run):
    later, replay = run.replay["rule_on_later_months"], run.replay["networks"]
    assert later["today_share_in_time"] == pytest.approx(replay[TODAY]["share_in_time"], abs=0.01)
    assert later["target_set_on_the_decision_day"] == run.network["target_share_in_time"]


def simulation_pays_the_same_monthly_cost(run):
    monthly, orders = run.stress["monthly_cost_of_buildings_and_stock"], run.replay["all_orders_per_month"]
    assert monthly["今天"] == 0
    for count, row in run.replay["by_count"].items():
        fixed = row["cost_parts"]["building"] + row["cost_parts"]["stock"]
        assert monthly[f"{count} 个仓"] == pytest.approx(fixed * orders, rel=1e-3, abs=0.002 * orders)


def late_new_stock_means_emptier_shelves(run):
    """Slower deliveries leave gaps on the shelves. In the invented data they are faster, which leaves fewer."""
    slower, late = run.stress["replenishment_slower"], run.stress["in_stock_when_replenishment_is_slow"]
    assert abs(slower - 1) > 0.02 and late
    for rate in late.values():
        assert rate < BASE["in_stock_rate"] - 0.001 if slower > 1 else rate > BASE["in_stock_rate"] + 0.001


def costs_add_up(run):
    replay = run.replay
    for part in [*replay["by_count"].values(), *replay["networks"].values(), *run.network["plans"]]:
        assert sum(part["cost_parts"].values()) == pytest.approx(part["cost_per_order"], abs=0.005)
    for name in (PLAN, BOTH):
        step = replay["after_step_one"][name]
        assert step["extra_cost_per_order"] == pytest.approx(replay["networks"][name]["cost_per_order"] - replay["networks"][QUICK]["cost_per_order"], abs=0.002)
        assert step["avg_days"]["average"] == pytest.approx(replay["networks"][name]["avg_days"] - replay["networks"][QUICK]["avg_days"], abs=0.002)


def empty_shelves_send_orders_direct(run):
    """At most 95% of the orders can leave from a warehouse, fewer if only popular products are stocked."""
    networks, rate = run.replay["networks"], BASE["in_stock_rate"]
    assert networks[TODAY]["through_warehouse"] == networks[QUICK]["through_warehouse"] == 0
    busiest = max(w["highest_week"] for w in networks[PLAN]["capacity_use"].values())
    assert networks[PLAN]["through_warehouse"] == pytest.approx(rate, abs=1e-6) if busiest <= 1 else networks[PLAN]["through_warehouse"] < rate
    stocked = run.replay["popular_coverage"][str(int(BASE["popular_min_units"]))]
    assert networks[POPULAR]["through_warehouse"] == pytest.approx(rate * stocked, abs=2e-4)
    assert networks[PLAN]["cost_parts"]["handling"] == pytest.approx(networks[PLAN]["through_warehouse"] * BASE["handling_per_order"], abs=0.001)


def solver_checks_passed(run):
    network = run.network
    assert network["small_case_check"]["same_answer"] == network["small_case_check"]["cases"]
    assert max(r["gap"] for r in network["full_case_check"]) < 1e-6
    rules = network["rules_against_integer_programme"]
    assert rules["greedy"]["average_gap"] >= 0
    low, high = rules["targets_as_multiples_of_today"]
    assert 1.4 <= low <= high <= 2.3


def replay_and_simulation_agree(run, days, reais=None):
    """Normal weeks in the simulation look like the replay. Costs only agree if the forecast was good,
    because the simulation spreads the monthly cost over the forecast orders."""
    replay, calm = run.replay, run.stress["results"]["平常"]
    assert calm["今天"]["avg_days"]["average"] == pytest.approx(replay["networks"][TODAY]["avg_days"], abs=days)
    assert calm[QUICK.replace(TODAY, "今天")]["avg_days"]["average"] == pytest.approx(replay["networks"][QUICK]["avg_days"], abs=days)
    for count, row in replay["by_count"].items():
        assert calm[f"{count} 个仓"]["avg_days"]["average"] == pytest.approx(row["avg_days"], abs=days)
        if reais is not None:
            assert calm[f"{count} 个仓"]["cost_per_order"]["average"] == pytest.approx(row["cost_per_order"], abs=reais)


def page_shows_the_results(run):
    page, replay, stress = run.page, run.replay, run.stress["results"]
    assert page["recommended"] == run.plan["recommended"]["count"]
    for choice in page["choices"][1:]:
        row = replay["by_count"][str(choice["count"])]
        assert (choice["avg_days"], choice["share_in_time"], choice["cost_per_order"]) == (row["avg_days"], row["share_in_time"], row["cost_per_order"])
        # the cost curve at the sample volume must be the replay itself, part by part
        parts = page["costs"][f"1|{BASE['site_fee_month']}"][choice["count"] - 1]
        assert parts == pytest.approx(list(row["cost_parts"].values()), abs=0.002)
        assert page["stress"]["需求涨三成"][choice["count"]]["avg_days"] == stress["需求涨三成"][f"{choice['count']} 个仓"]["avg_days"]
    assert page["choices"][0]["avg_days"] == replay["networks"][TODAY]["avg_days"]
    for case, row in page["stress_quick_sellers"].items():
        assert row["avg_days"] == stress[case][QUICK.replace(TODAY, "今天")]["avg_days"]
    assert [t["target"] for t in page["targets"]] == [t["target"] for t in run.network["targets"]]


def break_even_volumes_are_exact(run):
    """At the reported volume the plans must cost the same, not only at the next step of a table."""
    page, answers = run.page, run.volume_on_held_out_orders
    totals = {v: [sum(parts) for parts in page["costs"][f"{v}|{BASE['site_fee_month']}"]] for v in page["volumes"]}
    for v, costs in totals.items():
        assert answers["best_count_by_volume"][str(v)] == costs.index(min(costs)) + 1
        assert answers["recommended_cost_by_volume"][str(v)] == pytest.approx(costs[page["recommended"] - 1], abs=0.003)
        assert costs[page["recommended"] - 1] > answers["lowest_possible_cost_of_the_recommended_plan"]
    # the lowest possible cost, computed again: full trucks and rent for full buildings, no fee, no stock
    row, weekly = run.replay["by_count"][str(page["recommended"])]["cost_parts"], run.replay["all_orders_per_month"] * 12 / 52
    tonne_km = sum(k for _, k in run.replay["lanes_tonnes_and_tonne_km_per_week"][str(page["recommended"])].values()) / weekly
    planned = sum(max(v, 0.1) for v in run.demand["forecast_per_week"].values()) / weekly
    rent = planned * BASE["capacity_headroom"] / BASE["block_orders_week"] * BASE["block_rent_month"] * 12 / 52
    floor = row["parcel_freight"] + row["handling"] + tonne_km * BASE["truck_km"] / BASE["truck_full_tonnes"] + rent
    assert answers["lowest_possible_cost_of_the_recommended_plan"] == pytest.approx(floor, abs=0.01)
    never = answers["orders_per_month_when_the_recommended_plan_costs_no_more_than_today"] is None
    assert page["never_as_cheap_as_today"] == never
    if answers["lowest_possible_cost_of_the_recommended_plan"] >= answers["today_cost"]:
        assert never                                        # even an endless volume would not be enough
    # more orders fill the trucks: the transport to the warehouses gets cheaper, but never cheaper than with full trucks
    small, large = (page["costs"][f"{v}|{BASE['site_fee_month']}"] for v in (1, max(page["volumes"])))
    part = lambda costs, name: [row[page["parts"].index(name)] for row in costs]
    full = BASE["truck_km"] / BASE["truck_full_tonnes"] / BASE["shared_truck_tonne_km"]
    few, many = part(small, "linehaul"), part(large, "linehaul")
    assert many[0] < few[0]                                 # one warehouse has the fullest trucks
    assert all(a * full - 1e-3 <= b <= a for a, b in zip(few, many))
    # buildings and stock are spread over more orders, parcels and handling are not
    for name in ("building", "stock"):
        assert all(b < a for a, b in zip(part(small, name), part(large, name))), name
    for name in ("parcel_freight", "handling"):
        assert part(small, name) == part(large, name), name
    for count, orders in answers["orders_per_month_from_which_this_many_warehouses_or_more_are_cheapest"].items():
        few = {v: min(costs[: int(count) - 1]) - min(costs[int(count) - 1:]) for v, costs in totals.items()}
        for v, gain in few.items():                         # positive gain: more warehouses are cheaper
            if orders is None or v * page["monthly_orders"] < orders:
                assert gain <= 1e-3, (count, v)
            else:
                assert gain >= -1e-3, (count, v)


def forecasts_are_split_by_the_decision_day(run):
    """A start week counts as known only if all eight weeks after it were over on the decision day."""
    day, demand = date.fromisoformat(load_config()["periods"]["decision_day"]), run.demand
    over = [date.fromisoformat(s) + timedelta(weeks=demand["horizon_weeks"]) <= day for s in demand["starts"]]
    count = lambda rows: next(r["starts"] for r in rows if r["method"] == "最近 4 周平均")
    assert count(demand["result_known_on_decision_day"]) == sum(over)
    assert count(demand["result_known_only_later"]) == len(over) - sum(over)
    errors = {r["method"]: r["total_error"] for r in demand["result_known_on_decision_day"]}
    assert errors[demand["chosen_method"]] <= min(errors.values()) + 0.0101


def table_and_thresholds_agree(run):
    """The volumes in the table and the exact volumes at which more warehouses pay tell the same story."""
    volume = run.network["volume"]
    pays = volume["orders_per_month_from_which_this_many_warehouses_or_more_are_cheapest"]
    for row in volume["rows"]:
        for count, orders in pays.items():
            assert (row["cheapest"]["count"] >= int(count)) == (orders is not None and row["monthly_orders"] >= orders), (row["volume"], count)


CHECKS = [plan_is_the_same_everywhere, plan_meets_the_target_and_nothing_cheaper_does, choice_is_tested, moved_states_keep_the_target,
          stock_is_compared_fairly, simulation_pays_the_same_monthly_cost, late_new_stock_means_emptier_shelves, costs_add_up,
          step_one_helps_every_network, hindsight_uses_the_later_months,
          empty_shelves_send_orders_direct, solver_checks_passed, forecasts_are_split_by_the_decision_day, table_and_thresholds_agree, page_shows_the_results, break_even_volumes_are_exact]

"""Fill the document templates with numbers from results/*.json.

Every number in README.md and docs/*.md that describes a result is a {{name}} in the template and
is defined here once, with the results file and the path inside it. results/facts.json lists them all.
"""
import math
import re

import _path  # noqa: F401
from ecomnet.settings import RESULTS, ROOT, load_config, load_states, read_json, save_json

TEMPLATES = ROOT / "docs" / "templates"
TARGETS = {"README.md": ROOT / "README.md", "设计说明.md": ROOT / "docs" / "设计说明.md",
           "规划方案.md": ROOT / "docs" / "规划方案.md",
           "术语表.md": ROOT / "docs" / "术语表.md"}

TODAY, FAST, ONE = "今天（真实）", "今天 + 卖家 1 天内交货", "圣保罗单仓"
PLAN, POPULAR, BOTH = "推荐方案（全部商品入仓）", "推荐方案（只有畅销品入仓）", "推荐方案（只有畅销品入仓）+ 其余 1 天内交货"
CALM, GROWTH, CLOSED, SLOW = "平常", "需求涨三成", "最忙的仓停四周（只看停的四周）", "长途运输变慢"

# formats
one, two, whole, share = "{:.1f}".format, "{:.2f}".format, "{:,.0f}".format, "{:.0%}".format
share1, plain = "{:.1%}".format, "{}".format
wan = lambda v: f"{v / 10000:.1f} 万"
wan0 = lambda v: f"{v / 10000:.0f} 万"
ceil1 = lambda v: f"{math.ceil(v * 10) / 10:.1f}"
minus = lambda v: f"{abs(v):.1f}"


class Facts:
    def __init__(self):
        self.files, self.values, self.sources = {}, {}, {}

    def raw(self, file, path):
        if file not in self.files:
            self.files[file] = read_json(f"{file}.json")
        node = self.files[file]
        for part in path.split("/"):
            node = node[int(part)] if isinstance(node, list) else node[part]
        return node

    def add(self, name, file, path, form):
        assert name not in self.values, name
        self.values[name] = form(self.raw(file, path))
        self.sources[name] = f"results/{file}.json : {path}"

    def derive(self, name, text, source):
        assert name not in self.values, name
        self.values[name] = str(text)
        self.sources[name] = source


def collect():
    f = Facts()
    size = f.raw("demand", "forecast_per_week")
    city = Cities({s["state"]: s["capital_zh"] for s in load_states()}, size)
    state = {s["state"]: s["state_zh"] for s in load_states()}

    # data
    f.add("all_orders", "data_quality", "all_orders", whole)
    f.derive("all_orders_wan", wan(f.raw("data_quality", "all_orders")), "results/data_quality.json : all_orders")
    f.add("usable_orders", "data_quality", "usable_orders", whole)
    f.derive("usable_share", share1(f.raw("data_quality", "usable_orders") / f.raw("data_quality", "all_orders")), "usable_orders / all_orders")
    f.add("learning_orders", "data_quality", "learning_orders", whole)
    f.derive("learning_orders_wan", wan(f.raw("data_quality", "learning_orders")), "results/data_quality.json : learning_orders")
    f.add("test_orders", "data_quality", "test_orders", whole)
    reasons = [r for r in f.raw("data_quality", "reasons") if r["reason"] != "保留"]
    f.derive("quality_table", "\n".join(["| 没有用的原因 | 订单数 | 占比 |", "|---|---:|---:|"] + [
        f"| {r['reason']} | {r['orders']:,} | {r['share']:.2%} |" for r in reasons]), "results/data_quality.json : reasons")

    # current state
    origin = {r["state"]: r for r in f.raw("current_state", "by_origin")}
    destination = {r["state"]: r for r in f.raw("current_state", "by_destination")}
    f.derive("origin_sp", share(origin["SP"]["order_share"]), "results/current_state.json : by_origin")
    f.derive("destination_sp", share(destination["SP"]["order_share"]), "results/current_state.json : by_destination")
    f.derive("destination_rj", share(destination["RJ"]["order_share"]), "results/current_state.json : by_destination")
    f.add("near_days", "current_state", "by_distance/0/median_transit_days", one)
    f.add("far_days", "current_state", "by_distance/8/median_transit_days", one)
    f.add("near_freight", "current_state", "by_distance/0/median_freight", one)
    f.add("far_freight", "current_state", "by_distance/8/median_freight", one)
    weeks = {w["week"]: w["median_transit_days"] for w in f.raw("current_state", "by_handover_week")}
    f.derive("strike_before", one(weeks["2018-05-14"]), "results/current_state.json : by_handover_week")
    f.derive("strike_week", one(weeks["2018-05-21"]), "results/current_state.json : by_handover_week")

    # formulas
    for key, form in (("start", one), ("per_1000km", one), ("per_kg", one), ("per_kg_1000km", one), ("per_extra_item", one)):
        f.add(f"freight_{key}", "formulas", f"freight/{key}", form)
    f.derive("freight_same_state", minus(f.raw("formulas", "freight/same_state")), "results/formulas.json : freight/same_state")
    f.add("distance_share", "formulas", "freight_share_that_depends_on_distance", share)
    f.add("days_power", "formulas", "days/power", two)
    f.derive("half_distance", share(1 - f.raw("formulas", "days/days_when_distance_halves")), "results/formulas.json : days")
    f.derive("same_state_faster", share(1 - f.raw("formulas", "days/same_state")), "results/formulas.json : days/same_state")
    rows = {}
    for kind, label in (("freight_errors", "freight"), ("days_errors", "days")):
        for r in f.raw("formulas", kind):
            rows.setdefault(r["method"], {})[label] = r
    f.derive("formula_table", "\n".join(
        ["| 方法 | 运费误差，每条线路平均（雷亚尔） | 天数误差，每条线路平均（天） |", "|---|---:|---:|"]
        + [f"| {m} | {r['freight']['same_level_route_error']:.1f} | {r['days']['same_level_route_error']:.2f} |" for m, r in rows.items()]),
        "results/formulas.json : freight_errors, days_errors")
    f.add("routes_compared", "formulas", "days_errors/0/routes", plain)
    check = "local_check/held_out/outside_sao_paulo"
    f.add("local_orders", "formulas", f"{check}/local_orders", whole)
    f.add("local_real_7", "formulas", f"{check}/real_within_7", share1)
    f.add("local_formula_7", "formulas", f"{check}/formula_within_7", share1)
    f.add("local_real_days", "formulas", f"{check}/real_avg_days", one)
    f.add("local_formula_days", "formulas", f"{check}/formula_avg_days", one)
    f.add("local_naive_days", "formulas", "local_check/held_out_with_distance_only_power/formula_avg_days", one)
    f.add("local_naive_7", "formulas", "local_check/held_out_with_distance_only_power/formula_within_7", share1)
    f.add("rio_parcels", "formulas", "local_check/rio_as_origin/held_out/parcels", whole)
    f.derive("rio_real_faster", share(1 - f.raw("formulas", "local_check/rio_as_origin/held_out/real_ratio")), "results/formulas.json : local_check/rio_as_origin")
    f.derive("rio_formula_slower", share(f.raw("formulas", "local_check/rio_as_origin/held_out/formula_ratio") - 1), "results/formulas.json : local_check/rio_as_origin")
    gaps = [f.raw("formulas", f"local_check/{p}/local_freight_outside_sao_paulo") for p in ("learning", "held_out")]
    f.derive("local_freight_low", one(gaps[0]["real_avg_freight"] - gaps[0]["formula_avg_freight"]), "results/formulas.json : local_freight_outside_sao_paulo")
    f.derive("local_freight_high", one(gaps[1]["real_avg_freight"] - gaps[1]["formula_avg_freight"]), "results/formulas.json : local_freight_outside_sao_paulo")
    f.derive("northeast_local_orders", sum(f.raw("formulas", f"local_check/northeast/{p}/0/local_orders") for p in ("learning", "held_out")),
             "results/formulas.json : local_check/northeast")

    # demand
    f.add("demand_method", "demand", "chosen_method", plain)
    known = {r["method"]: r["total_error"] for r in f.raw("demand", "known_on_decision_day")}
    later = {r["method"]: r["total_error"] for r in f.raw("demand", "after_decision_day")}
    f.derive("demand_table", "\n".join(["| 方法 | 决策日以前的误差 | 决策日以后的误差 |", "|---|---:|---:|"] + [
        f"| {m} | {known[m]:.1%} | {later[m]:.1%} |" for m in known]), "results/demand.json")
    f.derive("demand_error", share(known[f.values["demand_method"]]), "results/demand.json : known_on_decision_day")
    f.derive("demand_error_ml", share(known["梯度提升树（机器学习）"]), "results/demand.json : known_on_decision_day")
    f.derive("demand_error_ml_later", share(later["梯度提升树（机器学习）"]), "results/demand.json : after_decision_day")
    f.derive("demand_error_later", share(later[f.values["demand_method"]]), "results/demand.json : after_decision_day")
    f.add("forecast_week", "demand", "forecast_total_per_week", whole)
    f.add("actual_week", "demand", "actual_total_per_week_in_test", whole)
    f.derive("peak_times", one(f.raw("demand", "highest_week/orders") / _average_before(f.raw("demand", "national_by_week"), "2017-11-20")),
             "results/demand.json : national_by_week, week of 2017-11-20 against the 8 weeks before")

    # network
    n = lambda path: f.raw("network", path)
    plans = {p["count"]: p for p in n("plans")}
    f.add("target", "network", "target_share_in_time", share1)
    f.derive("km_sp_rio", whole(round(n("km_sao_paulo_to_rio"), -1)), "results/network.json : km_sao_paulo_to_rio")
    f.derive("learning_in_time", share1(n("today/share_in_time")), "results/network.json : today")
    f.derive("plan_learning_in_time", share1(plans[2]["share_in_time"]), "results/network.json : plans/1")
    f.add("pairs_tried", "network", "pairs_against_target/pairs_tried", plain)
    f.derive("pairs_that_can", len(n("pairs_against_target/pairs_that_can")), "results/network.json : pairs_against_target")
    f.derive("small_cases", n("small_case_check/cases"), "results/network.json : small_case_check")
    f.derive("small_same", n("small_case_check/same_answer"), "results/network.json : small_case_check")
    f.derive("sets_tried", whole(sum(r["sets_tried"] for r in n("full_case_check"))), "results/network.json : full_case_check")
    rules = "rules_against_integer_programme"
    f.add("rule_cases", "network", f"{rules}/cases_solved", plain)
    f.add("greedy_same_cities", "network", f"{rules}/greedy_same_cities", plain)
    f.derive("greedy_gap", "{:.2%}".format(n(f"{rules}/greedy/average_gap")), f"results/network.json : {rules}")
    f.derive("greedy_worst", share1(n(f"{rules}/greedy/largest_gap")), f"results/network.json : {rules}")
    f.derive("search_gap", "{:.2%}".format(n(f"{rules}/local_search/average_gap")), f"results/network.json : {rules}")
    grid = "wide_grid"
    f.add("grid_cases", "network", f"{grid}/cases", plain)
    f.add("grid_sp", "network", f"{grid}/share_with_sao_paulo", share)
    f.add("grid_rj", "network", f"{grid}/share_with_rio", share)
    f.add("grid_small_cases", "network", f"{grid}/sample_volume_cases", plain)
    f.add("grid_small_dearer", "network", f"{grid}/sample_volume_cases_dearer_than_today", plain)
    single = {(r["key"], r["value"]): r for r in n("one_at_a_time")}
    f.derive("slow_dispatch_count", single[("warehouse_dispatch_days", 2.0)]["count"], "results/network.json : one_at_a_time")
    f.derive("sensitivity_table", _sensitivity(n("one_at_a_time"), city), "results/network.json : one_at_a_time")
    volume = n("volume/rows")
    grown = next(x for x in volume if x["volume"] == 1.3)
    f.derive("growth_replan", city.list(grown["cheapest_that_meets_target"]["warehouses"]), "results/network.json : volume/rows, volume 1.3")
    f.add("second_from_plan", "network", "volume/orders_per_month_when_second_warehouse_pays", wan)
    f.add("second_from_test", "volume_on_held_out_orders", "second_warehouse_cheaper_from_orders_per_month", wan)
    f.derive("four_from", wan(next(r["monthly_orders"] for r in volume if r["cheapest"]["count"] >= 4)), "results/network.json : volume")
    f.add("pays_from_test", "volume_on_held_out_orders", "network_no_dearer_than_today_from", wan0)
    f.add("pays_from_plan", "network", "volume/orders_per_month_when_network_costs_no_more_than_today", wan0)
    swaps = {r["city"]: r for r in n("swap_one_city_two_warehouses")}
    f.derive("ba_cheaper", minus(swaps["BA"]["extra_cost"]), "results/network.json : swap_one_city_two_warehouses")
    f.derive("mg_cheaper", minus(swaps["MG"]["extra_cost"]), "results/network.json : swap_one_city_two_warehouses")
    f.derive("ba_in_time", share1(swaps["BA"]["share_in_time"]), "results/network.json : swap_one_city_two_warehouses")
    f.derive("mg_in_time", share1(swaps["MG"]["share_in_time"]), "results/network.json : swap_one_city_two_warehouses")
    two_plan = plans[2]
    for code, name in (("SP", "sp"), ("RJ", "rj")):
        f.derive(f"{name}_states", "、".join(state[s] for s in two_plan["serves"][code]), "results/network.json : plans/1/serves")
        f.derive(f"{name}_state_count", len(two_plan["serves"][code]), "results/network.json : plans/1/serves")
        f.derive(f"{name}_share", share(two_plan["order_share"][code]), "results/network.json : plans/1/order_share")
    easy = [r for r in n("borderline_states") if r["extra_cost_per_order"] < 0.7]
    f.derive("borderline", "、".join(state[r["state"]] for r in easy), "results/network.json : borderline_states")
    f.derive("borderline_cost", ceil1(max(r["extra_cost_per_order"] for r in easy)), "results/network.json : borderline_states")

    # held-out replay
    r = lambda path: f.raw("replay", path)
    for key, name in ((TODAY, "today"), (FAST, "fast"), (ONE, "one"), (PLAN, "plan"), (POPULAR, "popular"), (BOTH, "both")):
        f.add(f"{name}_days", "replay", f"networks/{key}/avg_days", one)
        f.add(f"{name}_p90", "replay", f"networks/{key}/p90_days", one)
        f.add(f"{name}_in_time", "replay", f"networks/{key}/share_in_time", share)
        f.add(f"{name}_cost", "replay", f"networks/{key}/cost_per_order", one)
        f.add(f"{name}_promise", "replay", f"networks/{key}/promise_kept", share1)
    shown = lambda name: float(f.values[name])
    for name in ("fast", "one", "plan", "popular", "both"):
        f.derive(f"{name}_faster", one(shown("today_days") - shown(f"{name}_days")), "difference of the two rounded values")
        f.derive(f"{name}_dearer", one(shown(f"{name}_cost") - shown("today_cost")), "difference of the two rounded values")
    f.derive("plan_dearer_share", share(r(f"networks/{PLAN}/cost_per_order") / r(f"networks/{TODAY}/cost_per_order") - 1), "results/replay.json : networks")
    f.derive("fast_part_of_gain", share(shown("fast_faster") / shown("plan_faster")), "fast_faster / plan_faster")
    pair = r(f"paired_with_today/{PLAN}/avg_days")
    f.derive("plan_interval", f"{abs(pair['high']):.1f} 到 {abs(pair['low']):.1f}", "results/replay.json : paired_with_today")
    f.add("popular_share", "replay", "popular_coverage/3", share)
    f.add("popular_share_if_one", "replay", "popular_coverage/1", share)
    f.add("popular_products", "replay", "popular_products", whole)
    f.add("active_products", "replay", "all_products", whole)
    f.derive("slow_products", share(1 - r("popular_products") / r("all_products")), "results/replay.json")
    f.add("today_prep", "replay", "today_time_parts/prep_days", one)
    f.add("quick_sellers", "replay", "handed_over_within_one_day/held_out", share)
    f.derive("plan_points", round(100 * (r(f"networks/{PLAN}/share_in_time") - r(f"networks/{TODAY}/share_in_time"))), "results/replay.json : networks")
    f.add("average_use_sp", "replay", "by_count/2/capacity_use/SP/average", share)
    f.add("today_transit", "replay", "today_time_parts/transit_days", one)
    f.derive("sample_month", whole(round(r("all_orders_per_month"), -2)), "results/replay.json : all_orders_per_month")
    f.add("today_km", "replay", f"networks/{TODAY}/avg_km", whole)
    f.add("plan_km", "replay", f"networks/{PLAN}/avg_km", whole)
    f.add("plan_saves_parcel", "replay", f"paired_with_today/{PLAN}/transport_and_handling_cost/average", minus)
    parts_today, parts_plan = r(f"networks/{TODAY}/cost_parts"), r(f"networks/{PLAN}/cost_parts")
    names = (("parcel_freight", "快递运费"), ("linehaul", "干线（卖家到仓）"), ("handling", "仓内处理"), ("building", "开仓费和场地"), ("safety_stock", "备用库存"))
    f.derive("cost_table", "\n".join(["| 每单费用（雷亚尔） | 今天 | 两个仓 |", "|---|---:|---:|"] + [
        f"| {label} | {parts_today[k]:.1f} | {parts_plan[k]:.1f} |" for k, label in names]
        + [f"| **合计** | **{f.values['today_cost']}** | **{f.values['plan_cost']}** |"]), "results/replay.json : networks/*/cost_parts")
    f.derive("parcel_saved", one(float(one(parts_today["parcel_freight"])) - float(one(parts_plan["parcel_freight"]))), "results/replay.json")
    f.derive("handling_and_linehaul", one(parts_plan["linehaul"] + parts_plan["handling"]), "results/replay.json")
    f.derive("building_and_stock", one(parts_plan["building"] + parts_plan["safety_stock"]), "results/replay.json")
    regions = {x["group"]: x for x in r("by_region")}
    for name, key in (("southeast", "东南部"), ("northeast", "东北部"), ("north", "北部")):
        f.derive(f"{name}_today", one(regions[key]["today_days"]), "results/replay.json : by_region")
        f.derive(f"{name}_plan", one(regions[key]["plan_days"]), "results/replay.json : by_region")
    f.derive("rio_today_days", one(r("by_state/0/RJ/0")), "results/replay.json : by_state")
    f.derive("rio_plan_days", one(r("by_state/2/RJ/0")), "results/replay.json : by_state")
    f.derive("rio_today_in_time", share(r("by_state/0/RJ/1")), "results/replay.json : by_state")
    f.derive("rio_plan_in_time", share(r("by_state/2/RJ/1")), "results/replay.json : by_state")
    northeast = next(x for x in r("by_region_and_count") if x["name"] == "东北部")
    f.derive("four_northeast", one(northeast["days"][4]), "results/replay.json : by_region_and_count")
    f.add("four_days", "replay", "by_count/4/avg_days", one)
    f.derive("stock_two", one(plans[2]["cost_parts"]["safety_stock"] / plans[1]["cost_parts"]["safety_stock"]), "results/network.json : plans/*/cost_parts")
    f.derive("count_table", _count_table(r("by_count"), r(f"networks/{TODAY}"), city), "results/replay.json : by_count")
    f.derive("peak_use_sp", share(r("by_count/2/capacity_use/SP/highest_week")), "results/replay.json : by_count/2")

    # stress
    best = f.raw("stress", "recommended")
    for case, name in ((CALM, "calm"), (GROWTH, "growth"), (CLOSED, "closed"), (SLOW, "slow")):
        for who, short in (("今天", "today"), (best, "plan"), ("1 个仓", "one")):
            f.add(f"{name}_{short}_days", "stress", f"results/{case}/{who}/avg_days/average", one)
        f.add(f"{name}_plan_in_time", "stress", f"results/{case}/{best}/share_in_time/average", share)
        f.add(f"{name}_today_in_time", "stress", f"results/{case}/今天/share_in_time/average", share)
        f.add(f"{name}_plan_cost", "stress", f"results/{case}/{best}/cost_per_order/average", one)
        f.add(f"{name}_today_cost", "stress", f"results/{case}/今天/cost_per_order/average", one)
        gain = f.raw("stress", f"results/{case}/{best}/against_today/avg_days")
        f.derive(f"{name}_gain_range", f"{abs(gain['high']):.1f} 到 {abs(gain['low']):.1f}", f"results/stress.json : results/{case}/{best}/against_today")
    f.add("futures", "stress", "futures", plain)
    f.add("closed_rio_days", "stress", "closing_each_warehouse/RJ/avg_days/average", one)
    f.add("over_capacity", "stress", f"results/{CALM}/{best}/futures_over_capacity", share)
    late = f.raw("stress", "in_stock_when_replenishment_is_slow")
    f.derive("in_stock_slow", f"{min(late.values()):.0%} 到 {max(late.values()):.0%}", "results/stress.json : in_stock_when_replenishment_is_slow")
    f.add("slower_times", "stress", "replenishment_slower", one)

    # diagnosis
    f.add("hidden_found", "diagnosis", "hidden_problem_test/rule/found_share", share)
    f.add("hidden_right", "diagnosis", "hidden_problem_test/rule/flags_that_were_right", share)
    f.add("hidden_false", "diagnosis", "hidden_problem_test/rule/false_flags_per_100_clean", one)
    f.add("hidden_cause", "diagnosis", "hidden_problem_test/right_cause_share_of_found", share)
    f.add("hidden_count", "diagnosis", "hidden_problem_test/rule/planted", whole)
    f.add("naive_found", "diagnosis", "hidden_problem_test/naive_rule/found_share", share)
    f.add("naive_right", "diagnosis", "hidden_problem_test/naive_rule/flags_that_were_right", share)
    for path, name in (("five_weeks_before", "before"), ("weeks_of_28_may_and_4_june", "after")):
        f.add(f"event_{name}_checked", "diagnosis", f"weekly_2018/{path}/checked", plain)
        f.add(f"event_{name}_flagged", "diagnosis", f"weekly_2018/{path}/flagged", plain)

    december = next(m for m in f.raw("diagnosis", "real_by_month") if m["month_name"] == "2017-12")
    f.derive("december_checked", december["checked"], "results/diagnosis.json : real_by_month")
    f.derive("december_flagged", december["flagged"], "results/diagnosis.json : real_by_month")
    example = next(x for x in f.raw("diagnosis", "real_examples") if x["route"] == "SP→RJ" and x["month"] == "2018-03")
    f.derive("diagnosis_example", example["text"], "results/diagnosis.json : real_examples")

    # tests and planted bugs
    for name, key in (("bugs_planted", "planted"), ("bugs_caught", "caught"), ("tests", "tests")):
        if (RESULTS / "planted_bugs.json").exists():
            f.add(name, "planted_bugs", key, plain)
        else:
            f.derive(name, "（还没有运行）", "results/planted_bugs.json")
    f.derive("assumption_table", _assumptions(), "config/assumptions.json")
    return f


class Cities(dict):
    """Chinese names of the capitals; `list` puts the cities with the most customers first."""

    def __init__(self, names, size):
        super().__init__(names)
        self.size = size

    def list(self, codes):
        return "、".join(self[c] for c in sorted(codes, key=lambda c: -self.size[c]))


def _average_before(weeks, week, window=8):
    names = sorted(weeks)
    at = names.index(week)
    return sum(weeks[w] for w in names[at - window:at]) / window


def _count_table(by_count, today, city):
    lines = ["| 仓数 | 城市 | 平均天数 | 7 天内送达 | 每单费用（雷亚尔） |", "|---:|---|---:|---:|---:|",
             f"| 0（今天） | – | {today['avg_days']:.1f} | {today['share_in_time']:.0%} | {today['cost_per_order']:.1f} |"]
    for count, p in by_count.items():
        lines.append(f"| {count} | {city.list(p['warehouses'])} | {p['avg_days']:.1f} | {p['share_in_time']:.0%} | {p['cost_per_order']:.1f} |")
    return "\n".join(lines)


def _sensitivity(rows, city):
    lines = ["| 假设 | 改成 | 最省的达标方案 | 每单费用（雷亚尔） |", "|---|---|---|---:|"]
    for r in rows:
        value = f"{r['value']:.0%}" if r["unit"].startswith("比例") else f"{r['value']:,.6g}"
        unit = "" if r["unit"].startswith("比例") else f" {r['unit']}"
        lines.append(f"| {r['assumption']} | {value}{unit} | {city.list(r['warehouses'])} | {r['cost_per_order']:.1f} |")
    return "\n".join(lines)


def _assumptions():
    lines = ["| 假设 | 基准值 | 试过的范围 | 理由 |", "|---|---|---|---|"]
    show = lambda v, unit: f"{v:.0%}" if unit.startswith("比例") else f"{v:,.6g}"
    for item in load_config()["assumptions"].values():
        unit = "" if item["unit"].startswith("比例") else f" {item['unit']}"
        why = item["why"] + (f"（[出处]({item['source']})）" if item["source"] else "")
        lines.append(f"| {item['name']} | {show(item['base'], item['unit'])}{unit} | {show(item['low'], item['unit'])} 到 {show(item['high'], item['unit'])} | {why} |")
    return "\n".join(lines)


def fill(text, values):
    missing = sorted({m for m in re.findall(r"\{\{(\w+)\}\}", text) if m not in values})
    if missing:
        raise KeyError(f"no value for {missing}")
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], text)


def render_all():
    values = collect().values
    return {TARGETS[name]: fill((TEMPLATES / name).read_text(encoding="utf-8"), values) for name in TARGETS if (TEMPLATES / name).exists()}


def main():
    facts = collect()
    save_json("facts.json", {k: {"value": v if len(v) < 60 else "（表格或长文字）", "source": facts.sources[k]} for k, v in facts.values.items()})
    for path, text in render_all().items():
        path.write_text(text, encoding="utf-8", newline="\n")
        print("wrote", path.relative_to(ROOT))


if __name__ == "__main__":
    main()

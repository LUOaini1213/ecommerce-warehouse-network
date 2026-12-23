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

TODAY, QUICK, ONE = "今天（真实）", "今天 + 卖家下一个工作日交货", "圣保罗单仓"
PLAN, POPULAR = "推荐方案（全部商品入仓）", "推荐方案（只有畅销品入仓）"
BOTH = "推荐方案（只有畅销品入仓）+ 其余下一个工作日交货"
CALM, GROWTH, CLOSED, SLOW = "平常", "需求涨三成", "最忙的仓停四周（只看停的四周）", "长途运输变慢"
# the wording of the documents (why these cities, where to try first) is written for this result
DESCRIBED = ["SP", "RJ", "MG"]
NUMERALS = "零一二三四五六七八九十"

# formats
one, two, whole, share = "{:.1f}".format, "{:.2f}".format, "{:,.0f}".format, "{:.0%}".format
share1, plain = "{:.1%}".format, "{}".format
wan = lambda v: f"{v / 10000:.1f} 万"
wan0 = lambda v: f"{v / 10000:.0f} 万"
ceil1 = lambda v: f"{math.ceil(v * 10) / 10:.1f}"
minus = lambda v: f"{abs(v):.1f}"
between = lambda low, high: low if low == high else f"{low}到 {high}" if low.endswith("万") else f"{low} 到 {high}"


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

    def shown(self, name):
        """A value as the reader sees it. Differences are taken between these, so that they add up on paper."""
        return float(self.values[name])


class Cities(dict):
    """Chinese names of the capitals; `list` puts the cities with the most customers first."""

    def __init__(self, names, size):
        super().__init__(names)
        self.size = size

    def list(self, codes):
        return "、".join(self[c] for c in sorted(codes, key=lambda c: -self.size[c]))


def table(head, align, rows):
    line = lambda cells: "| " + " | ".join(str(c) for c in cells) + " |"
    return "\n".join([line(head), "|" + "|".join({"l": "---", "r": "---:"}[a] for a in align) + "|"] + [line(r) for r in rows])


def collect():
    f = Facts()
    size = f.raw("demand", "forecast_per_week")
    city = Cities({s["state"]: s["capital_zh"] for s in load_states()}, size)
    state = {s["state"]: s["state_zh"] for s in load_states()}
    about_the_data(f)
    about_the_formulas(f)
    about_demand(f)
    about_the_choice(f, city, state)
    about_volume(f)
    about_the_replay(f, city)
    about_stress(f)
    about_the_diagnosis(f)
    for name, key in (("bugs_planted", "planted"), ("bugs_caught", "caught"), ("tests", "tests")):
        if (RESULTS / "planted_bugs.json").exists():
            f.add(name, "planted_bugs", key, plain)
        else:
            f.derive(name, "（还没有运行）", "results/planted_bugs.json")
    f.derive("assumption_table", _assumptions(), "config/assumptions.json")
    for name, key in (("shared_truck", "shared_truck_tonne_km"), ("hired_truck", "truck_km"), ("full_truck", "truck_full_tonnes")):
        f.derive(name, f"{load_config()['assumptions'][key]['base']:g}", f"config/assumptions.json : {key}")
    return f


def about_the_data(f):
    f.add("all_orders", "data_quality", "all_orders", whole)
    f.derive("usable_share", share1(f.raw("data_quality", "usable_orders") / f.raw("data_quality", "all_orders")), "usable_orders / all_orders")
    f.add("test_orders", "data_quality", "test_orders", whole)
    reasons = [r for r in f.raw("data_quality", "reasons") if r["reason"] != "保留"]
    f.derive("quality_table", table(["没有用的原因", "订单数", "占比"], "lrr", [
        (r["reason"], f"{r['orders']:,}", f"{r['share']:.2%}") for r in reasons]), "results/data_quality.json : reasons")

    origin = {r["state"]: r for r in f.raw("current_state", "by_origin")}
    destination = {r["state"]: r for r in f.raw("current_state", "by_destination")}
    f.derive("origin_sp", share(origin["SP"]["order_share"]), "results/current_state.json : by_origin")
    for code in ("SP", "RJ", "MG"):
        f.derive(f"destination_{code.lower()}", share(destination[code]["order_share"]), "results/current_state.json : by_destination")
    for path, name in (("by_distance/0", "near"), ("by_distance/8", "far")):
        f.add(f"{name}_days", "current_state", f"{path}/median_transit_days", one)
        f.add(f"{name}_freight", "current_state", f"{path}/median_freight", one)
    weeks = {w["week"]: w["median_transit_days"] for w in f.raw("current_state", "by_handover_week")}
    f.derive("strike_before", one(weeks["2018-05-14"]), "results/current_state.json : by_handover_week")
    f.derive("strike_week", one(weeks["2018-05-21"]), "results/current_state.json : by_handover_week")
    days = f.raw("current_state", "by_weekday")
    f.derive("weekday_handover", share(sum(d["handed_share"] for d in days if d["weekday"] <= 5)), "results/current_state.json : by_weekday")
    f.derive("weekend_paid", share(sum(d["paid_share"] for d in days if d["weekday"] > 5)), "results/current_state.json : by_weekday")


def about_the_formulas(f):
    for key in ("start", "per_1000km", "per_kg", "per_kg_1000km", "per_extra_item"):
        f.add(f"freight_{key}", "formulas", f"freight/{key}", one)
    f.derive("freight_same_state", minus(f.raw("formulas", "freight/same_state")), "results/formulas.json : freight/same_state")
    f.add("distance_share", "formulas", "freight_share_that_depends_on_distance", share)
    f.add("days_power", "formulas", "days/power", two)
    f.derive("half_distance", share(1 - f.raw("formulas", "days/days_when_distance_halves")), "results/formulas.json : days")
    f.derive("same_state_faster", share(1 - f.raw("formulas", "days/same_state")), "results/formulas.json : days/same_state")
    rows = {}
    for kind, label in (("freight_errors", "freight"), ("days_errors", "days")):
        for r in f.raw("formulas", kind):
            rows.setdefault(r["method"], {})[label] = r
    f.derive("formula_table", table(["方法", "运费误差，每条线路平均（雷亚尔）", "天数误差，每条线路平均（天）"], "lrr", [
        (m, one(r["freight"]["same_level_route_error"]), two(r["days"]["same_level_route_error"])) for m, r in rows.items()]),
        "results/formulas.json : freight_errors, days_errors")
    f.add("routes_compared", "formulas", "days_errors/0/routes", plain)
    ours = rows["本项目的公式"]
    for label in ("days", "freight"):
        f.derive(f"{label}_bias", minus(ours[label]["bias"]), f"results/formulas.json : {label}_errors")
        f.derive(f"{label}_bias_share", share(abs(ours[label]["bias_share"])), f"results/formulas.json : {label}_errors")

    check = "local_check/held_out/outside_sao_paulo"
    f.add("local_orders", "formulas", f"{check}/local_orders", whole)
    f.add("local_real_7", "formulas", f"{check}/real_within_7", share1)
    f.add("local_formula_7", "formulas", f"{check}/formula_within_7", share1)
    f.add("local_naive_7", "formulas", "local_check/held_out_with_distance_only_power/formula_within_7", share1)
    learned = "local_check/learning_with_distance_only_power"
    f.add("local_learn_orders", "formulas", f"{learned}/local_orders", whole)
    f.add("local_learn_real_days", "formulas", f"{learned}/real_avg_days", one)
    f.add("local_learn_naive_days", "formulas", f"{learned}/formula_avg_days", one)
    for name, key in (("rio", "rio_as_origin"), ("minas", "minas_gerais_as_origin")):
        f.add(f"{name}_parcels", "formulas", f"local_check/{key}/held_out/parcels", whole)
        real, guess = (f.raw("formulas", f"local_check/{key}/held_out/{k}") for k in ("real_ratio", "formula_ratio"))
        f.derive(f"{name}_real_faster", share(1 - real), f"results/formulas.json : local_check/{key}")
        f.derive(f"{name}_formula", f"{'慢' if guess >= 1 else '快'} {abs(guess - 1):.0%}", f"results/formulas.json : local_check/{key}")
    gaps = [f.raw("formulas", f"local_check/{p}/local_freight_outside_sao_paulo") for p in ("learning", "held_out")]
    f.derive("local_freight_gap", between(*(one(g["real_avg_freight"] - g["formula_avg_freight"]) for g in gaps)),
             "results/formulas.json : local_freight_outside_sao_paulo")
    f.derive("northeast_local_orders", sum(f.raw("formulas", f"local_check/northeast/{p}/0/local_orders") for p in ("learning", "held_out")),
             "results/formulas.json : local_check/northeast")


def about_demand(f):
    f.add("demand_method", "demand", "chosen_method", plain)
    known = {r["method"]: r for r in f.raw("demand", "result_known_on_decision_day")}
    later = {r["method"]: r for r in f.raw("demand", "result_known_only_later")}
    f.derive("demand_table", table(
        ["方法", "决策日已经知道结果：误差", "起点数", "决策日以后才知道结果：误差", "起点数"], "lrrrr",
        [(m, share1(known[m]["total_error"]), known[m]["starts"], share1(later[m]["total_error"]), later[m]["starts"]) for m in known]),
        "results/demand.json")
    chosen, trees = f.values["demand_method"], "梯度提升树（机器学习）"
    before = [known[m]["total_error"] for m in known if known[m]["starts"] == known[chosen]["starts"]]
    f.derive("demand_errors_before", f"{share1(min(before))} 到 {share1(max(before))}", "results/demand.json : result_known_on_decision_day")
    f.derive("trees_too_high", share(later[trees]["country_bias"]), "results/demand.json : result_known_only_later")
    f.add("last_year_starts", "demand", "result_known_on_decision_day/0/starts", whole)
    assert len(before) == 3 and max(before) - min(before) < 0.015, "the documents say that three methods are about equally good before the decision day"
    assert later[chosen]["total_error"] < 0.7 * later[trees]["total_error"], "the documents say that the simple method is clearly better afterwards"
    f.add("forecast_week", "demand", "forecast_total_per_week", whole)
    f.add("actual_week", "demand", "actual_total_per_week_in_test", whole)
    f.derive("peak_times", one(f.raw("demand", "highest_week/orders") / _average_before(f.raw("demand", "national_by_week"), "2017-11-20")),
             "results/demand.json : national_by_week, week of 2017-11-20 against the 8 weeks before")


def about_the_choice(f, city, state):
    n = lambda path: f.raw("network", path)
    plans = {p["count"]: p for p in n("plans")}
    chosen = f.raw("plan", "recommended")
    assert sorted(chosen["warehouses"]) == sorted(DESCRIBED), "the documents describe another plan: rewrite the templates"
    count = chosen["count"]
    f.derive("plan_count", count, "results/plan.json : recommended/count")
    f.derive("plan_zh", NUMERALS[count], "results/plan.json : recommended/count")
    f.derive("plan_cities", city.list(chosen["warehouses"]), "results/plan.json : recommended/warehouses")
    f.add("target", "network", "target_share_in_time", share1)
    f.derive("learning_in_time", share1(n("today/share_in_time")), "results/network.json : today")
    f.derive("plan_learning_in_time", share1(chosen["share_in_time"]), "results/plan.json : recommended")
    f.derive("plan_margin", one(100 * (chosen["share_in_time"] - n("target_share_in_time"))), "results/plan.json, results/network.json : target_share_in_time")
    f.derive("plan_learning_cost", one(chosen["cost_per_order"]), "results/plan.json : recommended")

    # how firm is the choice?
    sets = {s["count"]: s for s in n("fastest_sets")}
    f.derive("pair_best", share1(sets[2]["fastest"]["share_in_time"]), "results/network.json : fastest_sets, 2 cities")
    f.derive("pair_best_cities", city.list(sets[2]["fastest"]["cities"]), "results/network.json : fastest_sets, 2 cities")
    f.derive("trios_tried", whole(sets[3]["sets_tried"]), "results/network.json : fastest_sets, 3 cities")
    f.derive("trios_that_can", sets[3]["sets_that_reach_the_target"], "results/network.json : fastest_sets, 3 cities")
    f.derive("trio_second", share1(sets[3]["second_fastest"]["share_in_time"]), "results/network.json : fastest_sets, 3 cities")
    f.derive("trio_second_cities", city.list(sets[3]["second_fastest"]["cities"]), "results/network.json : fastest_sets, 3 cities")
    again = "redraw_learning_weeks"
    f.add("redraws", "network", f"{again}/draws", plain)
    f.add("learning_weeks", "network", f"{again}/learning_weeks", plain)
    f.add("redraw_reach", "network", f"{again}/recommended/share_that_reaches_the_target", share)
    f.add("redraw_pair_reach", "network", f"{again}/fastest_by_count/2/share_that_reaches_the_target", share)
    f.derive("redraw_same_trio", share(n(f"{again}/fastest_by_count/3/how_often").get("+".join(sorted(DESCRIBED)), 0) / n(f"{again}/draws")), f"results/network.json : {again}")
    tried = [*n("targets"), *n("hand_over"), *n("one_at_a_time"), *n("wide_grid/rows"), *(r["cheapest"] for r in n("volume/rows"))]
    assert all("SP" in r["warehouses"] for r in tried if r["warehouses"]), "the documents say that Sao Paulo is needed in every case tried"
    levels = [t for t in n("targets") if t["warehouses"]]
    f.derive("target_table", table(["7 天送达率目标", "最省的达标方案", "每单费用（雷亚尔）"], "llr", [
        (f"**{share1(t['target'])}（本项目）**" if t["is_ours"] else share1(t["target"]), city.list(t["warehouses"]) if t["warehouses"] else "8 个仓也做不到",
         one(t["cost_per_order"]) if t["warehouses"] else "–") for t in n("targets")]), "results/network.json : targets")
    pair_target = max(t["target"] for t in levels if t["count"] == 2)
    f.derive("pair_target", share(pair_target), "results/network.json : targets")
    speed = {(h["ready_days"], h["pickup_days_per_week"]): h for h in n("hand_over")}
    ours = (load_config()["assumptions"]["warehouse_dispatch_days"]["base"], load_config()["assumptions"]["pickup_days_per_week"]["base"])
    f.derive("hand_over_table", table(["仓库备好货要多久", "承运商一周来几天", "平均多久交出去", "最省的达标方案", "每单费用（雷亚尔）"], "lrrlr", [
        ("{} 天{}".format(plain(h["ready_days"]), "（本项目）" if key == ours else ""), h["pickup_days_per_week"], f"{h['average_wait_days']:.1f} 天",
         city.list(h["warehouses"]) if h["warehouses"] else "8 个仓也做不到", one(h["cost_per_order"]) if h["warehouses"] else "–")
        for key, h in speed.items()]), "results/network.json : hand_over")
    f.derive("wait_days", one(speed[ours]["average_wait_days"]), "results/network.json : hand_over")
    f.derive("daily_pickup_cities", city.list(speed[(1.0, 7)]["warehouses"]), "results/network.json : hand_over, pick-up every day")
    f.derive("daily_pickup_zh", {1: "一", 2: "两"}.get(speed[(1.0, 7)]["count"], NUMERALS[speed[(1.0, 7)]["count"]]), "results/network.json : hand_over, pick-up every day")
    slower = 1.5                                            # the first step slower than ours that changes the plan a lot
    f.derive("later_ready_days", plain(speed[(slower, 5)]["ready_days"]), "results/network.json : hand_over")
    f.derive("later_ready_zh", NUMERALS[speed[(slower, 5)]["count"]], "results/network.json : hand_over, ready after 1.5 days")
    assert speed[(2.0, 5)]["warehouses"] is None, "the documents say that two days are too slow for any plan with 8 warehouses"

    # checks of the solver and simple rules
    f.add("small_cases", "network", "small_case_check/cases", plain)
    f.add("small_same", "network", "small_case_check/same_answer", plain)
    f.derive("sets_tried", whole(sum(r["sets_tried"] for r in n("full_case_check"))), "results/network.json : full_case_check")
    rules = "rules_against_integer_programme"
    f.add("rule_cases", "network", f"{rules}/cases_solved", plain)
    f.add("greedy_same_cities", "network", f"{rules}/greedy_same_cities", plain)
    f.add("greedy_gap", "network", f"{rules}/greedy/average_gap", "{:.2%}".format)
    f.add("greedy_worst", "network", f"{rules}/greedy/largest_gap", share1)
    f.add("search_saving", "network", "methods/局部搜索（完整费用）/saving_found", two)
    assert sorted(n("methods/贪心法/warehouses")) == sorted(DESCRIBED), "the documents say that the greedy rule finds the same cities"

    # sweeps
    f.add("grid_cases", "network", "wide_grid/cases", plain)
    f.derive("grid_ours", share(min(n(f"wide_grid/share_with_city/{c}") for c in DESCRIBED)), "results/network.json : wide_grid/share_with_city")
    f.add("grid_small_cases", "network", "wide_grid/sample_volume_cases", plain)
    f.add("grid_small_dearer", "network", "wide_grid/sample_volume_cases_dearer_than_today", plain)
    fee, truck = (load_config()["assumptions"][key] for key in ("site_fee_month", "shared_truck_tonne_km"))
    f.derive("grid_fees", f"{fee['low']:,} 到 {fee['high']:,}", "config/assumptions.json : site_fee_month")
    f.derive("grid_trucks", f"{truck['low']} 到 {truck['high']}", "config/assumptions.json : shared_truck_tonne_km")
    sweep = n("one_at_a_time")
    f.derive("sensitivity_table", _sensitivity(sweep, city), "results/network.json : one_at_a_time")
    timing = ("warehouse_dispatch_days", "pickup_days_per_week")
    assert all(sorted(r["warehouses"] or []) == sorted(DESCRIBED) for r in sweep if r["key"] not in timing), "the documents say that only the hand-over speed changes the plan"
    grown = next(x for x in n("volume/rows") if x["volume"] == 1.3)
    assert sorted(grown["cheapest_that_meets_target"]["warehouses"]) == sorted(DESCRIBED), "the documents say that 30% more demand leads to the same cities"
    f.derive("swaps_tried", len(n("swap_one_city")), "results/network.json : swap_one_city")
    assert all(s["extra_cost"] > 0 and not s["meets_target"] for s in n("swap_one_city")), "the documents say that every swap is dearer and too slow"

    # stock
    f.add("stock_times", "network", "stock_check/times_one_warehouse", one)
    f.derive("stock_kept", share(min(n("stock_check/share_of_products_kept").values())), "results/network.json : stock_check/share_of_products_kept, smallest warehouse")
    f.add("stock_root", "network", "stock_check/times_by_the_square_root_rule", one)
    f.derive("stock_strict_extra", one(n("stock_check/plan_if_every_product_reaches_the_rate") - n("stock_check/plan")), "results/network.json : stock_check")

    # which states each warehouse serves
    for code in DESCRIBED:
        name = code.lower()
        f.derive(f"{name}_states", "、".join(state[s] for s in chosen["serves"][code]), "results/plan.json : recommended/serves")
        if code == "RJ":
            assert chosen["serves"][code] == ["RJ"], "the documents say that this warehouse serves its own state only"
        else:
            f.derive(f"{name}_state_count", len(chosen["serves"][code]), "results/plan.json : recommended/serves")
        f.derive(f"{name}_share", share(chosen["order_share"][code]), "results/plan.json : recommended/order_share")
    easy = [r for r in n("borderline_states") if abs(r["extra_cost_per_order"]) < 0.7 and r["keeps_target"]]
    assert all((r["now"], r["other"]) == ("MG", "SP") for r in easy), "the documents describe these states as moves from Belo Horizonte to Sao Paulo"
    f.derive("borderline", "、".join(state[r["state"]] for r in easy), "results/network.json : borderline_states, |extra cost| < 0.7 and target still met")
    f.derive("borderline_cost", ceil1(max(abs(r["extra_cost_per_order"]) for r in easy)), "results/network.json : borderline_states")


def about_volume(f):
    planned, later = f.raw("network", "volume"), f.raw("volume_on_held_out_orders", "today_cost")
    where = "results/volume_on_held_out_orders.json and results/network.json : volume"
    both = lambda path, form: between(*sorted((form(f.raw("volume_on_held_out_orders", path)), form(f.raw("network", f"volume/{path}"))), key=lambda t: float(t.split()[0])))
    many = "orders_per_month_from_which_this_many_warehouses_or_more_are_cheapest"
    f.derive("second_pays", both(f"{many}/2", wan), where)
    f.derive("five_pay", both(f"{many}/5", wan0), where)
    even = "orders_per_month_when_some_network_costs_no_more_than_today"
    f.derive("network_pays", both(even, wan0), where)
    f.derive("network_pays_count", between(*map(str, sorted((f.raw("volume_on_held_out_orders", "warehouses_of_that_network"), planned["warehouses_of_that_network"])))), where)
    lowest = f.raw("volume_on_held_out_orders", "lowest_possible_cost_of_the_recommended_plan")
    assert lowest > later and planned["recommended_plan"]["lowest_possible_cost"] > planned["recommended_plan"]["today_cost"], "the documents say that the plan never costs less than today"
    f.derive("plan_floor", one(lowest), "results/volume_on_held_out_orders.json : lowest_possible_cost_of_the_recommended_plan")


def about_the_replay(f, city):
    r = lambda path: f.raw("replay", path)
    count = f.raw("plan", "recommended/count")
    for key, name in ((TODAY, "today"), (QUICK, "quick"), (ONE, "one"), (PLAN, "plan"), (POPULAR, "popular"), (BOTH, "both")):
        f.add(f"{name}_days", "replay", f"networks/{key}/avg_days", one)
        f.add(f"{name}_p90", "replay", f"networks/{key}/p90_days", one)
        f.add(f"{name}_in_time", "replay", f"networks/{key}/share_in_time", share)
        f.add(f"{name}_cost", "replay", f"networks/{key}/cost_per_order", one)
    gap = "difference of the two rounded values"
    for name in ("quick", "plan", "popular"):
        f.derive(f"{name}_faster", one(f.shown("today_days") - f.shown(f"{name}_days")), gap)
    for name in ("one", "plan", "popular", "both"):
        f.derive(f"{name}_dearer", one(f.shown(f"{name}_cost") - f.shown("today_cost")), gap)
    assert f.shown("quick_faster") > f.shown("plan_faster") / 2, "the documents say that step one gives more than half of the gain"
    for name in ("one", "plan", "both"):
        f.derive(f"{name}_after_quick", one(f.shown("quick_days") - f.shown(f"{name}_days")), gap)
    f.derive("plan_dearer_share", share(r(f"networks/{PLAN}/cost_per_order") / r(f"networks/{TODAY}/cost_per_order") - 1), "results/replay.json : networks")
    for name, path in (("plan_interval", f"paired_with_today/{PLAN}"), ("plan_after_quick_interval", f"after_step_one/{PLAN}")):
        pair = r(f"{path}/avg_days")
        f.derive(name, f"{abs(pair['high']):.1f} 到 {abs(pair['low']):.1f}", f"results/replay.json : {path}")
    f.add("popular_share", "replay", "popular_coverage/3", share)
    f.derive("slow_products", share(1 - r("popular_products") / r("all_products")), "results/replay.json")
    f.add("today_prep", "replay", "today_time_parts/prep_days", one)
    f.add("today_transit", "replay", "today_time_parts/transit_days", one)
    f.add("quick_sellers", "replay", "handed_over_by_the_next_working_day/held_out", share)
    f.derive("plan_points", round(100 * (r(f"networks/{PLAN}/share_in_time") - r(f"networks/{TODAY}/share_in_time"))), "results/replay.json : networks")
    f.derive("sample_month", whole(round(r("all_orders_per_month"), -2)), "results/replay.json : all_orders_per_month")
    f.add("today_km", "replay", f"networks/{TODAY}/avg_km", whole)
    f.add("tonnes_week", "replay", "tonnes_per_week_all_orders", one)
    lanes = {lane: tonnes for lane, (tonnes, _) in r(f"lanes_tonnes_and_tonne_km_per_week/{count}").items()}
    f.derive("largest_lane", one(max(lanes.values())), "results/replay.json : lanes_tonnes_and_tonne_km_per_week")

    # where the money goes
    parts = {name: r(f"networks/{key}/cost_parts") for name, key in (("today", TODAY), ("popular", POPULAR), ("plan", PLAN))}
    labels = (("parcel_freight", "快递运费"), ("linehaul", "入仓运输（卖家到仓）"), ("handling", "仓内处理"), ("building", "开仓费和场地"), ("stock", "备货的库存费用"))
    f.derive("cost_table", table(["每单费用（雷亚尔）", "今天", "只有畅销品入仓", "全部商品入仓"], "lrrr", [
        (label, *(one(parts[name][k]) for name in parts)) for k, label in labels]
        + [("**合计**", *(f"**{f.values[name + '_cost']}**" for name in parts))]), "results/replay.json : networks/*/cost_parts")
    f.derive("parcel_saved", one(float(one(parts["today"]["parcel_freight"])) - float(one(parts["plan"]["parcel_freight"]))), "results/replay.json")
    f.derive("handling_and_linehaul", one(float(one(parts["plan"]["linehaul"])) + float(one(parts["plan"]["handling"]))), "results/replay.json")
    f.derive("building_and_stock", one(float(one(parts["plan"]["building"])) + float(one(parts["plan"]["stock"]))), "results/replay.json")

    regions = {x["name"]: x["days"] for x in r("by_region_and_count")}
    for name, key in (("northeast", "东北部"), ("north", "北部")):
        f.derive(f"{name}_today", one(regions[key][0]), "results/replay.json : by_region_and_count")
    f.derive("northeast_five", one(regions["东北部"][5]), "results/replay.json : by_region_and_count")
    for code in ("RJ", "MG"):
        for which, n in (("today", "0"), ("plan", str(count))):
            f.derive(f"{code.lower()}_{which}_days", one(r(f"by_state/{n}/{code}/0")), "results/replay.json : by_state")
            f.derive(f"{code.lower()}_{which}_in_time", share(r(f"by_state/{n}/{code}/1")), "results/replay.json : by_state")
    f.add("five_days", "replay", "by_count/5/avg_days", one)
    f.derive("five_added", city.list(set(r("by_count/5/warehouses")) - set(DESCRIBED)), "results/replay.json : by_count/5")
    f.derive("count_table", _count_table(r("by_count"), r(f"networks/{TODAY}"), city), "results/replay.json : by_count")
    f.add("average_use_sp", "replay", f"by_count/{count}/capacity_use/SP/average", share)
    f.add("peak_use_sp", "replay", f"by_count/{count}/capacity_use/SP/highest_week", share)
    f.derive("average_use_others", between(*(share(v) for v in sorted(r(f"by_count/{count}/capacity_use/{c}/average") for c in ("RJ", "MG")))), "results/replay.json : by_count")

    # the planning rule applied to the later months
    later = "rule_on_later_months"
    one_enough = r(f"{later}/cheapest_plan_for_that_target")
    assert one_enough["warehouses"] == ["SP"] and r(f"{later}/cheapest_plan_for_twice_the_share")["warehouses"] is None, "rewrite the paragraph about the later months"
    f.derive("later_one_in_time", share(one_enough["share_in_time"]), f"results/replay.json : {later}")
    f.add("later_twice", "replay", f"{later}/twice_the_share_of_these_months", share)
    f.add("later_all_open", "replay", f"{later}/share_in_time_with_all_27_cities_open", share)


def about_stress(f):
    ours = f.raw("stress", "recommended")
    for case, name in ((CLOSED, "closed"), (SLOW, "slow")):
        for who, short in (("今天", "today"), (ours, "plan"), (QUICK.replace(TODAY, "今天"), "quick")):
            f.add(f"{name}_{short}_days", "stress", f"results/{case}/{who}/avg_days/average", one)
    f.add("growth_plan_days", "stress", f"results/{GROWTH}/{ours}/avg_days/average", one)
    for case, name in ((CALM, "calm"), (GROWTH, "growth")):
        f.add(f"{name}_plan_cost", "stress", f"results/{case}/{ours}/cost_per_order/average", one)
    for case in f.raw("stress", "results"):
        assert f.raw("stress", f"results/{case}/{ours}/against_today/avg_days/high") < 0, "the documents say that the plan is faster than today in every case"
    f.add("futures", "stress", "futures", plain)
    others = [f.raw("stress", f"closing_each_warehouse/{c}/avg_days/average") for c in ("RJ", "MG")]
    f.derive("closed_other_days", between(*sorted(map(one, others))), "results/stress.json : closing_each_warehouse")
    f.add("over_capacity", "stress", f"results/{CALM}/{ours}/futures_over_capacity", share)
    late = f.raw("stress", "in_stock_when_replenishment_is_slow")
    f.derive("in_stock_slow", f"{min(late.values()):.0%} 到 {max(late.values()):.0%}", "results/stress.json : in_stock_when_replenishment_is_slow")


def about_the_diagnosis(f):
    clear, mild = "hidden_problem_test", "hidden_problem_test_smaller_problems"
    f.add("hidden_count", "diagnosis", f"{clear}/rule/planted", whole)
    for test, name in ((clear, "hidden"), (mild, "mild")):
        f.add(f"{name}_found", "diagnosis", f"{test}/rule/found_share", share)
        f.add(f"{name}_cause", "diagnosis", f"{test}/right_cause_share_of_found", share)
        sizes = f.raw("diagnosis", f"{test}/sizes")
        f.derive(f"{name}_seller_days", "{} 到 {}".format(*sizes["seller_days"]), f"results/diagnosis.json : {test}/sizes")
        f.derive(f"{name}_slower", " 到 ".join(share(v - 1) for v in sizes["slower"]), f"results/diagnosis.json : {test}/sizes")
    f.add("hidden_right", "diagnosis", f"{clear}/rule/flags_that_were_right", share)
    f.add("naive_found", "diagnosis", f"{clear}/naive_rule/found_share", share)
    f.add("naive_right", "diagnosis", f"{clear}/naive_rule/flags_that_were_right", share)
    for path, name in (("ten_slow_weeks_from_12_february", "early"), ("five_weeks_before", "before"), ("weeks_of_28_may_and_4_june", "after")):
        for key in ("checked", "flagged"):
            f.add(f"event_{name}_{key}", "diagnosis", f"weekly_2018/{path}/{key}", plain)
    months = {m["month_name"]: m for m in f.raw("diagnosis", "real_by_month")}
    for month, name in (("2017-12", "december"), ("2018-05", "may"), ("2018-06", "june")):
        for key in ("checked", "flagged"):
            f.derive(f"{name}_{key}", months[month][key], "results/diagnosis.json : real_by_month")
    example = next(x for x in f.raw("diagnosis", "real_examples") if x["route"] == "SP→RJ" and x["month"] == "2018-03")
    f.derive("diagnosis_example", example["text"], "results/diagnosis.json : real_examples")


def _average_before(weeks, week, window=8):
    names = sorted(weeks)
    at = names.index(week)
    return sum(weeks[w] for w in names[at - window:at]) / window


def _count_table(by_count, today, city):
    row = lambda label, cities, p: (label, cities, one(p["avg_days"]), share(p["share_in_time"]), one(p["cost_per_order"]))
    return table(["仓数", "城市", "平均天数", "7 天内送达", "每单费用（雷亚尔）"], "rlrrr",
                 [row("0（今天）", "–", today)] + [row(n, city.list(p["warehouses"]), p) for n, p in by_count.items()])


def _value(value, unit):
    return f"{value:.0%}" if unit.startswith("比例") else f"{value:,.6g}"


def _with_unit(value, unit):
    return _value(value, unit) + ("" if unit.startswith("比例") else f" {unit}")


def _sensitivity(rows, city):
    base = rows[0]
    assert base["key"] == "base"
    lines = [("**基准值（什么都不改）**", "–", f"**{city.list(base['warehouses'])}**", f"**{one(base['cost_per_order'])}**", "–")]
    for r in rows[1:]:
        if r["warehouses"] is None:
            answer, cost, change = "8 个仓也做不到", "–", "–"
        else:
            answer = "不变" if sorted(r["warehouses"]) == sorted(base["warehouses"]) else city.list(r["warehouses"])
            cost = one(r["cost_per_order"])
            gap = round(float(cost) - float(one(base["cost_per_order"])), 1)
            change = f"{gap:+.1f}" if gap else "0"
        lines.append((r["assumption"], _with_unit(r["value"], r["unit"]), answer, cost, change))
    return table(["假设", "改成", "最省的达标方案", "每单费用（雷亚尔）", "比基准值"], "lllrr", lines)


def _assumptions():
    rows = []
    for item in load_config()["assumptions"].values():
        why = item["why"] + (f"（[出处]({item['source']})）" if item["source"] else "")
        rows.append((item["name"], _with_unit(item["base"], item["unit"]), f"{_value(item['low'], item['unit'])} 到 {_value(item['high'], item['unit'])}", why))
    return table(["假设", "基准值", "试过的范围", "理由"], "llll", rows)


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

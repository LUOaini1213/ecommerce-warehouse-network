"""Fill the document templates with numbers from results/*.json.

Every number in README.md and docs/*.md that describes a result is a {{name}} in the template and is
defined here once, with the results file it comes from. results/facts.json lists them all. Where the
wording depends on a result (which city is first, what is firm and what is not), an assertion stops
the build if the results no longer support the words.
"""
import re

import _path  # noqa: F401
from ecomnet.settings import RESULTS, ROOT, load_config, load_states, read_json, save_json

TEMPLATES = ROOT / "docs" / "templates"
TARGETS = {"README.md": ROOT / "README.md", **{name: ROOT / "docs" / name for name in ("规划方案.md", "核对与敏感性.md", "设计说明.md", "术语表.md")}}
STOP_AT = 0.25                          # the pilot stops if so many orders for listed goods find an empty shelf

# formats
one, two, whole, share, share1, plain = "{:.1f}".format, "{:.2f}".format, "{:,.0f}".format, "{:.0%}".format, "{:.1%}".format, "{}".format
days = lambda v: f"{v:.1f} 天"
between = lambda values, form=one: f"{form(min(values))} 到 {form(max(values))}"


class Facts:
    def __init__(self):
        self.files, self.values, self.sources = {}, {}, {}

    def raw(self, path):
        """raw("replay/steps/0/avg_days"): the file, then the keys inside it."""
        file, *keys = path.split("/")
        if file not in self.files:
            self.files[file] = read_json(f"{file}.json")
        node = self.files[file]
        for key in keys:
            node = node[int(key)] if isinstance(node, list) else node[key]
        return node

    def add(self, name, path, form=plain):
        self.derive(name, form(self.raw(path)), path)

    def derive(self, name, text, path):
        assert name not in self.values, name
        file, *inside = path.split("/")
        self.values[name] = str(text)
        self.sources[name] = path if file in ("config", "scripts") else f"results/{file}.json" + (" : " + "/".join(inside) if inside else "")


def table(head, align, rows):
    line = lambda cells: "| " + " | ".join(str(c) for c in cells) + " |"
    return "\n".join([line(head), "|" + "|".join({"l": "---", "r": "---:"}[a] for a in align) + "|"] + [line(r) for r in rows])


def collect():
    f = Facts()
    city = {s["state"]: s["capital_zh"] for s in load_states()}
    about_the_data(f)
    about_step_one(f)
    about_the_warehouses(f, city)
    about_the_pilot(f)
    about_how_firm_it_is(f, city)
    about_the_shelves(f, city)
    about_trouble(f, city)
    about_the_formulas(f, city)
    about_demand(f)
    about_the_diagnosis(f)
    about_the_tests(f)
    f.derive("assumption_table", _assumptions(), "config/assumptions.json")
    return f


def about_the_data(f):
    f.add("all_orders", "data_quality/all_orders", whole)
    f.add("test_orders", "data_quality/test_orders", whole)
    f.derive("usable_share", share1(f.raw("data_quality/usable_orders") / f.raw("data_quality/all_orders")), "data_quality/usable_orders")
    f.derive("quality_table", table(["没有用的原因", "订单数", "占比"], "lrr", [
        (r["reason"], f"{r['orders']:,}", f"{r['share']:.2%}") for r in f.raw("data_quality/reasons") if r["reason"] != "保留"]), "data_quality/reasons")
    states = {r["state"]: r for r in f.raw("current_state/by_state")}
    f.derive("origin_sp", share(states["SP"]["origin_share"]), "current_state/by_state")
    for code in ("SP", "RJ"):
        f.derive(f"destination_{code.lower()}", share(states[code]["destination_share"]), "current_state/by_state")
    bands = f.raw("current_state/by_distance")
    for band, name in ((bands[0], "near"), (bands[-1], "far")):
        f.derive(f"{name}_days", one(band["median_transit_days"]), "current_state/by_distance")
        f.derive(f"{name}_freight", one(band["median_freight"]), "current_state/by_distance")
    week = f.raw("current_state/by_weekday")
    f.derive("weekday_handover", share(sum(d["handed_share"] for d in week if d["weekday"] <= 5)), "current_state/by_weekday")
    f.derive("weekend_paid", share(sum(d["paid_share"] for d in week if d["weekday"] > 5)), "current_state/by_weekday")
    weeks = {w["week"]: w["median_transit_days"] for w in f.raw("current_state/by_handover_week")}
    f.derive("strike_before", one(weeks["2018-05-14"]), "current_state/by_handover_week")
    f.derive("strike_week", one(weeks["2018-05-21"]), "current_state/by_handover_week")
    f.derive("sample_month", whole(round(f.raw("replay/all_orders_per_month"), -2)), "replay/all_orders_per_month")


def about_step_one(f):
    for key, name in (("today", "today"), ("step_one", "step")):
        f.add(f"{name}_days", f"replay/{key}/avg_days", one)
        f.add(f"{name}_in_time", f"replay/{key}/share_in_time", share)
    f.add("today_km", "replay/today/km", whole)
    f.add("today_prep", "replay/today/prep_days", one)
    f.add("today_transit", "replay/today/transit_days", one)
    f.add("already_quick", "replay/already_quick", share)
    f.add("half_days", "replay/step_one_if_half_of_the_late_orders_comply/avg_days", one)
    f.add("half_in_time", "replay/step_one_if_half_of_the_late_orders_comply/share_in_time", share)
    f.add("sellers", "replay/late_sellers/sellers", whole)
    f.add("sellers_picked", "replay/late_sellers/picked")
    f.add("sellers_lost_days", "replay/late_sellers/share_of_the_lost_days", share)
    f.add("sellers_orders", "replay/late_sellers/share_of_the_orders", share)


def about_the_warehouses(f, city):
    """The main table and the ladder, always against step one."""
    steps, today, first = f.raw("replay/steps"), f.raw("replay/today"), f.raw("replay/step_one")
    assert [s["warehouses"] for s in steps] == [["RJ", "SP", "MG", "RS"][:n] for n in (1, 2, 3, 4)], "the documents describe another ladder: rewrite the templates"
    prices = [s["reais_per_day_last_step"] for s in steps]
    assert prices == sorted(prices), "the documents say that every further warehouse is dearer per day"
    assert [r["count"] for r in f.raw("replay/best_by_price") if r["from"] <= 20][-1] == 1, "the caption of the picture says that at 20 reais only Rio is worth it"
    line = lambda name, r: (name, two(r["avg_days"]), one(r["p90_days"]), share1(r["share_in_time"]), one(r["cost_per_order"]))
    bound = f.raw("replay/upper_bound/4")
    rows = [(*line("今天（真实值）", today), "–", "–", "–"), (*line("第一步：卖家在下一个工作日交货", first), "0", "–", "–")]
    for s in steps:
        name = f"第一步 + 1 个仓：{city[s['warehouses'][0]]}" if s["count"] == 1 else f"第一步 + {s['count']} 个仓：再加{city[s['warehouses'][-1]]}"
        rows.append((*line(name, s), one(s["extra_cost"]), one(s["reais_per_day"]), one(s["reais_per_day_last_step"])))
    rows.append(("做不到的上限：同样 4 个仓，每种商品都提前备好、从不缺货", two(bound["avg_days"]), one(bound["p90_days"]), share1(bound["share_in_time"]), "算不出", "–", "–", "–"))
    f.derive("main_table", table(["网络", "平均天数", "90% 的订单不超过", "7 天内送达", "每单费用", "比第一步多花", "每快一天多花：平均", "每快一天多花：最后加的仓"], "lrrrrrrr", rows), "replay/steps")
    for number, s in zip(("one", "two", "three", "four"), steps):
        f.derive(f"{number}_price", one(s["reais_per_day_last_step"]), "replay/steps")
    f.derive("one_extra", one(steps[0]["extra_cost"]), "replay/steps")
    f.derive("one_faster", two(steps[0]["days_saved"]), "replay/steps")
    f.derive("one_price_range", between(steps[0]["reais_per_day_95"].values()), "replay/steps/0/reais_per_day_95")
    f.derive("one_faster_range", between(steps[0]["days_saved_95"].values(), two), "replay/steps/0/days_saved_95")
    f.derive("price_table", table(["开几个仓", "加的城市", "每单多花", "平均快几天", "加这个仓，每快一天多花"], "rlrrr", [
        (s["count"], city[s["warehouses"][-1]], one(s["extra_cost"]), two(s["days_saved"]), one(s["reais_per_day_last_step"])) for s in steps]), "replay/steps")
    f.derive("trucks_per_order", one(steps[0]["cost_parts"]["trucks"]), "replay/steps/0/cost_parts/trucks")
    f.derive("one_warehouse_per_order", one(sum(v for k, v in steps[0]["cost_parts"].items() if k != "parcels")), "replay/steps/0/cost_parts")
    f.derive("one_building_per_order", one(steps[0]["cost_parts"]["building"]), "replay/steps/0/cost_parts/building")

    months = f.raw("replay/by_month")
    assert [m["steps"]["1"]["days_saved"] for m in months] == sorted((m["steps"]["1"]["days_saved"] for m in months), reverse=True), "the documents say that the gain gets smaller every month"
    f.derive("month_table", table(["下单月份", "只做第一步，平均天数", "里约仓再快几天", "每快一天多花", "3 个仓再快几天", "每快一天多花"], "lrrrrr", [
        (m["month"], one(m["step_one_days"]), *(x for n in ("1", "3") for x in (two(m["steps"][n]["days_saved"]), one(m["steps"][n]["reais_per_day"])))) for m in months]), "replay/by_month")
    f.derive("april_price", one(months[0]["steps"]["1"]["reais_per_day"]), "replay/by_month")
    f.derive("august_price", one(months[-1]["steps"]["1"]["reais_per_day"]), "replay/by_month")


def about_the_pilot(f):
    """The first warehouse: its customers, its costs and a third party that runs it for a fee per parcel."""
    first, group = f.raw("replay/steps/0"), f.raw("replay/customers/1/RJ")
    states = f.raw("replay/by_state")
    line = lambda name, part, g: (name, part, *(days(g[k]["avg_days"]) for k in ("today", "step_one", "with_warehouse")), " → ".join(share(g[k]["share_in_time"]) for k in ("today", "step_one", "with_warehouse")))
    es_share = group["served_states"]["share_of_all_orders"] - group["home_state"]["share_of_all_orders"]
    es = {k: dict(zip(("avg_days", "share_in_time"), states["ES"][column])) for k, column in (("today", "today"), ("step_one", "step_one"), ("with_warehouse", "1"))}
    f.derive("customer_table", table(["谁的订单", "占全国订单", "今天", "第一步以后", "再开里约仓", "7 天内送达：今天 → 第一步 → 开仓"], "lrrrrr", [
        line("里约热内卢州的全部订单", share(group["home_state"]["share_of_all_orders"]), group["home_state"]),
        line("圣埃斯皮里图州的全部订单", share(es_share), es),
        line("其中真的从里约仓发出的订单", share1(group["parcels_from_the_warehouse"]["share_of_all_orders"]), group["parcels_from_the_warehouse"]),
        line("全国所有订单", "100%", {"today": f.raw("replay/today"), "step_one": f.raw("replay/step_one"), "with_warehouse": first})]), "replay/customers/1")
    home = group["home_state"]
    for name, key in (("step", "step_one"), ("plan", "with_warehouse")):
        f.derive(f"rio_{name}_days", one(home[key]["avg_days"]), "replay/customers/1/RJ/home_state")
        f.derive(f"rio_{name}_in_time", share(home[key]["share_in_time"]), "replay/customers/1/RJ/home_state")
    f.derive("rio_orders", share(home["share_of_all_orders"]), "replay/customers/1/RJ/home_state")
    f.derive("rio_through", share1(first["through_warehouse"]), "replay/steps/0/through_warehouse")
    f.derive("rio_parcels", whole(first["parcels_per_month"]), "replay/steps/0/parcels_per_month")
    f.derive("rio_busiest", share(first["busiest_week"]["RJ"]), "replay/steps/0/busiest_week")

    parts, before = first["cost_parts"], f.raw("replay/today/cost_parts/parcels")
    assert parts["building"] > first["extra_cost"] / 2, "the plan says that most of the money goes into the building"
    goods = first["goods"]["RJ"]
    f.derive("rio_moved_in", whole(goods["units_moved_in"]), "replay/steps/0/goods")
    f.derive("rio_sold", whole(goods["units_sold"]), "replay/steps/0/goods")
    f.derive("rio_opening", f"{goods['opening'] / 10000:.1f} 万", "replay/steps/0/goods")
    sign = lambda v: f"{v:+.1f}".replace("-", "−")
    labels = (("trucks", "入仓运输（卖家到仓，拼车）"), ("handling", "收货和上架"), ("building", "场地和固定费"), ("stock", "货压在架上占用的钱"))
    f.derive("pilot_cost_table", table(["每单多花（全国平均，雷亚尔）", "里约仓"], "lr", [("快递运费", sign(parts["parcels"] - before)), *((label, sign(parts[k])) for k, label in labels),
                                                                     ("**合计**", f"**{sign(first['extra_cost'])}**")]), "replay/steps/0/cost_parts")
    f.add("own_per_parcel", "replay/third_party/own_building_per_parcel", whole)
    fees = f.raw("replay/third_party/by_fee")
    f.derive("fee_table", table(["第三方仓每发一件收费", *(f"{r['fee']} 雷亚尔" for r in fees), "自己租场地"], "l" + "r" * (len(fees) + 1), [
        ("每快一天多花", *(one(r["reais_per_day"]) for r in fees), one(first["reais_per_day"]))]), "replay/third_party/by_fee")
    f.add("stops_month", "replay/pick_ups/stops_per_month", whole)
    f.add("stop_price", "replay/pick_ups/extra_reais_per_day_if_a_stop_costs_10", one)


def about_how_firm_it_is(f, city):
    net = f.raw("network")
    names = lambda codes: "、".join(city[c] for c in codes)
    first = lambda rows: [r["steps"][0] for r in rows]
    groups = {"thresholds": first(net["thresholds"]), "days": first(net["decision_days"]), "changes": first(net["one_at_a_time"][1:])}
    assert all(s["warehouses"] == ["RJ"] for rows in groups.values() for s in rows) and net["redrawn_weeks"]["cities_1"] == {"RJ": net["redrawn_weeks"]["draws"]}, "the documents say that Rio is always the first"
    alone = net["opening_alone"]
    assert alone[0]["city"] == "RJ" and alone[1]["price"] > 1.4 * alone[0]["price"], "the documents say that Rio is far cheaper than the next city"
    f.derive("alone_table", table(["只开一个仓，开在哪", *(city[r["city"]] for r in alone[:5])], "l" + "r" * 5, [("从多少钱起值得", *(one(r["price"]) for r in alone[:5]))]), "network/opening_alone")
    redrawn = net["redrawn_weeks"]
    f.derive("firm_table", table(["换什么", "试了几种", "第一个仓", "从多少钱起值得"], "lrlr", [
        ("畅销品的门槛：90 天卖出 1、2、3、5 件", len(net["thresholds"]), "都是里约", between([s["price"] for s in groups["thresholds"]])),
        (f"决策日：{net['decision_days'][0]['day'][:7]} 到 {net['decision_days'][-1]['day'][:7]}，每月一个", len(net["decision_days"]), "都是里约", between([s["price"] for s in groups["days"]])),
        ("逐个改假设（见第三节）", len(groups["changes"]), "都是里约", between([s["price"] for s in groups["changes"]])),
        (f"把学习期的 {redrawn['learning_weeks']} 周重新抽样", redrawn["draws"], "都是里约", f"95% 在 {between(redrawn['first_price'].values())}")]), "network")
    f.add("planned_price", "plan/ladder/0/worth_it_from_price", one)
    f.derive("cases_tried", len(net["thresholds"]) + len(net["decision_days"]) + len(groups["changes"]) + redrawn["draws"] - 1, "network")

    choices = {r["city"]: r for r in f.raw("replay/second_cities")}
    assert list(choices) == ["SP", "MG", "BA"] and min(choices, key=lambda c: choices[c]["reais_per_day_last_step"]) == "BA", "the documents say: Sao Paulo first on the decision day, Salvador best afterwards"
    second = {c: sum(n for pair, n in redrawn["cities_2"].items() if c in pair.split("+")) for c in choices}
    f.derive("second_table", table(["第二个仓开在", "决策日算：从多少钱起", "重新抽样里排第二的次数", "检验期：每快一天多花"], "lrrr", [
        (city[c], one(r["planned_from_price"]), second[c], one(r["reais_per_day_last_step"])) for c, r in choices.items()]), "replay/second_cities")
    pairs = {step["warehouses"][-1]: step for step in f.raw("plan/ladder") + f.raw("plan/other_second_cities") if step["count"] == 2}
    alone, real_alone = f.raw("plan/ladder/0/days_saved"), f.raw("replay/steps/0/days_saved")
    lost = {c: 1 - (choices[c]["days_saved"] - real_alone) / (pairs[c]["days_saved"] - alone) for c in choices}
    assert 0 < lost["BA"] < 0.6 * min(lost["SP"], lost["MG"]), "the documents say that Salvador lost much less of its gain"
    faster = {c: 1 - r["transit_days"]["held_out"] / r["transit_days"]["learning"] for c, r in choices.items()}
    assert faster["BA"] < faster["MG"] < faster["SP"], "the documents say that near places became faster by more than far ones"
    for code in ("SP", "BA"):
        f.derive(f"second_{code.lower()}_transit", f"{one(choices[code]['transit_days']['learning'])} 天降到 {one(choices[code]['transit_days']['held_out'])} 天", "replay/second_cities")
        f.derive(f"second_{code.lower()}_faster", share(faster[code]), "replay/second_cities")
    for code in choices:
        f.derive(f"second_{code.lower()}_planned", one(choices[code]["planned_from_price"]), "replay/second_cities")
        f.derive(f"second_{code.lower()}_real", one(choices[code]["reais_per_day_last_step"]), "replay/second_cities")
        f.derive(f"second_{code.lower()}_lost", share(lost[code]), "replay/second_cities and results/plan.json")

    f.derive("change_table", _changes(net["one_at_a_time"], city), "network/one_at_a_time")
    f.derive("day_table", table(["决策日", "学习用的订单", "第一个仓", "从多少钱起", "第二、第三个仓"], "lrlrl", [
        (r["day"] + ("（本项目）" if r["day"] == f.raw("plan/decision_day") else ""), f"{r['learning_orders']:,}", names(r["steps"][0]["warehouses"]), one(r["steps"][0]["price"]), names(r["steps"][-1]["warehouses"][1:])) for r in net["decision_days"]]), "network/decision_days")
    rents = {(r["key"], r["value"]): r["steps"][0]["price"] for r in net["one_at_a_time"]}
    f.derive("fee_low_price", one(min(rents.values())), "network/one_at_a_time")
    f.derive("fee_high_price", one(max(rents.values())), "network/one_at_a_time")
    assert min(rents, key=rents.get)[0] == max(rents, key=rents.get)[0] == "site_fee_month", "the documents say that the monthly fee moves the price most"
    for name, key in (("ready_half", ("warehouse_dispatch_days", 0.5)), ("ready_two", ("warehouse_dispatch_days", 2.0))):
        f.derive(name, one(rents[key]), "network/one_at_a_time")

    # why the price of the plan and the price of the held-out weeks differ
    plan, real = f.raw("plan/ladder/0"), f.raw("replay/steps/0")
    planned_share = sum(plan["planned_orders_week"].values()) * 52 / 12 / net["monthly_orders_forecast"]
    assert abs(planned_share / real["through_warehouse"] - 1) < 0.1, "the documents say that about as many orders left from the warehouse as planned"
    planned_price, same_days = plan["extra_cost"] / plan["days_saved"], real["extra_cost"] / plan["days_saved"]
    assert same_days - planned_price < 0.5 * (real["reais_per_day"] - planned_price), "the documents say that the days explain most of the higher price, not the goods"
    f.derive("planned_saved_per_parcel", one(plan["days_saved_per_parcel"]), "plan/ladder/0/days_saved_per_parcel")
    f.derive("real_saved_per_parcel", one(real["days_saved_per_parcel"]), "replay/steps/0/days_saved_per_parcel")
    goods_cost = lambda parts, names: sum(parts[k] for k in names)
    f.derive("goods_dearer", one(goods_cost(real["cost_parts"], ("trucks", "handling", "stock")) - goods_cost(plan["extra_cost_parts"], ("trucks", "handling", "goods"))), "replay/steps/0/cost_parts")
    f.add("learning_step_days", "network/step_one_days_in_the_learning_months", one)
    f.add("learning_orders", "network/learning_orders", whole)

    # the solver and the simple rule
    check, rules = net["solver_check"], net["greedy_under_random_assumptions"]
    assert check["largest_gap"] < 1e-6 and check["prices_compared"] == check["greedy_same_cities"] == check["prices"] and rules["same_cities"] == rules["cases"], "the documents say that all methods agree"
    f.derive("sets_tried", whole(check["sets_tried"]), "network/solver_check")
    f.derive("largest_set", check["largest_set"], "network/solver_check")
    f.derive("prices_tried", check["prices"], "network/solver_check")
    f.derive("rule_cases", rules["cases"], "network/greedy_under_random_assumptions")
    f.derive("rule_most", rules["most_warehouses"], "network/greedy_under_random_assumptions")
    assert net["goods_line_largest_error"] < 0.1, "the documents call the straight line a close fit"
    f.derive("goods_line_error", share(net["goods_line_largest_error"]), "network/goods_line_largest_error")
    f.derive("goods_line_reais", two(max(abs(s["extra_cost"] - s["extra_cost_with_the_straight_line"]) for s in f.raw("plan/ladder"))), "plan/ladder")
    f.derive("highest_price", load_config()["price_of_speed"]["highest"], "config/assumptions.json : price_of_speed")
    f.derive("fifth_price", one(next(r["price"] for r in net["all_prices"] if len(r["warehouses"]) == 5)), "network/all_prices")
    f.derive("fifth_city", city[next(r["warehouses"][-1] for r in net["all_prices"] if len(r["warehouses"]) == 5)], "network/all_prices")


SEARCHED = 60                           # reais per day, as far as step 4 looks


def _changes(rows, city):
    """The large table: one assumption changed, everything else as before."""
    def line(name, to, steps):
        more, three = "、".join(city[c] for c in steps[-1]["warehouses"][1:]), len(steps[-1]["warehouses"]) == 3
        return (name, to, city[steps[0]["warehouses"][0]], one(steps[0]["price"]), more if three else f"{more}；第三个到 {SEARCHED} 也不值得", one(steps[-1]["price"]) if three else "–")
    out = [line("**基准值（什么都不改）**", "–", rows[0]["steps"])]
    out += [line(r["assumption"], _value(r["value"], r["unit"], True), r["steps"]) for r in rows[1:]]
    return table(["假设", "改成", "第一个仓", "从多少钱起", "第二、第三个仓", "三个都值得，从多少钱起"], "lllrlr", out)


def about_the_shelves(f, city):
    first, lists = f.raw("replay/steps/0"), f.raw("replay/lists_for_the_first_warehouse")
    f.add("in_stock", "replay/steps/0/in_stock", share)
    f.derive("in_stock_all", between([s["in_stock"] for s in f.raw("replay/steps")], share), "replay/steps")
    f.derive("missing", share(1 - first["in_stock"]), "replay/steps/0/in_stock")
    assert 1 - first["in_stock"] < STOP_AT - 0.04, "the pilot must not stop if everything goes as in the replay"
    f.derive("stop_at", share(STOP_AT), "scripts/build_docs.py : STOP_AT, a judgement that must stay above the missing share in results/replay.json")
    f.add("trial_in_stock", "network/trial_of_the_shelves/in_stock", share)
    base, trial = (f.raw(f"network/one_at_a_time/{row}/steps") for row in (0, len(f.raw("network/one_at_a_time")) - 1))
    assert [s["warehouses"] for s in base] == [s["warehouses"] for s in trial] and trial[0]["price"] > base[0]["price"], "the documents say: same cities, higher prices"
    f.add("trial_weeks", "network/trial_of_the_shelves/weeks")
    f.add("trial_orders", "network/trial_of_the_shelves/orders_on_the_list", whole)
    f.add("leaving", "replay/steps/0/products_leaving_the_list_per_month", share)
    price = {r["min_units"]: r["reais_per_day"] for r in lists}
    assert price[3] == min(price.values()) and price[1] == max(price.values()) and max(price[2], price[5]) < 1.1 * price[3], "the documents say: 3 units best, 2 and 5 close, 1 clearly worst"
    f.derive("stock_left", share(first["goods"]["RJ"]["value_not_on_the_list"] / first["goods"]["RJ"]["value_on_the_last_day"]), "replay/steps/0/goods")
    f.derive("list_table", table(["90 天卖出几件才算畅销品", "清单上几种商品", "整单都是畅销品的订单", "其中当时有货", "平均快几天", "每单多花", "每快一天多花"], "lrrrrrr", [
        (f"{r['min_units']} 件" + ("（本项目）" if r["min_units"] == load_config()["assumptions"]["popular_min_units"]["base"] else ""), f"{r['products']:,}", share(r["on_the_list"]), share(r["in_stock"]),
         two(r["days_saved"]), one(r["extra_cost"]), one(r["reais_per_day"])) for r in lists]), "replay/lists_for_the_first_warehouse")
    f.derive("products_listed", whole(next(r["products"] for r in lists if r["min_units"] == 3)), "replay/lists_for_the_first_warehouse")
    f.derive("slow_products", share(1 - next(r["products"] for r in lists if r["min_units"] == 3) / next(r["products"] for r in lists if r["min_units"] == 1)), "replay/lists_for_the_first_warehouse")
    f.add("shelf_orders", "replay/orders_on_the_shelves_test", whole)
    tonnes = max(g["kg_moved_in"] for s in f.raw("replay/steps") for g in s["goods"].values()) / 1000 / f.raw("replay/weeks")
    assert tonnes < 1.5, "the documents say that not even the busiest warehouse gets a full truck a week"
    f.derive("tonnes_week", one(tonnes), "replay/steps/3/goods")


def about_trouble(f, city):
    results = f.raw("stress/results")
    rows = []
    for case in results["1"]:
        a, b = results["1"][case], results["3"][case]
        rows.append((case, days(a["step_one"]["avg_days"]), days(a["with_warehouses"]["avg_days"]), two(a["days_saved"]), days(b["with_warehouses"]["avg_days"]), two(b["days_saved"])))
    f.derive("trouble_table", table(["情形", "只做第一步", "再开里约仓", "快几天", "再开 3 个仓", "快几天"], "lrrrrr", rows), "stress/results")
    late = f.raw("stress/in_stock_when_new_stock_is_late")
    f.derive("late_in_stock", between(list(late.values()), share), "stress/in_stock_when_new_stock_is_late")
    f.add("new_stock_slower", "stress/new_stock_slower", one)
    f.add("repeats", "stress/repeats")
    times = [r["times"] for r in f.raw("stress/slower_by_distance")]
    f.derive("slow_times", between(times), "stress/slower_by_distance")
    f.derive("busiest_of_three", city[f.raw("stress/busiest/3")], "stress/busiest")
    slow = results["1"]["长途运输变慢"]
    f.derive("slow_step_days", one(slow["step_one"]["avg_days"]), "stress/results/1")
    f.derive("slow_plan_days", one(slow["with_warehouses"]["avg_days"]), "stress/results/1")
    grown, closed = results["1"]["需求涨三成"], results["3"]["最忙的仓停四周（只看这四周）"]
    f.derive("growth_range", between([grown["days_saved_lowest"], grown["days_saved_highest"]], two), "stress/results/1")
    f.derive("closed_range", between([closed["days_saved_lowest"], closed["days_saved_highest"]], two), "stress/results/3")
    f.derive("growth_price", one(grown["extra_cost"] / grown["days_saved"]), "stress/results/1")


def about_the_formulas(f, city):
    for key in ("start", "per_1000km", "per_kg", "per_kg_1000km", "per_extra_item"):
        f.add(f"freight_{key}", f"formulas/freight/{key}", one)
    f.derive("freight_same_state", one(-f.raw("formulas/freight/same_state")), "formulas/freight/same_state")
    f.add("distance_share", "formulas/freight_share_that_depends_on_distance", share)
    f.add("days_power", "formulas/days/power", two)
    f.derive("half_distance", share(1 - f.raw("formulas/days/days_when_distance_halves")), "formulas/days")
    f.derive("same_state_faster", share(1 - f.raw("formulas/days/same_state")), "formulas/days/same_state")
    zone = f.raw("formulas/days/zone_level")
    f.derive("rio_zone", share(zone["里约热内卢州"] / zone["米纳斯吉拉斯州"] - 1), "formulas/days/zone_level")
    rows = {}
    for kind in ("freight", "days"):
        for r in f.raw(f"formulas/{kind}_errors"):
            rows.setdefault(r["method"], {})[kind] = r
    f.derive("formula_table", table(["方法", "运费误差，每条线路平均（雷亚尔）", "天数误差，每条线路平均（天）"], "lrr", [
        (m, one(r["freight"]["same_level_route_error"]), two(r["days"]["same_level_route_error"])) for m, r in rows.items()]), "formulas/days_errors")
    f.add("routes_compared", "formulas/days_errors/0/routes")
    ours, median = rows["本项目的公式"], rows["同线路中位数（州到州）"]
    assert round(ours["days"]["same_level_route_error"], 2) <= round(median["days"]["same_level_route_error"], 2) and ours["freight"]["same_level_route_error"] < median["freight"]["same_level_route_error"]
    f.derive("days_error", one(ours["days"]["average_error"]), "formulas/days_errors")
    f.derive("median_days_error", one(median["days"]["average_error"]), "formulas/days_errors")
    f.derive("days_bias", one(ours["days"]["bias"]), "formulas/days_errors")
    f.derive("median_days_bias", one(median["days"]["bias"]), "formulas/days_errors")
    f.derive("freight_bias", one(-ours["freight"]["bias"]), "formulas/freight_errors")

    check = "formulas/local_check"
    f.add("local_orders", f"{check}/held_out/outside_sao_paulo/local_orders", whole)
    f.add("local_real_7", f"{check}/held_out/outside_sao_paulo/real_within_7", share1)
    f.add("local_formula_7", f"{check}/held_out/outside_sao_paulo/formula_within_7", share1)
    f.add("local_simple_7", f"{check}/held_out/outside_sao_paulo_distance_only/formula_within_7", share1)
    f.add("sp_real_7", f"{check}/held_out/sao_paulo/real_within_7", share)
    f.add("sp_formula_7", f"{check}/held_out/sao_paulo/formula_within_7", share)
    f.add("learn_local_orders", f"{check}/learning/outside_sao_paulo/local_orders", whole)
    f.add("learn_real_days", f"{check}/learning/outside_sao_paulo/real_avg_days", one)
    f.add("learn_simple_days", f"{check}/learning/outside_sao_paulo_distance_only/formula_avg_days", one)
    near = {r["city"]: r for r in f.raw("formulas/planned_against_real_local_parcels")}
    f.derive("local_table", table(["城市", "真实的本地包裹", "方案里改从仓发的包裹", "运输天数：真实", "运输天数：方案", "运费：真实", "运费：方案"], "lrrrrrr", [
        (city[c], f"{near[c]['real_parcels']:,}", f"{near[c]['planned_parcels']:,}", two(near[c]["real_days"]), two(near[c]["planned_days"]), one(near[c]["real_freight"]), one(near[c]["planned_freight"])) for c in ("RJ", "SP", "MG")]),
        "formulas/planned_against_real_local_parcels")
    assert "BA" not in near and all(near[c]["planned_days"] >= near[c]["real_days"] and near[c]["planned_freight"] >= near[c]["real_freight"] for c in ("RJ", "SP", "MG")), "the documents say that the plan is on the safe side there"
    rio = f.raw("formulas/rio_as_origin")
    f.derive("rio_origin_parcels", whole(rio["parcels"]), "formulas/rio_as_origin")
    f.derive("rio_origin_real", share(1 - rio["real_ratio"]), "formulas/rio_as_origin")
    f.derive("rio_origin_formula", share(rio["formula_ratio"] - 1), "formulas/rio_as_origin")


def about_demand(f):
    known = {r["method"]: r for r in f.raw("demand/result_known_on_decision_day")}
    later = {r["method"]: r for r in f.raw("demand/result_known_only_later")}
    f.derive("demand_table", table(["方法", "决策日已经知道结果：误差", "起点数", "决策日以后才知道结果：误差", "起点数"], "lrrrr", [
        (m, share1(known[m]["total_error"]), known[m]["starts"], share1(later[m]["total_error"]), later[m]["starts"]) for m in known]), "demand")
    f.add("demand_method", "demand/chosen_method")
    chosen, trees = f.values["demand_method"], "梯度提升树（机器学习）"
    close = [known[m]["total_error"] for m in known if known[m]["starts"] == known[chosen]["starts"]]
    assert len(close) == 3 and max(close) - min(close) < 0.015 and later[chosen]["total_error"] < 0.7 * later[trees]["total_error"], "the documents say: equally good before, the simple one better afterwards"
    f.derive("trees_too_high", share(later[trees]["country_bias"]), "demand/result_known_only_later")
    f.add("last_year_starts", "demand/result_known_on_decision_day/0/starts")
    f.add("forecast_week", "demand/forecast_total_per_week", whole)
    f.add("actual_week", "demand/actual_total_per_week_in_test", whole)


def about_the_diagnosis(f):
    clear, mild = "diagnosis/hidden_problem_test", "diagnosis/hidden_problem_test_smaller_problems"
    f.add("hidden_count", f"{clear}/rule/planted", whole)
    for test, name in ((clear, "hidden"), (mild, "mild")):
        f.add(f"{name}_found", f"{test}/rule/found_share", share)
        f.add(f"{name}_cause", f"{test}/right_cause_share_of_found", share)
        sizes = f.raw(f"{test}/sizes")
        f.derive(f"{name}_seller_days", "{} 到 {}".format(*sizes["seller_days"]), f"{test}/sizes")
        f.derive(f"{name}_slower", " 到 ".join(share(v - 1) for v in sizes["slower"]), f"{test}/sizes")
    f.add("hidden_right", f"{clear}/rule/flags_that_were_right", share)
    f.add("naive_found", f"{clear}/naive_rule/found_share", share)
    f.add("naive_right", f"{clear}/naive_rule/flags_that_were_right", share)
    for path, name in (("ten_slow_weeks_from_12_february", "early"), ("four_weeks_before", "before"), ("first_week_of_the_stoppage", "first"), ("two_weeks_after_that", "after")):
        for key in ("checked", "flagged"):
            f.add(f"event_{name}_{key}", f"diagnosis/weekly_2018/{path}/{key}")
    assert int(f.values["event_before_flagged"]) == int(f.values["event_first_flagged"]) == 0
    months = {m["month_name"]: m for m in f.raw("diagnosis/real_by_month")}
    for month, name in (("2017-12", "december"), ("2018-05", "may"), ("2018-06", "june")):
        for key in ("checked", "flagged"):
            f.derive(f"{name}_{key}", months[month][key], "diagnosis/real_by_month")
    f.add("diagnosis_example", "diagnosis/largest_real_flag")


def about_the_tests(f):
    for name, key in (("bugs_planted", "planted"), ("bugs_caught", "caught"), ("tests", "tests")):
        if (RESULTS / "planted_bugs.json").exists():
            f.add(name, f"planted_bugs/{key}")
        else:
            f.derive(name, "（还没有运行）", "planted_bugs")


def _value(value, unit, with_unit=False):
    if unit.startswith("比例"):
        return f"{value:.0%}"
    return f"{value:,.6g}" + (f" {unit}" if with_unit else "")


def _assumptions():
    rows = []
    for item in load_config()["assumptions"].values():
        why = item["why"] + (f"（[出处]({item['source']})）" if item["source"] else "")
        rows.append((item["name"], _value(item["base"], item["unit"], True), f"{_value(item['low'], item['unit'])} 到 {_value(item['high'], item['unit'])}", why))
    return table(["假设", "基准值", "试过的范围", "理由"], "llll", rows)


def fill(text, values):
    missing = sorted({m for m in re.findall(r"\{\{(\w+)\}\}", text) if m not in values})
    if missing:
        raise KeyError(f"no value for {missing}")
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], text)


def render_all():
    values = collect().values
    return {path: fill((TEMPLATES / name).read_text(encoding="utf-8"), values) for name, path in TARGETS.items()}


def main():
    facts = collect()
    save_json("facts.json", {k: {"value": v if len(v) < 60 else "（表格或长文字）", "source": facts.sources[k]} for k, v in facts.values.items()})
    for path, text in render_all().items():
        path.write_text(text, encoding="utf-8", newline="\n")
        print("wrote", path.relative_to(ROOT))


if __name__ == "__main__":
    main()

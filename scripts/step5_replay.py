"""Step 5: replay the 20 held-out weeks of real orders through the plan frozen on the decision day."""
import duckdb
import numpy as np
import pandas as pd

from common import load_case
from ecomnet import data, network, replay, reroute
from ecomnet.settings import WORK, read_json, save_json
from step3_demand import load_table
from step4_network import short, speed_target

WEEKS = 20
TODAY, QUICK_SELLERS, ONE = "今天（真实）", "今天 + 卖家下一个工作日交货", "圣保罗单仓"
PLAN, POPULAR = "推荐方案（全部商品入仓）", "推荐方案（只有畅销品入仓）"
BOTH = "推荐方案（只有畅销品入仓）+ 其余下一个工作日交货"


def held_out_weeks(case):
    """All orders per week and state in the held-out period, also those that cannot be replayed."""
    table = load_table()
    weekly = table[table.index >= pd.Timestamp(case.config["periods"]["decision_day"])]
    assert len(weekly) == WEEKS
    return weekly


def load_trucks(case, route, via, scale):
    """Add the transport from the seller to the warehouse to every order of a route, with the trucks as
    full as the held-out weeks fill them. Returns the weekly load of every lane."""
    loads = replay.lane_loads(case.test, route, via, WEEKS, scale)
    route["linehaul"] = replay.linehaul(case.test, route, loads, case.assume)
    return loads


def rule_on_later_months(case, weekly):
    """What would the planning rule have asked for if it had known the held-out months?"""
    a, test = case.assume, case.test
    moved = reroute.ship_from_all(test, case.capitals, case.freight, case.days)
    actual = np.maximum(weekly.mean(axis=0).reindex(case.places).to_numpy(), 0.1)
    later = network.build_problem(network.average_tables(test, moved, case.places, a), case.places, actual, a, case.shelves())
    today = float((later.share * later.detail["today"]["within"]).sum())
    target, twice = speed_target(case), a["service_multiple"] * today
    return {
        "question": "同一条规划规则，用后 20 周的真实订单再算一遍，会要求开几个仓？",
        "today_share_in_time": round(today, 4),
        "target_set_on_the_decision_day": round(target, 4),
        "cheapest_plan_for_that_target": short(later, network.best_plan(later, target)),
        "twice_the_share_of_these_months": round(twice, 4),
        "cheapest_plan_for_twice_the_share": short(later, network.best_plan(later, twice)),
        "share_in_time_with_all_27_cities_open": round(float((later.share * later.within.max(axis=1)).sum()), 4),
    }


def main():
    case = load_case()
    a, test = case.assume, case.test
    weekly = held_out_weeks(case)
    weekly_orders = float(weekly.to_numpy().sum()) / WEEKS
    monthly_orders = weekly_orders * network.WEEKS_PER_MONTH
    scale = float(weekly.to_numpy().sum()) / len(test)          # the trucks also carry orders that cannot be replayed
    week = test.bought_at.dt.to_period("W-SUN").dt.start_time
    real_days = test.total_days.to_numpy()
    quick = reroute.quick_seller_days(test, a)

    con = duckdb.connect(str(WORK / "orders.duckdb"), read_only=True)
    coverage = {}
    for units in (1, 2, 3, 5):
        flags = data.query(con, "12_popular_orders.sql", min_units=units).set_index("order_id").popular
        coverage[units] = test.order_id.map(flags).fillna(False).to_numpy(dtype=bool)
    con.close()
    popular = coverage[a["popular_min_units"]]

    plans = read_json("network.json")["plans"]
    recommended = read_json("plan.json")["recommended"]
    base = case.problem()

    def run(plan, stocked=None, direct_days=real_days):
        """One network. `stocked`: which orders contain only stocked products (None = all of them)."""
        serve, everything = plan["serve_by_state"], stocked is None
        frozen = network.frozen_plan(case.places, serve)
        route = replay.routes(test, serve, case.capitals, case.freight, case.days, a)
        wanted = a["in_stock_rate"] * (1.0 if everything else float(stocked.mean()))
        load, served = replay.served_share(weekly, serve, plan["capacity_week"], wanted)
        by_order = served.stack()[pd.MultiIndex.from_arrays([week, route["warehouse"]])].to_numpy()
        via = a["in_stock_rate"] * by_order * (1.0 if everything else stocked.astype(float))
        loads = load_trucks(case, route, via, scale)
        shelves = case.shelves(popular_only=not everything)
        spare = sum(shelves.value(s) for s in network.warehouse_sizes(base, frozen)) * a["holding_rate_year"] / 12.0
        result = replay.blend(test, direct_days, via, route, a)
        numbers = replay.summary(test, result, direct_days, via, route, network.building_month(base, frozen), spare, monthly_orders)
        use = load / pd.Series(plan["capacity_week"])
        numbers["capacity_use"] = {w: {"average": round(float(use[w].mean()), 4), "highest_week": round(float(use[w].max()), 4)} for w in use}
        return numbers, result, loads

    today_result = replay.blend(test, real_days, 0.0, None, a)
    today = replay.summary(test, today_result, real_days, 0.0, None)
    quick_result = replay.blend(test, quick, 0.0, None, a)
    networks = {TODAY: today, QUICK_SELLERS: replay.summary(test, quick_result, quick, 0.0, None)}

    def per_state(result):
        g = result.groupby(test.to_state.to_numpy())[["days", "in_time", "parcel_freight"]].mean().round(3)
        return {state: list(map(float, row)) for state, row in zip(g.index, g.to_numpy())}

    by_count, by_count_popular, lanes = {}, {}, {}
    by_state = {"columns": ["days", "in_time", "parcel_freight"], "0": per_state(today_result)}
    for plan in plans:
        count = str(plan["count"])
        by_count[count], result, loads = run(plan)
        by_count[count]["warehouses"] = plan["warehouses"]
        by_state[count] = per_state(result)
        lanes[count] = {lane: [round(float(t), 4), round(float(k), 3)] for lane, t, k in loads.itertuples()}
        few = run(plan, popular)[0]
        by_count_popular[count] = {k: few[k] for k in ("avg_days", "share_in_time", "cost_per_order")}
    networks[ONE] = by_count["1"]
    networks[PLAN], plan_result, _ = run(recommended)
    networks[POPULAR], popular_result, _ = run(recommended, popular)
    networks[BOTH], both_result, _ = run(recommended, popular, quick)

    def paired(result, base=today_result):
        extra = lambda key: result[key].to_numpy() - base[key].to_numpy()
        freight = sum(extra(k) for k in ("parcel_freight", "linehaul", "handling"))
        return {"avg_days": replay.paired_interval(week, extra("days")),
                "share_in_time": replay.paired_interval(week, extra("in_time")),
                "transport_and_handling_cost": replay.paired_interval(week, freight)}

    def after_step_one(name, result):
        """What the warehouses add once every seller hands over by the next working day."""
        return {**paired(result, quick_result),
                "extra_cost_per_order": round(networks[name]["cost_per_order"] - networks[QUICK_SELLERS]["cost_per_order"], 3)}

    def split(key):
        out = []
        for name, index in test.groupby(key, sort=False).indices.items():
            pick = lambda frame, col: round(float(frame[col].to_numpy()[index].mean()), 4)
            out.append({"group": str(name), "orders": int(len(index)),
                        "today_days": pick(today_result, "days"), "plan_days": pick(plan_result, "days"),
                        "today_in_time": pick(today_result, "in_time"), "plan_in_time": pick(plan_result, "in_time"),
                        "today_freight": pick(today_result, "parcel_freight"), "plan_freight": pick(plan_result, "parcel_freight")})
        return out

    # the same per region, for 0 to 8 warehouses (states weighted by their real orders)
    orders = test.to_state.value_counts()
    region_of = {s["state"]: s["region"] for s in case.states}
    region_table = []
    for region in ("东南部", "南部", "中西部", "东北部", "北部"):
        codes = [c for c in case.places if region_of[c] == region]
        weight = orders[codes].to_numpy(dtype=float)
        averages = np.array([[by_state[str(n)][c][:2] for c in codes] for n in range(len(plans) + 1)])
        averages = (averages * weight[None, :, None]).sum(axis=1) / weight.sum()
        region_table.append({"name": region, "share": round(float(weight.sum() / len(test)), 4),
                             "days": averages[:, 0].round(2).tolist(), "in_time": averages[:, 1].round(3).tolist()})

    already = lambda orders: round(float((orders.prep_days <= reroute.quick_wait(orders, a) + 1e-9).mean()), 4)
    later = rule_on_later_months(case, weekly)
    save_json("replay.json", {
        "orders": len(test), "weeks": WEEKS, "all_orders_per_month": round(monthly_orders, 4),
        "kg_per_order": round(float(test.kg.mean()), 3), "tonnes_per_week_all_orders": round(float(test.kg.mean()) * weekly_orders / 1000, 2),
        "today_time_parts": {k: round(float(test[k].mean()), 3) for k in ("pay_days", "prep_days", "transit_days")},
        "warehouse_wait_days": round(float(reroute.warehouse_wait(test, a).mean()), 3),
        "handed_over_by_the_next_working_day": {"learning": already(case.learn), "held_out": already(test)},
        "networks": networks,
        "paired_with_today": {PLAN: paired(plan_result), POPULAR: paired(popular_result), BOTH: paired(both_result), QUICK_SELLERS: paired(quick_result)},
        "after_step_one": {PLAN: after_step_one(PLAN, plan_result), BOTH: after_step_one(BOTH, both_result)},
        "by_count": by_count, "by_count_popular_only": by_count_popular, "by_state": by_state,
        "lanes_tonnes_and_tonne_km_per_week": lanes,
        "by_region": split("region"), "by_region_and_count": region_table,
        "by_month": split(test.bought_at.dt.strftime("%Y-%m")),
        "popular_coverage": {str(k): round(float(v.mean()), 4) for k, v in coverage.items()},
        "popular_products": int((case.products.units >= a["popular_min_units"]).sum()), "all_products": len(case.products),
        "rule_on_later_months": later,
    })
    for name, row in networks.items():
        print(f"{name}: days {row['avg_days']} p90 {row['p90_days']} in time {row['share_in_time']} promise {row['promise_kept']} cost {row['cost_per_order']} via {row['through_warehouse']}")
    print(paired(plan_result)); print(later)


if __name__ == "__main__":
    main()

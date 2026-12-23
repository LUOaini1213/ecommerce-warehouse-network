"""Step 5: replay the 20 held-out weeks of real orders through the plan frozen on the decision day."""
import duckdb
import numpy as np
import pandas as pd

from common import load_case
from ecomnet import data, network, replay, reroute, stock
from ecomnet.settings import WORK, read_json, save_json
from step3_demand import load_table

WEEKS = 20


def warehouse_costs(case, plan, products, monthly_orders):
    """Monthly building and stock cost of a frozen plan (space and shares as planned)."""
    a = case.assume
    blocks = sum(plan["capacity_week"].values()) / a["block_orders_week"]
    building = plan["count"] * a["site_fee_month"] + blocks * a["block_rent_month"]
    single = stock.one_warehouse_value(products.units, products.price, a)
    return building, stock.cost_per_month(single, list(plan["order_share"].values()), a)


def main():
    case = load_case()
    a, test = case.assume, case.test
    table = load_table()
    weekly = table[table.index >= pd.Timestamp(case.config["periods"]["decision_day"])]
    assert len(weekly) == WEEKS
    monthly_orders = float(weekly.to_numpy().sum()) / (WEEKS / network.WEEKS_PER_MONTH)
    week = test.bought_at.dt.to_period("W-SUN").dt.start_time
    real_days = test.total_days.to_numpy()
    fast = reroute.fast_seller_days(test)

    con = duckdb.connect(str(WORK / "orders.duckdb"), read_only=True)
    coverage = {}
    for units in (1, 2, 3, 5):
        flags = data.query(con, "12_popular_orders.sql", min_units=units).set_index("order_id").popular
        coverage[units] = test.order_id.map(flags).fillna(False).to_numpy(dtype=bool)
    con.close()
    threshold = a["popular_min_units"]
    popular = coverage[threshold]
    popular_products = case.products[case.products.units >= threshold]

    plans = read_json("network.json")["plans"]
    recommended = read_json("plan.json")["recommended"]

    def run(plan, stocked=None, direct_days=real_days, products=None):
        stocked_share = 1.0 if stocked is None else float(stocked.mean())
        route = replay.routes(test, plan["serve_by_state"], case.capitals, case.freight, case.days, a)
        load, served = replay.served_share(weekly, plan["serve_by_state"], plan["capacity_week"], a["in_stock_rate"] * stocked_share)
        by_order = served.stack()[pd.MultiIndex.from_arrays([week, route["warehouse"]])].to_numpy()
        via = a["in_stock_rate"] * by_order * (1.0 if stocked is None else stocked.astype(float))
        building, spare = warehouse_costs(case, plan, case.products if products is None else products, monthly_orders)
        result = replay.blend(test, direct_days, via, route, a)
        numbers = replay.summary(test, result, direct_days, via, route, building, spare, monthly_orders)
        use = load / pd.Series(plan["capacity_week"])
        numbers["capacity_use"] = {w: {"average": round(float(use[w].mean()), 4), "highest_week": round(float(use[w].max()), 4)} for w in use}
        return numbers, result

    today_result = replay.blend(test, real_days, 0.0, None, a)
    today = replay.summary(test, today_result, real_days, 0.0, None)
    fast_result = replay.blend(test, fast, 0.0, None, a)
    networks = {"今天（真实）": today, "今天 + 卖家 1 天内交货": replay.summary(test, fast_result, fast, 0.0, None)}

    def per_state(result):
        g = result.groupby(test.to_state.to_numpy())[["days", "in_time", "parcel_freight"]].mean().round(3)
        return {state: list(map(float, row)) for state, row in zip(g.index, g.to_numpy())}

    by_count, by_count_popular = {}, {}
    by_state = {"columns": ["days", "in_time", "parcel_freight"], "0": per_state(today_result)}
    for plan in plans:
        count = str(plan["count"])
        by_count[count], result = run(plan)
        by_count[count]["warehouses"] = plan["warehouses"]
        by_state[count] = per_state(result)
        few, _ = run(plan, popular, products=popular_products)
        by_count_popular[count] = {k: few[k] for k in ("avg_days", "share_in_time", "cost_per_order")}
    plan_numbers, plan_result = run(recommended)
    networks["圣保罗单仓"] = by_count["1"]
    networks["推荐方案（全部商品入仓）"] = plan_numbers
    popular_numbers, popular_result = run(recommended, popular, products=popular_products)
    networks["推荐方案（只有畅销品入仓）"] = popular_numbers
    networks["推荐方案（只有畅销品入仓）+ 其余 1 天内交货"], both_result = run(recommended, popular, fast, popular_products)

    def paired(result, base=today_result):
        extra = lambda key: result[key].to_numpy() - base[key].to_numpy()
        freight = sum(extra(k) for k in ("parcel_freight", "linehaul", "handling"))
        return {"avg_days": replay.paired_interval(week, extra("days")),
                "share_in_time": replay.paired_interval(week, extra("in_time")),
                "transport_and_handling_cost": replay.paired_interval(week, freight)}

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

    # would another choice have been better, knowing the held-out months?
    moved = reroute.ship_from_all(test, case.capitals, case.freight, case.days)
    actual = np.maximum(weekly.mean(axis=0).reindex(case.places).to_numpy(), 0.1)
    later = network.build_problem(test, moved, case.places, actual, a, case.products)
    code = {p: i for i, p in enumerate(case.places)}
    frozen = network.Plan(open=[code[w] for w in recommended["warehouses"]],
                          serve=[code[recommended["serve_by_state"][s]] for s in case.places])
    speed = network.service(later, frozen.serve)
    best = network.solve(later, len(frozen.open), speed - 1e-9)
    hindsight = {
        "question": "知道后 20 周的真实订单以后，同样多的仓、同样快的前提下，最便宜的选法是什么？",
        "warehouses": [case.places[w] for w in best.open],
        "same_cities_as_frozen_plan": sorted(best.open) == sorted(frozen.open),
        "states_served_differently": [case.places[s] for s in range(len(case.places)) if best.serve[s] != frozen.serve[s]],
        "cost_saved_per_order": round(network.running_cost(later, frozen) - network.running_cost(later, best), 4),
    }

    save_json("replay.json", {
        "orders": len(test), "weeks": WEEKS, "all_orders_per_month": round(monthly_orders, 1),
        "today_time_parts": {k: round(float(test[k].mean()), 3) for k in ("pay_days", "prep_days", "transit_days")},
        "handed_over_within_one_day": {"learning": round(float((case.learn.prep_days <= 1).mean()), 4),
                                       "held_out": round(float((test.prep_days <= 1).mean()), 4)},
        "networks": networks,
        "paired_with_today": {"推荐方案（全部商品入仓）": paired(plan_result), "推荐方案（只有畅销品入仓）": paired(popular_result),
                              "推荐方案（只有畅销品入仓）+ 其余 1 天内交货": paired(both_result), "今天 + 卖家 1 天内交货": paired(fast_result)},
        "plan_against_fast_sellers": paired(plan_result, fast_result),
        "by_count": by_count, "by_count_popular_only": by_count_popular, "by_state": by_state,
        "by_region": split("region"), "by_region_and_count": region_table,
        "by_month": split(test.bought_at.dt.strftime("%Y-%m")),
        "popular_coverage": {str(k): round(float(v.mean()), 4) for k, v in coverage.items()},
        "popular_products": len(popular_products), "all_products": len(case.products),
        "hindsight": hindsight,
    })
    for name, row in networks.items():
        print(f"{name}: days {row['avg_days']} p90 {row['p90_days']} in time {row['share_in_time']} promise {row['promise_kept']} cost {row['cost_per_order']} via {row['through_warehouse']}")
    print(paired(plan_result)); print(hindsight)


if __name__ == "__main__":
    main()

"""Step 6: 300 paired futures: normal, demand +30%, a warehouse closed for four weeks, slow transport."""
import time
from concurrent.futures import ProcessPoolExecutor

import duckdb
import numpy as np

from common import load_case
from ecomnet import data, demand, replay, reroute, simulate, stock
from ecomnet.settings import WORK, read_json, save_json
from step3_demand import load_table
from step5_replay import warehouse_costs

FUTURES, WEEKS = 300, 20


def build_networks(case, plans, slower):
    """Per-order values of the held-out orders for today, fast sellers and every number of warehouses."""
    a, test = case.assume, case.test
    direct = dict(direct_cost=test.freight.to_numpy(), direct_km=test.km.to_numpy())
    waiting = (test.pay_days + test.prep_days).to_numpy()
    fast_wait = (test.pay_days + np.minimum(test.prep_days, 1.0)).to_numpy()
    networks = [
        simulate.Network("今天", direct_days=test.total_days.to_numpy(), direct_prep=waiting, **direct),
        simulate.Network("今天 + 卖家 1 天内交货", direct_days=reroute.fast_seller_days(test), direct_prep=fast_wait, **direct),
    ]
    for plan in plans:
        route = replay.routes(test, plan["serve_by_state"], case.capitals, case.freight, case.days, a)
        number = {w: i for i, w in enumerate(plan["warehouses"])}
        shares = [plan["order_share"][w] for w in plan["warehouses"]]
        late = [stock.in_stock_when_late(case.products.units, g, a, slower) for g in shares]
        networks.append(simulate.Network(
            f"{plan['count']} 个仓", direct_days=test.total_days.to_numpy(), direct_prep=waiting, **direct,
            warehouse=np.array([number[w] for w in route["warehouse"]]),
            days=route["days"], km=route["km"],
            cost=route["freight"] + route["linehaul"] + a["handling_per_order"],
            prep=(test.pay_days + a["warehouse_dispatch_days"]).to_numpy(),
            capacity=np.array([plan["capacity_week"][w] for w in plan["warehouses"]]),
            in_stock=np.full(len(shares), a["in_stock_rate"]), in_stock_slow=np.array(late),
            monthly_cost=sum(warehouse_costs(case, plan, case.products, 1.0)),
        ))
    return networks


STRESSES = [
    simulate.Stress("平常"),
    simulate.Stress("需求涨三成", demand=1.3),
    simulate.Stress("最忙的仓停四周（只看停的四周）", closed="busiest", first_week=8, last_week=12),
    simulate.Stress("长途运输变慢", slow=True),
]


def prepare():
    case = load_case()
    con = duckdb.connect(str(WORK / "orders.duckdb"), read_only=True)
    slow = data.query(con, "13_slowdown.sql")
    con.close()
    far = slow[slow.km_from >= 300]
    slower = float((far.times * far.slow_orders).sum() / far.slow_orders.sum())   # also applied to new stock
    networks = build_networks(case, read_json("network.json")["plans"], slower)
    return case, slow, slower, networks


def run_part(futures):
    """Play some of the futures (in a worker process): all networks, then closing each warehouse."""
    case, slow, _, networks = prepare()
    recommended = read_json("plan.json")["recommended"]
    chosen = networks[1 + recommended["count"]]
    closing = [simulate.Stress(city, closed=i, first_week=8, last_week=12) for i, city in enumerate(recommended["warehouses"])]
    common = dict(pool_size=len(case.test), weekly_level=read_json("demand.json")["forecast_total_per_week"],
                  swings=demand.weekly_swings(load_table()),
                  slow_rule=lambda km: simulate.slow_factor(km, slow.km_from, slow.times),
                  service_days=case.assume["service_days"], futures=futures, weeks=WEEKS)
    return (simulate.simulate(networks, STRESSES, **common),
            simulate.simulate([networks[0], chosen], closing, **common))


def main():
    began = time.time()
    half = FUTURES // 2
    with ProcessPoolExecutor(max_workers=2) as pool:
        parts = list(pool.map(run_part, [range(0, half), range(half, FUTURES)]))
    outcome = np.concatenate([p[0] for p in parts])
    closed = np.concatenate([p[1] for p in parts])

    case, slow, slower, networks = prepare()
    recommended = read_json("plan.json")["recommended"]
    count = recommended["count"]
    keys = ["avg_days", "share_in_time", "cost_per_order", "p90_days"]
    table = {}
    for s, stress in enumerate(STRESSES):
        table[stress.name] = {}
        for n, item in enumerate(networks):
            row = {k: simulate.interval(outcome[:, s, n, i]) for i, k in enumerate(keys)}
            if n:
                row["against_today"] = {k: simulate.interval(outcome[:, s, n, i] - outcome[:, s, 0, i])
                                        for i, k in enumerate(keys[:3])}
            if item.warehouse is not None:
                use = outcome[:, s, n, 4]
                row["highest_capacity_use"] = simulate.interval(use)
                row["futures_over_capacity"] = round(float((use > 1).mean()), 4)
            table[stress.name][item.name] = row
    closing = {}
    for i, city in enumerate(recommended["warehouses"]):
        closing[city] = {"avg_days": simulate.interval(closed[:, i, 1, 0]), "share_in_time": simulate.interval(closed[:, i, 1, 1]),
                         "today_avg_days": simulate.interval(closed[:, i, 0, 0])}

    save_json("stress.json", {
        "futures": FUTURES, "weeks": WEEKS, "weekly_level": read_json("demand.json")["forecast_total_per_week"],
        "recommended": f"{count} 个仓",
        "slowdown_by_distance": [{"km_from": int(r.km_from), "times": round(float(r.times), 3), "normal_orders": int(r.normal_orders),
                                  "slow_orders": int(r.slow_orders)} for r in slow.itertuples()],
        "replenishment_slower": round(slower, 3),
        "in_stock_when_replenishment_is_slow": {w: round(float(v), 4) for w, v in
                                                zip(recommended["warehouses"], networks[1 + count].in_stock_slow)},
        "results": table, "closing_each_warehouse": closing,
    })
    for stress in table:
        print(stress)
        for name in ("今天", "今天 + 卖家 1 天内交货", "1 个仓", f"{count} 个仓", "4 个仓"):
            r = table[stress][name]
            print("  ", name, "days", r["avg_days"]["average"], "in time", r["share_in_time"]["average"], "cost",
                  r["cost_per_order"]["average"], "over capacity", r.get("futures_over_capacity"))
    print("seconds", round(time.time() - began, 1))


if __name__ == "__main__":
    main()

"""Step 6: the same 20 weeks with trouble. Step one alone against step one plus warehouses, every time.

  growth   30% more orders: random real orders are repeated within their week; the shelves are planned for 30% more
  closed   the busiest warehouse ships nothing for four weeks; only these four weeks are measured
  slow     transport takes as much longer as in February and March 2018, by distance; new stock is late as well
"""
import time

import numpy as np

from common import Shop, frozen_plans, load_case
from ecomnet import data, replay, reroute
from ecomnet.settings import QUICK, read_json, save_json
from step5_replay import WEEKS, HeldOut

MORE, REPEATS = 0.3, 4 if QUICK else 50
CLOSED_DAYS = 28


def slowdown(case):
    """How many times longer did transport really take, by distance band, and for goods that travel far?"""
    table = data.query(case.world.con, "13_slowdown.sql")
    far = table[table.km_from >= 300]
    return table, float((far.times * far.slow_orders).sum() / far.slow_orders.sum())


def judge(held, step, route, rows, leaves, direct_days, building, stock):
    """Step one against step one plus warehouses for the usable orders in `rows` (an order can count twice)."""
    part, limit = held.test.iloc[rows], held.assume["service_days"]
    result = replay.outcome(part, direct_days[rows], leaves, {k: v[rows] for k, v in route.items()}, held.assume)
    extra = float((result.parcels + result.trucks + result.handling - part.freight.to_numpy()).mean()) + building + stock
    return {"step_one_days": float(direct_days[rows].mean()), "step_one_in_time": float((direct_days[rows] <= limit).mean()),
            "avg_days": float(result.days.mean()), "share_in_time": float((result.days <= limit).mean()), "extra_cost": extra}


def run(held, step, table, slower):
    """All four cases for one plan of the ladder. Every number is an average; growth and closing also get a range."""
    case, test, a, serve = held.case, held.test, held.assume, step["serve_by_state"]
    row_of = np.full(len(held.ids), -1)                       # number in the full order list -> row of the usable orders
    row_of[held.place] = np.arange(len(test))
    route = replay.from_warehouses(test, serve, case.capitals, case.freight, case.days, a)
    shop = Shop(case.world, a, serve, case.share, held.first, held.end)
    building = shop.monthly_building(step["blocks"]) / held.monthly_orders
    everyone = np.arange(len(test))

    # normal weeks
    found, _, value = shop.play(held.states, held.orders)
    stock = shop.monthly_stock(value) / held.monthly_orders
    out = {"平常": [judge(held, step, route, everyone, found[held.place], held.step_one, building, stock)]}

    # growth: 30% more orders of the same kind
    larger, out["需求涨三成"] = Shop(case.world, a, serve, case.share, held.first, held.end, times=1 + MORE), []
    day = np.array([d for d, _ in held.orders])
    for repeat in range(REPEATS):
        rng = np.random.default_rng([20180402, repeat])
        again = np.flatnonzero(rng.random(len(day)) < MORE)
        when = np.r_[day, 7 * (day[again] // 7) + rng.uniform(0, 7, len(again))]
        number = np.r_[np.arange(len(day)), again][np.argsort(when, kind="stable")]
        found, _, value = larger.play(held.states[number], [(t, held.orders[i][1]) for t, i in zip(np.sort(when, kind="stable"), number)])
        usable = row_of[number] >= 0
        out["需求涨三成"].append(judge(held, step, route, row_of[number][usable], found[usable], held.step_one,
                                      building / (1 + MORE), larger.monthly_stock(value) / held.monthly_orders / (1 + MORE)))

    # the busiest warehouse closes: every possible four weeks in turn
    busiest = max(shop.sizes, key=lambda w: step["planned_orders_week"][w])
    out["最忙的仓停四周（只看这四周）"] = []
    for first in range(0, 7 * WEEKS - CLOSED_DAYS + 1, 7):
        found, _, value = shop.play(held.states, held.orders, (busiest, first, first + CLOSED_DAYS))
        inside = (day[held.place] >= first) & (day[held.place] < first + CLOSED_DAYS)
        out["最忙的仓停四周（只看这四周）"].append(judge(held, step, route, everyone[inside], found[held.place][inside], held.step_one,
                                                      building, shop.monthly_stock(value) / held.monthly_orders))

    # slow transport, for parcels and for new stock
    longer = lambda km: replay.slow_factor(km, table.km_from, table.times)
    wait = test.pay_days.to_numpy() + reroute.quick_wait(test, a)
    before = test.pay_days.to_numpy() + reroute.warehouse_wait(test, a)
    slow_route = {**route, "days": before + (route["days"] - before) * longer(np.nan_to_num(route["km"]))}
    late = Shop(case.world, a, serve, case.share, held.first, held.end, slower=slower)
    found, listed, value = late.play(held.states, held.orders)
    out["长途运输变慢"] = [judge(held, step, slow_route, everyone, found[held.place], wait + test.transit_days.to_numpy() * longer(test.km), building, late.monthly_stock(value) / held.monthly_orders)]
    return out, busiest, float(found[listed].mean())


def shorten(cases):
    """Averages over the repeats, and the range of the days saved where there is more than one."""
    out = {}
    for name, rows in cases.items():
        saved = np.array([r["step_one_days"] - r["avg_days"] for r in rows])
        mean = {k: float(np.mean([r[k] for r in rows])) for k in rows[0]}
        out[name] = {"step_one": {"avg_days": round(mean["step_one_days"], 3), "share_in_time": round(mean["step_one_in_time"], 4)},
                     "with_warehouses": {"avg_days": round(mean["avg_days"], 3), "share_in_time": round(mean["share_in_time"], 4)},
                     "days_saved": round(float(saved.mean()), 4), "extra_cost": round(mean["extra_cost"], 4),
                     **({"days_saved_lowest": round(float(saved.min()), 4), "days_saved_highest": round(float(saved.max()), 4)} if len(rows) > 1 else {})}
    return out


def main():
    began, case = time.time(), load_case()
    held, (table, slower) = HeldOut(case), slowdown(case)
    results, busiest, in_stock, plans = {}, {}, {}, frozen_plans()
    for row in read_json("replay.json")["steps"]:
        count = str(row["count"])
        cases, busiest[count], in_stock[count] = run(held, plans[row["name"]], table, slower)
        results[count] = shorten(cases)
    save_json("stress.json", {
        "repeats": REPEATS, "busiest": busiest,
        "slower_by_distance": [{"km_from": int(r.km_from), "times": round(float(r.times), 3)} for r in table.itertuples()],
        "new_stock_slower": round(slower, 3), "in_stock_when_new_stock_is_late": {k: round(v, 4) for k, v in in_stock.items()},
        "results": results,
    })
    for count, cases in results.items():
        for name, r in cases.items():
            print(count, name, r)
    print("seconds", round(time.time() - began, 1))


if __name__ == "__main__":
    main()

"""Step 4: the ladder. At which price of a day is the first, second, third ... warehouse worth opening, where,
and how firm is the answer? Everything here only uses what was known on the decision day."""
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from common import OPENING_WEEKS, Case, Shop, load_case
from ecomnet import formulas, reroute
from ecomnet import network as net
from ecomnet.settings import QUICK, save_json

# the end-to-end test on invented data (QUICK) tries fewer cases
SEARCHED_TO = 12 if QUICK else 60                  # reais per day; the sweeps look no further
REDRAWS, RULE_CASES = (4, 4) if QUICK else (100, 100)
SETS_UP_TO = 3 if QUICK else 5
SWEPT = ("handling_per_unit", "in_stock_rate") if QUICK else None      # None: every assumption
OTHER_DAYS = ("2018-05-07",) if QUICK else ("2017-12-04", "2018-01-01", "2018-02-05", "2018-03-05", "2018-05-07", "2018-06-04", "2018-07-02", "2018-08-06")
THRESHOLDS = (1, 3) if QUICK else (1, 2, 3, 5)


def with_cities(problem, steps):
    """(price, plan, cities) for every step. The cities stand in the order in which they come in; if
    several come in at once, the one with more orders stands first."""
    out, before = [], []
    for price, plan in steps:
        size = {problem.places[w]: share for w, share in net.warehouse_sizes(problem, plan).items()}
        before = [c for c in before if c in size] + sorted(set(size) - set(before), key=lambda c: -size[c])
        out.append((price, plan, before))
    return out


def first_three(problem):
    """The short answer used in all tables: price and cities of the first plan with one, two and three warehouses."""
    return [{"price": round(price, 2), "warehouses": cities} for price, _, cities in with_cities(problem, net.ladder(problem, SEARCHED_TO, 3))]


# ---------- the plan ----------

def describe(problem, steps):
    """The ladder with its exact costs. Every number is an average over all orders and compares with step one."""
    rows, before = [], (0.0, 0.0)
    for price, plan, names in with_cities(problem, steps):
        parts, saved = net.cost_parts(problem, plan), net.days_saved(problem, plan)
        extra, space, load = sum(parts.values()), net.blocks(problem, plan), problem.weekly_orders * problem.through
        rows.append({
            "name": "+".join(names), "count": len(names), "warehouses": names, "worth_it_from_price": round(price, 3),
            "serve_by_state": {s: None if w == net.DIRECT else problem.places[w] for s, w in zip(problem.states, plan.serve)},
            "blocks": {problem.places[w]: round(b, 3) for w, b in space.items()},
            "planned_orders_week": {problem.places[w]: round(float(load[[now == w for now in plan.serve]].sum()), 1) for w in plan.open},
            "extra_cost": round(extra, 4), "extra_cost_parts": {k: round(float(v), 4) for k, v in parts.items()},
            "extra_cost_with_the_straight_line": round(net.extra_cost(problem, plan, exact=False), 4),
            "days_saved": round(saved, 4), "days_saved_per_parcel": round(saved / float(load[[now != net.DIRECT for now in plan.serve]].sum() / problem.weekly_orders.sum()), 3),
            "reais_per_day": round(extra / saved, 3),
            "reais_per_day_last_step": round((extra - before[0]) / (saved - before[1]), 3),
        })
        before = extra, saved
    return rows


def opening_alone(problem):
    """If only one warehouse may be opened: from which price on is each city worth it?"""
    out = []
    for w, place in enumerate(problem.places):
        first = net.ladder(net.only(problem, [w]), SEARCHED_TO, 1)
        if first:
            price, plan = first[0]
            out.append({"city": place, "price": round(price, 2), "states": [s for s, now in zip(problem.states, plan.serve) if now != net.DIRECT]})
    return sorted(out, key=lambda r: r["price"])


def opening_second(problem, first):
    """The first warehouse is given: from which price on is each other city worth opening as well? Returns the plans."""
    out, home = [], problem.places.index(first)
    for w in range(len(problem.places)):
        pair = net.only(problem, sorted({w, home}))
        rows = describe(pair, net.ladder(pair, SEARCHED_TO, 2)) if w != home else []
        if rows and rows[-1]["count"] == 2:
            out.append(rows[-1])
    return sorted(out, key=lambda r: r["worth_it_from_price"])


def trial_of_the_shelves(case, plan):
    """What share of the orders would have found their goods in the 13 weeks before the decision day?"""
    first = case.day - pd.Timedelta(weeks=OPENING_WEEKS)
    _, states, orders = case.world.order_list(first.date(), case.day.date())
    found, listed, _ = Shop(case.world, case.assume, plan["serve_by_state"], case.share, first, case.day).play(states, orders)
    return {"weeks": OPENING_WEEKS, "orders_on_the_list": int(listed.sum()), "in_stock": round(float(found[listed].mean()), 4)}


# ---------- is the programme right, and is it needed? ----------

def check_solver(problem, highest):
    """At every whole price: the solver against every set of cities, and against the simple greedy rule.
    Prices at which the best plan has more warehouses than the largest set are not compared."""
    gaps, same, prices = [], 0, range(int(highest) + 1)
    for price in prices:
        best = net.solve(problem, price)
        lowest, tried = net.try_all_sets(problem, price, SETS_UP_TO)
        if len(best.open) <= SETS_UP_TO:
            gaps.append(abs(net.net_cost(problem, best, price) - lowest))
        same += net.greedy(problem, price).open == best.open
    return {"prices": len(prices), "prices_compared": len(gaps), "largest_set": SETS_UP_TO, "sets_tried": tried, "largest_gap": round(max(gaps), 9), "greedy_same_cities": int(same)}


def compare_rules(case, seed=5):
    """The greedy rule against the integer programme under random assumptions and random prices."""
    rng, ranges = np.random.default_rng(seed), case.world.config["assumptions"]
    drawn = ("site_fee_month", "block_rent_month", "shared_truck_tonne_km", "block_orders_week")
    log = lambda low, high: float(np.exp(rng.uniform(np.log(low), np.log(high))))
    tables = {days: case.tables({**case.assume, "warehouse_dispatch_days": days}) for days in (0.5, 0.75, 1.0, 1.25, 1.5)}
    gaps, sizes, same = [], [], 0
    while len(gaps) < RULE_CASES:
        problem = case.problem(tables[float(rng.choice(list(tables)))], **{k: log(ranges[k]["low"], ranges[k]["high"]) for k in drawn})
        price = rng.uniform(5, SEARCHED_TO)
        best = net.solve(problem, price)
        if best.open:                                       # cases in which nothing is opened are no test
            simple = net.greedy(problem, price)
            same += simple.open == best.open
            sizes.append(len(best.open))
            gaps.append(net.net_cost(problem, simple, price) - net.net_cost(problem, best, price))
    return {"cases": len(gaps), "most_warehouses": max(sizes), "same_cities": int(same), "largest_loss": round(float(max(gaps)), 6)}


# ---------- how firm is the ladder? ----------

def other_thresholds(case):
    return [{"min_units": units, "products": len(case.world.list_of(case.day.date(), {**case.assume, "popular_min_units": units})[0]),
             "steps": first_three(case.problem(popular_min_units=units))} for units in THRESHOLDS]


def other_days(case):
    out = []
    for day in OTHER_DAYS:
        other = Case(case.world, day)
        out.append({"day": day, "learning_orders": len(other.learn), "steps": first_three(other.problem())})
    return out


def one_at_a_time(case):
    """Move one assumption to its low or high end and plan again. The first row is the base case."""
    out = [{"assumption": "基准值", "key": "base", "value": None, "unit": "", "steps": first_three(case.problem())}]
    for key, item in case.world.config["assumptions"].items():
        for end in ("low", "high"):
            if key == "popular_min_units" or item[end] == item["base"] or (SWEPT and key not in SWEPT):
                continue
            out.append({"assumption": item["name"], "key": key, "value": item[end], "unit": item["unit"], "steps": first_three(case.problem(**{key: item[end]}))})
    return out


def redraw_weeks(case, part):
    """Would other learning weeks have led to other cities? Draw the learning weeks again (with
    repetition), fit both formulas again, and plan again. Two halves, one for each worker process."""
    learn, stocked = case.learn, case.world.stocked(case.learn, case.assume["popular_min_units"])
    weeks, week = np.unique(learn.bought_at.dt.to_period("W-SUN").dt.start_time, return_inverse=True)
    out = []
    for draw in range(part, REDRAWS, 2):
        rng = np.random.default_rng([20180402, draw])
        weight = np.bincount(rng.integers(0, len(weeks), len(weeks)), minlength=len(weeks))[week].astype(float)
        if set(learn.to_state[weight > 0]) != set(case.places):         # a small state has no order in these weeks
            continue
        moved = reroute.ship_from_all(learn, case.capitals, formulas.fit_freight(learn, weight), formulas.fit_days(learn, weight))
        out.append(first_three(case.problem(net.averages(learn, stocked, moved, case.places, case.assume, weight))))
    return out


def count_cities(draws):
    """How often is each city the first, and how often is each group the first three?"""
    names = lambda steps, n: next(("+".join(sorted(s["warehouses"])) for s in steps if len(s["warehouses"]) == n), "–")
    prices = [steps[0]["price"] for steps in draws]
    count = lambda n: {k: int(v) for k, v in pd.Series([names(steps, n) for steps in draws]).value_counts().items()}
    low, high = np.quantile(prices, [0.025, 0.975])
    return {"draws": len(draws), "first_price": {"low": round(float(low), 2), "high": round(float(high), 2)}, **{f"cities_{n}": count(n) for n in (1, 2, 3)}}


JOBS = {"redraw_1": lambda case: redraw_weeks(case, 0), "redraw_2": lambda case: redraw_weeks(case, 1), "one_at_a_time": one_at_a_time,
        "other_days": other_days, "thresholds": other_thresholds, "rules": compare_rules}


def job(name):
    """Runs in a worker process, which loads its own copy of the data."""
    began = time.time()
    result = JOBS[name](load_case())
    print(f"  {name}: {time.time() - began:.1f} s", flush=True)
    return result


def main():
    case = load_case()
    limits, problem = case.world.config["price_of_speed"], case.problem()
    if QUICK:
        done = {name: job(name) for name in JOBS}
    else:
        with ProcessPoolExecutor(max_workers=2) as pool:
            done = dict(zip(JOBS, pool.map(job, JOBS)))

    steps = describe(problem, net.ladder(problem, limits["highest"], limits["largest"]))
    first = steps[0]["warehouses"][0]
    trial = trial_of_the_shelves(case, steps[-1])
    done["one_at_a_time"].append({"assumption": "真正有货的比例（备货不变，用决策日前 13 周的订单试放）", "key": "trial", "value": trial["in_stock"], "unit": "比例",
                                  "steps": first_three(case.problem(leaves=trial["in_stock"]))})
    step_one = pd.Series(reroute.quick_seller_days(case.learn, case.assume)).groupby(case.learn.to_state).mean()[case.places]
    error = case.goods(case.assume)[1][2]
    base = {"day": str(case.day.date()), "learning_orders": len(case.learn), "steps": done["one_at_a_time"][0]["steps"]}

    second = opening_second(problem, first)
    ladder = {step["name"] for step in steps}
    save_json("plan.json", {
        "note": "决策日定死的方案，后面只检验，不再改动。ladder 是价格从低到高时依次出现的方案；other_second_cities 是第二个仓的另外两个候选，也拿去检验。"
                "费用和天数都和第一步比，是全国所有订单的平均。",
        "decision_day": str(case.day.date()), "ladder": steps, "other_second_cities": [row for row in second[:3] if row["name"] not in ladder],
    })
    save_json("network.json", {
        "learning_orders": len(case.learn), "step_one_days_in_the_learning_months": round(float(problem.share @ step_one.to_numpy()), 3),
        "monthly_orders_forecast": round(problem.monthly_orders, 1),
        "goods_line_largest_error": round(error, 4),
        "all_prices": [{"price": round(price, 3), "warehouses": names, "states": sum(w != net.DIRECT for w in plan.serve)}
                       for price, plan, names in with_cities(problem, net.turning_points(problem, limits["highest"]))],
        "opening_alone": opening_alone(problem)[:5],
        "opening_second": [{"city": next(c for c in row["warehouses"] if c != first), "price": round(row["worth_it_from_price"], 2)} for row in second[:5]],
        "solver_check": check_solver(problem, limits["highest"]), "greedy_under_random_assumptions": done["rules"],
        "trial_of_the_shelves": trial,
        "thresholds": done["thresholds"], "decision_days": sorted([base, *done["other_days"]], key=lambda r: r["day"]),
        "one_at_a_time": done["one_at_a_time"],
        "redrawn_weeks": {"learning_weeks": int(case.learn.bought_at.dt.to_period("W-SUN").nunique()), **count_cities(done["redraw_1"] + done["redraw_2"])},
    })
    for step in steps:
        print(step["warehouses"], "from", step["worth_it_from_price"], "extra", step["extra_cost"], "days", step["days_saved"])


if __name__ == "__main__":
    main()

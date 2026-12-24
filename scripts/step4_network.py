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
REDRAWS, MIXES = (4, 4) if QUICK else (100, 100)
SETS_UP_TO = 3 if QUICK else 5
SWEPT = ("handling_per_unit", "in_stock_rate") if QUICK else None      # None: every assumption
OTHER_DAYS = ("2018-05-07",) if QUICK else ("2017-12-04", "2018-01-01", "2018-02-05", "2018-03-05", "2018-05-07", "2018-06-04", "2018-07-02", "2018-08-06")
THRESHOLDS = (5, 3) if QUICK else (20, 10, 5, 3, 1)                    # from a short to a long list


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
    return [{"price": price, "warehouses": cities} for price, _, cities in with_cities(problem, net.ladder(problem, SEARCHED_TO, 3))]


# ---------- the plan ----------

def describe(problem, steps):
    """The ladder with its exact costs. Every number is an average over all orders and compares with step one."""
    rows, before = [], (0.0, 0.0)
    for price, plan, names in with_cities(problem, steps):
        parts, saved, orders = net.cost_parts(problem, plan), net.days_saved(problem, plan), net.planned_orders(problem, plan)
        extra = sum(parts.values())
        rows.append({
            "name": "+".join(names), "count": len(names), "warehouses": names, "worth_it_from_price": price,
            "serve_by_state": {s: None if w == net.DIRECT else problem.places[w] for s, w in zip(problem.states, plan.serve)},
            "planned_orders_week": {problem.places[w]: n for w, n in orders.items()},
            "extra_cost": extra, "extra_cost_parts": parts, "extra_cost_with_the_straight_line": net.extra_cost(problem, plan, exact=False),
            "days_saved": saved, "days_saved_per_parcel": saved * problem.weekly_orders.sum() / sum(orders.values()),
            "reais_per_day": extra / saved, "reais_per_day_last_step": (extra - before[0]) / (saved - before[1]),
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
            out.append({"city": place, "price": price, "states": [s for s, now in zip(problem.states, plan.serve) if now != net.DIRECT]})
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


def longer_lists(case, first):
    """The first warehouse with a short list, and with longer and longer ones: what does every extra day cost?"""
    out, before = [], (0.0, 0.0)
    for units in THRESHOLDS:
        problem = case.problem(popular_min_units=units)
        plan = net.Plan(tuple(problem.places.index(w) if w else net.DIRECT for w in (first["serve_by_state"][s] for s in problem.states)))
        extra, saved = net.extra_cost(problem, plan), net.days_saved(problem, plan)
        out.append({"min_units": units, "reais_per_day": extra / saved, "reais_per_day_last_step": (extra - before[0]) / (saved - before[1])})
        before = extra, saved
    return out


def trial_of_the_shelves(case, plan):
    """What share of the orders would have found their goods in the 13 weeks before the decision day?"""
    first = case.day - pd.Timedelta(weeks=OPENING_WEEKS)
    _, states, orders = case.world.order_list(first.date(), case.day.date())
    found, listed, _ = Shop(case.world, case.assume, plan["serve_by_state"], case.share, first, case.day).play(states, orders)
    return {"weeks": OPENING_WEEKS, "orders_on_the_list": int(listed.sum()), "in_stock": found[listed].mean()}


# ---------- is the programme right, and is it needed? ----------

def check_solver(problem):
    """At every whole price from 0 on: the solver against every set of cities, and against the simple greedy
    rule. Stops when the best plan has more warehouses than the largest set that is tried."""
    gaps, same, price = [], 0, 0
    while len((best := net.solve(problem, price)).open) <= SETS_UP_TO and price <= SEARCHED_TO:
        lowest, tried = net.try_all_sets(problem, price, SETS_UP_TO)
        gaps.append(abs(net.net_cost(problem, best, price) - lowest))
        same += net.greedy(problem, price).open == best.open
        price += 1
    return {"prices": len(gaps), "largest_set": SETS_UP_TO, "sets_tried": tried, "largest_gap": max(gaps), "greedy_same_cities": int(same)}


def draw_assumptions(rng, ranges):
    """Every assumption at the same time, anywhere between its low and its high end. Lists with every product that was
    sold once are left out, because planning with 8,000 products takes too long."""
    between = lambda key: float(rng.uniform(ranges[key]["low"], ranges[key]["high"]))
    inside = lambda key, values: [v for v in values if ranges[key]["low"] <= v <= ranges[key]["high"]]
    out = {key: between(key) for key in ("fee_per_parcel", "monthly_fee", "handling_per_unit", "shared_truck_tonne_km", "holding_rate_year")}
    choices = {"warehouse_dispatch_days": (0.5, 1.0, 1.5, 2.0), "pickup_days_per_week": (5, 7), "in_stock_rate": (0.9, 0.95, 0.99), "replenish_weeks": (1.0, 2.0, 4.0), "popular_min_units": (3, 5, 10, 20)}
    return {**out, **{key: rng.choice(inside(key, values)).item() for key, values in choices.items()}}


def random_mixes(case, part):
    """All assumptions changed at the same time: which city comes first? And does the greedy rule find the same
    cities as the programme at a random price? Two halves, one for each worker process."""
    out = []
    for draw in range(part, MIXES, 2):
        rng = np.random.default_rng([5, draw])
        problem = case.problem(**draw_assumptions(rng, case.world.config["assumptions"]))
        (first, _, cities), = with_cities(problem, net.ladder(problem, 10 * SEARCHED_TO, 1))
        price = first * rng.uniform(1, 4)
        best, simple = net.solve(problem, price), net.greedy(problem, price)
        out.append({"first": cities[0], "price": first, "warehouses": len(best.open), "same_cities": simple.open == best.open,
                    "loss": net.net_cost(problem, simple, price) - net.net_cost(problem, best, price)})
    return out


def count_mixes(rows):
    low, high = np.quantile([r["price"] for r in rows], [0.025, 0.975])
    return {"cases": len(rows), "first_cities": {k: int(v) for k, v in pd.Series([r["first"] for r in rows]).value_counts().items()}, "first_price": {"low": low, "high": high},
            "greedy_same_cities": sum(r["same_cities"] for r in rows), "greedy_largest_loss": max(r["loss"] for r in rows), "most_warehouses": max(r["warehouses"] for r in rows)}


# ---------- how firm is the ladder? ----------

def other_thresholds(case):
    return [{"min_units": units, "steps": first_three(case.problem(popular_min_units=units))} for units in THRESHOLDS]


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
    learn, stocked = case.learn, case.world.stocked(case.learn, case.assume)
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
    """How often is each city the first, and how often is each group the first two or three?"""
    names = lambda steps, n: next(("+".join(sorted(s["warehouses"])) for s in steps if len(s["warehouses"]) == n), "–")
    prices = [steps[0]["price"] for steps in draws]
    count = lambda n: {k: int(v) for k, v in pd.Series([names(steps, n) for steps in draws]).value_counts().items()}
    low, high = np.quantile(prices, [0.025, 0.975])
    return {"draws": len(draws), "first_price": {"low": low, "high": high}, **{f"cities_{n}": count(n) for n in (1, 2, 3)}}


JOBS = {"redraw_1": lambda case: redraw_weeks(case, 0), "redraw_2": lambda case: redraw_weeks(case, 1), "mixes_1": lambda case: random_mixes(case, 0),
        "mixes_2": lambda case: random_mixes(case, 1), "other_days": other_days, "one_at_a_time": one_at_a_time, "thresholds": other_thresholds}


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
    error = case.goods(case.assume)[1][2]
    base = {"day": str(case.day.date()), "learning_orders": len(case.learn), "steps": done["one_at_a_time"][0]["steps"]}

    second = opening_second(problem, first)
    ladder = {step["name"] for step in steps}
    save_json("plan.json", {
        "note": "决策日定死的方案，后面只检验，不再改动。ladder 是价格从低到高时依次出现的方案；other_second_cities 是第二个仓的其他候选，也拿去检验。"
                "费用和天数都和第一步比，是全国所有订单的平均。",
        "decision_day": str(case.day.date()), "ladder": steps, "other_second_cities": [row for row in second[:4] if row["name"] not in ladder],
    })
    save_json("network.json", {
        "learning_orders": len(case.learn), "step_one_days_in_the_learning_months": problem.share @ case.tables(case.assume)["direct_days"],
        "monthly_orders_forecast": problem.monthly_orders, "goods_line_largest_error": error,
        "all_prices": [{"price": price, "warehouses": names, "states": sum(w != net.DIRECT for w in plan.serve)}
                       for price, plan, names in with_cities(problem, net.turning_points(problem, limits["highest"]))],
        "opening_alone": opening_alone(problem)[:5],
        "opening_second": [{"city": next(c for c in row["warehouses"] if c != first), "price": row["worth_it_from_price"]} for row in second[:5]],
        "longer_lists": longer_lists(case, steps[0]),
        "solver_check": check_solver(problem), "random_mixes": count_mixes(done["mixes_1"] + done["mixes_2"]),
        "trial_of_the_shelves": trial,
        "thresholds": done["thresholds"], "decision_days": sorted([base, *done["other_days"]], key=lambda r: r["day"]),
        "one_at_a_time": done["one_at_a_time"],
        "redrawn_weeks": {"learning_weeks": int(case.learn.bought_at.dt.to_period("W-SUN").nunique()), **count_cities(done["redraw_1"] + done["redraw_2"])},
    })
    for step in steps:
        print(step["warehouses"], *(f"{name} {step[key]:.4f}" for name, key in (("from", "worth_it_from_price"), ("extra", "extra_cost"), ("days", "days_saved"))))


if __name__ == "__main__":
    main()

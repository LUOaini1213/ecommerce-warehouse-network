"""Step 4: choose the warehouses, compare with simple rules, and sweep every assumption."""
import itertools
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

import numpy as np

from common import load_case
from ecomnet import formulas, reroute
from ecomnet import network as net
from ecomnet.settings import QUICK, save_json

# the end-to-end test on invented data (QUICK) tries fewer cases
LARGEST = 4 if QUICK else 8
SWEPT = ("handling_per_order", "in_stock_rate") if QUICK else None        # None: every assumption
VOLUMES = (1, 10) if QUICK else (1, 1.3, 2, 3, 5, 7, 10, 15, 20, 30, 40, 60, 80, 100)
RULE_CASES, REDRAWS = (3, 3) if QUICK else (100, 200)
GRID = ((6000,), (3.3,), (1, 10)) if QUICK else ((1000, 6000, 60000), (0.6, 3.3, 6.6), (1, 3, 10, 30))
# how fast a warehouse hands over: days to prepare the parcel, days per week the carrier comes
HAND_OVER = ((1.0, 7), (1.0, 5)) if QUICK else ((0.5, 5), (1.0, 7), (1.0, 5), (1.25, 5), (1.5, 5), (2.0, 5))


def names(problem, plan):
    return [problem.places[w] for w in plan.open] if plan else None


def short(problem, plan):
    if plan is None:
        return {"warehouses": None}
    return {"warehouses": names(problem, plan), "count": len(plan.open),
            "cost_per_order": round(net.total_cost(problem, plan), 3),
            "share_in_time": round(net.service(problem, plan.serve), 4)}


def today_average(problem, key):
    """Today's freight, days, share in time or distance, weighted by the forecast like every plan."""
    return float((problem.share * problem.detail["today"][key]).sum())


def speed_target(case):
    """The target is fixed once: a multiple of today's share in the learning months."""
    return case.assume["service_multiple"] * today_average(case.problem(with_stock=False), "within")


def today_numbers(case, problem):
    """Today's network and the no-building option (sellers hand over by the next working day)."""
    quick = reroute.quick_seller_days(case.learn, case.assume)
    code = {s: i for i, s in enumerate(problem.places)}
    weight = problem.share[case.learn.to_state.map(code).to_numpy()]
    weight = weight / case.learn.groupby("to_state").to_state.transform("size").to_numpy()
    same = {"cost_per_order": round(today_average(problem, "freight"), 3), "avg_km": round(today_average(problem, "km"), 1)}
    return {
        "today": {**same, "avg_days": round(today_average(problem, "days"), 3),
                  "share_in_time": round(today_average(problem, "within"), 4)},
        "sellers_hand_over_next_working_day": {
            **same, "avg_days": round(float((weight * quick).sum()), 3),
            "share_in_time": round(float((weight * (quick <= case.assume["service_days"])).sum()), 4)},
    }


def check_small_cases(cases=6 if QUICK else 60, seed=11):
    """The solver against trying every assignment, on small random problems."""
    rng = np.random.default_rng(seed)
    same = infeasible = 0
    worst = 0.0
    for _ in range(cases):
        states, places = 5, 4
        problem = net.Problem(
            states=list(range(states)), places=list(range(places)), weekly_orders=rng.uniform(10, 100, states),
            order_cost=rng.uniform(10, 40, (states, places)), within=rng.uniform(0.1, 0.9, (states, places)),
            site_fee=rng.uniform(50, 3000), block_rent=rng.uniform(50, 2000), block_orders=rng.uniform(60, 250),
            headroom=1.0)
        target = rng.uniform(0.4, 0.75)
        count = int(rng.integers(1, 4)) if rng.random() < 0.5 else None
        solver, truth = net.solve(problem, count, target), net.brute_force(problem, count, target)
        if truth is None or solver is None:
            infeasible += truth is None and solver is None
            same += truth is None and solver is None
            continue
        gap = abs(net.running_cost(problem, solver) - net.running_cost(problem, truth))
        worst = max(worst, gap)
        same += gap < 1e-6
    return {"cases": cases, "same_answer": int(same), "of_which_no_plan_possible": int(infeasible),
            "largest_cost_gap": round(worst, 9)}


def check_full_case(problem, largest=2 if QUICK else 4):
    """With plenty of space and no speed target, trying every set of cities gives the true best."""
    free = net.Problem(**{**problem.__dict__, "block_orders": 1e9})
    table = problem.share[:, None] * problem.order_cost
    out = []
    for count in range(1, largest + 1):
        sets = np.array(list(itertools.combinations(range(len(problem.places)), count)))
        cost = np.zeros(len(sets))
        for s in range(len(problem.states)):
            cost += table[s][sets].min(axis=1)
        truth = float(cost.min()) + count * (problem.site_fee + problem.block_rent) / problem.monthly_orders
        solver = net.running_cost(free, net.solve(free, count))
        out.append({"count": count, "sets_tried": len(sets), "gap": round(abs(solver - truth), 9)})
    return out


def compare_rules(case, target, runs=RULE_CASES, seed=5):
    """Greedy rule and local search against the integer programme under random assumptions.

    Stock and half-empty trucks are left out here, so the integer programme gives the true minimum.
    """
    rng = np.random.default_rng(seed)
    ranges = case.config["assumptions"]
    log = lambda low, high: float(np.exp(rng.uniform(np.log(low), np.log(high))))
    drawn = ("site_fee_month", "block_rent_month", "shared_truck_tonne_km", "block_orders_week")
    today = target / case.assume["service_multiple"]
    out, multiples = {"greedy": [], "local_search": []}, []
    same_sites = missed = 0
    while len(out["greedy"]) + missed < runs:
        problem = case.problem(
            volume=log(1, 20), with_stock=False, warehouse_dispatch_days=float(rng.choice((0.5, 0.75, 1.0, 1.25, 1.5))),
            **{key: log(ranges[key]["low"], ranges[key]["high"]) for key in drawn})
        problem.lanes = None
        aim = today * rng.uniform(1.4, 2.3)
        best = net.solve(problem, None, aim)
        if best is None:
            continue
        exact = net.running_cost(problem, best)
        first = net.greedy(problem, aim)
        if first is None:
            missed += 1
            continue
        second = net.local_search(problem, first, aim)
        same_sites += set(first.open) == set(best.open)
        multiples.append(aim / today_average(problem, "within"))
        out["greedy"].append(net.running_cost(problem, first) / exact - 1)
        out["local_search"].append(net.running_cost(problem, second) / exact - 1)
    summary = {"cases_solved": len(out["greedy"]), "greedy_found_no_plan": missed, "greedy_same_cities": int(same_sites),
               "targets_as_multiples_of_today": [round(min(multiples), 2), round(max(multiples), 2)]}
    for key, gaps in out.items():
        gaps = np.array(gaps)
        summary[key] = {"same_cost": int((gaps < 1e-5).sum()), "average_gap": round(float(gaps.mean()), 5),
                        "largest_gap": round(float(gaps.max()), 5)}
    return summary


# ---------- how firm is the choice of cities? ----------

def fastest_sets(problem, target, largest):
    """Every set of 1, 2, 3 ... cities with its fastest assignment: how many reach the target?"""
    out = []
    for count in range(1, largest + 1):
        sets = np.array(list(itertools.combinations(range(len(problem.places)), count)))
        speed = (problem.share[:, None] * problem.within[:, sets].max(axis=2)).sum(axis=0)
        order = np.argsort(-speed)[:2]
        first, second = ({"cities": [problem.places[w] for w in sets[i]], "share_in_time": round(float(speed[i]), 4)} for i in order)
        out.append({"count": count, "sets_tried": len(sets), "sets_that_reach_the_target": int((speed >= target).sum()),
                    "fastest": first, "second_fastest": second})
    return out


def redraw_weeks(case, target, draws=REDRAWS, seed=20180402):
    """Would other learning weeks have led to other cities?

    Draw the learning weeks again (with repetition), fit the days formula again, and look for the
    fastest set of 1, 2 and 3 cities. Speed is written as a multiple of today's share in time.
    """
    learn, places, a = case.learn, case.places, case.assume
    row = learn.to_state.map({s: i for i, s in enumerate(places)}).to_numpy()
    weeks, week = np.unique(learn.bought_at.dt.to_period("W-SUN").dt.start_time, return_inverse=True)
    share = case.weekly / case.weekly.sum()
    before = learn.pay_days.to_numpy() + reroute.warehouse_wait(learn, a)
    in_time_today = (learn.total_days <= a["service_days"]).to_numpy().astype(float)
    sets = {n: np.array(list(itertools.combinations(range(len(places)), n))) for n in (1, 2, 3)}
    chosen = net.best_plan(case.problem(), target, LARGEST)
    found = {n: [] for n in sets}
    recommended = []
    rng = np.random.default_rng(seed)
    for _ in range(draws):
        weight = np.bincount(rng.integers(0, len(weeks), len(weeks)), minlength=len(weeks))[week].astype(float)
        count = np.bincount(row, weights=weight, minlength=len(places))
        if (count == 0).any():                              # a small state has no order in these weeks
            continue
        average = lambda values: np.bincount(row, weights=weight * values, minlength=len(places)) / count
        days = formulas.fit_days(learn, weight)
        luck = learn.transit_days.to_numpy() / days.shape(learn.km, learn.same_state)
        today = average(in_time_today)
        within = np.column_stack([
            average(before + luck * days.shape(case.moved["km"][:, w], row == w) <= a["service_days"]) for w in range(len(places))])
        within = a["in_stock_rate"] * within + (1 - a["in_stock_rate"]) * today[:, None]
        multiple = lambda s: (share[:, None] * within[:, s].max(axis=2)).sum(axis=0) / (share @ today)
        for n, s in sets.items():
            speed = multiple(s)
            found[n].append((float(speed.max()), "+".join(places[w] for w in s[speed.argmax()])))
        recommended.append(float(multiple(np.array([chosen.open]))[0]))

    def spread(values):
        low, high = np.quantile(values, [0.025, 0.975])
        return {"average": round(float(np.mean(values)), 3), "low": round(float(low), 3), "high": round(float(high), 3),
                "share_that_reaches_the_target": round(float(np.mean(np.array(values) >= a["service_multiple"])), 4)}
    return {
        "draws": len(recommended), "learning_weeks": len(weeks), "target_multiple": a["service_multiple"],
        "recommended": {"cities": names(case.problem(with_stock=False), chosen), **spread(recommended)},
        "fastest_by_count": {str(n): {**spread([v for v, _ in rows]),
                                      "how_often": {c: sum(name == c for _, name in rows) for c in sorted({name for _, name in rows})}}
                             for n, rows in found.items()},
    }


def swap_one_city(problem, plan, target, keep):
    """How much dearer the plan gets if one city is replaced (all other cities fixed)."""
    out = []
    best = net.total_cost(problem, plan)
    for w in plan.open:
        if problem.places[w] == keep:
            continue
        others = [v for v in plan.open if v != w]
        for new in range(len(problem.places)):
            if new in plan.open:
                continue
            other = net.assign_states(problem, others + [new], None)
            if other is None or len(other.open) != len(plan.open):
                continue
            out.append({"instead_of": problem.places[w], "city": problem.places[new],
                        "extra_cost": round(net.total_cost(problem, other) - best, 3),
                        "share_in_time": round(net.service(problem, other.serve), 4),
                        "meets_target": net.service(problem, other.serve) >= target})
    return sorted(out, key=lambda r: r["extra_cost"])


def borderline_states(problem, plan, target):
    """Which states could just as well be served by another open warehouse?

    For every state: how the full cost changes, per order of that state, if it moves to its best
    other warehouse. `keeps_target` is true if the network stays fast enough when this state moves
    together with all states above it in the list that are marked true. A state that has a warehouse
    of its own is left out, because moving it would close that warehouse.
    """
    full, out = net.total_cost(problem, plan), []
    for s, now in enumerate(plan.serve):
        moves = [(net.total_cost(problem, net.move_state(plan, s, w)) - full, w) for w in plan.open if w != now]
        if not moves or plan.serve.count(now) == 1:
            continue
        extra, w = min(moves)
        out.append({"state": problem.states[s], "now": problem.places[now], "other": problem.places[w],
                    "order_share": round(float(problem.share[s]), 4),
                    "extra_cost_per_order": round(float(extra / problem.share[s]), 3),
                    "change_in_time_share": round(float(problem.within[s, w] - problem.within[s, now]), 4)})
    out.sort(key=lambda r: abs(r["extra_cost_per_order"]))
    together = plan
    for r in out:
        tried = net.move_state(together, problem.states.index(r["state"]), problem.places.index(r["other"]))
        r["keeps_target"] = net.service(problem, tried.serve) >= target
        together = tried if r["keeps_target"] else together
    return out


def stock_check(problem, plan):
    """The cheapest whole-unit stock against a stricter promise and against the square-root rule."""
    month = problem.holding_rate / 12.0 / problem.monthly_orders
    single = problem.shelves.value(problem.volume) * month
    sizes = net.warehouse_sizes(problem, plan)
    strict = sum(problem.shelves.exact_value(s, problem.shelves.equal_levels(s)) for s in sizes) * month
    kept = {w: round(float((problem.shelves.cheapest_levels(s) > 0).mean()), 4) for w, s in zip(names(problem, plan), sizes)}
    return {"share_of_products_kept": kept, "one_warehouse": round(single, 3), "plan": round(net.stock_cost(problem, plan), 3),
            "times_one_warehouse": round(net.stock_cost(problem, plan) / single, 3),
            "times_by_the_square_root_rule": round(float(np.sqrt(sizes / sizes.sum()).sum()), 3),
            "plan_if_every_product_reaches_the_rate": round(strict, 3)}


# ---------- sweeps ----------

def volume_table(case, target, largest=2 * LARGEST):
    """From which volume does another warehouse, or the whole network, pay for itself?

    The best plans of every volume in the table form a pool; the exact volume at which one group of
    plans becomes cheaper than another is then found by halving (network.first_volume).
    """
    today = today_average(case.problem(with_stock=False), "freight")
    chosen = net.best_plan(case.problem(), target, LARGEST)
    rows, pool = [], {}
    for volume in VOLUMES:
        problem = case.problem(volume=volume)
        tried = net.tried_plans(problem, None, largest)
        pool.update({tuple(plan.serve): plan for _, plan in tried})
        cheapest = min(tried, key=lambda t: t[0])[1]
        fast_enough = net.service(problem, cheapest.serve) >= target
        rows.append({
            "volume": volume, "monthly_orders": round(problem.monthly_orders), "today_cost": round(today, 3),
            "cheapest": short(problem, cheapest),
            "cheapest_that_meets_target": short(problem, cheapest if fast_enough else net.best_plan(problem, target, largest)),
            "recommended_cost": round(net.total_cost(problem, chosen), 3),
        })

    @lru_cache(maxsize=None)
    def cheapest_by_count(volume):
        problem, out = case.problem(volume=volume), {}
        for plan in pool.values():
            count = len(plan.open)
            out[count] = min(out.get(count, np.inf), net.total_cost(problem, plan))
        return out

    orders = lambda volume: None if volume is None else round(case.problem(volume=volume, with_stock=False).monthly_orders)
    counts = sorted({len(plan.open) for plan in pool.values()})
    pays = {n: orders(v) for n, v in net.volumes_at_which_more_pay(lambda count, v: cheapest_by_count(v)[count], counts).items()}
    even = net.first_volume(lambda v: min(cheapest_by_count(v).values()) - today)
    winner = None if even is None else min(pool.values(), key=lambda plan: net.total_cost(case.problem(volume=even), plan))
    base = case.problem()
    return {
        "rows": rows,
        "orders_per_month_from_which_this_many_warehouses_or_more_are_cheapest": pays,
        "orders_per_month_when_some_network_costs_no_more_than_today": orders(even),
        "warehouses_of_that_network": None if winner is None else len(winner.open),
        "recommended_plan": {"lowest_possible_cost": round(net.lowest_possible_cost(base, chosen), 3), "today_cost": round(today, 3)},
    }


def one_at_a_time(case, target):
    """Move one assumption to its low or high end and plan again. The first row is the base case."""
    out = [{"assumption": "基准值", "key": "base", "value": None, "unit": "", **short(case.problem(), net.best_plan(case.problem(), target, LARGEST))}]
    for key, item in case.config["assumptions"].items():
        for end in ("low", "high"):
            if key == "popular_min_units" or item[end] == item["base"] or (SWEPT and key not in SWEPT):
                continue
            problem = case.problem(**{key: item[end]})
            out.append({"assumption": item["name"], "key": key, "value": item[end], "unit": item["unit"],
                        **short(problem, net.best_plan(problem, target, LARGEST))})
    return out


def hand_over_table(case, target):
    """The one assumption that decides how many warehouses are needed: how fast parcels leave."""
    out = []
    for ready, pickup in HAND_OVER:
        problem = case.problem(warehouse_dispatch_days=ready, pickup_days_per_week=pickup)
        wait = reroute.wait_for_carrier(case.learn, ready, pickup).mean()
        out.append({"ready_days": ready, "pickup_days_per_week": pickup, "average_wait_days": round(float(wait), 2),
                    **short(problem, net.best_plan(problem, target, LARGEST))})
    return out


def wide_grid(case, target):
    """Site fee x price of a shared truck x volume, all far from the base values."""
    rows = []
    for fee, shared, volume in itertools.product(*GRID):
        problem = case.problem(volume=volume, site_fee_month=fee, shared_truck_tonne_km=shared)
        plan = net.best_plan(problem, target, LARGEST)
        rows.append({"site_fee": fee, "shared_truck_tonne_km": shared, "volume": volume, **short(problem, plan),
                     "dearer_than_today": net.total_cost(problem, plan) > today_average(problem, "freight")})
    share = lambda test: round(sum(test(r) for r in rows) / len(rows), 4)
    cities = sorted({w for r in rows for w in r["warehouses"]})
    return {
        "cases": len(rows),
        "share_with_city": {c: share(lambda r: c in r["warehouses"]) for c in cities},
        "share_dearer_than_today": share(lambda r: r["dearer_than_today"]),
        "sample_volume_cases": sum(r["volume"] == 1 for r in rows),
        "sample_volume_cases_dearer_than_today": sum(r["volume"] == 1 and r["dearer_than_today"] for r in rows),
        "rows": rows,
    }


HEAVY = {"volume": volume_table, "rules": compare_rules, "redraw": redraw_weeks, "wide_grid": wide_grid,
         "one_at_a_time": one_at_a_time, "hand_over": hand_over_table}


def heavy(name, case=None):
    """Runs in a worker process, so it loads its own copy of the data."""
    case = case or load_case()
    began = time.time()
    result = HEAVY[name](case, speed_target(case))
    print(f"  {name}: {time.time() - began:.1f} s", flush=True)
    return result


def main():
    began = time.time()
    case = load_case()
    if QUICK:
        sweeps = {name: heavy(name, case) for name in HEAVY}
    else:
        pool = ProcessPoolExecutor(max_workers=2)
        waiting = {name: pool.submit(heavy, name) for name in HEAVY}
    problem = case.problem()
    base, target = today_numbers(case, problem), speed_target(case)

    plans = []
    for count in range(1, LARGEST + 1):
        plan, reached = net.solve_or_fastest(problem, count, target)
        plans.append({**net.describe(problem, plan), "meets_target": reached,
                      "serve_by_state": {s: problem.places[w] for s, w in zip(problem.states, plan.serve)}})
    chosen = net.best_plan(problem, target, LARGEST)
    single = net.assign_states(problem, [problem.places.index("SP")])
    greedy = net.greedy(problem, target)
    # what the integer programme loses because stock and truck loads are added afterwards
    searched = net.local_search(problem, chosen, target)
    print("base plans", round(time.time() - began, 1), "s", names(problem, chosen))

    region = {s["state"]: s["region"] for s in case.states}
    rows = np.arange(len(problem.states))
    by_region = []
    for name in ("东南部", "南部", "中西部", "东北部", "北部"):
        mask = np.array([region[s] == name for s in problem.states])
        weight = problem.share[mask] / problem.share[mask].sum()
        pick = lambda table: float((weight * table[rows, chosen.serve][mask]).sum())
        now = lambda key: float((weight * problem.detail["today"][key][mask]).sum())
        by_region.append({"region": name, "order_share": round(float(problem.share[mask].sum()), 4),
                          "today_days": round(now("days"), 2), "plan_days": round(pick(problem.detail["days"]), 2),
                          "today_freight": round(now("freight"), 2), "plan_freight": round(pick(problem.detail["freight"]), 2),
                          "today_in_time": round(now("within"), 4), "plan_in_time": round(pick(problem.within), 4)})

    levels = sorted({target, 0.45} if QUICK else {0.35, 0.38, 0.41, 0.45, 0.50, 0.55, target})
    targets = [{"target": round(t, 4), "is_ours": t == target, **short(problem, net.best_plan(problem, t, LARGEST))} for t in levels]
    print("own part", round(time.time() - began, 1), "s")
    if not QUICK:
        sweeps = {name: job.result() for name, job in waiting.items()}
        pool.shutdown()

    where = {c["state"]: c for c in case.capitals}
    apart = lambda a, b: float(reroute.distance_km(where[a]["lat"], where[a]["lng"], where[b]["lat"], where[b]["lng"]))
    save_json("network.json", {
        "km_sao_paulo_to_rio": round(apart("SP", "RJ"), 1), "km_sao_paulo_to_belo_horizonte": round(apart("SP", "MG"), 1),
        "target_share_in_time": round(target, 4), "service_days": case.assume["service_days"],
        "monthly_orders_in_sample": round(problem.monthly_orders, 1), **base, "plans": plans,
        "methods": {
            "圣保罗单仓": net.describe(problem, single), "贪心法": short(problem, greedy), "整数规划": short(problem, chosen),
            "局部搜索（完整费用）": {**short(problem, searched),
                                     "saving_found": round(net.total_cost(problem, chosen) - net.total_cost(problem, searched), 4)},
        },
        "by_region": by_region,
        "swap_one_city": swap_one_city(problem, chosen, target, "SP"),
        "fastest_sets": fastest_sets(problem, target, len(chosen.open)),
        "redraw_learning_weeks": sweeps["redraw"],
        "borderline_states": borderline_states(problem, chosen, target),
        "stock_check": stock_check(problem, chosen),
        "targets": targets, "hand_over": sweeps["hand_over"],
        "volume": sweeps["volume"], "one_at_a_time": sweeps["one_at_a_time"], "wide_grid": sweeps["wide_grid"],
        "small_case_check": check_small_cases(), "full_case_check": check_full_case(problem),
        "rules_against_integer_programme": sweeps["rules"],
    })
    save_json("plan.json", {
        "note": "决策日定死的方案，后面的检验和压力测试都用它，不再改动。",
        "decision_day": case.config["periods"]["decision_day"],
        "recommended": {**net.describe(problem, chosen),
                        "serve_by_state": {s: problem.places[w] for s, w in zip(problem.states, chosen.serve)}},
        "by_count": {str(p["count"]): p["serve_by_state"] for p in plans},
    })
    print("done", round(time.time() - began, 1), "s")


if __name__ == "__main__":
    main()

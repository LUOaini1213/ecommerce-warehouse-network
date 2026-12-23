"""Which warehouses to open and which states each one serves.

Costs are per order and per month in reais. `Problem` holds everything the solvers need:
for every state (row) and possible warehouse (column) the cost and speed of serving one order.
"""
from dataclasses import dataclass, field
from itertools import product

import highspy
import numpy as np

from . import stock
from .reroute import linehaul_cost, warehouse_days

WEEKS_PER_MONTH = 52.0 / 12.0
SMALL = 1e-9


@dataclass
class Problem:
    states: list              # customer states (rows); the candidate warehouses use the same codes
    places: list              # candidate warehouses (columns)
    weekly_orders: np.ndarray # forecast orders per week and state
    order_cost: np.ndarray    # state x warehouse: freight + line-haul + handling, incl. out-of-stock orders
    within: np.ndarray        # state x warehouse: share delivered within the promised days
    site_fee: float           # per warehouse and month, whatever its size
    block_rent: float         # per block of space and month
    block_orders: float       # most orders one block can handle in a week
    headroom: float           # planned orders are multiplied by this before renting space
    stock_single: float = 0.0 # monthly cost of spare stock with one national warehouse
    detail: dict = field(default_factory=dict)

    @property
    def share(self):
        return self.weekly_orders / self.weekly_orders.sum()

    @property
    def monthly_orders(self):
        return self.weekly_orders.sum() * WEEKS_PER_MONTH


@dataclass
class Plan:
    open: list      # column numbers of the open warehouses
    serve: list     # for every state, the column number of its warehouse


def build_problem(orders, moved, places, weekly_orders, assume, products, volume=1.0):
    """Average the re-routed orders (see reroute.ship_from_all) per state and warehouse.

    `volume` multiplies the number of orders; the rented space grows with it.
    """
    code = {s: i for i, s in enumerate(places)}
    row = orders.to_state.map(code).to_numpy()
    count = np.bincount(row, minlength=len(places)).astype(float)
    if (count == 0).any():
        raise ValueError("no past orders for: " + ", ".join(places[i] for i in np.flatnonzero(count == 0)))

    def per_state(values):
        values = np.asarray(values, dtype=float)
        if values.ndim == 1:
            return np.bincount(row, weights=values, minlength=len(places)) / count
        return np.column_stack([per_state(values[:, w]) for w in range(values.shape[1])])

    keep = assume["in_stock_rate"]
    in_time = lambda days: days <= assume["service_days"]
    today = {
        "freight": per_state(orders.freight),
        "days": per_state(orders.total_days),
        "within": per_state(in_time(orders.total_days.to_numpy())),
        "km": per_state(orders.km),
    }
    days = warehouse_days(orders, moved["transit"], assume)
    tables = {"freight": per_state(moved["freight"]), "days": per_state(days),
              "within": per_state(in_time(days)), "km": per_state(moved["km"])}
    linehaul = keep * per_state(linehaul_cost(orders, moved["seller_km"], assume))
    handling = keep * assume["handling_per_order"]
    # orders that find the shelf empty are still sent by the seller, as today
    mix = {k: keep * tables[k] + (1 - keep) * today[k][:, None] for k in tables}
    single = stock.one_warehouse_value(products.units, products.price, assume, volume)
    return Problem(
        states=list(places), places=list(places),
        weekly_orders=np.asarray(weekly_orders, dtype=float) * volume,
        order_cost=mix["freight"] + linehaul + handling, within=mix["within"],
        site_fee=assume["site_fee_month"], block_rent=assume["block_rent_month"],
        block_orders=assume["block_orders_week"], headroom=assume["capacity_headroom"],
        stock_single=stock.cost_per_month(single, [1.0], assume),
        detail={"today": today, "freight": mix["freight"], "linehaul": linehaul, "handling": handling,
                "days": mix["days"], "km": mix["km"]},
    )


# ---------- numbers of one plan ----------

def warehouse_load(problem, serve):
    return np.bincount(serve, weights=problem.weekly_orders, minlength=len(problem.places))


def space_needed(problem, plan):
    """Blocks of space per warehouse: at least one, more in proportion to the planned orders."""
    wanted = warehouse_load(problem, plan.serve) * problem.headroom / problem.block_orders
    space = np.zeros(len(problem.places))
    space[plan.open] = np.maximum(1.0, wanted[plan.open])
    return space


def service(problem, serve):
    rows = np.arange(len(problem.states))
    return float((problem.share * problem.within[rows, serve]).sum())


def building_cost(problem, plan):
    month = len(plan.open) * problem.site_fee + space_needed(problem, plan).sum() * problem.block_rent
    return float(month / problem.monthly_orders)


def running_cost(problem, plan):
    """Cost per order without the spare stock: this is what the integer programme minimises."""
    rows = np.arange(len(problem.states))
    variable = float((problem.share * problem.order_cost[rows, plan.serve]).sum())
    return variable + building_cost(problem, plan)


def stock_cost(problem, plan):
    load = warehouse_load(problem, plan.serve)
    return problem.stock_single * stock.network_factor(load) / problem.monthly_orders


def total_cost(problem, plan):
    return running_cost(problem, plan) + stock_cost(problem, plan)


def describe(problem, plan):
    """Everything worth reporting about one plan, per order."""
    rows = np.arange(len(problem.states))
    average = lambda table: float((problem.share * table[rows, plan.serve]).sum())
    load = warehouse_load(problem, plan.serve)
    space = space_needed(problem, plan)
    parts = {
        "parcel_freight": average(problem.detail["freight"]),
        "linehaul": average(problem.detail["linehaul"]),
        "handling": problem.detail["handling"],
        "building": building_cost(problem, plan),
        "safety_stock": stock_cost(problem, plan),
    }
    return {
        "count": len(plan.open),
        "warehouses": [problem.places[w] for w in plan.open],
        "serves": {problem.places[w]: [problem.states[s] for s in rows if plan.serve[s] == w] for w in plan.open},
        "order_share": {problem.places[w]: round(float(load[w] / load.sum()), 4) for w in plan.open},
        "capacity_week": {problem.places[w]: round(float(space[w] * problem.block_orders), 1) for w in plan.open},
        "capacity_use": {problem.places[w]: round(float(load[w] / (space[w] * problem.block_orders)), 4) for w in plan.open},
        "cost_parts": {k: round(v, 3) for k, v in parts.items()},
        "cost_per_order": round(sum(parts.values()), 3),
        "avg_days": round(average(problem.detail["days"]), 3),
        "share_in_time": round(service(problem, plan.serve), 4),
        "avg_km": round(average(problem.detail["km"]), 1),
    }


# ---------- the integer programme ----------

def solve(problem, count=None, target=None, fastest=False):
    """Choose warehouses, rent space, and give every state exactly one warehouse (HiGHS solver).

    count    open exactly this many warehouses
    target   smallest allowed share of orders delivered in time
    fastest  maximise that share instead of minimising the cost
    Returns a Plan, or None if no plan can meet the conditions.
    """
    share, orders = problem.share, problem.monthly_orders
    S, W = range(len(problem.states)), range(len(problem.places))
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("threads", 1)
    h.setOptionValue("mip_rel_gap", 1e-6)

    price = 0.0 if fastest else 1.0
    value = -problem.within if fastest else problem.order_cost
    opened = [h.addBinary(obj=price * problem.site_fee / orders) for _ in W]
    space = [h.addVariable(lb=0, obj=price * problem.block_rent / orders) for _ in W]
    serves = [[h.addBinary(obj=float(share[s] * value[s, w])) for w in W] for s in S]

    for s in S:
        h.addConstr(sum(serves[s]) == 1)                        # every state has one warehouse
    for w in W:
        for s in S:
            h.addConstr(serves[s][w] <= opened[w])              # only open warehouses can serve
        h.addConstr(sum(serves[s][w] for s in S) >= opened[w])  # an open warehouse serves someone
        h.addConstr(space[w] >= opened[w])                      # at least one block of space
        load = sum(float(problem.weekly_orders[s] * problem.headroom) * serves[s][w] for s in S)
        h.addConstr(load <= problem.block_orders * space[w])    # enough space for the planned orders
    if target is not None:                                      # speed
        h.addConstr(sum(float(share[s] * problem.within[s, w]) * serves[s][w] for s in S for w in W) >= target)
    if count is not None:
        h.addConstr(sum(opened) == count)

    h.minimize()
    if h.getModelStatus() != highspy.HighsModelStatus.kOptimal:
        return None
    x = np.array(h.getSolution().col_value)
    serve = x[2 * len(W):].reshape(len(S), len(W)).argmax(axis=1)
    return Plan(open=[int(w) for w in W if x[w] > 0.5], serve=[int(w) for w in serve])


def best_plan(problem, target=None, largest=8):
    """Try 1, 2, 3 ... warehouses, add the stock cost, keep the cheapest total.

    Stops once two more warehouses in a row have made things dearer.
    """
    best, best_cost, worse = None, np.inf, 0
    for count in range(1, largest + 1):
        plan = solve(problem, count, target)
        if plan is None:
            continue
        cost = total_cost(problem, plan)
        if cost < best_cost - SMALL:
            best, best_cost, worse = plan, cost, 0
        else:
            worse += 1
            if worse == 2:
                break
    return best


# ---------- simple rules to compare with ----------

def assign_states(problem, opened, target=None):
    """Give each state its cheapest open warehouse; if that is too slow, buy speed where it is cheapest."""
    opened = sorted(opened)
    cost, within, share = problem.order_cost, problem.within, problem.share
    serve = np.array([min(opened, key=lambda w: cost[s, w]) for s in range(len(problem.states))])
    while target is not None and service(problem, serve) < target - SMALL:
        moves = []
        for s, now in enumerate(serve):
            for w in opened:
                faster = within[s, w] - within[s, now]
                if share[s] * faster > SMALL:
                    moves.append(((cost[s, w] - cost[s, now]) / faster, s, w))
        if not moves:
            return None
        _, s, w = min(moves)
        serve[s] = w
    return Plan(open=sorted({int(w) for w in serve}), serve=[int(w) for w in serve])


def greedy(problem, target=None, largest=8):
    """Add one warehouse at a time.

    While the network is too slow, add the city that helps speed most (or the cheapest one that
    reaches the target). After that, go on only as long as the total cost falls.
    """
    opened, plan = [], None
    while len(opened) < largest:
        ready, slow = [], []
        for w in range(len(problem.places)):
            if w in opened:
                continue
            candidate = assign_states(problem, opened + [w], target)
            if candidate is not None:
                ready.append((total_cost(problem, candidate), w, candidate))
            else:
                loose = assign_states(problem, opened + [w])
                slow.append((-service(problem, loose.serve), w))
        if plan is None and not ready:
            opened.append(min(slow)[1])
            continue
        if not ready:
            break
        cost, w, candidate = min(ready, key=lambda r: r[:2])
        if plan is not None and cost >= total_cost(problem, plan) - SMALL:
            break
        opened, plan = opened + [w], candidate
    return plan


def local_search(problem, start, target=None):
    """Keep opening, closing or swapping one warehouse as long as the total cost falls."""
    plan = start
    while True:
        now = set(plan.open)
        others = [w for w in range(len(problem.places)) if w not in now]
        tries = [now | {w} for w in others] + [now - {v} for v in now if len(now) > 1]
        tries += [(now - {v}) | {w} for v in now for w in others]
        found = [p for p in (assign_states(problem, t, target) for t in tries) if p is not None]
        if not found:
            return plan
        better = min(found, key=lambda p: total_cost(problem, p))
        if total_cost(problem, better) >= total_cost(problem, plan) - SMALL:
            return plan
        plan = better


def brute_force(problem, count=None, target=None):
    """Try every possible assignment. Only for small cases, to check the solver."""
    best, best_cost = None, np.inf
    for serve in product(range(len(problem.places)), repeat=len(problem.states)):
        used = sorted(set(serve))
        if count is not None and len(used) != count:
            continue
        if target is not None and service(problem, np.array(serve)) < target - SMALL:
            continue
        plan = Plan(open=used, serve=list(serve))
        cost = running_cost(problem, plan)
        if cost < best_cost:
            best, best_cost = plan, cost
    return best

"""Which warehouses to open and which states each one serves.

Costs are per order and per month in reais. `Problem` holds everything the solvers need:
for every state (row) and possible warehouse (column) the cost and speed of serving one order.

Two costs depend on the whole plan, not on one state alone: how full the trucks to every warehouse
are, and how much stock every warehouse keeps. They do not fit into a linear programme. The solver
therefore works with one average truck price and without stock. Afterwards both are computed for the
plan it found, and plans with 1, 2, 3 ... warehouses are compared on the full cost.
"""
from dataclasses import dataclass, field
from itertools import product

import highspy
import numpy as np

from . import stock
from .reroute import truck_price, warehouse_days

WEEKS_PER_MONTH = 52.0 / 12.0
SMALL = 1e-9


@dataclass
class Lanes:
    """Transport from the sellers to the warehouses, per order. Every lane sends its goods once a week."""
    tonnes: np.ndarray        # customer state x seller state
    tonne_km: np.ndarray      # customer state x seller state x warehouse
    assume: dict

    def per_week(self, serve, weekly_orders):
        """Reais per week, with the trucks as full as this assignment fills them."""
        serve, total = np.asarray(serve), 0.0
        for w in np.unique(serve):
            orders = np.where(serve == w, weekly_orders, 0.0)
            total += float((orders @ self.tonne_km[:, :, w]) @ truck_price(orders @ self.tonnes, self.assume))
        return total

    def average_price(self, weekly_orders):
        """Reais per tonne-km if one warehouse, in the state that sends most goods, served everybody."""
        home = int((weekly_orders @ self.tonnes).argmax())
        week = self.per_week(np.full(len(weekly_orders), home), weekly_orders)
        return week / float(weekly_orders @ self.tonne_km[:, :, home].sum(axis=1))


@dataclass
class Problem:
    states: list              # customer states (rows); the candidate warehouses use the same codes
    places: list              # candidate warehouses (columns)
    weekly_orders: np.ndarray # forecast orders per week and state
    order_cost: np.ndarray    # state x warehouse: freight + handling + trucks at the average price
    within: np.ndarray        # state x warehouse: share delivered within the promised days
    site_fee: float           # per warehouse and month, whatever its size
    block_rent: float         # per block of space and month
    block_orders: float       # most orders one block can handle in a week
    headroom: float           # planned orders are multiplied by this before renting space
    lanes: Lanes = None       # None: order_cost already holds the final transport cost
    shelves: stock.Shelves = None  # None: leave the stock out
    holding_rate: float = 0.0 # yearly cost of stock as a share of its value
    volume: float = 1.0       # times the orders of the sample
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


def average_tables(orders, moved, places, assume):
    """Average the re-routed orders (see reroute.ship_from_all) per customer state and warehouse.

    Of the assumptions, only those about time matter here: when a parcel leaves the warehouse and
    how many days count as in time.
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

    def per_lane(values):
        lane = row * len(places) + orders.from_state.map(code).to_numpy()
        return np.bincount(lane, weights=values, minlength=len(places) ** 2).reshape(len(places), -1) / count[:, None]

    in_time = lambda days: days <= assume["service_days"]
    days = warehouse_days(orders, moved["transit"], assume)
    tonnes = orders.kg.to_numpy() / 1000.0
    return {
        "today": {"freight": per_state(orders.freight), "days": per_state(orders.total_days),
                  "within": per_state(in_time(orders.total_days.to_numpy())), "km": per_state(orders.km)},
        "freight": per_state(moved["freight"]), "days": per_state(days),
        "within": per_state(in_time(days)), "km": per_state(moved["km"]),
        "tonnes": per_lane(tonnes),
        "tonne_km": np.stack([per_lane(tonnes * moved["seller_km"][:, w]) for w in range(len(places))], axis=2),
    }


def build_problem(tables, places, weekly_orders, assume, shelves=None, volume=1.0):
    """Combine the averages with the assumptions about money, stock and volume."""
    keep, today = assume["in_stock_rate"], tables["today"]
    weekly = np.asarray(weekly_orders, dtype=float) * volume
    # orders that find the shelf empty are still sent by the seller, as today
    mix = {k: keep * tables[k] + (1 - keep) * today[k][:, None] for k in ("freight", "days", "within", "km")}
    lanes = Lanes(keep * tables["tonnes"], keep * tables["tonne_km"], assume)
    linehaul = lanes.average_price(weekly) * lanes.tonne_km.sum(axis=1)
    handling = keep * assume["handling_per_order"]
    return Problem(
        states=list(places), places=list(places), weekly_orders=weekly,
        order_cost=mix["freight"] + linehaul + handling, within=mix["within"],
        site_fee=assume["site_fee_month"], block_rent=assume["block_rent_month"],
        block_orders=assume["block_orders_week"], headroom=assume["capacity_headroom"],
        lanes=lanes, shelves=shelves, holding_rate=assume["holding_rate_year"], volume=volume,
        detail={"today": today, "freight": mix["freight"], "linehaul": linehaul, "handling": handling,
                "days": mix["days"], "km": mix["km"]},
    )


# ---------- numbers of one plan ----------

def warehouse_load(problem, serve):
    return np.bincount(serve, weights=problem.weekly_orders, minlength=len(problem.places))


def average(problem, plan, table):
    """Average of a state x warehouse table over all orders of a plan."""
    return float((problem.share * table[np.arange(len(problem.states)), plan.serve]).sum())


def service(problem, serve):
    return average(problem, Plan([], serve), problem.within)


def space_needed(problem, plan):
    """Blocks of space per warehouse: at least one, more in proportion to the planned orders."""
    wanted = warehouse_load(problem, plan.serve) * problem.headroom / problem.block_orders
    space = np.zeros(len(problem.places))
    space[plan.open] = np.maximum(1.0, wanted[plan.open])
    return space


def building_month(problem, plan):
    return len(plan.open) * problem.site_fee + float(space_needed(problem, plan).sum()) * problem.block_rent


def building_cost(problem, plan):
    return building_month(problem, plan) / problem.monthly_orders


def running_cost(problem, plan):
    """Cost per order as the integer programme sees it: trucks at one average price, no stock."""
    return average(problem, plan, problem.order_cost) + building_cost(problem, plan)


def linehaul_cost(problem, plan):
    """Trucks from the sellers to the warehouses per order, as full as this plan fills them."""
    return problem.lanes.per_week(plan.serve, problem.weekly_orders) / float(problem.weekly_orders.sum())


def warehouse_sizes(problem, plan):
    """Size of every open warehouse; 1.0 is the national demand of the sample."""
    load = warehouse_load(problem, plan.serve)
    return problem.volume * load[plan.open] / load.sum()


def stock_month(problem, plan):
    return sum(problem.shelves.value(size) for size in warehouse_sizes(problem, plan)) * problem.holding_rate / 12.0


def stock_cost(problem, plan):
    return stock_month(problem, plan) / problem.monthly_orders


def total_cost(problem, plan):
    """The full cost per order: the solver's cost with the trucks corrected and the stock added."""
    cost = running_cost(problem, plan)
    if problem.lanes is not None:
        cost += linehaul_cost(problem, plan) - average(problem, plan, problem.detail["linehaul"])
    if problem.shelves is not None:
        cost += stock_cost(problem, plan)
    return cost


def lowest_possible_cost(problem, plan):
    """What the cost per order approaches if the volume grows without end: every truck and every
    building is full, and the monthly fee and the stock are spread over so many orders that they vanish."""
    trucks = average(problem, plan, problem.lanes.tonne_km.sum(axis=1)) * float(truck_price(np.inf, problem.lanes.assume))
    rent = problem.headroom / problem.block_orders * problem.block_rent / WEEKS_PER_MONTH
    return average(problem, plan, problem.detail["freight"]) + problem.detail["handling"] + trucks + rent


def describe(problem, plan):
    """Everything worth reporting about one plan, per order."""
    load = warehouse_load(problem, plan.serve)
    space = space_needed(problem, plan)
    parts = {
        "parcel_freight": average(problem, plan, problem.detail["freight"]),
        "linehaul": linehaul_cost(problem, plan),
        "handling": problem.detail["handling"],
        "building": building_cost(problem, plan),
        "stock": stock_cost(problem, plan),
    }
    return {
        "count": len(plan.open),
        "warehouses": [problem.places[w] for w in plan.open],
        "serves": {problem.places[w]: [s for s, now in zip(problem.states, plan.serve) if now == w] for w in plan.open},
        "order_share": {problem.places[w]: round(float(load[w] / load.sum()), 4) for w in plan.open},
        "capacity_week": {problem.places[w]: round(float(space[w] * problem.block_orders), 1) for w in plan.open},
        "capacity_use": {problem.places[w]: round(float(load[w] / (space[w] * problem.block_orders)), 4) for w in plan.open},
        "cost_parts": {k: round(v, 3) for k, v in parts.items()},
        "cost_per_order": round(sum(parts.values()), 3),
        "avg_days": round(average(problem, plan, problem.detail["days"]), 3),
        "share_in_time": round(service(problem, plan.serve), 4),
        "avg_km": round(average(problem, plan, problem.detail["km"]), 1),
    }


def frozen_plan(places, serve_by_state):
    """A plan read back from a results file."""
    serve = [places.index(serve_by_state[s]) for s in places]
    return Plan(open=sorted(set(serve)), serve=serve)


def first_volume(gap, low=1.0, high=200.0):
    """Smallest volume at which gap(volume) is no longer positive, or None if it always is.

    Walk upwards in small steps until the gap closes, then halve the last step again and again.
    """
    below = None
    for volume in np.geomspace(low, high, 80):
        if gap(volume) <= 0:
            break
        below = volume
    else:
        return None
    if below is None:
        return low
    above = volume
    for _ in range(30):
        middle = (below * above) ** 0.5
        below, above = (middle, above) if gap(middle) > 0 else (below, middle)
    return float(above)


def volumes_at_which_more_pay(cost, counts, up_to=5):
    """{n: smallest volume at which n or more warehouses are cheaper than fewer than n}.

    `cost(count, volume)` is the cost per order of the cheapest plan with exactly that many
    warehouses. "n or more", because a third warehouse can pay before a second one alone does.
    """
    lowest = lambda some, volume: min(cost(k, volume) for k in some)
    out = {}
    for n in range(2, up_to + 1):
        more, fewer = [k for k in counts if k >= n], [k for k in counts if k < n]
        if more and fewer:
            out[str(n)] = first_volume(lambda v: lowest(more, v) - lowest(fewer, v))
    return out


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


def solve_or_fastest(problem, count, target):
    """The cheapest plan with `count` warehouses that meets the target, and True. If so few warehouses
    are never fast enough: the fastest plan, the cheapest one if several are equally fast, and False."""
    plan = solve(problem, count, target)
    if plan is not None:
        return plan, True
    speed = service(problem, solve(problem, count, fastest=True).serve)
    return solve(problem, count, speed - 1e-6), False


def tried_plans(problem, target=None, largest=8):
    """The solver's plan with 1, 2, 3 ... warehouses and its full cost, as (cost, plan).

    Stops once two more warehouses in a row have made things dearer.
    """
    out, lowest, worse = [], np.inf, 0
    for count in range(1, largest + 1):
        plan = solve(problem, count, target)
        if plan is None:
            continue
        cost = total_cost(problem, plan)
        out.append((cost, plan))
        lowest, worse = (cost, 0) if cost < lowest - SMALL else (lowest, worse + 1)
        if worse == 2:
            break
    return out


def best_plan(problem, target=None, largest=8):
    """The plan with the lowest full cost, or None if the target is out of reach."""
    tried = tried_plans(problem, target, largest)
    return min(tried, key=lambda t: t[0])[1] if tried else None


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


def move_state(plan, s, w):
    """The same plan, but state number `s` is served by warehouse `w`."""
    serve = list(plan.serve)
    serve[s] = w
    return Plan(open=sorted(set(serve)), serve=serve)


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
    """Keep opening, closing or swapping one warehouse, or moving one state to another warehouse,
    as long as the total cost falls."""
    plan = start
    while True:
        now = set(plan.open)
        others = [w for w in range(len(problem.places)) if w not in now]
        tries = [now | {w} for w in others] + [now - {v} for v in now if len(now) > 1]
        tries += [(now - {v}) | {w} for v in now for w in others]
        found = [p for p in (assign_states(problem, t, target) for t in tries) if p is not None]
        moved = [move_state(plan, s, w) for s, here in enumerate(plan.serve) for w in now if w != here]
        found += [p for p in moved if target is None or service(problem, p.serve) >= target - SMALL]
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

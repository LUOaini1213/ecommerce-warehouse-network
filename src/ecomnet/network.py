"""Which warehouses to open, and which states use them.

The starting point is step one: every seller hands over by the next working day and ships directly.
Each state either stays like that or uses one open warehouse. Compared with shipping directly, a
warehouse costs something extra and saves some days. Both are averages over all orders of the country.

The planner puts a price on speed: the reais that the business would pay to have every order arrive
one day earlier. It looks for the plan with the lowest

    extra cost per order  -  price of a day x days saved per order

At a price of 0 nothing is opened. As the price rises, the first, second, third ... warehouse
becomes worth its money. This series of plans is called the ladder.

Parcels, trucks, handling and buildings fit into an integer programme as they are. The goods do not,
because their cost is a curve: the money tied up on the shelves, and the new products that have to be
moved in every month because the list of popular goods changes. Inside the programme this is a straight
line: a fixed part for every warehouse and a part that grows with its orders. Afterwards every plan is
priced with the curve.
"""
from dataclasses import dataclass, field, replace
from itertools import combinations
from typing import Callable

import highspy
import numpy as np

from .reroute import quick_seller_days, warehouse_days

WEEKS_PER_MONTH = 52.0 / 12.0
DIRECT = -1                    # this state uses no warehouse
SMALL = 1e-9


@dataclass
class Problem:
    states: list               # customer states (rows)
    places: list               # possible warehouses (columns)
    weekly_orders: np.ndarray  # forecast orders per week and state
    through: np.ndarray        # per state: share of its orders that leave from its warehouse, if it uses one
    days_saved: np.ndarray     # state x place, per order of the state
    parts: dict                # parcels, trucks, handling: state x place, extra reais per order of the state
    site_fee: float            # per warehouse and month, whatever its size
    block_rent: float          # per block of space and month
    block_orders: float        # most orders that one block can handle in a week
    headroom: float            # planned orders are multiplied by this before renting space
    goods_fixed: np.ndarray = 0.0    # the straight line per place, reais per month: for every warehouse ...
    goods_growing: np.ndarray = 0.0  # ... and more if it served the whole country
    goods_curve: Callable = field(default=None, repr=False)     # size of a warehouse -> exact reais per month and place

    def __post_init__(self):
        self.goods_fixed, self.goods_growing = (np.broadcast_to(np.asarray(v, dtype=float), len(self.places)) for v in (self.goods_fixed, self.goods_growing))

    @property
    def share(self):
        return self.weekly_orders / self.weekly_orders.sum()

    @property
    def monthly_orders(self):
        return self.weekly_orders.sum() * WEEKS_PER_MONTH

    def goods_month(self, w, size, exact=True):
        """Reais per month for the goods of warehouse `w`."""
        if exact and self.goods_curve is not None:
            return float(self.goods_curve(size)[w])
        return float(self.goods_fixed[w] + self.goods_growing[w] * size)


@dataclass(frozen=True)
class Plan:
    serve: tuple               # for every state the column of its warehouse, or DIRECT

    @property
    def open(self):
        return sorted(set(self.serve) - {DIRECT})


def averages(orders, stocked, moved, places, assume, weight=None):
    """What changes for an average order of every state (rows) if the state uses a warehouse (columns)?

    orders   past orders; moved: the same orders sent from every warehouse (reroute.ship_from_all)
    stocked  per order: a warehouse would stock all its goods
    weight   per order: how often it counts (used to redraw the learning weeks)
    Only stocked orders can leave from a warehouse, and only the planned share of them finds its goods
    on the shelf. All other orders ship directly and change nothing.
    """
    code = {s: i for i, s in enumerate(places)}
    row = orders.to_state.map(code).to_numpy()
    weight = np.ones(len(orders)) if weight is None else weight
    count = np.bincount(row, weights=weight, minlength=len(places))
    if (count == 0).any():
        raise ValueError("no past orders for: " + ", ".join(places[i] for i in np.flatnonzero(count == 0)))
    per_state = lambda values: np.bincount(row, weights=weight * values, minlength=len(places)) / count
    table = lambda values: np.column_stack([per_state(values[:, w]) for w in range(len(places))])

    leaves = assume["in_stock_rate"] * np.asarray(stocked, dtype=float)
    units = np.outer(leaves * orders["items"].to_numpy(), np.ones(len(places)))
    direct = quick_seller_days(orders, assume)
    house = warehouse_days(orders, moved["transit"], assume)
    tonnes = orders.kg.to_numpy() / 1000.0
    return {
        "through": per_state(leaves), "direct_days": per_state(direct),
        "days_saved": table(leaves[:, None] * (direct[:, None] - house)),
        "parcels": table(leaves[:, None] * (moved["freight"] - orders.freight.to_numpy()[:, None])),
        "tonne_km": table((leaves * tonnes)[:, None] * moved["seller_km"]), "units": table(units),
    }


def build_problem(tables, places, weekly_orders, assume, goods_curve, goods_line):
    """Combine the averages with the assumptions about money. `goods_line`: fixed and growing part per place."""
    return Problem(
        states=list(places), places=list(places), weekly_orders=np.asarray(weekly_orders, dtype=float),
        through=tables["through"], days_saved=tables["days_saved"],
        parts={"parcels": tables["parcels"], "trucks": tables["tonne_km"] * assume["shared_truck_tonne_km"],
               "handling": tables["units"] * assume["handling_per_unit"]},
        site_fee=assume["site_fee_month"], block_rent=assume["block_rent_month"],
        block_orders=assume["block_orders_week"], headroom=assume["capacity_headroom"],
        goods_fixed=goods_line[0], goods_growing=goods_line[1], goods_curve=goods_curve)


# ---------- numbers of one plan, always compared with step one and per order of the whole country ----------

def average(problem, plan, table):
    """Average of a state x place table over all orders. States that ship directly count as 0."""
    serve = np.array(plan.serve)
    users = np.flatnonzero(serve != DIRECT)
    return float((problem.share[users] * table[users, serve[users]]).sum())


def days_saved(problem, plan):
    return average(problem, plan, problem.days_saved)


def warehouse_sizes(problem, plan):
    """Share of the country's orders that come from the states of every open warehouse."""
    share, serve = problem.share, np.array(plan.serve)
    return {w: float(share[serve == w].sum()) for w in plan.open}


def blocks(problem, plan):
    """Space per open warehouse: at least one block, more in proportion to its planned orders."""
    load, serve = problem.weekly_orders * problem.through * problem.headroom / problem.block_orders, np.array(plan.serve)
    return {w: max(1.0, float(load[serve == w].sum())) for w in plan.open}


def building_month(problem, plan):
    return sum(problem.site_fee + space * problem.block_rent for space in blocks(problem, plan).values())


def cost_parts(problem, plan, exact=True):
    """Where the extra cost comes from. `exact=False` uses the straight line for the goods, like the programme."""
    goods = sum(problem.goods_month(w, size, exact) for w, size in warehouse_sizes(problem, plan).items())
    return {**{name: average(problem, plan, table) for name, table in problem.parts.items()},
            "building": building_month(problem, plan) / problem.monthly_orders, "goods": goods / problem.monthly_orders}


def extra_cost(problem, plan, exact=True):
    return sum(cost_parts(problem, plan, exact).values())


def net_cost(problem, plan, price):
    """What the integer programme makes as small as possible."""
    return extra_cost(problem, plan, exact=False) - price * days_saved(problem, plan)


# ---------- the integer programme ----------

def value_per_order(problem, price):
    """State x place: extra cost minus the worth of the days saved, per order of the state, without the fixed costs."""
    return sum(problem.parts.values()) + problem.goods_growing / problem.monthly_orders - price * problem.days_saved


def solve(problem, price):
    """The best plan if a day is worth `price` reais. Every state ships directly or uses one open warehouse."""
    S, W, month = range(len(problem.states)), range(len(problem.places)), problem.monthly_orders
    value = problem.share[:, None] * value_per_order(problem, price)
    h = highspy.Highs()
    for option, setting in (("output_flag", False), ("threads", 1), ("mip_rel_gap", 0.0), ("mip_abs_gap", SMALL)):
        h.setOptionValue(option, setting)
    opened = [h.addBinary(obj=float(problem.site_fee + problem.goods_fixed[w]) / month) for w in W]
    space = [h.addVariable(lb=0, obj=problem.block_rent / month) for _ in W]
    # a state never uses a warehouse that is worse for it than shipping directly, so these pairs are left out
    uses = {(s, w): h.addBinary(obj=float(value[s, w])) for s in S for w in W if value[s, w] < 0}

    load = problem.weekly_orders * problem.through * problem.headroom
    choices, loads = {}, {}
    for (s, w), x in uses.items():
        h.addConstr(x <= opened[w])                              # only open warehouses can be used
        choices.setdefault(s, []).append(x)
        loads.setdefault(w, []).append(float(load[s]) * x)
    for xs in choices.values():
        h.addConstr(h.qsum(xs) <= 1)                             # one warehouse, or none: ship directly
    for w, xs in loads.items():
        h.addConstr(h.qsum(xs) <= problem.block_orders * space[w])    # enough space for the planned orders
    for w in W:
        h.addConstr(space[w] >= opened[w])                       # at least one block of space
    h.minimize()
    if h.getModelStatus() != highspy.HighsModelStatus.kOptimal:
        raise RuntimeError("the solver found no proven best plan")
    chosen = np.array(h.getSolution().col_value)[2 * len(W):] > 0.5
    serve = [DIRECT] * len(problem.states)
    for (s, w), yes in zip(uses, chosen):
        if yes:
            serve[s] = w
    return Plan(tuple(serve))


# ---------- the ladder ----------

def turning_points(problem, highest):
    """Every price from 0 to `highest` at which another plan becomes the best one, as (price, new plan).

    Take the best plans at both ends. At one price they are equally good: solve again there. If nothing
    better turns up, this price is a turning point. Otherwise look on both sides of the better plan.
    """
    def between(low, high):
        gain = days_saved(problem, high) - days_saved(problem, low)
        if gain <= SMALL:
            return
        price = (extra_cost(problem, high, False) - extra_cost(problem, low, False)) / gain
        best = solve(problem, price)
        if net_cost(problem, best, price) >= net_cost(problem, low, price) - 1e-7:
            yield price, high
        else:
            yield from between(low, best)
            yield from between(best, high)
    yield from between(Plan((DIRECT,) * len(problem.states)), solve(problem, highest))


def ladder(problem, highest, largest):
    """The first plan with one, two, three ... up to `largest` warehouses, as (price, plan)."""
    steps = []
    for price, plan in turning_points(problem, highest):
        if len(plan.open) > (len(steps[-1][1].open) if steps else 0):
            steps.append((price, plan))
        if len(plan.open) >= largest:
            break
    return [(price, plan) for price, plan in steps if len(plan.open) <= largest]


def only(problem, columns):
    """The same problem with fewer possible warehouses."""
    curve = problem.goods_curve
    return replace(problem, places=[problem.places[w] for w in columns], days_saved=problem.days_saved[:, columns],
                   parts={name: table[:, columns] for name, table in problem.parts.items()},
                   goods_fixed=problem.goods_fixed[columns], goods_growing=problem.goods_growing[columns],
                   goods_curve=None if curve is None else lambda size: curve(size)[columns])


def best_by_price(cost, saved):
    """For finished plans with known extra cost and days saved (number 0 is step one): from which price on
    is each plan the best? Returns [(price, number), ...]. Plans that are never the best do not appear."""
    now, out = 0, [(0.0, 0)]
    while True:
        faster = [((cost[i] - cost[now]) / (saved[i] - saved[now]), -saved[i], i) for i in range(len(cost)) if saved[i] > saved[now] + SMALL]
        if not faster:
            return out
        price, _, now = min(faster)
        out.append((float(price), now))


# ---------- ways to check the programme ----------

def assign(problem, price, opened):
    """Every state takes what is best for it: one of the open warehouses, or shipping directly."""
    opened = list(opened)
    value = value_per_order(problem, price)[:, opened]
    return Plan(tuple(opened[v.argmin()] if v.min() < 0 else DIRECT for v in value))


def try_all_sets(problem, price, largest):
    """Lowest net cost over every set of 0 to `largest` cities, and the number of sets.

    Only right if one block of space is enough for any set, so this is checked first.
    """
    if (problem.weekly_orders * problem.through).sum() * problem.headroom > problem.block_orders:
        raise ValueError("one block of space is not enough for all orders")
    value = problem.share[:, None] * value_per_order(problem, price)
    each = (problem.site_fee + problem.block_rent + problem.goods_fixed) / problem.monthly_orders
    lowest, tried = 0.0, 1
    for count in range(1, largest + 1):
        sets = np.array(list(combinations(range(len(problem.places)), count)))
        total = sum(np.minimum(row[sets].min(axis=1), 0.0) for row in value)
        lowest, tried = min(lowest, float((total + each[sets].sum(axis=1)).min())), tried + len(sets)
    return lowest, tried


def greedy(problem, price):
    """A simple rule to compare with: add the warehouse that helps most, one at a time, until none helps."""
    best = Plan((DIRECT,) * len(problem.states))
    while True:
        others = [w for w in range(len(problem.places)) if w not in best.open]
        tries = [assign(problem, price, best.open + [w]) for w in others]
        better = min(tries, key=lambda plan: net_cost(problem, plan, price), default=best)
        if net_cost(problem, better, price) >= net_cost(problem, best, price) - SMALL:
            return best
        best = better

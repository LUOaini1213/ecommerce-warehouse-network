"""How much a warehouse plans to keep on its shelves, counted in whole units.

A warehouse keeps `s` units of a product, on the shelf or already ordered. Until new stock arrives,
customers want `m` units on average, at random moments (Poisson). Then
    chance that a customer finds a unit     P(demand <= s - 1)
    units on the shelf, on average          P(demand <= 0) + P(demand <= 1) + ... + P(demand <= s - 1)
so one more unit raises the chance by P(demand = s) and fills the shelf by P(demand <= s) units.

The cheapest stock for a planned in-stock rate: start with empty shelves and always add the unit
that serves the most extra orders per reais lying on the shelf, until enough orders find their
product. Most products here sell a few units in 90 days, so fractions of a unit would be misleading.

This is only the plan. It assumes that every product keeps selling as it did. How many real orders
find their goods on these shelves, and how many units have to be moved in, is counted in shelf_replay.py.
"""
import numpy as np
from scipy.special import gammaln

SALES_WEEKS = 90.0 / 7.0                     # product sales are counted over 90 days


def demand_table(wanted):
    """P(demand = k) and P(demand <= k): one row per average in `wanted`, one column per k = 0, 1, 2 ..."""
    wanted = np.asarray(wanted, dtype=float)[:, None]
    k = np.arange(useful_units(wanted).max())
    exactly = np.exp(k * np.log(wanted) - wanted - gammaln(k + 1))
    return exactly, np.cumsum(exactly, axis=1)


def useful_units(wanted):
    """More units than this are practically never sold before new stock arrives."""
    return np.ceil(wanted + 4 * np.sqrt(wanted) + 4).astype(int)


class Shelves:
    """What a warehouse has to keep on its shelves, depending on its size.

    The size is the share of the country's orders that come from the states of the warehouse.
    """

    def __init__(self, units_90_days, price, in_stock_rate, replenish_weeks):
        self.per_week = np.asarray(units_90_days, dtype=float) / SALES_WEEKS
        self.price = np.asarray(price, dtype=float)
        self.rate, self.weeks = in_stock_rate, replenish_weeks
        # products that sell equally fast share one row of the demand table
        self.speeds, self.speed = np.unique(self.per_week, return_inverse=True)
        self.kept = {}

    def _table(self, size):
        return demand_table(self.speeds * size * self.weeks)

    def cheapest_levels(self, size):
        """Units to keep of every product so that the planned share of orders finds its product."""
        if size not in self.kept:
            levels = self._cheapest_levels(size)
            self.kept[size] = levels, self.on_the_shelf(size, levels)
        return self.kept[size][0]

    def _cheapest_levels(self, size):
        exactly, up_to = self._table(size)
        steps = useful_units(self.speeds * size * self.weeks)[self.speed]
        product = np.repeat(np.arange(len(steps)), steps)
        unit = np.arange(len(product)) - np.repeat(np.cumsum(steps) - steps, steps)     # 0, 1, 2 ... per product
        gain = (exactly / up_to)[self.speed[product], unit]                             # extra chance per extra unit on the shelf
        best_first = np.argsort(-gain * self.per_week[product] / self.price[product], kind="stable")
        served = np.cumsum(exactly[self.speed[product], unit][best_first] * self.per_week[product[best_first]])
        enough = int(np.searchsorted(served, self.rate * self.per_week.sum())) + 1
        return np.bincount(product[best_first[:enough]], minlength=len(steps))

    def found(self, size, levels):
        """Planned share of the orders that find their product."""
        _, up_to = self._table(size)
        chance = np.column_stack([np.zeros(len(up_to)), up_to])[self.speed, levels]
        return float((chance * self.per_week).sum() / self.per_week.sum())

    def on_the_shelf(self, size, levels=None):
        """Average units of every product on the shelf; with the cheapest levels if none are given."""
        if levels is None:
            self.cheapest_levels(size)
            return self.kept[size][1]
        _, up_to = self._table(size)
        return np.cumsum(np.column_stack([np.zeros(len(up_to)), up_to]), axis=1)[self.speed, levels]

    def value(self, size, levels=None):
        """Average value (reais) of the units on the shelf."""
        return float(self.on_the_shelf(size, levels) @ self.price)


def straight_line(cost, sizes=np.geomspace(0.05, 1.0, 13)):
    """The integer programme needs the costs of the goods as a fixed part per warehouse plus a part that
    grows with its size. `cost(size)` gives the exact reais, one number per possible place. Returns both
    parts per place and the largest error as a share of the exact costs."""
    exact = np.array([cost(size) for size in sizes])
    parts = []
    for values in exact.T:                                       # one place after the other; errors count as shares, not in reais
        columns = np.column_stack([np.ones(len(sizes)), sizes]) / values[:, None]
        parts.append(np.linalg.lstsq(columns, np.ones(len(sizes)), rcond=None)[0])
    fixed, growing = np.array(parts).T
    return fixed, growing, float(np.abs((fixed + growing * sizes[:, None]) / exact - 1).max())

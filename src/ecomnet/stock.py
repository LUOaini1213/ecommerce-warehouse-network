"""Stock on the shelves of a warehouse, counted in whole units.

A warehouse keeps `s` units of a product, on the shelf or already ordered. Until new stock arrives,
customers want `m` units on average, at random moments (Poisson). Then
    chance that a customer finds a unit     P(demand <= s - 1)
    units on the shelf, on average          P(demand <= 0) + P(demand <= 1) + ... + P(demand <= s - 1)
so one more unit raises the chance by P(demand = s) and fills the shelf by P(demand <= s) units.

The cheapest stock for a promised in-stock rate: start with empty shelves and always add the unit
that serves the most extra orders per reais lying on the shelf, until enough orders find their
product. Most products here sell one or two units in 90 days. The usual square-root rule would keep
fractions of a unit of them and make every extra warehouse look too cheap.
"""
import numpy as np
from scipy.special import gammaln

SALES_WEEKS = 90.0 / 7.0                     # product sales are counted over 90 days
SIZES = np.geomspace(0.001, 200.0, 90)       # the cost curve is computed here and read in between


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

    Size 1.0 means: it sells as many units of every product as the whole country did in the sample.
    """

    def __init__(self, units_90_days, price, in_stock_rate, replenish_weeks):
        self.per_week = np.asarray(units_90_days, dtype=float) / SALES_WEEKS
        self.price = np.asarray(price, dtype=float)
        self.rate, self.weeks = in_stock_rate, replenish_weeks
        # products that sell equally fast share one row of the demand table
        self.speeds, self.speed = np.unique(self.per_week, return_inverse=True)
        self._curve = None

    def _table(self, size, slower=1.0):
        return demand_table(self.speeds * size * self.weeks * slower)

    def cheapest_levels(self, size):
        """Units to keep of every product so that the promised share of orders finds its product."""
        exactly, up_to = self._table(size)
        steps = useful_units(self.speeds * size * self.weeks)[self.speed]
        product = np.repeat(np.arange(len(steps)), steps)
        unit = np.arange(len(product)) - np.repeat(np.cumsum(steps) - steps, steps)     # 0, 1, 2 ... per product
        # extra chance / extra units on the shelf. The first units of a product that sells very fast
        # have a chance too small for the computer (0 / 0); the ratio is then 1, the best there is.
        gain = np.divide(exactly, up_to, out=np.ones_like(up_to), where=up_to > 0)
        per_reais = gain[self.speed[product], unit] * self.per_week[product] / self.price[product]
        best_first = np.argsort(-per_reais, kind="stable")
        served = np.cumsum(exactly[self.speed[product], unit][best_first] * self.per_week[product[best_first]])
        enough = int(np.searchsorted(served, self.rate * self.per_week.sum())) + 1
        return np.bincount(product[best_first[:enough]], minlength=len(steps))

    def equal_levels(self, size):
        """The stricter promise, for comparison: every single product reaches the in-stock rate."""
        _, up_to = self._table(size)
        return ((up_to < self.rate).sum(axis=1) + 1)[self.speed]

    def exact_value(self, size, levels):
        """Average value (reais) of the units on the shelf."""
        _, up_to = self._table(size)
        on_shelf = np.cumsum(np.column_stack([np.zeros(len(up_to)), up_to]), axis=1)
        return float((on_shelf[self.speed, levels] * self.price).sum())

    def found(self, size, levels, slower=1.0):
        """Share of the orders that find their product, if new stock takes `slower` times as long."""
        _, up_to = self._table(size, slower)
        chance = np.column_stack([np.zeros(len(up_to)), up_to])[self.speed, levels]
        return float((chance * self.per_week).sum() / self.per_week.sum())

    def value(self, size):
        """Value on the shelf with the cheapest stock, read from a curve so that it can be used often."""
        if self._curve is None:
            self._curve = np.log([self.exact_value(s, self.cheapest_levels(s)) for s in SIZES])
        return float(np.exp(np.interp(np.log(size), np.log(SIZES), self._curve)))

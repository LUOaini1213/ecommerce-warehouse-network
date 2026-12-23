"""Many possible futures, played with the same orders and the same luck for every network.

One future = 20 weeks. National volume follows real past swings (blocks of 4 real weeks), every
order is drawn from the pool of real orders, and one random number decides whether its product is
on the shelf. An order leaves from the warehouse only if the product is there, the warehouse is
open and it still has capacity that week; otherwise the seller sends it, as today.
"""
from dataclasses import dataclass

import numpy as np


@dataclass
class Network:
    name: str
    direct_days: np.ndarray      # per pool order, if the seller sends it
    direct_cost: np.ndarray
    direct_km: np.ndarray
    warehouse: np.ndarray = None # per pool order, number of its warehouse; None = no warehouses
    days: np.ndarray = None      # per pool order, if it leaves from the warehouse
    cost: np.ndarray = None      # freight + line-haul + handling
    km: np.ndarray = None
    prep: np.ndarray = None      # waiting + dispatch part of `days`
    direct_prep: np.ndarray = None
    capacity: np.ndarray = None  # orders per week and warehouse
    in_stock: np.ndarray = None  # planned in-stock rate per warehouse
    in_stock_slow: np.ndarray = None  # the same when new stock arrives late
    monthly_cost: float = 0.0    # buildings and spare stock
    busiest: int = None          # filled in by `simulate`


@dataclass
class Stress:
    name: str
    demand: float = 1.0
    closed: str = None           # None, "busiest", or the number of a warehouse
    slow: bool = False
    first_week: int = 0          # weeks that are measured
    last_week: int = 20


def draw_swings(rng, swings, weeks, block=4):
    """Glue together blocks of real consecutive weeks; the long-run average is 1."""
    starts = rng.integers(0, len(swings) - block + 1, int(np.ceil(weeks / block)))
    path = np.concatenate([swings[s:s + block] for s in starts])[:weeks]
    return path / swings.mean()


def running_number(keys):
    """0, 1, 2 ... within every group of equal keys, in the order given."""
    order = np.argsort(keys, kind="stable")
    ordered = keys[order]
    starts = np.r_[0, np.flatnonzero(np.diff(ordered)) + 1]
    lengths = np.diff(np.r_[starts, len(ordered)])
    number = np.empty(len(keys), dtype=int)
    number[order] = np.arange(len(keys)) - np.repeat(starts, lengths)
    return number


def slow_factor(km, bands, times):
    """How many times longer a transport takes, by distance band."""
    return np.asarray(times)[np.searchsorted(np.asarray(bands), km, side="right") - 1]


def play(network, stress, week, pick, shelf, weeks, slow_rule, service_days, weeks_per_month):
    """One future for one network. Returns average days, share in time, cost, p90, capacity use."""
    days = network.direct_days[pick]
    cost = network.direct_cost[pick]
    if stress.slow:
        prep = network.direct_prep[pick]
        days = prep + (days - prep) * slow_rule(network.direct_km[pick])
    highest_use = 0.0
    if network.warehouse is not None:
        where = network.warehouse[pick]
        rate = network.in_stock_slow if stress.slow else network.in_stock
        via = shelf < rate[where]
        if stress.closed is not None:
            shut = network.busiest if stress.closed == "busiest" else stress.closed
            via &= ~((where == shut) & (week >= stress.first_week) & (week < stress.last_week))
        key = week * len(network.capacity) + where
        load = np.bincount(key[via], minlength=weeks * len(network.capacity)).reshape(weeks, -1)
        highest_use = float((load / network.capacity).max())
        if highest_use > 1.0:                          # over capacity: the last orders stay with the seller
            rows = np.flatnonzero(via)
            too_late = running_number(key[rows]) + 1 > network.capacity[where[rows]]
            via[rows[too_late]] = False
        house = network.days[pick]
        if stress.slow:
            prep = network.prep[pick]
            house = prep + (house - prep) * slow_rule(network.km[pick])
        days = np.where(via, house, days)
        cost = np.where(via, network.cost[pick], cost)
    seen = (week >= stress.first_week) & (week < stress.last_week)
    fixed = network.monthly_cost * weeks / weeks_per_month / len(week)
    return (float(days[seen].mean()), float((days[seen] <= service_days).mean()),
            float(cost[seen].mean()) + fixed, float(np.quantile(days[seen], 0.9)), highest_use)


def simulate(networks, stresses, pool_size, weekly_level, swings, slow_rule, service_days,
             futures=range(300), weeks=20, seed=20180402, weeks_per_month=52 / 12):
    """Returns an array futures x stresses x networks x 5 numbers (see `play`).

    Every future has its own number and its own random generator, so the work can be split over
    processes without changing the result.
    """
    out = np.empty((len(futures), len(stresses), len(networks), 5))
    for network in networks:
        if network.warehouse is not None:
            network.busiest = int(np.bincount(network.warehouse, minlength=len(network.capacity)).argmax())
    for row, f in enumerate(futures):
        for s, stress in enumerate(stresses):
            rng = np.random.default_rng([seed, f])     # same luck for every stress and network
            path = draw_swings(rng, swings, weeks)
            counts = rng.poisson(weekly_level * path * stress.demand)
            week = np.repeat(np.arange(weeks), counts)
            pick = rng.integers(0, pool_size, len(week))
            shelf = rng.random(len(week))
            for n, network in enumerate(networks):
                out[row, s, n] = play(network, stress, week, pick, shelf, weeks, slow_rule, service_days, weeks_per_month)
    return out


def interval(values):
    """Average over all futures and the range that holds 95% of them."""
    low, high = np.quantile(values, [0.025, 0.975])
    return {"average": round(float(np.mean(values)), 4), "low": round(float(low), 4), "high": round(float(high), 4)}

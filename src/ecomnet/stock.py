"""Safety stock: the more warehouses, the more spare units in total.

One product sells `u` units a week. A warehouse that serves the share `g` of the country sells
u * g units a week of it. If orders arrive at random (Poisson), the units sold while waiting
`L` weeks for new stock have the standard deviation sqrt(u * g * L), so the spare stock is
    z * sqrt(u * g * L)          z = 1.645 for a 95% in-stock rate
Added up over products and warehouses, the network needs sqrt(g1) + sqrt(g2) + ... times the
stock of a single national warehouse. With N equal warehouses that is sqrt(N).
"""
from statistics import NormalDist

import numpy as np


def z_value(in_stock_rate):
    return NormalDist().inv_cdf(in_stock_rate)


def one_warehouse_value(units_90_days, price, assume, volume=1.0):
    """Value (reais) of the spare stock if a single warehouse served the whole country."""
    per_week = np.asarray(units_90_days, dtype=float) * volume / (90.0 / 7.0)
    units = z_value(assume["in_stock_rate"]) * np.sqrt(per_week * assume["replenish_weeks"])
    return float((units * np.asarray(price, dtype=float)).sum())


def network_factor(shares):
    """How many times the single-warehouse stock a network needs."""
    shares = np.asarray([s for s in shares if s > 0], dtype=float)
    return float(np.sqrt(shares / shares.sum()).sum())


def cost_per_month(single_value, shares, assume):
    return single_value * network_factor(shares) * assume["holding_rate_year"] / 12.0


def in_stock_when_late(units_90_days, share, assume, slower):
    """In-stock rate if new stock takes `slower` times longer than planned, weighted by sales."""
    per_week = np.asarray(units_90_days, dtype=float) * share / (90.0 / 7.0)
    planned = per_week * assume["replenish_weeks"]
    level = planned + z_value(assume["in_stock_rate"]) * np.sqrt(planned)
    late = planned * slower
    normal = NormalDist()
    rate = np.array([normal.cdf(v) for v in (level - late) / np.sqrt(late)])
    return float((rate * per_week).sum() / per_week.sum())

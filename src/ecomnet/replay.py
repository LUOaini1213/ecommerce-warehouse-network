"""Judge a finished plan with real orders: days and costs, order by order.

Every order has two possible ways:
  direct     the seller ships it: real freight, and the days of step one
  warehouse  it leaves from the warehouse of its state: real values rescaled by the formulas
Which way an order takes is decided by the shelves (shelf_replay.py), not by an assumed rate.
"""
import numpy as np
import pandas as pd

from .reroute import ship_from, warehouse_days


def from_warehouses(orders, serve_by_state, capitals, freight, days, assume):
    """Freight, days and distances of every order if it leaves from the warehouse of its state.
    States that always ship directly get no values (NaN), so that using them by mistake shows up."""
    out = {k: np.full(len(orders), np.nan) for k in ("freight", "days", "km", "seller_km")}
    place = {c["state"]: c for c in capitals}
    where = orders.to_state.map(serve_by_state)
    for w in sorted(set(where.dropna())):
        mask = (where == w).to_numpy()
        moved = ship_from(orders[mask], place[w], freight, days)
        for key in ("freight", "km", "seller_km"):
            out[key][mask] = moved[key]
        out["days"][mask] = warehouse_days(orders[mask], moved["transit"], assume)
    return out


def outcome(orders, direct_days, leaves, route, assume):
    """Per order: days and costs if the orders marked in `leaves` go through a warehouse and the rest ships directly."""
    tonnes = orders.kg.to_numpy() / 1000.0
    pick = lambda house, direct: np.where(leaves, house, direct)
    return pd.DataFrame({
        "days": pick(route["days"], direct_days),
        "parcels": pick(route["freight"], orders.freight.to_numpy()),
        "trucks": pick(tonnes * route["seller_km"] * assume["shared_truck_tonne_km"], 0.0),
        "handling": pick(assume["handling_per_order"], 0.0),
    })


def summary(result, service_days, building=0.0, stock=0.0):
    """Averages over all orders and the 90% point of the days. Building and stock are given in reais per order."""
    parts = {**{k: float(result[k].mean()) for k in ("parcels", "trucks", "handling")}, "building": building, "stock": stock}
    return {
        "avg_days": round(float(result.days.mean()), 4), "p90_days": round(float(result.days.quantile(0.9)), 3),
        "share_in_time": round(float((result.days <= service_days).mean()), 5),
        "cost_parts": {k: round(v, 4) for k, v in parts.items()},
        "cost_per_order": round(sum(parts.values()), 4),
    }


def redraw_weeks(week, values, draws=2000, seed=1):
    """Draw whole weeks again (with repetition) and average every column of `values` in every draw.

    Orders of the same week share the same weather, strikes and peaks, so single orders must not be
    drawn. Returns an array draws x columns.
    """
    groups = pd.DataFrame(np.asarray(values, dtype=float)).groupby(np.asarray(week))
    total, size = groups.sum().to_numpy(), groups.size().to_numpy()
    pick = np.random.default_rng(seed).integers(0, len(size), (draws, len(size)))
    return total[pick].sum(axis=1) / size[pick].sum(axis=1)[:, None]


def middle_95(values, digits=3):
    low, high = np.quantile(values, [0.025, 0.975])
    return {"low": round(float(low), digits), "high": round(float(high), digits)}


def slow_factor(km, bands, times):
    """How many times longer a transport takes, by distance band."""
    return np.asarray(times)[np.searchsorted(np.asarray(bands), km, side="right") - 1]

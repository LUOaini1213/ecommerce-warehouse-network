"""Replay real orders through a frozen plan and compare with what really happened.

Every order has two possible routes:
  direct     the seller sends it, as today: real freight, real days
  warehouse  it leaves from the warehouse of its state: real values rescaled by the formulas
`via` is the share of an order that takes the warehouse route: the product must be stocked, on the
shelf, and the warehouse must not be over capacity in that week. Everything else stays direct.
"""
import numpy as np
import pandas as pd

from .reroute import ship_from, truck_price, warehouse_days


def routes(orders, serve_by_state, capitals, freight, days, assume):
    """Freight, days and distances of the warehouse route, order by order."""
    out = {k: np.empty(len(orders)) for k in ("freight", "days", "km", "seller_km")}
    out["warehouse"] = orders.to_state.map(serve_by_state).to_numpy()
    out["lane"] = (orders.from_state + ">" + out["warehouse"]).to_numpy()
    place = {c["state"]: c for c in capitals}
    for w in sorted(set(out["warehouse"])):
        mask = out["warehouse"] == w
        part = orders[mask]
        moved = ship_from(part, place[w], freight, days)
        for key in ("freight", "km", "seller_km"):
            out[key][mask] = moved[key]
        out["days"][mask] = warehouse_days(part, moved["transit"], assume)
    return out


def lane_loads(orders, route, via, weeks, scale=1.0):
    """Tonnes and tonne-km per week on every lane (seller state > warehouse).

    via    share of every order that goes through the warehouse
    scale  all orders / orders that can be replayed, because the trucks carry the others too
    """
    tonnes = via * orders.kg.to_numpy() / 1000.0 * scale / weeks
    table = pd.DataFrame({"lane": route["lane"], "tonnes": tonnes, "tonne_km": tonnes * route["seller_km"]})
    return table.groupby("lane").sum()


def linehaul(orders, route, loads, assume):
    """Transport from the seller to the warehouse per order, at the price that the weekly load of its lane gives."""
    price = pd.Series(truck_price(loads.tonnes.to_numpy(), assume), index=loads.index)
    return orders.kg.to_numpy() / 1000.0 * route["seller_km"] * price.reindex(route["lane"]).to_numpy()


def served_share(weekly_orders, serve_by_state, capacity_week, reaching):
    """Share of the wanted orders each warehouse can handle, per week (1.0 = no overload).

    weekly_orders  table weeks x states with all orders placed
    reaching       share of those orders that want to use the warehouse
    """
    load = weekly_orders.T.groupby(serve_by_state).sum().T * reaching
    limit = pd.Series(capacity_week).reindex(load.columns)
    return load, (limit / load).clip(upper=1.0)


def delivered_by_promise(orders, total_days):
    """True if the order arrives on or before the promised calendar day."""
    clock = (orders.bought_at - orders.bought_at.dt.normalize()).dt.total_seconds().to_numpy() / 86400.0
    return np.floor(clock + total_days) <= orders.promised_days.to_numpy()


def weighted_quantile(values, weights, q):
    order = np.argsort(values)
    total = np.cumsum(weights[order])
    return float(values[order][np.searchsorted(total, q * total[-1])])


def blend(orders, direct_days, via, route, assume):
    """Per-order results when the share `via` leaves from a warehouse and the rest goes direct."""
    limit = assume["service_days"]
    direct_freight = orders.freight.to_numpy()
    if route is None:
        route = {"days": direct_days, "freight": direct_freight, "linehaul": 0.0, "km": orders.km.to_numpy()}
    mix = lambda a, b: via * a + (1 - via) * b
    return pd.DataFrame({
        "days": mix(route["days"], direct_days),
        "in_time": mix((route["days"] <= limit).astype(float), (direct_days <= limit).astype(float)),
        "promise_kept": mix(delivered_by_promise(orders, route["days"]).astype(float),
                            delivered_by_promise(orders, direct_days).astype(float)),
        "parcel_freight": mix(route["freight"], direct_freight),
        "linehaul": via * route["linehaul"],
        "handling": via * assume["handling_per_order"] * np.ones(len(orders)),
        "km": mix(route["km"], orders.km.to_numpy()),
        "via": via * np.ones(len(orders)),
    })


def summary(orders, result, direct_days, via, route, monthly_building=0.0, monthly_stock=0.0, monthly_orders=1.0):
    """Averages over all orders, plus the 90% point of the delivery days."""
    if route is None:
        p90 = float(np.quantile(direct_days, 0.9))
    else:
        weight = via * np.ones(len(orders))
        p90 = weighted_quantile(np.concatenate([route["days"], direct_days]),
                                np.concatenate([weight, 1 - weight]), 0.9)
    parts = {k: float(result[k].mean()) for k in ("parcel_freight", "linehaul", "handling")}
    parts["building"] = monthly_building / monthly_orders
    parts["stock"] = monthly_stock / monthly_orders
    return {
        "avg_days": round(float(result.days.mean()), 3), "p90_days": round(p90, 2),
        "share_in_time": round(float(result.in_time.mean()), 4),
        "promise_kept": round(float(result.promise_kept.mean()), 4),
        "avg_km": round(float(result.km.mean()), 1),
        "through_warehouse": round(float(result.via.mean()), 4),
        "cost_parts": {k: round(v, 3) for k, v in parts.items()},
        "cost_per_order": round(sum(parts.values()), 3),
    }


def paired_interval(week, difference, draws=2000, seed=1):
    """95% interval of an average paired difference. Whole weeks are drawn again, because orders of
    the same week share the same weather, strikes and peaks."""
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame({"week": np.asarray(week), "d": np.asarray(difference)}).groupby("week").d.agg(["sum", "size"])
    pick = rng.integers(0, len(frame), (draws, len(frame)))
    totals = frame["sum"].to_numpy()[pick].sum(axis=1) / frame["size"].to_numpy()[pick].sum(axis=1)
    low, high = np.quantile(totals, [0.025, 0.975])
    return {"average": round(float(np.mean(difference)), 4), "low": round(float(low), 4), "high": round(float(high), 4)}

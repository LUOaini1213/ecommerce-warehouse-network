"""What would this order have cost and taken if it had left from another place?"""
import numpy as np


def distance_km(lat1, lng1, lat2, lng2):
    """Straight-line distance on the globe, the same formula as in sql/02_places.sql."""
    lat1, lng1, lat2, lng2 = (np.radians(np.asarray(v, dtype=float)) for v in (lat1, lng1, lat2, lng2))
    part = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(np.minimum(1.0, part)))


def ship_from(orders, place, freight, days):
    """Move every order to a warehouse in `place` (a dict with state, lat, lng).

    new value = real value x formula(warehouse) / formula(real seller), so each order keeps its luck.
    Nothing here depends on an assumption; assumptions are added later.
    """
    km = distance_km(place["lat"], place["lng"], orders.to_lat, orders.to_lng)
    same = (orders.to_state == place["state"]).to_numpy()
    kg, items = orders.kg.to_numpy(), orders["items"].to_numpy()
    old_km, old_same = orders.km.to_numpy(), orders.same_state.to_numpy()
    return {
        "freight": orders.freight.to_numpy() * freight.predict(km, same, kg, items)
        / freight.predict(old_km, old_same, kg, items),
        "transit": orders.transit_days.to_numpy() * days.shape(km, same) / days.shape(old_km, old_same),
        "seller_km": distance_km(place["lat"], place["lng"], orders.from_lat, orders.from_lng),
        "km": km,
    }


def ship_from_all(orders, capitals, freight, days):
    """`ship_from` for every candidate warehouse: one array (orders x warehouses) per quantity."""
    moved = [ship_from(orders, place, freight, days) for place in capitals]
    return {key: np.column_stack([m[key] for m in moved]).astype(np.float32) for key in moved[0]}


def linehaul_cost(orders, seller_km, assume):
    """Bulk transport from the seller to the warehouse, per order."""
    kg = orders.kg.to_numpy()
    return (kg if seller_km.ndim == 1 else kg[:, None]) / 1000.0 * seller_km * assume["linehaul_per_tonne_km"]


def warehouse_days(orders, transit, assume):
    """Waiting for payment + leaving the warehouse + transport."""
    pay = orders.pay_days.to_numpy()
    return (pay if transit.ndim == 1 else pay[:, None]) + assume["warehouse_dispatch_days"] + transit


def fast_seller_days(orders, limit=1.0):
    """Today's network, but every seller hands over within `limit` days."""
    return (orders.pay_days + np.minimum(orders.prep_days, limit) + orders.transit_days).to_numpy()

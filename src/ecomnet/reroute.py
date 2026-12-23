"""What would this order have cost and taken if it had left from another place?"""
import numpy as np
import pandas as pd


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


# ---------- time between payment and hand-over ----------

def wait_for_carrier(orders, ready_days, pickup_days):
    """Days from the payment to the hand-over: `ready_days` to prepare the parcel, then the next pick-up.

    The carrier comes on the first `pickup_days` days of the week (5 = Monday to Friday). A parcel
    that is ready later in the week leaves on Monday at the same time of day.
    """
    ready = orders.bought_at + pd.to_timedelta(orders.pay_days + ready_days, unit="D")
    day = ready.dt.day_of_week.to_numpy()                       # Monday is 0
    return ready_days + np.where(day >= pickup_days, 7 - day, 0)


def warehouse_wait(orders, assume):
    return wait_for_carrier(orders, assume["warehouse_dispatch_days"], assume["pickup_days_per_week"])


def warehouse_days(orders, transit, assume):
    """Waiting for payment + leaving the warehouse + transport."""
    before = orders.pay_days.to_numpy() + warehouse_wait(orders, assume)
    return (before if transit.ndim == 1 else before[:, None]) + transit


def quick_wait(orders, assume):
    """Every seller hands over by the next working day; those who are faster today stay as fast."""
    return np.minimum(orders.prep_days.to_numpy(), wait_for_carrier(orders, 1.0, assume["pickup_days_per_week"]))


def quick_seller_days(orders, assume):
    """Today's network, but with `quick_wait`."""
    return orders.pay_days.to_numpy() + quick_wait(orders, assume) + orders.transit_days.to_numpy()


# ---------- transport from the sellers to the warehouse ----------

def truck_price(tonnes_per_week, assume):
    """Reais per tonne-km on one lane (seller state -> warehouse) that sends its goods once a week.

    Two ways, and the cheaper one is used: share a truck with other shippers and pay per tonne-km,
    or hire whole trucks and pay per km. A hired truck costs the same whatever it carries, so the
    price per tonne falls with the load until the truck is full.
    """
    whole_truck = assume["truck_km"] / np.clip(tonnes_per_week, 1e-6, assume["truck_full_tonnes"])
    return np.minimum(whole_truck, assume["shared_truck_tonne_km"])

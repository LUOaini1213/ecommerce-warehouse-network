"""Write the small invented data set used by the tests (tests/fixture/*.csv).

Nothing here is real: sellers, buyers, products, post codes and times are drawn by a seeded
generator. The files have the same names and columns as the real ones, the freight and the
transport days follow formulas that the tests know, and a fixed number of rows is broken on purpose.

Run `python tests/make_fixture.py` to write the files again.
"""
import csv
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
FOLDER = HERE / "fixture"
STATES_CSV = HERE.parent / "config" / "states.csv"

TRUE_FREIGHT = {"start": 11.0, "per_1000km": 6.0, "per_kg": 1.5, "per_kg_1000km": 1.2, "per_extra_item": 8.0, "same_state": -3.0}
TRUE_POWER, TRUE_SAME_STATE = 0.25, 0.80
TRUE_LEVEL = {"北部": 2.9, "东北部": 2.6, "中西部": 2.3, "南部": 2.2, "圣埃斯皮里图州": 2.3, "米纳斯吉拉斯州": 2.0, "里约热内卢州": 2.6, "圣保罗州": 1.9}
# how many rows are broken, by the reason the cleaning step must give
BROKEN = {
    "没有送达（取消、在途等）": 12, "一单由多个卖家发货，分不清签收的是哪一包": 9, "缺少付款、交货或签收时间": 4,
    "时间先后顺序不对": 5, "邮编查不到坐标": 6, "登记的州和邮编所在的州不一致": 7, "商品缺重量或尺寸": 3,
    "运费为 0（包邮活动），看不出真实费用": 8,
}
GOOD_ORDERS = 1500

# rough positions of the 27 capitals (whole degrees are enough for invented data)
CAPITALS = {
    "AC": (-10, -68), "AL": (-9.7, -35.7), "AM": (-3, -60), "AP": (0, -51), "BA": (-13, -38.5), "CE": (-3.7, -38.5),
    "DF": (-15.8, -47.9), "ES": (-20.3, -40.3), "GO": (-16.7, -49.3), "MA": (-2.5, -44.3), "MG": (-19.9, -43.9),
    "MS": (-20.5, -54.6), "MT": (-15.6, -56.1), "PA": (-1.5, -48.5), "PB": (-7.1, -34.9), "PE": (-8.1, -34.9),
    "PI": (-5.1, -42.8), "PR": (-25.4, -49.3), "RJ": (-22.9, -43.2), "RN": (-5.8, -35.2), "RO": (-8.8, -63.9),
    "RR": (2.8, -60.7), "RS": (-30, -51.2), "SC": (-27.6, -48.5), "SE": (-10.9, -37.1), "SP": (-23.5, -46.6), "TO": (-10.2, -48.3),
}


def km_between(a, b):
    lat1, lng1, lat2, lng2 = map(np.radians, (*a, *b))
    part = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lng2 - lng1) / 2) ** 2
    return float(2 * 6371 * np.arcsin(np.sqrt(part)))


def write(name, header, rows):
    FOLDER.mkdir(exist_ok=True)
    with open(FOLDER / name, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def main():
    rng = np.random.default_rng(42)
    with open(STATES_CSV, encoding="utf-8", newline="") as handle:
        states = {r["state"]: r for r in csv.DictReader(handle)}

    # post codes: the capital and two other towns per state; the middle one of three points is the truth
    places, geo = {}, []
    for i, (state, (lat, lng)) in enumerate(sorted(CAPITALS.items())):
        for town in range(3):
            zip_code = f"{(i + 1) * 1000 + town:05d}"
            at = (lat, lng) if town == 0 else (lat - 0.9 * town * (1 if lat > -20 else -1), lng - 0.7 * town)
            places[zip_code] = (state, at)
            city = states[state]["capital"] if town == 0 else f"town {town} {state.lower()}"
            for shift in (-0.02, 0.0, 0.02):
                geo.append([zip_code, round(at[0] + shift, 5), round(at[1] + shift, 5), city, state])
    geo.append(["01000", 48.85, 2.35, "rio branco", "AC"])                 # a point far outside Brazil
    write("olist_geolocation_dataset.csv",
          ["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng", "geolocation_city", "geolocation_state"], geo)
    by_state = {s: [z for z, (state, _) in places.items() if state == s] for s in CAPITALS}

    sellers = []
    for i in range(40):
        state = "SP" if i < 24 else ("MG", "PR", "RJ", "RS", "SC", "BA", "PE", "GO")[i % 8]
        sellers.append((f"s{i:03d}", by_state[state][i % 3], state))
    sellers += [("s_wrong", by_state["PR"][0], "SP")]                     # says SP, but the post code is in PR
    write("olist_sellers_dataset.csv", ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"],
          [[s, z.lstrip("0"), "x", st] for s, z, st in sellers])

    products = {f"p{i:03d}": (float(np.round(rng.lognormal(0.2, 0.7), 3)), int(rng.integers(10, 60))) for i in range(120)}
    write("olist_products_dataset.csv",
          ["product_id", "product_category_name", "product_name_lenght", "product_description_lenght", "product_photos_qty",
           "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"],
          [[p, "x", 1, 1, 1, round(kg * 1000), side, 10, 20] for p, (kg, side) in products.items()] + [["p_nosize", "x", 1, 1, 1, "", "", "", ""]])

    customers, orders, items = [], [], []
    names = sorted(CAPITALS)
    chance = np.array([{"SP": 40, "RJ": 13, "MG": 12}.get(s, 35 / 24) for s in names])
    first, last = datetime(2017, 3, 1), datetime(2018, 8, 19, 23, 0)
    span = (last - first).total_seconds()

    def add(number, broken=None):
        # the first orders walk through all states, so that every state has learning orders
        state = names[number % 27] if number < 81 else str(rng.choice(names, p=chance / chance.sum()))
        zip_code = by_state[state][int(rng.integers(3))]
        # as in the real data, nearly every product has one seller; one order in twenty comes from somebody else
        number_of_product = min(int(rng.exponential(25)), 119)
        seller, seller_zip, seller_state = sellers[int(rng.integers(40)) if rng.random() < 0.05 else number_of_product * 7 % 40]
        product = f"p{number_of_product:03d}"
        count = 2 if rng.random() < 0.12 else 1
        bought = first + timedelta(seconds=float(rng.random() * (span if number >= 81 else span * 0.5)))
        bought = bought.replace(microsecond=0)
        kg = products[product][0] * count
        km = km_between(places[seller_zip][1], places[zip_code][1])
        same = seller_state == state
        f = TRUE_FREIGHT
        freight = f["start"] + f["per_1000km"] * km / 1000 + f["per_kg"] * kg + f["per_kg_1000km"] * kg * km / 1000 \
            + f["per_extra_item"] * (count - 1) + f["same_state"] * same
        freight = max(1.0, freight + rng.normal(0, 0.8))
        mean_days = TRUE_LEVEL[states[state]["zone"]] * (km + 10) ** TRUE_POWER * (TRUE_SAME_STATE if same else 1)
        transit = mean_days * rng.lognormal(-0.3 ** 2 / 2, 0.3)
        paid = bought + timedelta(days=float(rng.uniform(0.01, 0.5)))
        handed = paid + timedelta(days=float(rng.uniform(0.3, 4.0)))
        delivered = handed + timedelta(days=float(transit))
        promised = (bought + timedelta(days=int(mean_days + 9))).replace(hour=0, minute=0, second=0)
        status = "delivered"
        rows = [[f"o{number:05d}", k + 1, product, seller, bought, 50 + int(product[1:]), round(freight / count, 2)] for k in range(count)]
        if broken == "没有送达（取消、在途等）":
            status, delivered = "canceled", None
        elif broken == "一单由多个卖家发货，分不清签收的是哪一包":
            rows.append([f"o{number:05d}", count + 1, "p001", "s000" if seller != "s000" else "s001", bought, 60, 12.0])
        elif broken == "缺少付款、交货或签收时间":
            handed = None
        elif broken == "时间先后顺序不对":
            delivered = handed - timedelta(days=1)
        elif broken == "邮编查不到坐标":
            zip_code = "88888"
        elif broken == "登记的州和邮编所在的州不一致":
            if number % 2:                                                # the buyer's post code is in another state ...
                zip_code = by_state["BA" if state != "BA" else "SP"][0]
            else:                                                         # ... or the seller's
                for r in rows:
                    r[3] = "s_wrong"
        elif broken == "商品缺重量或尺寸":
            for r in rows:
                r[2] = "p_nosize"
        elif broken == "运费为 0（包邮活动），看不出真实费用":
            for r in rows:
                r[6] = 0
        customers.append([f"c{number:05d}", f"u{number:05d}", zip_code.lstrip("0"), "x", state])
        orders.append([f"o{number:05d}", f"c{number:05d}", status, bought, paid, handed, delivered, promised])
        items.extend(rows)

    for number in range(GOOD_ORDERS):
        add(number)
    number = GOOD_ORDERS
    for reason, how_many in BROKEN.items():
        for _ in range(how_many):
            add(number, reason)
            number += 1

    stamp = lambda v: "" if v is None else (v.replace(microsecond=0).isoformat(sep=" ") if isinstance(v, datetime) else v)
    write("olist_customers_dataset.csv",
          ["customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state"], customers)
    write("olist_orders_dataset.csv",
          ["order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_approved_at",
           "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"],
          [[stamp(v) for v in row] for row in orders])
    write("olist_order_items_dataset.csv",
          ["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price", "freight_value"],
          [[stamp(v) for v in row] for row in items])


if __name__ == "__main__":
    main()
    print({p.name: p.stat().st_size for p in sorted(FOLDER.glob("*.csv"))})

"""Step 1: clean the data with SQL and describe the current state."""
import _path  # noqa: F401
from ecomnet import data
from ecomnet.settings import RAW, WORK, base_values, load_config, save_json


def rows(frame):
    """A pandas table as a list of dictionaries with plain Python numbers, rounded."""
    out = []
    for record in frame.to_dict("records"):
        clean = {}
        for key, value in record.items():
            if hasattr(value, "item"):
                value = value.item()
            if isinstance(value, float):
                value = None if value != value else round(value, 4)
            clean[key] = value
        out.append(clean)
    return out


def main():
    config = load_config()
    days = base_values(config)["service_days"]
    WORK.mkdir(parents=True, exist_ok=True)
    database = WORK / "orders.duckdb"
    database.unlink(missing_ok=True)
    con = data.build(RAW, database)

    quality = data.query(con, "04_quality.sql")
    orders = data.table(con, "orders")
    learn, test = data.split_periods(orders, config["periods"])
    not_yet_known = int((
        (orders.bought_at >= config["periods"]["learn_from"])
        & (orders.bought_at < config["periods"]["learn_until"])
        & (orders.delivered_at >= config["periods"]["decision_day"])
    ).sum())
    one = lambda sql: con.execute(sql).fetchone()[0]
    save_json("data_quality.json", {
        "all_orders": int(quality.orders.sum()),
        "usable_orders": len(orders),
        "reasons": rows(quality),
        "geolocation_rows": one("SELECT count(*) FROM raw_geolocation"),
        "geolocation_outside_brazil": one("SELECT count(*) FROM raw_geolocation") - one("SELECT count(*) FROM geo_points"),
        "handed_over_before_payment_confirmed": one(
            "SELECT count(*) FROM orders_all WHERE drop_reason IS NULL AND handed_at < paid_at"),
        "learning_orders": len(learn),
        "learning_orders_not_yet_delivered_on_decision_day": not_yet_known,
        "test_orders": len(test),
        "first_order": str(one("SELECT min(bought_at) FROM orders_all")),
        "last_order": str(one("SELECT max(bought_at) FROM orders_all")),
    })
    total = orders.total_days
    save_json("current_state.json", {
        "all_usable_orders": {
            "orders": len(orders),
            "avg_days": round(float(total.mean()), 3),
            "median_days": round(float(total.median()), 3),
            "p90_days": round(float(total.quantile(0.9)), 3),
            "avg_pay_days": round(float(orders.pay_days.mean()), 3),
            "avg_prep_days": round(float(orders.prep_days.mean()), 3),
            "avg_transit_days": round(float(orders.transit_days.mean()), 3),
            "avg_freight": round(float(orders.freight.mean()), 3),
            "median_freight": round(float(orders.freight.median()), 3),
            "avg_km": round(float(orders.km.mean()), 1),
            "avg_kg": round(float(orders.kg.mean()), 3),
            "on_time_share": round(float(orders.on_time.mean()), 4),
            "avg_promised_days": round(float(orders.promised_days.mean()), 2),
            "share_within_target": round(float((total <= days).mean()), 4),
        },
        "service_days": days,
        "by_destination": rows(data.query(con, "05_by_destination.sql", days=days)),
        "by_origin": rows(data.query(con, "06_by_origin.sql", days=days)),
        "by_route_top": rows(data.query(con, "07_by_route.sql", days=days).head(40)),
        "by_month": rows(data.query(con, "08_by_month.sql", days=days)),
        "by_distance": rows(data.query(con, "09_by_distance.sql")),
        "by_weekday": rows(data.query(con, "16_by_weekday.sql")),
        "by_handover_week": [{**r, "week": str(r["week"])[:10]} for r in rows(data.query(con, "14_by_handover_week.sql"))],
    })
    con.close()
    print(quality.to_string(index=False))
    print("usable", len(orders), "learning", len(learn), "held-out", len(test), "not yet known", not_yet_known)


if __name__ == "__main__":
    main()

"""Step 1: clean the data with SQL and describe the current state."""
import _path  # noqa: F401
from ecomnet import data
from ecomnet.settings import RAW, WORK, load_config, save_json


def rows(frame):
    """A pandas table as a list of dictionaries with plain Python numbers, rounded."""
    out = []
    for record in frame.to_dict("records"):
        clean = {}
        for key, value in record.items():
            if hasattr(value, "item"):
                value = value.item()
            clean[key] = round(value, 4) if isinstance(value, float) else value
        out.append(clean)
    return out


def main():
    config = load_config()
    WORK.mkdir(parents=True, exist_ok=True)
    database = WORK / "orders.duckdb"
    database.unlink(missing_ok=True)
    con = data.build(RAW, database)

    quality, orders = data.query(con, "04_quality.sql"), data.table(con, "orders")
    learn, test = data.split_periods(orders, config["periods"])
    save_json("data_quality.json", {
        "all_orders": int(quality.orders.sum()), "usable_orders": len(orders),
        "learning_orders": len(learn), "test_orders": len(test), "reasons": rows(quality),
    })
    by_week = data.query(con, "08_by_handover_week.sql")
    save_json("current_state.json", {
        "by_state": rows(data.query(con, "05_by_state.sql")),
        "by_distance": rows(data.query(con, "06_by_distance.sql")),
        "by_weekday": rows(data.query(con, "07_by_weekday.sql")),
        "by_handover_week": rows(by_week.assign(week=by_week.week.astype(str).str[:10])),
    })
    con.close()
    print(quality.to_string(index=False))
    print("usable", len(orders), "learning", len(learn), "held-out", len(test))


if __name__ == "__main__":
    main()

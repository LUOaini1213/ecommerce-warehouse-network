"""Run the SQL files with DuckDB and hand clean tables to the rest of the code."""
import duckdb
import pandas as pd

from .settings import CONFIG, SQL

BUILD_STEPS = ("01_load.sql", "02_places.sql", "03_orders.sql")


def read_sql(name, **values):
    """Read a .sql file and fill in {placeholders}."""
    text = (SQL / name).read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("{" + key + "}", str(value))
    return text


def build(raw_folder, database=":memory:"):
    """Load the six CSV files, clean them, and return the open database."""
    con = duckdb.connect(str(database))
    con.execute("SET threads = 2")
    con.execute("SET memory_limit = '1500MB'")
    con.execute("SET preserve_insertion_order = true")
    states_csv = (CONFIG / "states.csv").as_posix()
    con.execute(f"CREATE OR REPLACE TABLE states AS SELECT * FROM read_csv('{states_csv}', header = true, all_varchar = true)")
    raw = str(raw_folder).replace("\\", "/")
    for step in BUILD_STEPS:
        con.execute(read_sql(step, raw=raw))
    return con


def query(con, name, **values):
    """Run one query file and return a pandas table."""
    return con.execute(read_sql(name, **values)).df()


def table(con, name):
    return con.execute(f"SELECT * FROM {name}").df()


def split_periods(orders, periods):
    """Learning orders (known on the decision day) and held-out orders."""
    decision_day = pd.Timestamp(periods["decision_day"])
    learn = orders[
        (orders.bought_at >= pd.Timestamp(periods["learn_from"]))
        & (orders.bought_at < pd.Timestamp(periods["learn_until"]))
        & (orders.delivered_at < decision_day)
    ]
    test = orders[
        (orders.bought_at >= decision_day)
        & (orders.bought_at < pd.Timestamp(periods["test_until"]))
    ]
    return learn.reset_index(drop=True), test.reset_index(drop=True)

"""The real scripts, run from start to end on the invented data in another folder.

Every number of this run is meaningless, but the results must belong together. This is the only
place where a mistake in scripts/step1 to step8 (not in src/) can show up in the offline tests.
"""
import json
import os
import shutil
import subprocess
import sys

import duckdb
import pandas as pd
import pytest

import consistency
from conftest import FIXTURE, ROOT
from ecomnet.settings import load_config

STEPS = ("step1_data", "step3_demand", "step4_network", "step5_replay", "step6_stress", "step8_web")
RUN = "import " + ", ".join(STEPS) + "\n" + "\n".join(f"{step}.main()" for step in STEPS)


def small_platform():
    """The invented platform has about 75 times fewer orders: its popular goods sell fewer units, and its stock costs less."""
    config = load_config(ROOT / "config" / "assumptions.json")
    for key, base, low, high in (("popular_min_units", 3, 1, 5), ("holding_rate_year", 0.02, 0.01, 0.04), ("fee_per_parcel", 5, 2, 10), ("monthly_fee", 5, 0, 50)):
        config["assumptions"][key].update(base=base, low=low, high=high)
    config["price_of_speed"]["highest"] = 12
    config["own_site"]["month"] = 200
    return config


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    folder = tmp_path_factory.mktemp("invented")
    shutil.copytree(FIXTURE, folder / "data" / "raw")
    (folder / "config").mkdir()
    (folder / "config" / "assumptions.json").write_text(json.dumps(small_platform(), ensure_ascii=False), encoding="utf-8")
    env = {**os.environ, "ECOMNET_HOME": str(folder), "ECOMNET_QUICK": "1", "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-c", RUN], cwd=ROOT / "scripts", env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert done.returncode == 0, done.stderr[-3000:]
    return folder


@pytest.fixture(scope="module")
def run(home):
    return consistency.Run(home)


@pytest.fixture(scope="module")
def database(home):
    con = duckdb.connect(str(home / "data" / "work" / "orders.duckdb"), read_only=True)
    yield con
    con.close()


@pytest.mark.parametrize("check", consistency.CHECKS, ids=lambda c: c.__name__)
def test_invented_run(run, check):
    check(run)


def test_today_and_step_one_from_plain_sql(run, database):
    """The two starting points, computed again without the project's Python code. Step one: a day after the
    payment, or on Monday if that is a weekend; sellers who were faster stay as they were."""
    today, step_one, quick, days, freight = database.execute("""
        WITH parts AS (SELECT *, bought_at + INTERVAL 1 DAY + to_microseconds(CAST(round(pay_days * 86400e6) AS BIGINT)) AS ready FROM orders
                       WHERE bought_at >= '2018-04-02' AND bought_at < '2018-08-20'),
             waits AS (SELECT *, 1 + CASE isodow(ready) WHEN 6 THEN 2 WHEN 7 THEN 1 ELSE 0 END AS wait FROM parts)
        SELECT avg(total_days), avg(pay_days + least(prep_days, wait) + transit_days), avg((prep_days <= wait + 1e-9)::INT),
               avg((total_days <= 7)::INT), avg(freight) FROM waits""").fetchone()
    r = run.replay
    assert (r["today"]["avg_days"], r["today"]["share_in_time"], r["today"]["cost_per_order"]) == pytest.approx((today, days, freight), abs=2e-4)
    assert r["step_one"]["avg_days"] == pytest.approx(step_one, abs=2e-4) and r["already_quick"] == pytest.approx(quick, abs=2e-4)


def test_orders_on_the_list_from_plain_sql(run, database):
    """How many orders of the first warehouse contain listed products only? The list of 2 April counts until the end of
    April, then a new one starts on the first day of every month. Every list is fixed two weeks earlier, and goods that
    mostly come from the state of the warehouse are not on it."""
    states, (warehouse,) = [s for s, w in run.plan["ladder"][0]["serve_by_state"].items() if w], run.plan["ladder"][0]["warehouses"]
    lines = database.execute("""SELECT o.order_id, o.bought_at, c.state, i.product_id, s.state AS origin FROM raw_orders o JOIN raw_customers c USING (customer_id)
                                JOIN raw_items i USING (order_id) JOIN raw_sellers s USING (seller_id)""").df()
    test = lines[(lines.bought_at >= "2018-04-02") & (lines.bought_at < "2018-08-20") & lines.state.isin(states)]
    listed = {}
    for order, rows in test.groupby("order_id"):
        when = rows.bought_at.iloc[0]
        fixed = max(pd.Timestamp("2018-04-02"), when.to_period("M").start_time) - pd.Timedelta(days=14)
        past = lines[(lines.bought_at >= fixed - pd.Timedelta(days=90)) & (lines.bought_at < fixed)]
        origins = [past[past.product_id == p].origin.value_counts() for p in rows.product_id]
        listed[order] = all(o.sum() >= 3 and min(o[o == o.max()].index) != warehouse for o in origins)
    assert run.replay["steps"][0]["on_the_list"] == pytest.approx(sum(listed.values()) / len(listed), abs=1e-4)


def test_late_sellers_are_picked_with_past_orders(run, database):
    """Recomputed with pandas: the sellers with the most late days in the 90 days before the decision day."""
    orders = database.execute("SELECT * FROM orders").df()
    ready = (orders.bought_at + pd.to_timedelta(orders.pay_days + 1, unit="D")).dt.day_of_week
    orders["late"] = (orders.prep_days - 1 - ready.map({5: 2, 6: 1}).fillna(0)).clip(lower=0)
    past = orders[(orders.bought_at >= "2018-01-02") & (orders.handed_at < "2018-04-02")]
    test = orders[(orders.bought_at >= "2018-04-02") & (orders.bought_at < "2018-08-20")]
    r = run.replay["late_sellers"]
    worst = past.groupby("seller_id").late.sum().nlargest(r["picked"]).index
    assert 0.05 < r["share_of_the_lost_days"] < 0.7
    theirs = test.seller_id.isin(worst)
    assert r["share_of_the_lost_days"] == pytest.approx(test.late[theirs].sum() / test.late.sum(), abs=1e-3)
    assert r["sellers"] == test.seller_id.nunique() and r["also_among_the_largest"] == len(set(worst) & set(past.groupby("seller_id").size().nlargest(r["picked"]).index))
    # if only they hand over in time, their parcels arrive as many days earlier as they were late
    only = test.total_days - test.late.where(theirs, 0)
    assert (r["if_only_they_comply"]["avg_days"], r["if_only_they_comply"]["share_in_time"]) == pytest.approx((only.mean(), (only <= 7).mean()), abs=1e-3)

"""Cleaning: every order is accounted for, broken rows get the right reason, nothing leaks."""
import numpy as np
import pandas as pd
import pytest

import make_fixture
from ecomnet import data, reroute
from ecomnet.settings import read_json, save_json


def test_every_broken_row_gets_its_reason(con):
    log = data.query(con, "04_quality.sql").set_index("reason").orders.to_dict()
    assert log.pop("保留") == make_fixture.GOOD_ORDERS
    assert log == make_fixture.BROKEN


def test_buyers_and_sellers_with_a_wrong_state_are_both_dropped(con):
    """The registered state must be the state of the post code, for the buyer and for the seller."""
    wrong = con.execute("""
        SELECT count(*) FILTER (WHERE zc.state <> c.state), count(*) FILTER (WHERE zs.state <> s.state)
        FROM orders_all o JOIN raw_orders r USING (order_id) JOIN raw_customers c USING (customer_id)
        JOIN zip_points zc ON zc.zip = c.zip JOIN order_items_sum i USING (order_id)
        JOIN raw_sellers s ON s.seller_id = i.seller_id JOIN zip_points zs ON zs.zip = s.zip
        WHERE o.drop_reason = '登记的州和邮编所在的州不一致'""").fetchone()
    assert wrong == (3, 4)


def test_weekday_table_by_hand(con, orders):
    table = data.query(con, "07_by_weekday.sql").set_index("weekday")
    assert table.index.tolist() == [1, 2, 3, 4, 5, 6, 7]
    handed = orders.handed_at.dt.day_of_week.value_counts(normalize=True).sort_index()
    paid = (orders.bought_at + pd.to_timedelta(orders.pay_days, unit="D")).dt.day_of_week.value_counts(normalize=True).sort_index()
    assert np.allclose(table.handed_share, handed) and np.allclose(table.paid_share, paid)


def test_quality_log_adds_up_to_all_orders(con):
    log = data.query(con, "04_quality.sql")
    total = con.execute("SELECT count(*) FROM raw_orders").fetchone()[0]
    assert log.orders.sum() == total
    assert log.share.sum() == pytest.approx(1.0)


def test_kept_orders_are_complete(orders):
    assert not orders.isna().any().any()
    assert orders.order_id.is_unique
    assert (orders.transit_days > 0).all() and (orders.freight > 0).all() and (orders.kg > 0).all()


def test_time_parts_add_up(orders):
    assert np.allclose(orders.pay_days + orders.prep_days + orders.transit_days, orders.total_days, atol=1e-9)
    assert (orders.prep_days >= 0).all()


def test_hand_over_before_payment_counts_as_no_preparation(con):
    """The seller may ship before the payment is confirmed: preparation is then 0, never negative."""
    raw = con.execute("SELECT count(*) FROM orders_all WHERE handed_at < paid_at AND drop_reason IS NULL").fetchone()[0]
    assert raw == 0                                     # the invented data has none ...
    text = data.read_sql("03_orders.sql")
    assert "least(paid_at, handed_at)" in text          # ... so check that the rule is in the query
    t = con.execute("""SELECT date_diff('second', TIMESTAMP '2018-01-01 00:00', least(p, h)) / 86400.0,
                              date_diff('second', least(p, h), h) / 86400.0
                       FROM (SELECT TIMESTAMP '2018-01-03 00:00' AS p, TIMESTAMP '2018-01-02 00:00' AS h)""").fetchone()
    assert t == (1.0, 0.0)


def test_post_code_uses_the_middle_point_and_ignores_far_outliers(con):
    lat, lng = con.execute("SELECT lat, lng FROM zip_points WHERE zip = '01000'").fetchone()
    assert (lat, lng) == pytest.approx(make_fixture.CAPITALS["AC"], abs=1e-6)


def test_all_27_capitals_are_found(capitals):
    assert [c["state"] for c in capitals] == sorted(make_fixture.CAPITALS)
    for c in capitals:
        assert (c["lat"], c["lng"]) == pytest.approx(make_fixture.CAPITALS[c["state"]], abs=0.011)


def test_distance_known_value_and_same_in_sql_and_python(con):
    sao_paulo, rio = (-23.5505, -46.6333), (-22.9068, -43.1729)
    python = float(reroute.distance_km(*sao_paulo, *rio))
    sql = con.execute("SELECT distance_km(?, ?, ?, ?)", [*sao_paulo, *rio]).fetchone()[0]
    assert python == pytest.approx(360.7, abs=1.0)      # straight line Sao Paulo - Rio
    assert sql == pytest.approx(python, abs=1e-6)
    assert float(reroute.distance_km(1.0, 2.0, 1.0, 2.0)) == 0.0


def test_distance_column_matches_the_coordinates(orders):
    km = reroute.distance_km(orders.from_lat, orders.from_lng, orders.to_lat, orders.to_lng)
    assert np.allclose(km, orders.km, atol=1e-6)


def test_weekly_demand_counts_every_order_and_starts_on_monday(con):
    weekly = data.query(con, "09_weekly_demand.sql")
    assert weekly.orders.sum() == con.execute("SELECT count(*) FROM raw_orders").fetchone()[0]
    assert (pd.to_datetime(weekly.week).dt.day_of_week == 0).all()


def test_product_sales_window_is_the_90_days_before(con):
    sales = data.query(con, "10_product_sales.sql", day="2018-04-02")
    raw = con.execute("""SELECT i.product_id, o.bought_at FROM raw_items i JOIN raw_orders o USING (order_id)""").df()
    day = pd.Timestamp("2018-04-02")
    inside = raw[(raw.bought_at >= day - pd.Timedelta(days=90)) & (raw.bought_at < day)]
    assert sales.set_index("product_id").units.sort_index().to_dict() == inside.product_id.value_counts().sort_index().to_dict()
    # weight, position and state of the sellers, needed to pay for moving goods in and to leave near goods out
    where = con.execute("""SELECT i.product_id, z.lat, i.seller_id, s.state, p.kg FROM raw_items i JOIN raw_orders o USING (order_id) JOIN raw_sellers s USING (seller_id)
                           JOIN zip_points z ON z.zip = s.zip LEFT JOIN raw_products p USING (product_id) WHERE o.bought_at >= '2018-01-02' AND o.bought_at < '2018-04-02'""").df()
    best = sales.iloc[0]
    mine = where[where.product_id == best.product_id]
    assert best.lat == pytest.approx(mine.lat.mean()) and best.kg == mine.kg.iloc[0]
    most_common = lambda values: sorted(values.value_counts().items(), key=lambda pair: (-pair[1], pair[0]))[0][0]      # ties: the first in the alphabet
    for column, name in (("seller_id", "seller_id"), ("seller_state", "state")):
        assert sales.set_index("product_id")[column].to_dict() == where.groupby("product_id")[name].agg(most_common).to_dict() and sales[column].nunique() > 5


@pytest.mark.parametrize("units, ahead", [(1, 0), (3, 14), (3, 28)])
def test_popular_products_use_only_what_was_known_when_the_list_was_fixed(con, units, ahead):
    """Recompute the list of every month with pandas; it is fixed `ahead` days before the month begins. Also the states
    of the sellers: the first and the last one in the alphabet, so that a warehouse can leave out goods that are near."""
    rows = data.query(con, "11_popular_orders.sql", min_units=units, days_ahead=ahead).set_index("order_id")
    raw = con.execute("SELECT i.order_id, i.product_id, i.seller_id, s.state, o.bought_at FROM raw_items i JOIN raw_orders o USING (order_id) JOIN raw_sellers s USING (seller_id)").df()
    raw["month"] = raw.bought_at.dt.to_period("M").dt.start_time
    popular, states = {}, {}
    for month, part in raw.groupby("month"):
        fixed = month - pd.Timedelta(days=ahead)
        past = raw[(raw.bought_at < fixed) & (raw.bought_at >= fixed - pd.Timedelta(days=90))]
        sold, state = past.product_id.value_counts(), past.groupby("product_id").state.agg(lambda s: sorted(s.value_counts().items(), key=lambda pair: (-pair[1], pair[0]))[0][0])
        listed = {p: state[p] for p in sold[sold >= units].index}
        for order, lines in part.groupby("order_id"):
            popular[order] = set(lines.product_id) <= set(listed)
            states[order] = sorted(listed[p] for p in lines.product_id if p in listed)
    assert rows.popular.to_dict() == popular and 0 < rows.popular.mean() < 1
    assert all((s[0], s[-1]) == (rows.seller_state[o], rows.other_seller_state[o]) for o, s in states.items() if s)


def test_periods_do_not_overlap_and_learning_orders_were_known(orders, config):
    learn, test = data.split_periods(orders, config["periods"])
    day = pd.Timestamp(config["periods"]["decision_day"])
    assert len(learn) > 300 and len(test) > 200
    assert (learn.bought_at < day).all() and (learn.delivered_at < day).all()
    assert (test.bought_at >= day).all()
    assert not set(learn.order_id) & set(test.order_id)
    weeks = (pd.Timestamp(config["periods"]["test_until"]) - day).days / 7
    assert weeks == 20 and day.day_of_week == 0


def test_an_order_still_on_the_road_on_the_decision_day_is_not_learned_from():
    periods = {"learn_from": "2018-01-01", "learn_until": "2018-03-01", "decision_day": "2018-04-02", "test_until": "2018-08-20"}
    orders = pd.DataFrame({
        "order_id": ["known", "on the road", "too old", "gap", "first test day", "too late"],
        "bought_at": pd.to_datetime(["2018-02-20", "2018-02-20", "2017-12-31", "2018-03-15", "2018-04-02", "2018-08-20"]),
        "delivered_at": pd.to_datetime(["2018-03-05", "2018-04-10", "2018-01-05", "2018-03-20", "2018-04-09", "2018-08-25"]),
    })
    learn, test = data.split_periods(orders, periods)
    assert learn.order_id.tolist() == ["known"] and test.order_id.tolist() == ["first test day"]


def test_order_lines_hold_every_order_of_the_period(con):
    """Also orders that were cancelled later or cannot be used: a warehouse must be ready for them, too."""
    lines = data.query(con, "12_order_lines.sql", first="2018-04-02", end="2018-08-20")
    raw = con.execute("""SELECT o.order_id, o.bought_at, i.product_id, c.state FROM raw_items i JOIN raw_orders o USING (order_id)
                         JOIN raw_customers c USING (customer_id)""").df()
    inside = raw[(raw.bought_at >= "2018-04-02") & (raw.bought_at < "2018-08-20")]
    assert lines.units.sum() == len(inside) and lines.order_id.nunique() == inside.order_id.nunique()
    assert lines.units.max() == 2 and lines.bought_at.is_monotonic_increasing
    assert lines.set_index("order_id").state.to_dict() == inside.set_index("order_id").state.to_dict()
    usable = con.execute("SELECT count(*) FROM orders WHERE bought_at >= '2018-04-02' AND bought_at < '2018-08-20'").fetchone()[0]
    assert lines.order_id.nunique() > usable


def test_shares_per_state_agree_with_pandas(con, orders):
    table = data.query(con, "05_by_state.sql").set_index("state")
    assert len(table) == 27 and table.destination_share.sum() == pytest.approx(1.0) and table.origin_share.sum() == pytest.approx(1.0)
    assert table.destination_share["SP"] == pytest.approx((orders.to_state == "SP").mean())
    assert table.origin_share["SP"] == pytest.approx((orders.from_state == "SP").mean()) and table.origin_share["AC"] == 0


def test_the_map_leaves_out_cells_in_the_wrong_state():
    """A cell of state B in the middle of state A has a wrong position. A lonely cell far away is fine."""
    con = data.duckdb.connect()
    rows = [(0.4 * y + 0.1, 0.4 * x + 0.1, "B" if (y, x) == (1, 1) else "A") for y in range(3) for x in range(3)] + [(8.1, 8.1, "C")]
    con.execute("CREATE TABLE zip_points (lat DOUBLE, lng DOUBLE, state VARCHAR)")
    con.executemany("INSERT INTO zip_points VALUES (?, ?, ?)", rows)
    points = data.query(con, "14_map_points.sql")
    con.close()
    assert points.state.value_counts().to_dict() == {"A": 8, "C": 1} and (points.lat[points.state == "C"] == 8.2).all()


def test_slowdown_compares_the_two_windows(con, orders):
    table = data.query(con, "13_slowdown.sql").set_index("km_from")
    near = orders[orders.km < 100]
    slow = near[(near.handed_at >= "2018-02-01") & (near.handed_at < "2018-03-21")].transit_days.mean()
    normal = near[(near.handed_at >= "2017-06-01") & (near.handed_at < "2017-11-01")].transit_days.mean()
    assert table.times[0] == pytest.approx(slow / normal)


def test_results_are_saved_with_six_decimals_and_plain_numbers(tmp_path):
    """Two decimals would turn 4.748 into 4.75, and the documents would print 4.8."""
    save_json("x.json", {"price": np.float64(4.7481234567), "count": np.int64(3), "rows": [(1.0000004, None, "a")], "yes": np.bool_(True)}, tmp_path)
    assert read_json("x.json", tmp_path) == {"price": 4.748123, "count": 3, "rows": [[1.0, None, "a"]], "yes": True}

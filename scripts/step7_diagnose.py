"""Step 7: test the slow-route rule on hidden problems, then run it on the real months."""
from dataclasses import asdict

import duckdb
import numpy as np
import pandas as pd

import _path  # noqa: F401
from ecomnet import data, diagnose
from ecomnet.settings import WORK, load_states, save_json

ROUNDS = 20
FIRST_MONDAY = pd.Timestamp("2018-01-01")


def load():
    """Delivered orders by route and month of delivery (0 = January 2017), and by week in 2018."""
    con = duckdb.connect(str(WORK / "orders.duckdb"), read_only=True)
    orders = data.table(con, "orders")
    con.close()
    orders = orders[orders.delivered_at >= "2017-01-01"].copy()
    orders["route"] = orders.from_state + "→" + orders.to_state
    orders = orders[orders.groupby("route").order_id.transform("size") >= 200]
    when = orders.delivered_at
    by_month = diagnose.group_periods(orders.assign(period=(when.dt.year - 2017) * 12 + when.dt.month - 1))
    in_2018 = orders[(when >= FIRST_MONDAY) & (when < "2018-08-20")]
    by_week = diagnose.group_periods(in_2018.assign(period=(in_2018.delivered_at - FIRST_MONDAY).dt.days // 7))
    return by_month, by_week


def month_name(number):
    return f"{2017 + number // 12}-{number % 12 + 1:02d}"


def hidden_problem_test(routes, sizes):
    """Shuffle the parcels over the months, hide problems of a known size, and see what the rules find."""
    rows, found, right = {"rule": [], "naive_rule": []}, 0, 0
    for r in range(ROUNDS):
        rng = np.random.default_rng([77, r])
        clean = diagnose.shuffle_periods(routes, rng)
        first = diagnose.check_routes(clean)
        changed, truth = diagnose.plant(clean, list(zip(first.route, first.period)), rng, sizes=sizes)
        table = diagnose.check_routes(changed)
        checked = set(zip(table.route, table.period))
        flagged = table[table.flagged]
        causes = dict(zip(zip(flagged.route, flagged.period), flagged.cause))
        rows["rule"].append(diagnose.score(checked, truth, causes))
        rows["naive_rule"].append(diagnose.score(checked, truth, diagnose.naive_rule(changed)))
        seen = set(truth) & checked & set(causes)
        found, right = found + len(seen), right + sum(causes[key] == truth[key] for key in seen)

    def rates(scores):
        t = pd.DataFrame(scores).sum()
        return {"planted": int(t.planted), "found_share": round(float(t.found / t.planted), 4),
                "flags_that_were_right": round(float(t.found / t.flagged), 4)}
    return {"sizes": asdict(sizes), "rule": rates(rows["rule"]), "naive_rule": rates(rows["naive_rule"]), "right_cause_share_of_found": round(right / found, 4)}


def weekly_check(by_week):
    """The same rule week by week. A real event to compare with: the national truck stoppage that
    began on 21 May 2018 (sources in docs/术语表.md). A week contains the parcels delivered in it, so
    the parcels that were stuck in the first week of the stoppage only show up later. The ten weeks
    from 12 February to 22 April were slow in the whole country, so the rule raises many flags there."""
    table = diagnose.check_routes(by_week)
    table["week"] = [str((FIRST_MONDAY + pd.Timedelta(weeks=int(p))).date()) for p in table.period]
    weeks = table.groupby("week").agg(checked=("flagged", "size"), flagged=("flagged", "sum")).reset_index()
    def between(first, end):
        part = weeks[(weeks.week >= first) & (weeks.week < end)]
        return {"checked": int(part.checked.sum()), "flagged": int(part.flagged.sum())}
    return {"ten_slow_weeks_from_12_february": between("2018-02-12", "2018-04-23"),
            "four_weeks_before": between("2018-04-23", "2018-05-21"),
            "first_week_of_the_stoppage": between("2018-05-21", "2018-05-28"),
            "two_weeks_after_that": between("2018-05-28", "2018-06-11")}


NAMES = {s["state"]: s["state_zh"] for s in load_states()}


def sentence(r):
    """One line a planner can read: where, how many, how much slower, and why."""
    route = " → ".join(NAMES[code] for code in r.route.split("→"))
    seller = r.cause == diagnose.SELLER
    part, share, limit = (("卖家备货", r.seller_slow_share, r.seller_limit_days) if seller
                          else ("运输途中", r.road_slow_share, r.road_limit_days))
    return (f"{route}，{r.month_name}：签收 {r.orders} 单，{part}超过 {limit:.1f} 天的占 {share:.0%}（平时约 20%）；"
            f"全程中位数 {r.median_days:.1f} 天，平时 {r.past_median_days:.1f} 天。可能原因：{r.cause}。")


def main():
    routes, by_week = load()
    hidden, mild = (hidden_problem_test(routes, sizes) for sizes in (diagnose.CLEAR, diagnose.MILD))
    weekly = weekly_check(by_week)
    real = diagnose.check_routes(routes)
    real["month_name"] = real.period.map(month_name)
    per_month = real.groupby("month_name").agg(checked=("flagged", "size"), flagged=("flagged", "sum")).reset_index()
    largest = real[real.flagged].sort_values(["orders", "route"], ascending=[False, True]).iloc[0]
    save_json("diagnosis.json", {
        "hidden_problem_test": hidden, "hidden_problem_test_smaller_problems": mild,
        "real_by_month": per_month.to_dict("records"), "weekly_2018": weekly, "largest_real_flag": sentence(largest),
    })
    print(hidden, mild, per_month.to_string(index=False), weekly, sentence(largest), sep="\n")


if __name__ == "__main__":
    main()

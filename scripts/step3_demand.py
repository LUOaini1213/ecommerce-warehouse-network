"""Step 3: compare four ways to forecast weekly orders per state, then forecast from the decision day."""
import duckdb
import numpy as np
import pandas as pd

import _path  # noqa: F401
from ecomnet import data, demand
from ecomnet.settings import QUICK, WORK, load_config, load_states, save_json

FIRST_WEEK, LAST_WEEK = "2017-01-02", "2018-08-13"   # full weeks only; later weeks are incomplete
HORIZON = 8


def load_table():
    con = duckdb.connect(str(WORK / "orders.duckdb"), read_only=True)
    weekly = data.query(con, "10_weekly_demand.sql")
    con.close()
    return demand.weekly_table(weekly, [s["state"] for s in load_states()], FIRST_WEEK, LAST_WEEK)


def main():
    table = load_table()
    decision_day = pd.Timestamp(load_config()["periods"]["decision_day"])
    last_start = table.index[len(table) - HORIZON]
    starts = list(pd.date_range("2017-09-04", last_start, freq="28D"))[:: 5 if QUICK else 1]
    result = demand.backtest(table, starts, HORIZON)
    result["known_on_decision_day"] = pd.to_datetime(result.start) + pd.Timedelta(weeks=HORIZON) <= decision_day

    def average(part):
        g = part.groupby("method").agg(starts=("start", "nunique"), week_error=("week_error", "mean"),
                                       total_error=("total_error", "mean"), country_bias=("country_bias", "mean"))
        return [{"method": m, "starts": int(r.starts), "week_error": round(float(r.week_error), 4),
                 "total_error": round(float(r.total_error), 4), "country_bias": round(float(r.country_bias), 4)}
                for m, r in g.reindex(list(demand.METHODS)).dropna().iterrows()]

    known = average(result[result.known_on_decision_day])
    later = average(result[~result.known_on_decision_day])
    # same start weeks for all four methods, because last year's week is only available in 2018
    in_2018 = average(result[result.start >= "2018-01-01"])

    # the choice may only use what was known on the decision day; close calls go to the simpler method
    order = ["最近 4 周平均", "指数平滑", "梯度提升树（机器学习）", "去年同一周"]
    errors = {r["method"]: r["total_error"] for r in known}
    best = min(errors.values())
    chosen = next(m for m in order if m in errors and errors[m] <= best + 0.01)

    past = table[table.index < decision_day]
    future = table[table.index >= decision_day]
    weekly = demand.METHODS[chosen](past, 1)[0]
    actual = future.mean(axis=0).to_numpy()
    swings = demand.weekly_swings(table)
    save_json("demand.json", {
        "weeks": len(table), "horizon_weeks": HORIZON,
        "starts": sorted(result.start.unique().tolist()),
        "result_known_on_decision_day": known, "result_known_only_later": later, "all_starts_in_2018": in_2018,
        "chosen_method": chosen,
        "choice_rule": "只看决策日以前已有结果的起点；误差相差不到 1 个百分点时选更简单的方法。",
        "smoothing_weight_on_decision_day": demand.best_alpha(past.to_numpy()),
        "forecast_per_week": {s: round(float(v), 3) for s, v in zip(table.columns, weekly)},
        "forecast_total_per_week": round(float(weekly.sum()), 1),
        "actual_total_per_week_in_test": round(float(actual.sum()), 1),
        "forecast_error_total": round(float(weekly.sum() / actual.sum() - 1), 4),
        "forecast_error_by_state": round(float(np.abs(weekly - actual).sum() / actual.sum()), 4),
        "highest_week": {"week": str(table.sum(axis=1).idxmax().date()), "orders": int(table.sum(axis=1).max())},
        "weekly_swings": {"p5": round(float(np.quantile(swings, 0.05)), 3), "median": round(float(np.median(swings)), 3),
                          "p95": round(float(np.quantile(swings, 0.95)), 3)},
        "national_by_week": {str(d.date()): int(v) for d, v in table.sum(axis=1).items()},
    })
    print("chosen:", chosen)
    for name, rows in (("known on decision day", known), ("after", later), ("2018 starts", in_2018)):
        print(name)
        for r in rows:
            print("  ", r)
    print("forecast", weekly.sum().round(1), "actual", actual.sum().round(1))


if __name__ == "__main__":
    main()

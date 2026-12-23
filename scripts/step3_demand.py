"""Step 3: compare four ways to forecast weekly orders per state, then forecast from the decision day."""
import pandas as pd

from common import World
from ecomnet import demand
from ecomnet.settings import QUICK, save_json

HORIZON = 8


def main():
    world = World()
    table, decision_day = world.weekly, pd.Timestamp(world.config["periods"]["decision_day"])
    starts = demand.start_weeks(table, "2017-09-04", HORIZON)[:: 12 if QUICK else 1]
    result = demand.backtest(table, starts, HORIZON)
    known_then = pd.to_datetime(result.start) + pd.Timedelta(weeks=HORIZON) <= decision_day

    def average(part):
        g = part.groupby("method").agg(starts=("start", "nunique"), total_error=("total_error", "mean"), country_bias=("country_bias", "mean"))
        return [{"method": m, "starts": int(r.starts), "total_error": round(float(r.total_error), 4), "country_bias": round(float(r.country_bias), 4)}
                for m, r in g.reindex(list(demand.METHODS)).dropna().iterrows()]

    known, later = average(result[known_then]), average(result[~known_then])
    # the choice may only use what was known on the decision day; close calls go to the simpler method
    order = ["最近 4 周平均", "指数平滑", "梯度提升树（机器学习）", "去年同一周"]
    errors = {r["method"]: r["total_error"] for r in known}
    chosen = next(m for m in order if m in errors and errors[m] <= min(errors.values()) + 0.01)

    weekly = demand.METHODS[chosen](table[table.index < decision_day], 1)[0]
    actual = table[table.index >= decision_day].mean(axis=0).to_numpy()
    save_json("demand.json", {
        "horizon_weeks": HORIZON, "starts": sorted(result.start.unique().tolist()),
        "result_known_on_decision_day": known, "result_known_only_later": later,
        "chosen_method": chosen,
        "forecast_per_week": {s: round(float(v), 3) for s, v in zip(table.columns, weekly)},
        "forecast_total_per_week": round(float(weekly.sum()), 1),
        "actual_total_per_week_in_test": round(float(actual.sum()), 1),
    })
    print("chosen:", chosen, "forecast", weekly.sum().round(1), "actual", actual.sum().round(1))
    for name, rows in (("known on the decision day", known), ("known only later", later)):
        print(name, *rows, sep="\n  ")


if __name__ == "__main__":
    main()

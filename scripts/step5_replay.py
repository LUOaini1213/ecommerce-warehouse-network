"""Step 5: judge the plan that was frozen on the decision day with the real orders of the next 20 weeks."""
import numpy as np
import pandas as pd

from common import Shop, frozen_plans, load_case
from ecomnet import network, replay, reroute
from ecomnet.settings import QUICK, save_json

WEEKS = 20
FEES = (10, 20, 30, 40)            # reais per parcel that a third-party warehouse might ask
# step one: how much would it help to start with the slowest sellers of the last 90 days?
SELLERS, RECENT_DAYS = 5 if QUICK else 100, 90


class HeldOut:
    """The held-out weeks: everything that is the same for all plans."""

    def __init__(self, case):
        self.case, self.assume, self.test = case, case.assume, case.test
        self.first, self.end = case.world.config["periods"]["decision_day"], case.world.config["periods"]["test_until"]
        # the shelves see every order, also those that cannot be used to measure days
        self.ids, self.states, self.orders = case.world.order_list(self.first, self.end)
        self.place = pd.Series(np.arange(len(self.ids)), index=self.ids)[self.test.order_id].to_numpy()     # test order -> number in that list
        weekly = case.world.weekly
        self.monthly_orders = float(weekly[weekly.index >= case.day].to_numpy().sum()) / WEEKS * network.WEEKS_PER_MONTH
        self.week = self.test.bought_at.dt.to_period("W-SUN").dt.start_time.to_numpy()
        self.step_one = reroute.quick_seller_days(self.test, self.assume)

    def summary(self, days):
        """Days without any warehouse: only the seller's own freight counts."""
        nobody = np.zeros(len(days), dtype=bool)
        nowhere = {k: np.full(len(days), np.nan) for k in ("days", "freight", "seller_km")}
        return replay.summary(replay.outcome(self.test, days, nobody, nowhere, self.assume), self.assume["service_days"])

    def play(self, step, assume=None):
        """One plan against real shelves: the result of every order, the monthly costs and what happened in the warehouses."""
        assume, serve, case = assume or self.assume, step["serve_by_state"], self.case
        shop = Shop(case.world, assume, serve, case.share, self.first, self.end)
        found, listed, value = shop.play(self.states, self.orders)
        leaves = found[self.place]
        route = replay.from_warehouses(self.test, serve, case.capitals, case.freight, case.days, assume)
        where = pd.Series(self.states).map(serve)
        load = pd.Series(found).groupby([where, pd.Series([int(day // 7) for day, _ in self.orders])]).sum()
        return {
            "result": replay.outcome(self.test, self.step_one, leaves, route, assume), "leaves": leaves, "route": route,
            "building": shop.monthly_building(step["blocks"]) / self.monthly_orders, "stock": shop.monthly_stock(value) / self.monthly_orders,
            "in_stock": float(found[listed].mean()), "listed": float(listed.sum() / where.notna().sum()), "found_share": float(found.mean()),
            "stock_value": value, "leaving": shop.leaving_the_list(), "busiest_week": {w: float(load[w].max() / (step["blocks"][w] * assume["block_orders_week"])) for w in shop.sizes},
        }

    def report(self, step, played):
        """Everything is compared with step one. `reais_per_day`: extra cost divided by the days saved."""
        result = played["result"]
        numbers = replay.summary(result, self.assume["service_days"], played["building"], played["stock"])
        saved = self.step_one - result.days.to_numpy()
        variable = result.parcels.to_numpy() - self.test.freight.to_numpy() + result.trucks.to_numpy() + result.handling.to_numpy()
        fixed = played["building"] + played["stock"]
        extra = float(variable.mean()) + fixed
        draws = replay.redraw_weeks(self.week, np.column_stack([saved, variable]))
        return {
            "name": step["name"], "count": step["count"], "warehouses": step["warehouses"], **numbers,
            "extra_cost": round(extra, 4), "days_saved": round(float(saved.mean()), 4), "days_saved_95": replay.middle_95(draws[:, 0]),
            "reais_per_day": round(extra / float(saved.mean()), 3), "reais_per_day_95": replay.middle_95((draws[:, 1] + fixed) / draws[:, 0]),
            "through_warehouse": round(float(played["leaves"].mean()), 4), "parcels_per_month": round(played["found_share"] * self.monthly_orders, 1),
            "in_stock": round(played["in_stock"], 4), "on_the_list": round(played["listed"], 4),
            "days_saved_per_parcel": round(float(saved[played["leaves"]].mean()), 3), "products_leaving_the_list_per_month": round(played["leaving"], 4),
            "stock_value": {w: {k: round(v) for k, v in value.items()} for w, value in played["stock_value"].items()},
            "busiest_week": {w: round(v, 4) for w, v in played["busiest_week"].items()},
        }

    def group(self, mask, days):
        days = days[mask]
        return {"avg_days": round(float(days.mean()), 3), "share_in_time": round(float((days <= self.assume["service_days"]).mean()), 5)}

    def customers(self, step, played):
        """What do the customers of every warehouse notice? Also for its home state and for the parcels that left from it."""
        out, days, real = {}, played["result"].days.to_numpy(), self.test.total_days.to_numpy()
        where = self.test.to_state.map(step["serve_by_state"])
        for w in step["warehouses"]:
            served, home = (where == w).to_numpy(), (self.test.to_state == w).to_numpy()
            out[w] = {}
            for name, mask in (("served_states", served), ("home_state", home), ("parcels_from_the_warehouse", served & played["leaves"])):
                out[w][name] = {"orders": int(mask.sum()), "share_of_all_orders": round(float(mask.mean()), 4), "today": self.group(mask, real),
                                "step_one": self.group(mask, self.step_one), "with_warehouse": self.group(mask, days)}
        return out


def last_step(row, before=None):
    """Price of a day for the warehouse that was added last, compared with the plan before."""
    cost, saved = (before["extra_cost"], before["days_saved"]) if before else (0.0, 0.0)
    return round((row["extra_cost"] - cost) / (row["days_saved"] - saved), 3)


def one_row_per_count(reports):
    """The table of results: for every number of warehouses the frozen plan with the lowest price of a
    day. Only the second warehouse has several candidates. Cities stand in the order in which they come in."""
    rows, before = [], None
    for count in sorted({r["count"] for r in reports}):
        row = dict(min((r for r in reports if r["count"] == count), key=lambda r: r["reais_per_day"]))
        known = before["warehouses"] if before else []
        row["warehouses"] = [w for w in known if w in row["warehouses"]] + [w for w in row["warehouses"] if w not in known]
        row["reais_per_day_last_step"] = last_step(row, before)
        rows.append(row)
        before = row
    return rows


def second_choices(plans, reports, first):
    """The second warehouse was a close call on the decision day. What did each candidate cost in the held-out weeks?"""
    return [{"city": next(w for w in r["warehouses"] if w not in first["warehouses"]), "planned_from_price": round(plans[r["name"]]["worth_it_from_price"], 2),
             "extra_cost": r["extra_cost"], "days_saved": r["days_saved"], "reais_per_day_last_step": last_step(r, first)}
            for r in reports if r["count"] == first["count"] + 1 and set(first["warehouses"]) < set(r["warehouses"])]


def by_month(held, played, rows):
    """Is the gain the same in every month? The monthly costs are spread evenly over all orders."""
    month, out = held.test.bought_at.dt.strftime("%Y-%m").to_numpy(), []
    for name in sorted(set(month)):
        mask = month == name
        line = {"month": name, "orders": int(mask.sum()), "step_one_days": held.group(mask, held.step_one)["avg_days"], "steps": {}}
        for one, row in zip(played, rows):
            result = one["result"][mask]
            saved = float((held.step_one[mask] - result.days).mean())
            extra = float((result.parcels + result.trucks + result.handling - held.test.freight.to_numpy()[mask]).mean()) + one["building"] + one["stock"]
            line["steps"][str(row["count"])] = {"days_saved": round(saved, 4), "reais_per_day": round(extra / saved, 2)}
        out.append(line)
    return out


def late_sellers(case, held):
    """Step one: how much of the lost time comes from few sellers? They are picked with what was known on the decision day."""
    late = lambda orders: orders.prep_days.to_numpy() - reroute.quick_wait(orders, case.assume)
    past = case.world.orders
    past = past[(past.bought_at >= case.day - pd.Timedelta(days=RECENT_DAYS)) & (past.handed_at < case.day)]
    before = pd.Series(late(past)).groupby(past.seller_id.to_numpy()).sum().sort_values(ascending=False, kind="stable")
    now, theirs = late(held.test), held.test.seller_id.isin(before.index[:SELLERS]).to_numpy()
    return {"sellers": int(held.test.seller_id.nunique()), "picked": SELLERS,
            "share_of_the_lost_days": round(float(now[theirs].sum() / now.sum()), 4), "share_of_the_orders": round(float(theirs.mean()), 4)}


def third_party(first):
    """The first warehouse run by somebody else who asks one fee per parcel, handling included."""
    parts, through = first["cost_parts"], first["through_warehouse"]
    others = first["extra_cost"] - parts["building"] - parts["handling"]
    return {"own_building_per_parcel": round((parts["building"] + parts["handling"]) / through, 2),
            "by_fee": [{"fee": fee, "extra_cost": round(others + through * fee, 4), "reais_per_day": round((others + through * fee) / first["days_saved"], 2)} for fee in FEES]}


def pick_ups(held, step, played, row):
    """Collecting goods from the sellers is not in the costs. How many stops would it take, if every seller is visited at most once a week?"""
    leaves = played["leaves"]
    stops = held.test[leaves].groupby([held.week[leaves], held.test.to_state[leaves].map(step["serve_by_state"])]).seller_id.nunique().sum()
    month = stops / WEEKS * network.WEEKS_PER_MONTH * len(held.ids) / len(held.test)
    return {"stops_per_month": round(float(month)), "extra_reais_per_day_if_a_stop_costs_10": round(10 * float(month) / held.monthly_orders / row["days_saved"], 2)}


def heaviest_lane(held, step, leaves):
    """Tonnes a week on the fullest lane from the sellers of one state to one warehouse. All transport to
    the warehouses is priced as shared trucks; that is right as long as no lane fills a truck of its own."""
    tonnes = held.test.kg.to_numpy() / 1000 * leaves / WEEKS * len(held.ids) / len(held.test)
    lane = held.test.from_state + ">" + held.test.to_state.map(step["serve_by_state"]).fillna("")
    return round(float(pd.Series(tonnes).groupby(lane.to_numpy()).sum().max()), 3)


def main():
    case = load_case()
    held, plans = HeldOut(case), frozen_plans()
    test, real = held.test, held.test.total_days.to_numpy()
    everything = {name: held.play(step) for name, step in plans.items()}
    reports = [held.report(plans[name], one) for name, one in everything.items()]
    rows = one_row_per_count(reports)
    steps, played = [plans[r["name"]] for r in rows], [everything[r["name"]] for r in rows]
    late = test.prep_days.to_numpy() > reroute.quick_wait(test, case.assume) + 1e-9

    # half of the late orders comply: every order counts once as late as today and once in time
    half = np.concatenate([real, held.step_one])
    days_of = lambda d: {"avg_days": round(float(d.mean()), 4), "p90_days": round(float(np.quantile(d, 0.9)), 3), "share_in_time": round(float((d <= case.assume["service_days"]).mean()), 5)}
    # the upper bound: every order of the served states leaves from the warehouse, as if nothing were ever missing
    bound = {str(s["count"]): days_of(np.where(np.isnan(one["route"]["days"]), held.step_one, one["route"]["days"])) for s, one in zip(steps, played)}

    lists = []
    for units in (1, 2, 3, 5):
        assume = {**case.assume, "popular_min_units": units}
        row = held.report(steps[0], held.play(steps[0], assume))
        lists.append({"min_units": units, "products": len(case.world.list_of(case.day.date(), assume)[0]),
                      **{k: row[k] for k in ("on_the_list", "in_stock", "through_warehouse", "avg_days", "days_saved", "extra_cost", "reais_per_day")}})

    per_state = pd.DataFrame({"today": real, "step_one": held.step_one, **{str(s["count"]): one["result"].days for s, one in zip(steps, played)}})
    limit = case.assume["service_days"]
    by_state = {s: {k: [round(float(v.mean()), 2), round(float((v <= limit).mean()), 3)] for k, v in part.items()} for s, part in per_state.groupby(test.to_state.to_numpy())}

    save_json("replay.json", {
        "orders": len(test), "orders_on_the_shelves_test": len(held.ids), "weeks": WEEKS, "all_orders_per_month": round(held.monthly_orders, 1),
        "today": {**held.summary(real), **{k: round(float(test[k].mean()), 3) for k in ("prep_days", "transit_days", "km")}},
        "step_one": held.summary(held.step_one), "step_one_if_half_of_the_late_orders_comply": days_of(half),
        "already_quick": round(float(1 - late.mean()), 4), "late_sellers": late_sellers(case, held),
        "steps": rows, "best_by_price": [{"from": round(price, 3), "count": n} for price, n in network.best_by_price([0.0] + [r["extra_cost"] for r in rows], [0.0] + [r["days_saved"] for r in rows])],
        "choices_for_the_second": second_choices(plans, reports, rows[0]),
        "upper_bound": bound, "customers": {str(s["count"]): held.customers(s, one) for s, one in zip(steps, played)},
        "by_month": by_month(held, played, rows), "lists_for_the_first_warehouse": lists,
        "third_party": third_party(rows[0]), "pick_ups": pick_ups(held, steps[0], played[0], rows[0]),
        "heaviest_lane_tonnes_per_week": heaviest_lane(held, steps[-1], played[-1]["leaves"]),
        "by_state": by_state,
    })
    for r in rows:
        print(r["warehouses"], {k: r[k] for k in ("avg_days", "p90_days", "share_in_time", "extra_cost", "days_saved", "reais_per_day", "reais_per_day_last_step", "in_stock", "on_the_list", "through_warehouse")})


if __name__ == "__main__":
    main()

"""Step 5: judge the plan that was frozen on the decision day with the real orders of the next 20 weeks."""
from collections import Counter

import numpy as np
import pandas as pd

from common import Shop, ladder, load_case
from ecomnet import network, replay, reroute
from ecomnet.settings import QUICK, read_json, save_json
from step4_network import THRESHOLDS

WEEKS = 20
FEES = (10, 20, 30, 40)            # reais per parcel that a third-party warehouse might ask
# step one: how much would it help to start with the sellers who lost the most days in the last 90 days?
SELLERS, RECENT_DAYS = 5 if QUICK else 100, 90
OPENED_EARLIER = "2017-10-02"      # half a year before the decision day
# the pilot, opened on the first Monday of other months: how many goods are missing in its first weeks?
PILOT_WEEKS = 8
PILOT_DAYS = ("2018-03-05", "2018-05-07") if QUICK else ("2017-08-07", "2017-09-04", "2017-10-02", "2017-11-06", "2017-12-04", "2018-01-01", "2018-02-05", "2018-03-05", "2018-04-02", "2018-05-07", "2018-06-04")


class HeldOut:
    """The held-out weeks: everything that is the same for all plans. The warehouses open on the decision day,
    or on `opened`; costs, days and goods only count from the decision day on."""

    def __init__(self, case, opened=None):
        self.case, self.assume, self.test = case, case.assume, case.test
        self.start, self.end = case.world.config["periods"]["decision_day"], case.world.config["periods"]["test_until"]
        self.first = opened or self.start
        # the shelves see every order, also those that cannot be used to measure days
        self.ids, self.states, self.orders = case.world.order_list(self.first, self.end)
        self.day = np.array([day for day, _ in self.orders]) - (pd.Timestamp(self.start) - pd.Timestamp(self.first)).days     # 0: decision day
        self.place = pd.Series(np.arange(len(self.ids)), index=self.ids)[self.test.order_id].to_numpy()     # test order -> number in that list
        weekly = case.world.weekly
        self.monthly_orders = float(weekly[weekly.index >= case.day].to_numpy().sum()) / WEEKS * network.WEEKS_PER_MONTH
        self.week = self.test.bought_at.dt.to_period("W-SUN").dt.start_time.to_numpy()
        self.step_one = reroute.quick_seller_days(self.test, self.assume)

    def summary(self, days):
        """Days without any warehouse: only the seller's own freight counts."""
        nobody, nowhere = np.zeros(len(days), dtype=bool), dict.fromkeys(("days", "freight"), np.nan)
        return replay.summary(replay.outcome(self.test, days, nobody, nowhere), self.assume["service_days"])

    def play(self, step, assume=None):
        """One plan against real shelves: the result of every order, the costs and what happened in the warehouses."""
        assume, serve, case = assume or self.assume, step["serve_by_state"], self.case
        shop = Shop(case.world, assume, serve, case.share, self.first, self.end, since=self.start)
        found, listed, goods = shop.play(self.states, self.orders)
        leaves = found[self.place]
        route = replay.from_warehouses(self.test, serve, case.capitals, case.freight, case.days, assume)
        now, served = self.day >= 0, pd.Series(self.states).map(serve).notna().to_numpy()
        return {
            "result": replay.outcome(self.test, self.step_one, leaves, route, assume["fee_per_parcel"]), "leaves": leaves, "route": route,
            "costs": shop.costs(goods, self.monthly_orders), "found": found, "listed": listed, "shop": shop,
            "in_stock": float(found[listed & now].mean()), "on_the_list": float(listed[now].sum() / served[now].sum()), "found_share": float(found[now].mean()),
            "goods": goods, "leaving": shop.leaving_the_list(),
        }

    def report(self, step, played):
        """Everything is compared with step one. `reais_per_day`: extra cost divided by the days saved."""
        result, leaves = played["result"], played["leaves"]
        numbers = replay.summary(result, self.assume["service_days"], **played["costs"])
        saved = self.step_one - result.days.to_numpy()
        paid, monthly = (result.parcels + result.fee).to_numpy() - self.test.freight.to_numpy(), sum(played["costs"].values())
        extra = float(paid.mean()) + monthly
        draws = replay.redraw_weeks(self.week, np.column_stack([saved, paid]))
        return {
            "name": step["name"], "count": step["count"], "warehouses": step["warehouses"], **numbers,
            "extra_cost": extra, "days_saved": float(saved.mean()), "days_saved_95": replay.middle_95(draws[:, 0]),
            "reais_per_day": extra / float(saved.mean()), "reais_per_day_95": replay.middle_95((draws[:, 1] + monthly) / draws[:, 0]),
            "through_warehouse": float(leaves.mean()), "parcels_per_month": played["found_share"] * self.monthly_orders,
            "days_saved_per_parcel": float(saved[leaves].mean()), "extra_cost_per_parcel": extra / float(leaves.mean()), "price_of_the_goods_per_parcel": float(self.test.price[leaves].mean()),
            "in_stock": played["in_stock"], "on_the_list": played["on_the_list"], "products_leaving_the_list_per_month": played["leaving"], "goods": played["goods"],
        }

    def group(self, mask, days):
        days = days[mask]
        return {"avg_days": float(days.mean()), "share_in_time": float((days <= self.assume["service_days"]).mean())}

    def customers(self, step, played):
        """What do the customers of every warehouse notice? Also for its home state and for the parcels that left from it."""
        out, days, real = {}, played["result"].days.to_numpy(), self.test.total_days.to_numpy()
        where = self.test.to_state.map(step["serve_by_state"])
        for w in step["warehouses"]:
            served, home = (where == w).to_numpy(), (self.test.to_state == w).to_numpy()
            out[w] = {}
            for name, mask in (("served_states", served), ("home_state", home), ("parcels_from_the_warehouse", served & played["leaves"])):
                out[w][name] = {"orders": int(mask.sum()), "share_of_all_orders": float(mask.mean()), "today": self.group(mask, real),
                                "step_one": self.group(mask, self.step_one), "with_warehouse": self.group(mask, days)}
        return out


def last_step(row, before=None):
    """Price of a day for what was added last (a warehouse, or more goods), compared with the row before."""
    cost, saved = (before["extra_cost"], before["days_saved"]) if before else (0.0, 0.0)
    return (row["extra_cost"] - cost) / (row["days_saved"] - saved)


def second_cities(held, first, plans):
    """The first warehouse is there. What did each candidate for the second cost in the held-out weeks?"""
    rows = [(step, held.report(step, held.play(step))) for step in plans]
    return [{"city": step["warehouses"][-1], "planned_from_price": step["worth_it_from_price"], "extra_cost": row["extra_cost"],
             "days_saved": row["days_saved"], "reais_per_day_last_step": last_step(row, first)} for step, row in rows]


def by_month(held, played, rows):
    """Is the gain the same in every month? Freight and fees belong to the orders of the month; what the goods cost is
    spread evenly over all orders."""
    month, out = held.test.bought_at.dt.strftime("%Y-%m").to_numpy(), []
    for name in sorted(set(month)):
        mask = month == name
        line = {"month": name, "orders": int(mask.sum()), "step_one_days": held.group(mask, held.step_one)["avg_days"], "steps": {}}
        for one, row in zip(played, rows):
            result = one["result"][mask]
            saved = float((held.step_one[mask] - result.days).mean())
            extra = float((result.parcels + result.fee - held.test.freight.to_numpy()[mask]).mean()) + sum(one["costs"].values())
            line["steps"][str(row["count"])] = {"days_saved": saved, "reais_per_day": extra / saved}
        out.append(line)
    return out


def days_of(days, limit):
    return {"avg_days": float(days.mean()), "p90_days": float(np.quantile(days, 0.9)), "share_in_time": float((days <= limit).mean())}


def late_sellers(case, held):
    """Step one: how much of the lost time comes from few sellers, and what if only they comply? They are picked with
    what was known on the decision day: the largest number of late days, added up over all their orders."""
    late = lambda orders: orders.prep_days.to_numpy() - reroute.quick_wait(orders, case.assume)
    past = case.world.orders
    past = past[(past.bought_at >= case.day - pd.Timedelta(days=RECENT_DAYS)) & (past.handed_at < case.day)]
    lost = pd.Series(late(past)).groupby(past.seller_id.to_numpy()).agg(["sum", "size"])
    picked = lost["sum"].sort_values(ascending=False, kind="stable").index[:SELLERS]
    largest = lost["size"].sort_values(ascending=False, kind="stable").index[:SELLERS]
    now, theirs = late(held.test), held.test.seller_id.isin(picked).to_numpy()
    return {"sellers": int(held.test.seller_id.nunique()), "picked": SELLERS, "also_among_the_largest": len(set(picked) & set(largest)),
            "share_of_the_lost_days": float(now[theirs].sum() / now.sum()), "share_of_the_orders": float(theirs.mean()),
            "if_only_they_comply": days_of(np.where(theirs, held.step_one, held.test.total_days), case.assume["service_days"])}


def contracts(first, monthly_orders, own_month):
    """The first warehouse at other fees, and on a site of our own that costs `own_month` reais a month and no fee per
    parcel. The goods, the freight and the days stay the same."""
    through, fee = first["through_warehouse"], first["cost_parts"]["fee"]
    line = lambda extra: {"extra_cost": extra, "reais_per_day": extra / first["days_saved"], "extra_cost_per_parcel": extra / through}
    others = first["extra_cost"] - fee
    return {"by_fee": [{"fee": f, **line(others + through * f)} for f in FEES],
            "own_site": {"month": own_month, "site_per_parcel": own_month / monthly_orders / through, **line(others + own_month / monthly_orders)},
            "reais_per_day_if_1000_more_a_month": 1000 / monthly_orders / first["days_saved"]}


def pick_ups(first, monthly_orders):
    """Collecting goods from the sellers is not in the costs. How many stops would it take, if a seller with goods is visited once a week?"""
    month = sum(g["pick_ups"] for g in first["goods"].values()) / WEEKS * network.WEEKS_PER_MONTH
    return {"stops_per_month": month, "extra_reais_per_day_if_a_stop_costs_10": 10 * month / monthly_orders / first["days_saved"]}


def missing_goods(held, played):
    """Which product is missing most often in the first warehouse, and did it sell faster than planned?"""
    shop, (w, lists), wanted, gone, expected = played["shop"], next(iter(played["shop"].lists.items())), Counter(), Counter(), Counter()
    mine = np.flatnonzero((pd.Series(held.states).map(shop.serve) == w).to_numpy() & played["listed"])
    for i in mine:
        for product, units in held.orders[i][1].items():
            wanted[product] += units
            gone[product] += not played["found"][i]
    for (_, start, _), stop in zip(lists, [start for _, start, _ in lists[1:]] + [shop.days]):
        goods, shelves = held.case.world.list_of((shop.first + pd.Timedelta(days=start)).date(), shop.assume, w)
        for product, per_week in zip(goods.product_id, shelves.per_week):
            expected[product] += per_week * shop.sizes[w] * (stop - start) / 7
    (worst, times), = gone.most_common(1)
    missing = int((~played["found"][mine]).sum())
    return {"orders_on_the_list": len(mine), "missing": missing, "share_of_one_product": times / missing, "its_units_wanted": wanted[worst], "its_units_planned": expected[worst]}


def first_weeks(case, step):
    """The pilot opened on other days: share of the orders for listed goods that find an empty shelf, in the first four
    weeks, in all eight, and the highest running total since the opening, read once a week from week four on."""
    out = []
    for opened in PILOT_DAYS:
        end = pd.Timestamp(opened) + pd.Timedelta(weeks=PILOT_WEEKS)
        _, states, orders = case.world.order_list(opened, end.date())
        found, listed, _ = Shop(case.world, case.assume, step["serve_by_state"], case.share, opened, end).play(states, orders)
        gone, day = ~found[listed], np.array([day for day, _ in orders])[listed]
        running = [float(gone[day < 7 * week].mean()) for week in range(4, PILOT_WEEKS + 1)]
        out.append({"opened": opened, "orders_on_the_list": int(listed.sum()), "first_four_weeks": running[0], "all_weeks": running[-1], "highest_running_total": max(running)})
    return out


def main():
    case = load_case()
    held, steps = HeldOut(case), ladder()
    test, real, limit = held.test, held.test.total_days.to_numpy(), case.assume["service_days"]
    played = [held.play(step) for step in steps]
    rows = [held.report(step, one) for step, one in zip(steps, played)]
    for row, before in zip(rows, [None, *rows]):
        row["reais_per_day_last_step"] = last_step(row, before)
    late, own_month = test.prep_days.to_numpy() > reroute.quick_wait(test, case.assume) + 1e-9, case.world.config["own_site"]["month"]

    # half of the late orders comply: every order counts once as late as today and once in time
    half = np.concatenate([real, held.step_one])
    # the upper bound: every order of the served states leaves from the warehouse, as if nothing were ever missing
    bound = {str(s["count"]): days_of(np.where(np.isnan(one["route"]["days"]), held.step_one, one["route"]["days"]), limit) for s, one in zip(steps, played)}

    lists = []
    for units in THRESHOLDS:                                 # from a short to a long list
        assume = {**case.assume, "popular_min_units": units}
        row = held.report(steps[0], held.play(steps[0], assume))
        lists.append({"min_units": units, "products": len(case.world.list_of(held.start, assume, steps[0]["warehouses"][0])[0]),
                      **{k: row[k] for k in ("on_the_list", "in_stock", "through_warehouse", "parcels_per_month", "avg_days", "days_saved", "extra_cost", "extra_cost_per_parcel", "reais_per_day")},
                      "own_site_reais_per_day": contracts(row, held.monthly_orders, own_month)["own_site"]["reais_per_day"]})
    for row, before in zip(lists, [None, *lists]):
        row["reais_per_day_last_step"] = last_step(row, before)

    earlier = HeldOut(case, OPENED_EARLIER)
    earlier = earlier.report(steps[0], earlier.play(steps[0]))
    per_state = pd.DataFrame({"today": real, "step_one": held.step_one, **{str(s["count"]): one["result"].days for s, one in zip(steps, played)}})
    by_state = {s: {k: [float(v.mean()), float((v <= limit).mean())] for k, v in part.items()} for s, part in per_state.groupby(test.to_state.to_numpy())}

    save_json("replay.json", {
        "orders": len(test), "orders_on_the_shelves_test": len(held.ids), "weeks": WEEKS, "all_orders_per_month": held.monthly_orders,
        "today": {**held.summary(real), **{k: float(test[k].mean()) for k in ("prep_days", "transit_days", "km")}},
        "step_one": held.summary(held.step_one), "step_one_if_half_of_the_late_orders_comply": days_of(half, limit),
        "already_quick": float(1 - late.mean()), "late_sellers": late_sellers(case, held),
        "steps": rows, "best_by_price": [{"from": price, "count": n} for price, n in network.best_by_price([0.0] + [r["extra_cost"] for r in rows], [0.0] + [r["days_saved"] for r in rows])],
        "second_cities": second_cities(held, rows[0], sorted([s for s in steps if s["count"] == 2] + read_json("plan.json")["other_second_cities"], key=lambda s: s["worth_it_from_price"])),
        "upper_bound": bound, "customers": {str(s["count"]): held.customers(s, one) for s, one in zip(steps, played)},
        "by_month": by_month(held, played, rows), "lists_for_the_first_warehouse": lists,
        "contracts": contracts(rows[0], held.monthly_orders, own_month), "pick_ups": pick_ups(rows[0], held.monthly_orders),
        "opened_earlier": {"opened": OPENED_EARLIER, **{k: earlier[k] for k in ("days_saved", "extra_cost", "reais_per_day")}},
        "missing_goods": missing_goods(held, played[0]), "first_weeks_of_the_pilot": first_weeks(case, steps[0]),
        "by_state": by_state,
    })
    for r in rows:
        print(r["warehouses"], *(f"{k} {r[k]:.4f}" for k in ("avg_days", "p90_days", "share_in_time", "extra_cost", "days_saved", "reais_per_day", "reais_per_day_last_step", "in_stock", "on_the_list", "through_warehouse")))


if __name__ == "__main__":
    main()

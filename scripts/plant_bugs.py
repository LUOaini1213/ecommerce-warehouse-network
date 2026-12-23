"""Do the tests notice mistakes? Plant one deliberate bug at a time in a copy and run the tests there.

The copy lives in .planted/ (ignored by git) and is removed afterwards. The first run is a control
without any bug and must pass. Results go to results/planted_bugs.json.
"""
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import _path  # noqa: F401
import build_docs
from ecomnet.settings import ROOT, save_json

PLACE = ROOT / ".planted"
COPY = ("src", "sql", "config", "tests", "scripts", "results", "docs", "web", "data/raw_manifest.json", "README.md", "pytest.ini", "LICENSE")

# file, original text, planted text, what is wrong
BUGS = [
    # SQL
    ("sql/02_places.sql", "lat BETWEEN -34.0 AND 5.5 AND lng BETWEEN -74.0 AND -34.5", "lat IS NOT NULL", "坐标错点没有去掉"),
    ("sql/03_orders.sql", "WHEN i.sellers > 1 ", "WHEN i.sellers > 2 ", "多个卖家的订单混了进来"),
    ("sql/03_orders.sql", "WHEN zs.state <> s.state OR zc.state <> c.state ", "WHEN zs.state <> s.state ", "买家登记的州和邮编不一致的订单混了进来"),
    ("sql/03_orders.sql", "<= CAST(promised_at AS DATE)", "< CAST(promised_at AS DATE)", "承诺当天送到被算成迟到"),
    ("sql/03_orders.sql", "date_diff('second', least(paid_at, handed_at), handed_at)", "date_diff('second', bought_at, handed_at)", "等付款的时间重复计算"),
    ("sql/11_product_sales.sql", "INTERVAL 90 DAY", "INTERVAL 180 DAY", "商品销量的统计窗口错了"),
    ("sql/12_popular_orders.sql", "AND o.bought_at < m.month_start\n", "AND o.bought_at < m.month_start + INTERVAL 31 DAY\n", "畅销品清单用了未来的销量"),
    ("sql/16_by_weekday.sql", "isodow(o.handed_at) = d.weekday", "dayofweek(o.handed_at) = d.weekday", "周日被当成别的日子"),
    # formulas and periods
    ("src/ecomnet/data.py", "        & (orders.delivered_at < decision_day)\n", "", "学习期用了决策日还不知道的签收结果"),
    ("src/ecomnet/formulas.py", "+ self.per_extra_item * (np.asarray(items) - 1)", "+ self.per_extra_item * np.asarray(items)", "第一件商品也收加件费"),
    ("src/ecomnet/formulas.py", "np.where(same, self.same_state, 1.0)", "np.where(same, 1.0, self.same_state)", "同州系数用反"),
    ("src/ecomnet/formulas.py", "/ formula.shape(pick.km.to_numpy(), False))", "/ formula.shape(new_km, False))", "本地检查没有换距离"),
    ("src/ecomnet/formulas.py", "routes = routes[routes.n >= at_least]", "routes = routes[routes.n >= 0]", "订单太少的线路也参加比较"),
    ("src/ecomnet/formulas.py", "if len(new) >= at_least and len(old) >= at_least:", "if len(new) and len(old):", "几个包裹的地方也拿来比较"),
    ("src/ecomnet/formulas.py", "sample_weight=weight)", "sample_weight=None)", "重新抽样的权重没有用上"),
    # moving orders to a warehouse
    ("src/ecomnet/reroute.py", '"transit": orders.transit_days.to_numpy() * days.shape(km, same) / days.shape(old_km, old_same)', '"transit": days.shape(km, same)', "丢掉了每单自己的运气"),
    ("src/ecomnet/reroute.py", "before = orders.pay_days.to_numpy() + warehouse_wait(orders, assume)", "before = orders.pay_days.to_numpy()", "忘了仓库出库时间"),
    ("src/ecomnet/reroute.py", "pd.to_timedelta(orders.pay_days + ready_days, unit=\"D\")", "pd.to_timedelta(ready_days, unit=\"D\")", "备货从下单算起，没有等付款"),
    ("src/ecomnet/reroute.py", "np.where(day >= pickup_days, 7 - day, 0)", "0 * day", "周末也当作有人来取货"),
    ("src/ecomnet/reroute.py", 'np.minimum(orders.prep_days.to_numpy(), wait_for_carrier(orders, 1.0, assume["pickup_days_per_week"]))', 'wait_for_carrier(orders, 1.0, assume["pickup_days_per_week"])', "本来更快的卖家反而变慢"),
    ("src/ecomnet/reroute.py", 'distance_km(place["lat"], place["lng"], orders.from_lat, orders.from_lng)', 'distance_km(place["lat"], place["lng"], orders.to_lat, orders.to_lng)', "入仓距离算成了到客户的距离"),
    ("src/ecomnet/reroute.py", 'return np.minimum(whole_truck, assume["shared_truck_tonne_km"])', "return whole_truck", "货很少也要自己包一辆车"),
    ("src/ecomnet/reroute.py", 'np.clip(tonnes_per_week, 1e-6, assume["truck_full_tonnes"])', "np.maximum(tonnes_per_week, 1e-6)", "一辆车可以装无限多的货"),
    # stock
    ("src/ecomnet/stock.py", " * self.per_week[product] / self.price[product]", " * self.per_week[product]", "备货时不看价格"),
    ("src/ecomnet/stock.py", "np.column_stack([np.zeros(len(up_to)), up_to])[self.speed, levels]", "up_to[self.speed, levels]", "货架空了也算有货"),
    ("src/ecomnet/stock.py", "return demand_table(self.speeds * size * self.weeks * slower)", "return demand_table(self.speeds * size * self.weeks)", "补货变慢却不影响现货率"),
    ("src/ecomnet/stock.py", "out=np.ones_like(up_to)", "out=np.zeros_like(up_to)", "单量很大时最畅销的商品没有备货"),
    ("src/ecomnet/stock.py", "return ((up_to < self.rate).sum(axis=1) + 1)[self.speed]", "return (up_to < self.rate).sum(axis=1)[self.speed]", "严格的备法少备一件"),
    # the network model
    ("src/ecomnet/network.py", 'in_time = lambda days: days <= assume["service_days"]', 'in_time = lambda days: days <= assume["service_days"] + 1', "规划时 8 天也算 7 天内送到"),
    ("src/ecomnet/network.py", 'mix = {k: keep * tables[k] + (1 - keep) * today[k][:, None] for k in', "mix = {k: tables[k] for k in", "缺货的订单也按仓库发货算"),
    ("src/ecomnet/network.py", 'order_cost=mix["freight"] + linehaul + handling, within', 'order_cost=mix["freight"] + linehaul, within', "规划时忘了仓内处理费"),
    ("src/ecomnet/network.py", "np.maximum(1.0, wanted[plan.open])", "wanted[plan.open]", "场地可以租得比一块还小"),
    ("src/ecomnet/network.py", "h.addConstr(serves[s][w] <= opened[w])", "h.addConstr(serves[s][w] <= 1)", "没开的仓也能发货"),
    ("src/ecomnet/network.py", "for s in S for w in W) >= target)", "for s in S for w in W) >= 0.9 * target)", "求解器把时效目标放松一成"),
    ("src/ecomnet/network.py", "load = sum(float(problem.weekly_orders[s] * problem.headroom) * serves[s][w] for s in S)", "load = sum(float(problem.weekly_orders[s]) * serves[s][w] for s in S)", "租场地时忘了留余量"),
    ("src/ecomnet/network.py", "        cost = total_cost(problem, plan)\n        out.append((cost, plan))", "        cost = running_cost(problem, plan)\n        out.append((cost, plan))", "比较仓数时忘了备货和货车装载"),
    ("src/ecomnet/network.py", 'cost += linehaul_cost(problem, plan) - average(problem, plan, problem.detail["linehaul"])', "cost += 0.0", "总费用没有按实际装载算货车"),
    ("src/ecomnet/network.py", "return problem.volume * load[plan.open] / load.sum()", "return load[plan.open] / load.sum()", "单量变大，备货却不变"),
    ("src/ecomnet/network.py", '+ problem.detail["handling"] + trucks + rent', '+ problem.detail["handling"] + trucks', "最低可能费用忘了场地租金"),
    ("src/ecomnet/network.py", "    for _ in range(30):\n        middle", "    for _ in range(0):\n        middle", "盈亏平衡点只取到表格的下一格"),
    ("src/ecomnet/network.py", "home = int((weekly_orders @ self.tonnes).argmax())", "home = 0", "平均运价取自别的州的仓"),
    ("src/ecomnet/network.py", "more, fewer = [k for k in counts if k >= n], [k for k in counts if k < n]", "more, fewer = [k for k in counts if k == n], [k for k in counts if k < n]", "只看正好几个仓，漏掉更多仓先划算的情况"),
    ("src/ecomnet/network.py", "return solve(problem, count, speed - 1e-6), False", "return solve(problem, count, fastest=True), False", "同样快的方案里没有挑最便宜的"),
    ("src/ecomnet/network.py", "        _, s, w = min(moves)\n", "        _, s, w = max(moves)\n", "提速时先挑最贵的州"),
    ("src/ecomnet/network.py", "cost, w, candidate = min(ready, key=lambda r: r[:2])", "cost, w, candidate = ready[0]", "贪心法随便加了一个仓"),
    ("src/ecomnet/network.py", "        tries += [(now - {v}) | {w} for v in now for w in others]\n", "", "局部搜索不会换城市"),
    ("src/ecomnet/network.py", "        found += [p for p in moved if target is None or service(problem, p.serve) >= target - SMALL]\n", "", "局部搜索不会给一个州换仓"),
    # demand
    ("src/ecomnet/demand.py", "method(table.iloc[:t], horizon)", "method(table.iloc[:t + 1], horizon)", "预测时偷看了一周"),
    ("src/ecomnet/demand.py", "if pd.Timestamp(first) <= week <= last]", "if pd.Timestamp(first) <= week <= last][::4]", "只挑几周当起点来比较预测方法"),
    ("src/ecomnet/demand.py", "values[len(values) - YEAR + h]", "values[len(values) - YEAR + h + 1]", "去年同期错位一周"),
    ("src/ecomnet/demand.py", "level = alpha * row + (1 - alpha) * level", "level = (1 - alpha) * row + alpha * level", "平滑系数用反"),
    # replay
    ("src/ecomnet/replay.py", '"linehaul": via * route["linehaul"]', '"linehaul": route["linehaul"]', "直发的订单也付入仓运输费"),
    ("src/ecomnet/replay.py", 'return orders.kg.to_numpy() / 1000.0 * route["seller_km"]', 'return orders.kg.to_numpy() / 1000.0 * route["km"]', "重放时入仓运输用成了到客户的距离"),
    ("src/ecomnet/replay.py", "/ 1000.0 * scale / weeks", "/ 1000.0 / weeks", "货车没有算上不能重放的订单"),
    ("src/ecomnet/replay.py", "(limit / load).clip(upper=1.0)", "(load / limit).clip(upper=1.0)", "超载比例算反"),
    ("src/ecomnet/replay.py", "return np.floor(clock + total_days) <= orders.promised_days.to_numpy()", "return total_days <= orders.promised_days.to_numpy()", "承诺日期没有按日历天算"),
    ("src/ecomnet/replay.py", '.groupby("week").d.agg(["sum", "size"])', '.groupby(level=0).d.agg(["sum", "size"])', "重新抽样时没有按整周抽"),
    ("src/ecomnet/replay.py", 'parts["building"] = monthly_building / monthly_orders', 'parts["building"] = monthly_building', "整月的场地费算到每一单头上"),
    ("src/ecomnet/replay.py", "total = np.cumsum(weights[order])", "total = np.cumsum(np.ones(len(order)))", "算分位数时忘了权重"),
    # simulation
    ("src/ecomnet/simulate.py", " & (week >= stress.first_week) & (week < stress.last_week))\n        key", ")\n        key", "仓停四周变成一直停"),
    ("src/ecomnet/simulate.py", "rate = network.in_stock_slow if stress.slow else network.in_stock", "rate = network.in_stock", "模拟里补货变慢却不缺货"),
    ("src/ecomnet/simulate.py", "house = prep + (house - prep) * slow_rule(network.km[pick])", "house = prep + (house - prep)", "从仓库发出的包裹没有变慢"),
    ("src/ecomnet/simulate.py", "running_number(key[rows]) + 1 > network.capacity[where[rows]]", "running_number(key[rows]) > 2 * network.capacity[where[rows]]", "处理能力被放大一倍"),
    ("src/ecomnet/simulate.py", "return path / swings.mean()", "return path", "模拟的平均单量高于预测"),
    # diagnosis
    ("src/ecomnet/diagnose.py", "for k in range(1, PAST_PERIODS + 1) if period - k in periods]", "for k in range(-1, PAST_PERIODS) if period - k in periods]", "报警时看到了以后的月份"),
    ("src/ecomnet/diagnose.py", "quiet = [p for p in window if p not in flagged_before]", "quiet = window", "变慢的月份被当成正常"),
    ("src/ecomnet/diagnose.py", "return max(rule.smallest_excess, rule.noise_width * noise)", "return rule.smallest_excess", "小线路的正常波动也报警"),
    ("src/ecomnet/diagnose.py", "if seller_share > road_share:", "if seller_share < road_share:", "卖家和运输的责任说反"),
    ("src/ecomnet/diagnose.py", "rng.uniform(*sizes.slower)", "rng.uniform(1.4, 2.0)", "说是小问题，埋进去的却是大问题"),
    # scripts: only the run on invented data can notice these
    ("scripts/step3_demand.py", "pd.to_datetime(result.start) + pd.Timedelta(weeks=HORIZON) <= decision_day", "pd.to_datetime(result.start) <= decision_day", "决策日还不知道的结果也用来选方法"),
    ("scripts/step4_network.py", 'today = target / case.assume["service_multiple"]', "today = target", "比较简单规则时目标定得过高"),
    ("scripts/step5_replay.py", "networks[BOTH], both_result, _ = run(recommended, popular, quick)", "networks[BOTH], both_result, _ = run(recommended, popular)", "合并的方案里漏了第一步"),
    ("scripts/step5_replay.py", "network.average_tables(test, moved, case.places, a)", "network.average_tables(case.learn, case.moved, case.places, a)", "事后检查用的还是学习期的订单"),
    ("scripts/step5_replay.py", "loads = replay.lane_loads(case.test, route, via, WEEKS, scale)", "loads = replay.lane_loads(case.test, route, via, 1, scale)", "20 周的货装在一周的车上"),
    ("scripts/step8_web.py", 'return real["parcel_freight"] + trucks + real["handling"] + rent', 'return real["parcel_freight"] + real["handling"]', "最低可能费用漏了货车和场地"),
    ("scripts/step4_network.py", 'return case.assume["service_multiple"] * today_average(', 'return 0.9 * case.assume["service_multiple"] * today_average(', "规划脚本把目标放松一成"),
    ("scripts/step4_network.py", 'r["keeps_target"] = net.service(problem, tried.serve) >= target', 'r["keeps_target"] = True', "换仓后不达标的州也说可以换"),
    ("scripts/step4_network.py", '"extra_cost_per_order": round(float(extra / problem.share[s]), 3)', '"extra_cost_per_order": round(float(extra), 3)', "换仓多花的钱摊到了所有订单上"),
    ("scripts/step4_network.py", "wait = reroute.wait_for_carrier(case.learn, ready, pickup).mean()", "wait = reroute.wait_for_carrier(case.learn, ready, 7).mean()", "平均交货时间没有算周末"),
    ("scripts/step4_network.py", "problem.shelves.equal_levels(s)) for s in sizes", "problem.shelves.cheapest_levels(s)) for s in sizes", "严格的备法其实并不严格"),
    ("scripts/step4_network.py", "float(np.sqrt(sizes / sizes.sum()).sum())", "float((sizes / sizes.sum()).sum())", "平方根规律忘了开平方"),
    ("scripts/step4_network.py", "weight = np.bincount(rng.integers(0, len(weeks), len(weeks)), minlength=len(weeks))[week].astype(float)", "weight = np.ones(len(week))", "说是重新抽样，其实每次都一样"),
    ("scripts/step5_replay.py", 'via = a["in_stock_rate"] * by_order', "via = 1.0 * by_order", "重放脚本忘了缺货的订单"),
    ("scripts/step5_replay.py", "shelves = case.shelves(popular_only=not everything)", "shelves = case.shelves()", "只放畅销品却按全部商品算库存"),
    ("scripts/step5_replay.py", 'target, twice = speed_target(case), a["service_multiple"] * today', 'target = twice = a["service_multiple"] * today', "事后检查没有用决策日的目标"),
    ("scripts/step6_stress.py", "monthly_cost=network.building_month(base, frozen) + network.stock_month(base, frozen)", "monthly_cost=network.building_month(base, frozen)", "模拟里忘了库存费用"),
    ("scripts/step6_stress.py", "late = [shelves.found(size, shelves.cheapest_levels(size), slower) for size in sizes]", 'late = [a["in_stock_rate"] for size in sizes]', "补货变慢，现货率却照旧"),
    ("scripts/step8_web.py", "orders = self.monthly * volume", "orders = self.monthly", "网页的费用曲线没有把场地费摊到更多订单"),
    ("scripts/step8_web.py", "reroute.truck_price(tonnes * volume, self.case.assume)", "reroute.truck_price(tonnes, self.case.assume)", "网页的费用曲线里货车一直装不满"),
    ("scripts/step7_diagnose.py", '"ten_slow_weeks_from_12_february": between("2018-02-12", "2018-04-23")', '"ten_slow_weeks_from_12_february": between("2018-04-23", "2018-05-28")', "报警很多的十周没有写出来"),
    ("scripts/run_all.py", 'env={**os.environ, "PYTHONUTF8": "1"}', "env=dict(os.environ)", "中文 Windows 上看不到出错原因"),
]


def run_copy(number, bug):
    """Copy the project, plant the bug, run the tests. Returns (passed, last line)."""
    folder = PLACE / f"copy{number:02d}"
    for name in COPY:
        source, target = ROOT / name, folder / name
        if source.is_dir():
            shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    if bug is not None:
        file, old, new, _ = bug
        text = (folder / file).read_text(encoding="utf-8")
        if text.count(old) != 1:
            raise SystemExit(f"{file}: the original text must appear exactly once: {old!r}")
        (folder / file).write_text(text.replace(old, new), encoding="utf-8", newline="\n")
    done = subprocess.run([sys.executable, "-m", "pytest", "-x"], cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace")
    shutil.rmtree(folder, ignore_errors=True)
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    return done.returncode == 0, "\n".join(lines[-3:])


def main():
    shutil.rmtree(PLACE, ignore_errors=True)
    began = time.time()
    passed, tail = run_copy(0, None)
    seconds = round(time.time() - began, 1)
    if not passed:
        sys.exit("the control run without a bug fails:\n" + tail)
    tests = int(re.search(r"(\d+) passed", tail).group(1))
    print(f"control: {tests} tests pass in {seconds} s", flush=True)
    rows = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for bug, (survived, tail) in zip(BUGS, pool.map(lambda job: run_copy(*job), enumerate(BUGS, start=1))):
            failed = re.search(r"FAILED (\S+)", tail)
            if not survived and not failed:                 # broken syntax would be a fake catch
                raise SystemExit(f"{bug[3]}: the planted text breaks the code instead of changing it\n{tail}")
            rows.append({"file": bug[0], "bug": bug[3], "caught": not survived, "first_failing_test": failed.group(1) if failed else None})
            print("caught " if not survived else "MISSED ", bug[0], bug[3], rows[-1]["first_failing_test"] or "", flush=True)
    shutil.rmtree(PLACE, ignore_errors=True)
    save_json("planted_bugs.json", {"tests": tests, "control_seconds": seconds, "planted": len(rows), "caught": sum(r["caught"] for r in rows), "bugs": rows})
    print(sum(r["caught"] for r in rows), "of", len(rows), "caught;", round(time.time() - began), "s")
    build_docs.main()                                       # the documents quote these numbers


if __name__ == "__main__":
    main()

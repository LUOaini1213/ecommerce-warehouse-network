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
from ecomnet.settings import ROOT, save_json

PLACE = ROOT / ".planted"
COPY = ("src", "sql", "config", "tests", "scripts", "results", "docs", "web", "data/raw_manifest.json", "README.md", "pytest.ini", "LICENSE")

# file, original text, planted text, what is wrong
BUGS = [
    ("sql/02_places.sql", "lat BETWEEN -34.0 AND 5.5 AND lng BETWEEN -74.0 AND -34.5", "lat IS NOT NULL", "坐标错点没有去掉"),
    ("sql/03_orders.sql", "WHEN i.sellers > 1 ", "WHEN i.sellers > 2 ", "多个卖家的订单混了进来"),
    ("sql/03_orders.sql", "<= CAST(promised_at AS DATE)", "< CAST(promised_at AS DATE)", "承诺当天送到被算成迟到"),
    ("sql/03_orders.sql", "date_diff('second', least(paid_at, handed_at), handed_at)", "date_diff('second', bought_at, handed_at)", "等付款的时间重复计算"),
    ("sql/11_product_sales.sql", "INTERVAL 90 DAY", "INTERVAL 180 DAY", "商品销量的统计窗口错了"),
    ("sql/12_popular_orders.sql", "AND o.bought_at < m.month_start\n", "AND o.bought_at < m.month_start + INTERVAL 31 DAY\n", "畅销品清单用了未来的销量"),
    ("src/ecomnet/data.py", "        & (orders.delivered_at < decision_day)\n", "", "学习期用了决策日还不知道的签收结果"),
    ("src/ecomnet/formulas.py", "+ self.per_extra_item * (np.asarray(items) - 1)", "+ self.per_extra_item * np.asarray(items)", "第一件商品也收加件费"),
    ("src/ecomnet/formulas.py", "np.where(same, self.same_state, 1.0)", "np.where(same, 1.0, self.same_state)", "同州系数用反"),
    ("src/ecomnet/formulas.py", "/ formula.shape(pick.km.to_numpy(), False))", "/ formula.shape(new_km, False))", "本地检查没有换距离"),
    ("src/ecomnet/formulas.py", "routes = routes[routes.n >= at_least]", "routes = routes[routes.n >= 0]", "订单太少的线路也参加比较"),
    ("src/ecomnet/reroute.py", '"transit": orders.transit_days.to_numpy() * days.shape(km, same) / days.shape(old_km, old_same)', '"transit": days.shape(km, same)', "丢掉了每单自己的运气"),
    ("src/ecomnet/reroute.py", 'assume["warehouse_dispatch_days"] + transit', "transit", "忘了仓库出库时间"),
    ("src/ecomnet/reroute.py", 'distance_km(place["lat"], place["lng"], orders.from_lat, orders.from_lng)', 'distance_km(place["lat"], place["lng"], orders.to_lat, orders.to_lng)', "干线距离算成了到客户的距离"),
    ("src/ecomnet/stock.py", "return float(np.sqrt(shares / shares.sum()).sum())", "return float((shares / shares.sum()).sum())", "仓多了备用库存却不增加"),
    ("src/ecomnet/stock.py", 'np.sqrt(per_week * assume["replenish_weeks"])', 'np.sqrt(per_week) * assume["replenish_weeks"]', "补货时间没有开平方"),
    ("src/ecomnet/network.py", "mix = {k: keep * tables[k] + (1 - keep) * today[k][:, None] for k in tables}", "mix = {k: tables[k] for k in tables}", "缺货的订单也按仓库发货算"),
    ("src/ecomnet/network.py", "np.maximum(1.0, wanted[plan.open])", "wanted[plan.open]", "场地可以租得比一块还小"),
    ("src/ecomnet/network.py", "h.addConstr(serves[s][w] <= opened[w])", "h.addConstr(serves[s][w] <= 1)", "没开的仓也能发货"),
    ("src/ecomnet/network.py", "for s in S for w in W) >= target)", "for s in S for w in W) >= 0.9 * target)", "时效目标被放松一成"),
    ("src/ecomnet/network.py", "        cost = total_cost(problem, plan)\n        if cost < best_cost - SMALL:", "        cost = running_cost(problem, plan)\n        if cost < best_cost - SMALL:", "选仓数时忘了备用库存"),
    ("src/ecomnet/network.py", "        _, s, w = min(moves)\n", "        _, s, w = max(moves)\n", "提速时先挑最贵的州"),
    ("src/ecomnet/demand.py", "method(table.iloc[:t], horizon)", "method(table.iloc[:t + 1], horizon)", "预测时偷看了一周"),
    ("src/ecomnet/demand.py", "values[len(values) - YEAR + h]", "values[len(values) - YEAR + h + 1]", "去年同期错位一周"),
    ("src/ecomnet/demand.py", "level = alpha * row + (1 - alpha) * level", "level = (1 - alpha) * row + alpha * level", "平滑系数用反"),
    ("src/ecomnet/replay.py", '"linehaul": via * route["linehaul"]', '"linehaul": route["linehaul"]', "直发的订单也付干线费"),
    ("src/ecomnet/replay.py", "(limit / load).clip(upper=1.0)", "(load / limit).clip(upper=1.0)", "超载比例算反"),
    ("src/ecomnet/replay.py", "return np.floor(clock + total_days) <= orders.promised_days.to_numpy()", "return total_days <= orders.promised_days.to_numpy()", "承诺日期没有按日历天算"),
    ("src/ecomnet/replay.py", '.groupby("week").d.agg(["sum", "size"])', '.groupby(level=0).d.agg(["sum", "size"])', "重新抽样时没有按整周抽"),
    ("src/ecomnet/simulate.py", " & (week >= stress.first_week) & (week < stress.last_week))\n        key", ")\n        key", "仓停四周变成一直停"),
    ("src/ecomnet/simulate.py", "rate = network.in_stock_slow if stress.slow else network.in_stock", "rate = network.in_stock", "补货变慢却不缺货"),
    ("src/ecomnet/simulate.py", "running_number(key[rows]) + 1 > network.capacity[where[rows]]", "running_number(key[rows]) > 2 * network.capacity[where[rows]]", "处理能力被放大一倍"),
    ("src/ecomnet/diagnose.py", "for k in range(1, PAST_PERIODS + 1) if period - k in periods]", "for k in range(-1, PAST_PERIODS) if period - k in periods]", "报警时看到了以后的月份"),
    ("src/ecomnet/diagnose.py", "quiet = [p for p in window if p not in flagged_before]", "quiet = window", "变慢的月份被当成正常"),
    ("src/ecomnet/diagnose.py", "return max(rule.smallest_excess, rule.noise_width * noise)", "return rule.smallest_excess", "小线路的正常波动也报警"),
    ("src/ecomnet/diagnose.py", "if seller_share > road_share:", "if seller_share < road_share:", "卖家和运输的责任说反"),
    ("src/ecomnet/network.py", "load = sum(float(problem.weekly_orders[s] * problem.headroom) * serves[s][w] for s in S)", "load = sum(float(problem.weekly_orders[s]) * serves[s][w] for s in S)", "租场地时忘了留余量"),
    ("src/ecomnet/network.py", "cost, w, candidate = min(ready, key=lambda r: r[:2])", "cost, w, candidate = ready[0]", "贪心法随便加了一个仓"),
    ("src/ecomnet/network.py", "        tries += [(now - {v}) | {w} for v in now for w in others]\n", "", "局部搜索不会换城市"),
    ("src/ecomnet/stock.py", "late = planned * slower", "late = planned", "补货变慢却不影响现货率"),
    ("src/ecomnet/replay.py", 'parts["building"] = monthly_building / monthly_orders', 'parts["building"] = monthly_building', "整月的场地费算到每一单头上"),
    ("src/ecomnet/replay.py", "total = np.cumsum(weights[order])", "total = np.cumsum(np.ones(len(order)))", "算分位数时忘了权重"),
    ("src/ecomnet/simulate.py", "return path / swings.mean()", "return path", "模拟的平均单量高于预测"),
    ("src/ecomnet/formulas.py", "if len(new) >= at_least and len(old) >= at_least:", "if len(new) and len(old):", "几个包裹的地方也拿来比较"),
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


if __name__ == "__main__":
    main()

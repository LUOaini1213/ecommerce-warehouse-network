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
    ("sql/03_orders.sql", "date_diff('second', least(paid_at, handed_at), handed_at)", "date_diff('second', bought_at, handed_at)", "等付款的时间重复计算"),
    ("sql/07_by_weekday.sql", "isodow(o.handed_at) = d.weekday", "dayofweek(o.handed_at) = d.weekday", "周日被当成别的日子"),
    ("sql/10_product_sales.sql", "INTERVAL 90 DAY", "INTERVAL 180 DAY", "商品销量的统计窗口错了"),
    ("sql/10_product_sales.sql", "mode(s.state ORDER BY s.state)", "min(s.state)", "几个州都有卖家时，没有取卖得最多的州"),
    ("sql/11_popular_orders.sql", "AND o.bought_at < m.fixed_on\n", "AND o.bought_at < m.month_start\n", "清单提前定，却用了后来才知道的销量"),
    ("sql/12_order_lines.sql", "WHERE o.bought_at >=", "WHERE o.status = 'delivered' AND o.bought_at >=", "后来取消的订单没有占用货架"),
    ("sql/14_map_points.sql", "HAVING count(*) FILTER (WHERE n.state = c.state) > 0 OR", "HAVING true OR", "坐标登记错的格子也画在地图上"),
    # formulas, periods, saving
    ("src/ecomnet/data.py", "        & (orders.delivered_at < decision_day)\n", "", "学习期用了决策日还不知道的签收结果"),
    ("src/ecomnet/formulas.py", "+ self.per_extra_item * (np.asarray(items) - 1)", "+ self.per_extra_item * np.asarray(items)", "第一件商品也收加件费"),
    ("src/ecomnet/formulas.py", "np.where(same, self.same_state, 1.0)", "np.where(same, 1.0, self.same_state)", "同州系数用反"),
    ("src/ecomnet/formulas.py", "/ formula.shape(pick.km.to_numpy(), False))", "/ formula.shape(new_km, False))", "本地检查没有换距离"),
    ("src/ecomnet/formulas.py", "routes = routes[routes.n >= at_least]", "routes = routes[routes.n >= 0]", "订单太少的线路也参加比较"),
    ("src/ecomnet/formulas.py", "sample_weight=weight)", "sample_weight=None)", "重新抽样的权重没有用上"),
    ("src/ecomnet/formulas.py", "alike = real.reindex(planned.kind)", "alike = real", "和真实本地包裹比的时候没有按重量配比"),
    ("src/ecomnet/settings.py", "return round(value, 6) if", "return round(value, 2) if", "结果先舍入到两位小数，文档里又舍入一次"),
    # moving orders to a warehouse, step one
    ("src/ecomnet/reroute.py", '"transit": orders.transit_days.to_numpy() * days.shape(km, same) / days.shape(old_km, old_same)', '"transit": days.shape(km, same)', "丢掉了每单自己的运气"),
    ("src/ecomnet/reroute.py", "before = orders.pay_days.to_numpy() + warehouse_wait(orders, assume)", "before = orders.pay_days.to_numpy()", "忘了仓库出库时间"),
    ("src/ecomnet/reroute.py", "np.where(day >= pickup_days, 7 - day, 0)", "0 * day", "周末也当作有人来取货"),
    ("src/ecomnet/reroute.py", 'np.minimum(orders.prep_days.to_numpy(), wait_for_carrier(orders, 1.0, assume["pickup_days_per_week"]))', 'wait_for_carrier(orders, 1.0, assume["pickup_days_per_week"])', "本来更快的卖家反而变慢"),
    ("src/ecomnet/reroute.py", 'distance_km(place["lat"], place["lng"], orders.from_lat, orders.from_lng)', 'distance_km(place["lat"], place["lng"], orders.to_lat, orders.to_lng)', "入仓距离算成了到客户的距离"),
    ("src/ecomnet/reroute.py", "return goods.kg.to_numpy() / 1000.0 * km", "return km / 1000.0", "入仓运输不看货有多重"),
    # stock
    ("src/ecomnet/stock.py", " * self.per_week[product] / self.price[product]", " * self.per_week[product]", "备货时不看价格"),
    ("src/ecomnet/stock.py", "np.column_stack([np.zeros(len(up_to)), up_to])[self.speed, levels]", "up_to[self.speed, levels]", "货架空了也算有货"),
    ("src/ecomnet/stock.py", "sizes]) / values[:, None]", "sizes]) / values.mean()", "货的费用那条直线没有按相对误差拟合"),
    ("src/ecomnet/stock.py", "if size not in self.kept:", "if not self.kept:", "换了仓的大小，还用原来的备货"),
    # the network model
    ("src/ecomnet/network.py", 'leaves = assume["in_stock_rate"] * stocked', 'leaves = assume["in_stock_rate"] * np.ones_like(stocked)', "规划时没入仓的商品也从仓里发"),
    ("src/ecomnet/network.py", 'leaves = assume["in_stock_rate"] * stocked', "leaves = stocked", "规划时当作从不缺货"),
    ("src/ecomnet/network.py", "direct = quick_seller_days(orders, assume)", "direct = orders.pay_days.to_numpy() + orders.prep_days.to_numpy() + orders.transit_days.to_numpy()", "仓的好处和今天比，没有和第一步比"),
    ("src/ecomnet/network.py", '* moved["seller_km"])', '* moved["km"])', "入仓运输按到客户的距离算"),
    ("src/ecomnet/network.py", '* assume["handling_per_unit"], "fee"', '* 0.0, "fee"', "规划时忘了收货和上架的费用"),
    ("src/ecomnet/network.py", '"fee": tables["through"] * assume["fee_per_parcel"]', '"fee": tables["through"] * 0.0', "规划时忘了第三方仓的收费"),
    ("src/ecomnet/network.py", "goods_fixed=goods_line[0],", "goods_fixed=0.0,", "货的固定费用没有放进规划"),
    ("src/ecomnet/network.py", "float(problem.monthly_fee + problem.goods_fixed[w]) / month", "float(problem.monthly_fee) / month", "求解器没有算每个仓的货要多少固定的钱"),
    ("src/ecomnet/network.py", "float(problem.monthly_fee + problem.goods_fixed[w]) / month", "float(problem.goods_fixed[w]) / month", "求解器忘了每月的固定费"),
    ("src/ecomnet/network.py", '"monthly_fee": len(plan.open) * problem.monthly_fee', '"monthly_fee": problem.monthly_fee', "开几个仓都只付一份固定费"),
    ("src/ecomnet/network.py", "goods_fixed=problem.goods_fixed[columns]", "goods_fixed=problem.goods_fixed[:len(columns)]", "只看几个城市时用错了别的城市的费用"),
    ("src/ecomnet/network.py", "through=problem.through[:, columns]", "through=problem.through[:, :len(columns)]", "只看几个城市时用错了别的城市的单量"),
    ("src/ecomnet/network.py", "(problem.weekly_orders * problem.through[:, w])[serve == w]", "(problem.weekly_orders * problem.through[:, 0])[serve == w]", "每个仓的单量都按第一个仓算"),
    ("src/ecomnet/network.py", "- price * problem.days_saved\n", "- 0.5 * price * problem.days_saved\n", "规划时把快一天的价值打了对折"),
    ("src/ecomnet/network.py", "h.addConstr(x <= opened[w])", "h.addConstr(x <= 1)", "没开的仓也能发货"),
    ("src/ecomnet/network.py", "goods = sum(problem.goods_month(w, size, exact) for", "goods = sum(problem.goods_month(w, size, False) for", "选完以后没有按曲线重新算货的费用"),
    ("src/ecomnet/network.py", "price = (extra_cost(problem, high, False) - extra_cost(problem, low, False)) / gain", "price = extra_cost(problem, high, False) / days_saved(problem, high)", "转折点按平均价格算，没有按多开的那个仓算"),
    ("src/ecomnet/network.py", "        yield 0.0, start\n", "        pass\n", "价格是 0 时就值得开的仓没有列出来"),
    ("src/ecomnet/network.py", "if len(plan.open) > (len(steps[-1][1].open) if steps else 0):", "if True:", "只多管一个州也算多开了一个仓"),
    ("src/ecomnet/network.py", "total = sum(np.minimum(row[sets].min(axis=1), 0.0) for row in value)", "total = sum(row[sets].min(axis=1) for row in value)", "穷举时不许直发"),
    ("src/ecomnet/network.py", "if v.min() < 0 else DIRECT", "if True else DIRECT", "贪心法里每个州都必须走仓"),
    ("src/ecomnet/network.py", "better = min(tries, key=", "better = max(tries, key=", "贪心法加了最差的仓"),
    ("src/ecomnet/network.py", "        price, _, now = min(faster)\n", "        price, _, now = max(faster)\n", "网页跳过了便宜的方案"),
    # the shelves
    ("src/ecomnet/shelf_replay.py", "heapq.heappush(arrivals, (now + days, number, product, missing))", "heapq.heappush(arrivals, (now, number, product, missing))", "补货当天就到"),
    ("src/ecomnet/shelf_replay.py", "order_missing(product, day, lead_days if i else lists[0][1] - day)", "order_missing(product, day, 0.0)", "定清单那天新货就到"),
    ("src/ecomnet/shelf_replay.py", " - coming.get(product, 0)\n", "\n", "已经在路上的货又订了一遍"),
    ("src/ecomnet/shelf_replay.py", "found[i] = not shut and all(", "found[i] = not shut and any(", "只要有一种商品在架上就从仓里发"),
    ("src/ecomnet/shelf_replay.py", "                order_missing(product, now, lead_days)\n", "", "卖掉以后没有补货"),
    ("src/ecomnet/shelf_replay.py", "closed[0] <= now < closed[1]", "closed[0] <= now", "仓停四周变成一直停"),
    ("src/ecomnet/shelf_replay.py", "listed[i] = all(product in listed_now for product in wanted)", "listed[i] = all(product in wanted_now for product in wanted)", "清单刚定好就当作已经生效"),
    ("src/ecomnet/shelf_replay.py", "if units and p not in listed_now]:", "if False]:", "掉出清单的货没有退回去"),
    ("src/ecomnet/shelf_replay.py", "                if product not in listed_now and product not in wanted_now:\n", "                if False:\n", "清单换了以后才到的货留在了架上"),
    ("src/ecomnet/shelf_replay.py", "shelf.get(product, 0) * days\n", "days\n", "库存没有按件数算"),
    ("src/ecomnet/shelf_replay.py", "if day > max(since, lists[0][1]):", "if True:", "开仓时装满货架的货也算成后来搬进的"),
    ("src/ecomnet/shelf_replay.py", "days = max(0.0, now - max(since, changed.get(product, now)))", "days = now - changed.get(product, now)", "仓开得早，以前的库存也算进来"),
    # judging a plan
    ("src/ecomnet/replay.py", "(result.days <= service_days).mean()", "(result.days <= service_days + 1).mean()", "8 天也算 7 天内送到"),
    ("src/ecomnet/replay.py", '"fee": np.where(leaves, fee, 0.0)', '"fee": np.full(len(leaves), fee)', "直发的订单也付了第三方仓的收费"),
    ("src/ecomnet/replay.py", ".groupby(np.asarray(week))", ".groupby(np.arange(len(week)))", "重新抽样时没有按整周抽"),
    # demand
    ("src/ecomnet/demand.py", "method(table.iloc[:t], horizon)", "method(table.iloc[:t + 1], horizon)", "预测时偷看了一周"),
    ("src/ecomnet/demand.py", "values[len(values) - YEAR + h]", "values[len(values) - YEAR + h + 1]", "去年同期错位一周"),
    ("src/ecomnet/demand.py", "level = alpha * row + (1 - alpha) * level", "level = (1 - alpha) * row + alpha * level", "平滑系数用反"),
    # diagnosis
    ("src/ecomnet/diagnose.py", "for k in range(1, PAST_PERIODS + 1) if period - k in periods]", "for k in range(-1, PAST_PERIODS) if period - k in periods]", "报警时看到了以后的月份"),
    ("src/ecomnet/diagnose.py", "quiet = [p for p in window if p not in flagged_before]", "quiet = window", "变慢的月份被当成正常"),
    ("src/ecomnet/diagnose.py", "if seller_share > road_share:", "if seller_share < road_share:", "卖家和运输的责任说反"),
    # scripts: the run on invented data and the tests of the steps must notice these
    ("scripts/common.py", "past = world.weekly[world.weekly.index < self.day]", "past = world.weekly", "预测用到了决策日以后的周"),
    ("scripts/common.py", " - pd.Timedelta(days=days_ahead(assume))).date())", ").date())", "清单没有提前定，用了后来的销量"),
    ("scripts/common.py", ' & (sold.seller_state != place)]', "]", "本州卖家的货也进了仓"),
    ("scripts/common.py", "(rows.popular.to_numpy() == 1)[:, None] & ~near[0] & ~near[1]", "(rows.popular.to_numpy() == 1)[:, None] & (column >= 0)", "规划时没有去掉本州卖家的货"),
    ("scripts/common.py", "max(0, start - days_ahead(self.assume))", "start", "清单到生效那天才定，新货晚两周"),
    ("scripts/common.py", "self.sizes = {w: times * sum(", "self.sizes = {w: sum(", "需求涨了，备货却没有按涨后的计划"),
    ("scripts/common.py", "if self.first < d < self.end]", "if False]", "清单从来没有更新"),
    ("scripts/common.py", '"stock": total("value")', '"stock": total("value_on_the_last_day")', "备货费用按最后一天算，没有按平均算"),
    ("scripts/common.py", '"handling": total("units_moved_in")', '"handling": total("units_sold")', "没卖掉的货没有算收货上架的钱"),
    ("scripts/common.py", '"trucks": sum(n * truck[p] for _, p, n in played.arrivals)', '"trucks": sum(truck[p] for _, p, n in played.arrivals)', "一次搬进几件只算了一件的运费"),
    ("scripts/common.py", "sum(n * (truck[p] + handling) for _, p, n in played.sent_back)", "sum(n * handling for _, p, n in played.sent_back)", "退货没有算运费"),
    ("scripts/common.py", '"sending_back": total("sending_back") / months', '"sending_back": 0.0', "退货的费用没有算进总费用"),
    ("scripts/common.py", "(self.days - self.since) / 7 / network.WEEKS_PER_MONTH", "(self.days - self.since) / 7 / 4.0", "一个月当成四周"),
    ("scripts/common.py", "len({(int(day // 7), seller[p])", "len({(day, seller[p])", "同一周去同一家取货算了好几次"),
    ("scripts/common.py", 'assume["holding_rate_year"] / 12.0 + shelves', 'assume["holding_rate_year"] + shelves', "一年的库存费用算成了一个月的"),
    ("scripts/common.py", "np.where(goods.product_id.isin(stay.product_id), 0.0, reroute", "np.where(goods.units > 0, 0.0, reroute", "规划时忘了每月换清单要搬的货"),
    ("scripts/common.py", "+ old.on_the_shelf(size) @ moving_out", "+ old.cheapest_levels(size) @ moving_out", "规划时按备满的数退货，没有扣掉已经卖掉的"),
    ("scripts/common.py", "self.day - pd.DateOffset(months=1), []", "self.day - pd.DateOffset(months=2), []", "新上清单的商品和两个月前的清单比"),
    ("scripts/common.py", "reroute.moving_in(goods, place, assume) +", "reroute.moving_in(goods, self.capitals[0], assume) +", "搬新货的运费没有看仓在哪里"),
    ("scripts/step3_demand.py", "pd.to_datetime(result.start) + pd.Timedelta(weeks=HORIZON) <= decision_day", "pd.to_datetime(result.start) <= decision_day", "决策日还不知道的结果也用来选方法"),
    ("scripts/step4_network.py", 'first_three(case.problem(leaves=trial["in_stock"]))', "first_three(case.problem())", "试放的有货比例没有用上"),
    ("scripts/step4_network.py", "weight = np.bincount(rng.integers(0, len(weeks), len(weeks)), minlength=len(weeks))[week].astype(float)", "weight = np.ones(len(week))", "说是重新抽样，其实每次都一样"),
    ("scripts/step4_network.py", 'case.problem(**draw_assumptions(rng, case.world.config["assumptions"]))', "case.problem()", "说是随机改假设，其实每次都一样"),
    ("scripts/step5_replay.py", "self.step_one = reroute.quick_seller_days(self.test, self.assume)", "self.step_one = self.test.total_days.to_numpy()", "检验时没有先做第一步"),
    ("scripts/step5_replay.py", "float(weekly[weekly.index >= case.day].to_numpy().sum())", "float(len(self.test))", "仓库的费用只摊到能算天数的订单上"),
    ("scripts/step5_replay.py", '"in_stock": float(found[listed & now].mean())', '"in_stock": float(found[served & now].mean())', "不在清单上的商品也算成缺货"),
    ("scripts/step5_replay.py", "        extra = float(paid.mean()) + monthly\n", "        extra = float(paid.mean())\n", "检验时忘了货的费用"),
    ("scripts/step5_replay.py", "extra = float((result.parcels + result.fee - held.test", "extra = float((result.parcels - held.test", "按月的价格忘了第三方仓的收费"),
    ("scripts/step5_replay.py", '"reais_per_day_last_step": last_step(row, first)}', '"reais_per_day_last_step": last_step(row)}', "第二个仓的价格没有扣掉第一个仓"),
    ("scripts/step5_replay.py", "past = past[(past.bought_at >= case.day - pd.Timedelta(days=RECENT_DAYS)) & (past.handed_at < case.day)]", "past = held.test", "挑卖家时用了事后的记录"),
    ("scripts/step5_replay.py", "np.where(theirs, held.step_one, held.test.total_days)", "np.where(theirs, held.test.total_days, held.step_one)", "算成了别的卖家做到，挑出来的没有做到"),
    ("scripts/step5_replay.py", 'others = first["extra_cost"] - fee', 'others = first["extra_cost"]', "换了合同，还在付原来的收费"),
    ("scripts/step5_replay.py", "gone[day < 7 * week].mean()", "gone[(day >= 7 * (week - 4)) & (day < 7 * week)].mean()", "缺货没有从开仓第一天累计，只看了最近四周"),
    ("scripts/step5_replay.py", "gone[product] += not played", "gone[product] += played", "数成了有货的订单"),
    ("scripts/step6_stress.py", "7 * (day[again] // 7) + rng.uniform(0, 7, len(again))", "rng.uniform(0, 7 * WEEKS, len(again))", "多出来的订单落在别的周"),
    ("scripts/step6_stress.py", "cost(larger, goods, 1 + MORE)", "cost(larger, goods)", "单量涨了，费用却只摊到原来的单量上"),
    ("scripts/step6_stress.py", "inside = (day[held.place] >= first) & (day[held.place] < first + CLOSED_DAYS)", "inside = day[held.place] >= first", "仓停四周，却量了后面所有的周"),
    ("scripts/step6_stress.py", "held.end, slower=slower)", "held.end)", "长途变慢，补货却没有变慢"),
    ("scripts/step6_stress.py", '"days": before + (route["days"] - before) * longer(np.nan_to_num(route["km"]))', '"days": route["days"]', "从仓里发出的包裹没有变慢"),
    ("scripts/step7_diagnose.py", '"four_weeks_before": between("2018-04-23", "2018-05-21")', '"four_weeks_before": between("2018-04-23", "2018-05-28")', "停运第一周又混进了停运以前"),
    ("scripts/step8_web.py", '"plans": [nobody] + [{"count": r["count"], "warehouses": r["warehouses"], "serve": serve[r["count"]]', '"plans": [nobody] + [{"count": r["count"], "warehouses": r["warehouses"], "serve": nobody["serve"]', "网页地图没有画出走仓的州"),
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
    save_json("planted_bugs.json", {"tests": tests, "planted": len(rows), "caught": sum(r["caught"] for r in rows), "bugs": rows})
    print(sum(r["caught"] for r in rows), "of", len(rows), "caught;", round(time.time() - began), "s")
    build_docs.main()                                       # the documents quote these numbers


if __name__ == "__main__":
    main()

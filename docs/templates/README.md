# 电商仓网规划：开几个仓，开在哪里

用巴西一个线上平台 2016 到 2018 年的 {{all_orders}} 个真实订单，回答一个问题：平台如果自己开仓，该开几个、开在哪些城市、每个仓服务哪些州，能快多少，贵多少。

下载后用浏览器打开 `web/index.html`，拖动仓的数量就能看结果，不用联网。两页的方案见 [规划方案](docs/规划方案.md)，不熟的词见 [术语表](docs/术语表.md)。

![网页截图：两个仓时每个州由哪个仓发货](docs/img/page_desktop.png)

手机上也能看，见 [手机截图](docs/img/page_mobile.png)。

## 结论

1. **按样本里的单量，开仓不省钱。** 今天每单运费 {{today_cost}} 雷亚尔（巴西货币）。最省钱的开法是只开圣保罗一个仓，每单也要 {{one_cost}} 雷亚尔。
2. **开仓买到的是速度。** 开圣保罗和里约热内卢两个仓，平均送达从 {{today_days}} 天降到 {{plan_days}} 天，7 天内送达的订单从 {{today_in_time}} 升到 {{plan_in_time}}，每单多花 {{plan_dearer}} 雷亚尔。
3. **这 {{plan_faster}} 天里，有 {{fast_faster}} 天不开仓也能得到。** 只要卖家在付款确认后 1 天内交货就行，检验期里已有 {{quick_sellers}} 的订单做到了。
4. **上面是全部商品都提前入仓的最好情况。** 如果只有畅销品入仓（占 {{popular_share}} 的订单），平均只快 {{popular_faster}} 天。
5. **单量大了才值得多开。** 每月约 {{second_from_plan}}到 {{second_from_test}}单起，开两个仓比只开一个便宜；每月约 {{pays_from_test}}到 {{pays_from_plan}}单，整个网络才和今天一样便宜。样本现在每月约 {{sample_month}} 单。

![单量是样本 5 倍时：运输费随仓数下降，建仓费用随仓数上升，合计先降后升](docs/img/page_cost_curve.png)

检验期结果：方案在 2018 年 4 月 2 日定死，再用后面 20 周的 {{test_orders}} 个真实订单重放（`results/replay.json`）。

| 网络 | 平均天数 | 90% 的订单不超过 | 7 天内送达 | 每单费用（雷亚尔） |
|---|---:|---:|---:|---:|
| 今天（真实值） | {{today_days}} | {{today_p90}} | {{today_in_time}} | {{today_cost}} |
| 今天，但卖家 1 天内交货 | {{fast_days}} | {{fast_p90}} | {{fast_in_time}} | {{fast_cost}} |
| 只开圣保罗一个仓 | {{one_days}} | {{one_p90}} | {{one_in_time}} | {{one_cost}} |
| **圣保罗 + 里约热内卢，全部商品入仓** | **{{plan_days}}** | **{{plan_p90}}** | **{{plan_in_time}}** | **{{plan_cost}}** |
| 圣保罗 + 里约热内卢，只有畅销品入仓 | {{popular_days}} | {{popular_p90}} | {{popular_in_time}} | {{popular_cost}} |
| 上一行，再加其余卖家 1 天内交货 | {{both_days}} | {{both_p90}} | {{both_in_time}} | {{both_cost}} |

两个仓比今天平均快 {{plan_faster}} 天；按周重新抽样，95% 的结果落在 {{plan_interval}} 天之间。选方案时的目标是让 7 天送达率翻倍；到了检验期，今天的网络自己也变快了，所以没有再翻倍，而是多出 {{plan_points}} 个百分点。

## 四个问题的回答

| 问题 | 回答 | 结果文件 |
|---|---|---|
| 开几个，开在哪 | 目标是让 7 天送达率翻倍（学习期从 {{learning_in_time}} 到 {{target}}）。最省的达标方案是 2 个仓：圣保罗和里约热内卢。27 个候选城市两两组合有 {{pairs_tried}} 对，只有这 {{pairs_that_can}} 对能达标。 | `network.json` |
| 每个仓服务哪些州 | 圣保罗仓 {{sp_state_count}} 个州，占 {{sp_share}} 的订单；里约仓 {{rj_state_count}} 个州，占 {{rj_share}}。{{borderline}}换到另一个仓，每单只差不到 {{borderline_cost}} 雷亚尔。圣保罗仓平均用掉 {{average_use_sp}} 的处理能力，最忙的一周 {{peak_use_sp}}。 | `network.json` |
| 快多少，便宜多少 | 平均快 {{plan_faster}} 天，但每单贵 {{plan_dearer}} 雷亚尔。省下的快递费（{{parcel_saved}}）刚好被干线和仓内处理用掉（{{handling_and_linehaul}}），多出来的是场地和备用库存（{{building_and_stock}}）。 | `replay.json` |
| 遇到麻烦怎样 | 需求涨三成：平均仍是 {{growth_plan_days}} 天；按涨后的单量重新规划，选出的还是{{growth_replan}}。圣保罗仓停四周：那四周平均 {{closed_plan_days}} 天，今天是 {{closed_today_days}} 天。长途运输变慢：方案 {{slow_plan_days}} 天，今天 {{slow_today_days}} 天。 | `stress.json` |

不同仓数的检验期结果（`results/replay.json`）：

{{count_table}}

## 怎么做的

| 步骤 | 做法 | 代码 |
|---|---|---|
| 1. 整理数据 | 用 SQL（查询数据库的语言）清洗，一个订单一行；{{usable_share}} 的订单可用，丢掉的逐条记原因 | `sql/`，`scripts/step1_data.py` |
| 2. 两条公式 | 运费看距离、重量、件数、是否同州；运输天数看距离、是否同州、收货大区 | `src/ecomnet/formulas.py` |
| 3. 需求 | 每州每周订单数，四种预测方法比较，选用"{{demand_method}}" | `src/ecomnet/demand.py` |
| 4. 选仓 | 整数规划：开或不开、归哪个仓，都是只能取 0 或 1 的决定，由 HiGHS 求解器算出总费用最低的组合 | `src/ecomnet/network.py` |
| 5. 备用库存 | 仓越多，备用库存总量越大，按各仓单量占比的平方根相加 | `src/ecomnet/stock.py` |
| 6. 检验 | 方案定死后，重放后面 20 周的真实订单 | `src/ecomnet/replay.py` |
| 7. 压力 | {{futures}} 个随机未来，两种网络用同一批订单 | `src/ecomnet/simulate.py` |
| 8. 诊断 | 每条线路和自己的过去比，找出异常变慢，并给出可能原因 | `src/ecomnet/diagnose.py` |

没有用到的订单和原因（`results/data_quality.json`）：

<details><summary>展开表格</summary>

{{quality_table}}

</details>

主要公式：

- 运费 = {{freight_start}} + {{freight_per_1000km}} × 千公里 + {{freight_per_kg}} × 公斤 + {{freight_per_kg_1000km}} × 公斤 × 千公里 + {{freight_per_extra_item}} × 多出的件数 − {{freight_same_state}}（同州）。平均运费里只有 {{distance_share}} 和距离有关，所以仓离客户再近，也省不了太多。
- 运输天数 = 大区系数 × (公里 + 10) 的 {{days_power}} 次方 × 同州系数。距离减半，天数约减 {{half_distance}}；同州再快 {{same_state_faster}}。
- 从仓库发货的天数和运费 = 真实值 × 公式给出的比例。这样每一单自己的运气（遇到堵车或顺利）保留不变。

## 怎么检查这些数字

**公式在后来的月份上准不准。** 误差按线路（州到州）计算，先去掉整体快慢，只看各线路之间的差别；共 {{routes_compared}} 条线路，每条至少 30 单（`results/formulas.json`）：

{{formula_table}}

本项目的公式比"同线路中位数"更好或一样好，而且能推算从没有发生过的线路，后者做不到。机器学习稍准一些，但讲不清楚，也不能保证"越近越快"，所以没有采用。

**会不会把本地配送估得太快。** 会，如果只看距离的话。检验期里，圣保罗州以外有 {{local_orders}} 个真实的本地订单，{{local_real_7}} 在 7 天内运到。本项目的公式推算是 {{local_formula_7}}，只看距离的公式会说 {{local_naive_7}}，把方案的好处夸大。所以公式里加上了大区和同州两项。

**里约作为发货地真有这么快吗。** 检验期有 {{rio_parcels}} 个真实包裹从里约发往其他州，比圣保罗发往同样地方的快 {{rio_real_faster}}；公式认为会慢 {{rio_formula_slower}}。所以这一点偏保守。

**求解器算对了吗。** {{small_cases}} 个随机小例子逐一试完所有组合，{{small_same}} 个答案都一致。真实规模下，从 27 个城市里选 1 到 4 个的 {{sets_tried}} 种组合全部试过，费用也一致。

**一定要用整数规划吗。** 不一定。贪心法（一次加一个最划算的仓）在基准情形选出同样的两个城市。换 {{rule_cases}} 组随机假设，它有 {{greedy_same_cities}} 组选出同样的城市，平均只贵 {{greedy_gap}}，最多贵 {{greedy_worst}}。整数规划的好处是能证明没有更好的答案，也方便加条件。

**事后看会不会后悔。** 用检验期的真实订单重新求解，同样快的前提下，两个仓的最优选择还是这两个城市，每个州的分配也不变。

**需求预测为什么不用机器学习。** 起点只取决策日以前的，按未来 8 周各州总量计算误差（`results/demand.json`）：

{{demand_table}}

**诊断规则管用吗。** 先把每条线路的包裹在各月之间打乱，再埋进 {{hidden_count}} 个已知的问题：规则找出 {{hidden_found}}，报警里 {{hidden_right}} 是对的，原因说对 {{hidden_cause}}。简单的"比上三个月慢两成就报警"只找出 {{naive_found}}，报警里 {{naive_right}} 是对的。再看一件真事：2018 年 5 月 21 日起全国货车司机停运，之前五周检查 {{event_before_checked}} 次，报警 {{event_before_flagged}} 次；之后两周检查 {{event_after_checked}} 次，报警 {{event_after_flagged}} 次。用在真实月份上，2017 年 12 月（黑色星期五大促之后）检查 {{december_checked}} 条线路，{{december_flagged}} 条报警。报警的写法是这样：

> {{diagnosis_example}}

**测试本身靠得住吗。** 共 {{tests}} 个测试，全部离线，用虚构的小数据。另外故意往核心代码里逐个埋入 {{bugs_planted}} 个错误，测试抓到 {{bugs_caught}} 个（`results/planted_bugs.json`）。

## 假设变了，哪些结论不变

| 结论 | 试过的范围 | 结果 |
|---|---|---|
| 圣保罗一定要开 | 开仓费 1,000 到 60,000、干线运价 0.1 到 2.0、单量 1 到 30 倍，共 {{grid_cases}} 组 | {{grid_sp}} 的情况都包含圣保罗 |
| 达标方案里有里约 | 同上 | {{grid_rj}} 的情况都包含里约；但出库更快或现货率更高时，第二个仓会换成贝洛奥里藏特（见下表） |
| 按样本单量，开仓比今天贵 | 上面 {{grid_cases}} 组里单量等于样本的 {{grid_small_cases}} 组 | {{grid_small_dearer}} 组都更贵 |
| 出库快慢比仓数更重要 | 仓库从 1 天出库变成 2 天 | 要开 {{slow_dispatch_count}} 个仓才能达到同样的目标 |

每次只改一个假设（`results/network.json`）：

{{sensitivity_table}}

## 真实、估算、假设、模拟

| 类别 | 内容 |
|---|---|
| 真实 | 订单、运费、下单到签收的时间、承诺日期、买卖双方的邮编坐标、商品重量和售价。"今天"的所有数字都是真实值。 |
| 估算 | 从仓库发货时的运费和运输天数（真实值 × 公式比例）；每州每周的需求。 |
| 假设 | 下表各项；另外假设卖家手里仍留有货，仓库缺货或停用时能照今天的方式直发。 |
| 模拟 | 三种压力情形；测试用的小数据（`tests/fixture/`）完全是虚构的。 |

{{assumption_table}}

## 怎么运行

需要 Python 3.11。

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt    # Linux 和 macOS 用 .venv/bin/python
.venv/Scripts/python -m pytest                             # 离线测试，几秒钟
.venv/Scripts/python scripts/fetch_data.py                 # 下载 6 个数据文件，约 105 MB
.venv/Scripts/python scripts/run_all.py                    # 全部重算，几分钟
```

文档里描述结果的数字由 `scripts/build_docs.py` 从 `results/` 填入，出处列在 `results/facts.json`。

## 局限

- 运费是向买家收取的金额，不一定等于付给承运商的成本。
- 距离是直线距离，没有用真实道路。
- 本地运费的公式偏低约 {{local_freight_low}} 到 {{local_freight_high}} 雷亚尔，也就是省下的运费算得偏乐观。即使这样，多开仓仍不省钱。
- 东北部的真实本地订单只有 {{northeast_local_orders}} 个，那里的仓能快多少，把握较小。
- 没有计算各州之间的税、退货、货损，也没有计算"送得更快能多卖多少"。
- 数据是抽样，平台的真实单量不知道，所以单量做成了可以调的倍数。

## 数据和许可

- 数据：[olist/work-at-olist-data](https://github.com/olist/work-at-olist-data)，提交号和每个文件的 SHA-256 校验值见 `data/raw_manifest.json`。原始数据不放进仓库，由脚本下载。
- 数据许可有两种说法：官方代码仓库附 MIT 许可文件（Copyright (c) 2019 @olist）；同一份数据在 [Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) 上标注 CC BY-NC-SA 4.0（署名、非商业、相同方式共享）。本项目按更严格的后者对待：只用于学习，不作商业用途。
- 代码：MIT，见 `LICENSE`。
- 本项目在 AI 助手协助下完成，包括代码、测试和文档。

## English summary

A small, reproducible study of warehouse network design on {{all_orders}} real orders from a Brazilian online marketplace (2016-2018). Two transparent formulas for freight and transport days are fitted on early orders and checked on later ones. An integer programme (HiGHS) picks the cities and assigns the 27 states; the plan is frozen on 2 April 2018 and replayed on {{test_orders}} real later orders. Two warehouses, Sao Paulo and Rio de Janeiro, are the cheapest way to double the learning-period share of orders delivered within seven days. On the held-out orders they cut the average delivery time from {{today_days}} to {{plan_days}} days and raise that share from {{today_in_time}} to {{plan_in_time}}, but cost {{plan_dearer}} reais more per order: at the volume of this sample, warehouses buy speed, not savings. Asking sellers to hand over within one day already gives {{fast_faster}} of the {{plan_faster}} days. All fixed costs are assumptions and are swept over wide ranges. Data: Olist, treated as non-commercial. Built with AI assistance.

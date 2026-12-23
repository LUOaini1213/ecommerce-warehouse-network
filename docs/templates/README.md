# 电商仓网规划：开几个仓，开在哪里

用巴西一个线上平台 2016 到 2018 年的 {{all_orders}} 个真实订单，回答一个问题：平台如果自己开仓，该开几个、开在哪些城市、每个仓服务哪些州，能快多少，贵多少。

下载后用浏览器打开 `web/index.html`，拖动仓的数量就能看结果，不用联网。两页的方案见 [规划方案](docs/规划方案.md)，不熟的词见 [术语表](docs/术语表.md)。

![网页截图：{{plan_zh}}个仓时每个州由哪个仓发货](docs/img/page_desktop.png)

手机上也能看，见 [手机截图](docs/img/page_mobile.png)。

## 结论

1. **按样本里的单量，开仓不省钱。** 今天每单运费 {{today_cost}} 雷亚尔（巴西货币）。最省钱的开法是只开圣保罗一个仓，每单也要 {{one_cost}} 雷亚尔。
2. **开仓买到的是速度，而且很贵。** 要让 7 天送达率翻倍，需要{{plan_cities}}{{plan_zh}}个仓。平均送达从 {{today_days}} 天降到 {{plan_days}} 天，7 天内送达的订单从 {{today_in_time}} 升到 {{plan_in_time}}，每单多花 {{plan_dearer}} 雷亚尔，贵 {{plan_dearer_share}}。
3. **这 {{plan_faster}} 天里，有 {{quick_faster}} 天不开仓也能得到。** 只要卖家在付款后的下一个工作日交货就行，检验期里已有 {{quick_sellers}} 的订单做到了。做到这一步以后，{{plan_zh}}个仓只再快 {{plan_after_quick}} 天。
4. **上面是全部商品都提前入仓的最好情况。** 如果只有畅销品入仓（占 {{popular_share}} 的订单），平均只快 {{popular_faster}} 天，每单多花 {{popular_dearer}} 雷亚尔。
5. **圣保罗每次都要开，另外两个城市取决于目标和交货速度。** 目标从 {{target}} 降到 {{pair_target}}，{{pair_best_cities}}两个仓就够；仓库备货从 1 天拖到 {{later_ready_days}} 天，就要{{later_ready_zh}}个仓。
6. **单量大了才值得多开。** 每月约 {{second_pays}}单起，多开几个仓才比只开一个便宜。推荐的{{plan_zh}}个仓在任何单量下都比今天贵；要 {{network_pays_count}} 个仓的大网络、每月约 {{network_pays}}单，才和今天一样便宜。样本现在每月约 {{sample_month}} 单。

![单量是样本 10 倍时：运输费随仓数下降，建仓费用随仓数上升，合计先降后升，但仍高于今天](docs/img/page_cost_curve.png)

检验期结果：方案在 2018 年 4 月 2 日定死，再用后面 20 周的 {{test_orders}} 个真实订单重放（`results/replay.json`）。

| 网络 | 平均天数 | 90% 的订单不超过 | 7 天内送达 | 每单费用（雷亚尔） | 和第一步相比 |
|---|---:|---:|---:|---:|---|
| 今天（真实值） | {{today_days}} | {{today_p90}} | {{today_in_time}} | {{today_cost}} | – |
| 第一步：今天的网络，但卖家在付款后的下一个工作日交货 | {{quick_days}} | {{quick_p90}} | {{quick_in_time}} | {{quick_cost}} | – |
| 只开圣保罗一个仓，全部商品入仓 | {{one_days}} | {{one_p90}} | {{one_in_time}} | {{one_cost}} | 快 {{one_after_quick}} 天，贵 {{one_dearer}} |
| **{{plan_cities}}，全部商品入仓** | **{{plan_days}}** | **{{plan_p90}}** | **{{plan_in_time}}** | **{{plan_cost}}** | **快 {{plan_after_quick}} 天，贵 {{plan_dearer}}** |
| 同样{{plan_zh}}个仓，只有畅销品入仓 | {{popular_days}} | {{popular_p90}} | {{popular_in_time}} | {{popular_cost}} | – |
| 上一行，再加其余卖家下一个工作日交货 | {{both_days}} | {{both_p90}} | {{both_in_time}} | {{both_cost}} | 快 {{both_after_quick}} 天，贵 {{both_dearer}} |

{{plan_zh}}个仓比今天平均快 {{plan_faster}} 天；按周重新抽样，95% 的结果落在 {{plan_interval}} 天之间；和只做第一步相比，是 {{plan_after_quick_interval}} 天。选方案时的目标是让 7 天送达率翻倍；到了检验期，今天的网络自己也变快了，所以没有再翻倍，而是多出 {{plan_points}} 个百分点。

## 四个问题的回答

| 问题 | 回答 | 结果文件 |
|---|---|---|
| 开几个，开在哪 | 目标是让 7 天送达率翻倍（从学习期的 {{learning_in_time}} 到 {{target}}；算平均时，各州按决策日预测的单量加权）。最省的达标方案是 {{plan_count}} 个仓：{{plan_cities}}，能到 {{plan_learning_in_time}}。两个仓最多 {{pair_best}}，不够。27 个候选城市每三个一组共 {{trios_tried}} 组，只有这 {{trios_that_can}} 组能达标，第二名是 {{trio_second}}。 | `network.json` |
| 每个仓服务哪些州 | 圣保罗仓 {{sp_state_count}} 个州，占 {{sp_share}} 的订单；贝洛奥里藏特仓 {{mg_state_count}} 个州，占 {{mg_share}}；里约仓只管里约州，占 {{rj_share}}。{{borderline}}换到圣保罗仓，每单只差不到 {{borderline_cost}} 雷亚尔，全部换过去也仍然达标。圣保罗仓平均用掉 {{average_use_sp}} 的处理能力，另外两个仓只用掉 {{average_use_others}}。 | `network.json`，`replay.json` |
| 快多少，便宜多少 | 平均快 {{plan_faster}} 天，但每单贵 {{plan_dearer}} 雷亚尔。快递费省 {{parcel_saved}}，入仓运输和仓内处理要花 {{handling_and_linehaul}}，场地和备货再花 {{building_and_stock}}。 | `replay.json` |
| 遇到麻烦怎样 | 需求涨三成：平均仍是 {{growth_plan_days}} 天；按涨后的单量重新规划，选出的还是这{{plan_zh}}个城市。圣保罗仓停四周：那四周平均 {{closed_plan_days}} 天，今天是 {{closed_today_days}} 天，和只做第一步（{{closed_quick_days}} 天）一样。长途运输变慢：方案 {{slow_plan_days}} 天，今天 {{slow_today_days}} 天，只做第一步 {{slow_quick_days}} 天。 | `stress.json` |

不同仓数的检验期结果（`results/replay.json`）。1 个和 2 个仓达不到目标，表里是最快的选法：

{{count_table}}

## 选址有多确定

圣保罗在试过的每一种情形里都要开。另外两个城市取决于两件事：目标定多高，货交得多快。

**目标变了**（`results/network.json`）：

{{target_table}}

**交货快慢变了。** 数据里 {{weekday_handover}} 的包裹在周一到周五交给承运商，而 {{weekend_paid}} 的付款在周末确认。所以本项目假设：付款后 1 天备好货，承运商周一到周五来取，周末备好的货周一才交出去。

{{hand_over_table}}

这两张表用决策日以前的订单算，每单费用的基准是 {{plan_learning_cost}}，不能和上面检验期的 {{plan_cost}} 直接比。

**换一批学习用的订单呢。** 方案做到 {{plan_learning_in_time}}，比目标高 {{plan_margin}} 个百分点。把学习期的 {{learning_weeks}} 周重新抽样 {{redraws}} 次，每次重新拟合公式：这三个城市有 {{redraw_same_trio}} 的次数是最快的三个，{{redraw_reach}} 的次数能让 7 天送达率翻倍；两个仓能翻倍的次数是 {{redraw_pair_reach}}。

## 怎么做的

| 步骤 | 做法 | 代码 |
|---|---|---|
| 1. 整理数据 | 用 SQL（查询数据库的语言）清洗，一个订单一行；{{usable_share}} 的订单可用，丢掉的逐条记原因 | `sql/`，`scripts/step1_data.py` |
| 2. 两条公式 | 运费看距离、重量、件数、是否同州；运输天数看距离、是否同州、收货大区 | `src/ecomnet/formulas.py` |
| 3. 需求 | 每州每周订单数，四种预测方法比较，选用"{{demand_method}}" | `src/ecomnet/demand.py` |
| 4. 选仓 | 整数规划：开或不开、归哪个仓，都是只能取 0 或 1 的决定，由 HiGHS 求解器算出总费用最低的组合 | `src/ecomnet/network.py` |
| 5. 备货 | 按整件算每种商品在每个仓放几件：先放每花 1 雷亚尔能多接住最多订单的那一件，直到 95% 的订单有货 | `src/ecomnet/stock.py` |
| 6. 入仓运输 | 每个州的卖家每周合发一次货：货少就和别人拼车，货多就包车，哪个便宜用哪个 | `src/ecomnet/reroute.py` |
| 7. 检验 | 方案定死后，重放后面 20 周的真实订单 | `src/ecomnet/replay.py` |
| 8. 压力 | {{futures}} 个随机未来，两种网络用同一批订单 | `src/ecomnet/simulate.py` |
| 9. 诊断 | 每条线路和自己的过去比，找出异常变慢，并给出可能原因 | `src/ecomnet/diagnose.py` |

备货和入仓货车的费用不是直线关系，放不进整数规划。所以先用一个平均运价选仓，再把这两项按选出的方案算准，最后比较不同仓数的总费用。选完以后再逐个仓、逐个州试着调整，每单最多还能省 {{search_saving}} 雷亚尔。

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

如果不去掉整体快慢，公式在检验期的天数平均多估 {{days_bias}} 天（{{days_bias_share}}），运费平均少估 {{freight_bias}} 雷亚尔（{{freight_bias_share}}），因为后来的月份整体更快、更贵。方案只用两个发货地之间的比例，整体的偏差会互相抵消。

**会不会把本地配送估得太快。** 会，如果只看距离的话。学习期里，圣保罗州以外有 {{local_learn_orders}} 个真实的本地订单，平均运输 {{local_learn_real_days}} 天，只看距离的公式会说 {{local_learn_naive_days}} 天，把方案的好处夸大。所以公式里加上了大区和同州两项。检验期的 {{local_orders}} 个本地订单只用来检查：真实有 {{local_real_7}} 在 7 天内运到，本项目的公式推算 {{local_formula_7}}，只看距离的公式会说 {{local_naive_7}}。

**里约和贝洛奥里藏特作为发货地真有这么快吗。** 检验期有 {{rio_parcels}} 个真实包裹从里约州发往其他州，比圣保罗发往同样地方的快 {{rio_real_faster}}，公式认为会{{rio_formula}}；从米纳斯吉拉斯州发出的有 {{minas_parcels}} 个，实际快 {{minas_real_faster}}，公式认为会{{minas_formula}}。两处都略偏保守。

**求解器算对了吗。** {{small_cases}} 个随机小例子逐一试完所有组合，{{small_same}} 个答案都一致。真实规模下，从 27 个城市里选 1 到 4 个的 {{sets_tried}} 种组合全部试过，费用也一致。

**一定要用整数规划吗。** 不一定。贪心法（一次加一个最划算的仓）在基准情形选出同样的三个城市。换 {{rule_cases}} 组随机假设，它有 {{greedy_same_cities}} 组选出同样的城市，平均只贵 {{greedy_gap}}，最多贵 {{greedy_worst}}。整数规划的好处是能证明没有更好的答案，也方便加条件。

**事后看，三个仓开多了吗。** 开多了。检验期整体变快，原来的 {{target}} 目标，只开圣保罗一个仓就能达到（{{later_one_in_time}}），不开仓、只做第一步也有 {{quick_in_time}}。如果目标跟着翻倍到 {{later_twice}}，8 个仓也做不到，27 个城市全开也只有 {{later_all_open}}。所以方案建议先做第一步，看到效果再决定开不开仓。

**需求预测为什么不用机器学习。** 从 2017 年 9 月起，每一周都当一次起点，预测之后 8 周各州的总量，再求平均误差（`results/demand.json`）：

{{demand_table}}

决策日以前，后三种方法差不多，误差在 {{demand_errors_before}} 之间，所以选了最简单的"{{demand_method}}"。决策日以后，简单方法明显更准，机器学习平均高估 {{trees_too_high}}。"去年同一周"要有一年以上的数据，决策日以前只有 {{last_year_starts}} 个起点能用，而且平台在长大，去年的单量偏低。

**诊断规则管用吗。** 先把每条线路的包裹在各月之间打乱，再埋进 {{hidden_count}} 个已知的问题：卖家多备 {{hidden_seller_days}} 天，或者运输慢 {{hidden_slower}}。规则找出 {{hidden_found}}，报警里 {{hidden_right}} 是对的，原因说对 {{hidden_cause}}。简单的"比上三个月慢两成就报警"只找出 {{naive_found}}，报警里 {{naive_right}} 是对的。问题小一些（多备 {{mild_seller_days}} 天，或者慢 {{mild_slower}}），就只找出 {{mild_found}}，原因说对 {{mild_cause}}。

再看一件真事：2018 年 5 月 21 日起全国货车司机停运。**按月检查没有看出来**：5 月检查 {{may_checked}} 条线路，报警 {{may_flagged}} 条；6 月检查 {{june_checked}} 条，报警 {{june_flagged}} 条，因为两周的中断被整月冲淡，拿来对比的前几个月又本来就慢。改成按周检查才看得出：之前五周检查 {{event_before_checked}} 次，报警 {{event_before_flagged}} 次；之后两周检查 {{event_after_checked}} 次，报警 {{event_after_flagged}} 次。但按周检查也更容易报警：再往前十周全国普遍变慢，检查 {{event_early_checked}} 次，报警 {{event_early_flagged}} 次。

按月检查用在真实数据上，2017 年 12 月（黑色星期五大促之后）检查 {{december_checked}} 条线路，{{december_flagged}} 条报警。报警的写法是这样：

> {{diagnosis_example}}

**测试本身靠得住吗。** 共 {{tests}} 个测试，全部离线，用虚构的小数据，其中一组用虚构数据把主要的计算脚本从头跑一遍。另外故意往代码里逐个埋入 {{bugs_planted}} 个错误，测试抓到 {{bugs_caught}} 个（`results/planted_bugs.json`）。这些错误是自己挑的，没抓到的会先补测试再重跑，所以这个比例不能说明没有别的错误。

## 假设变了，哪些结论不变

| 结论 | 试过的范围 | 结果 |
|---|---|---|
| 达标方案里有圣保罗、里约、贝洛奥里藏特 | 开仓费 {{grid_fees}}、拼车运价 {{grid_trucks}}、单量 1 到 30 倍，共 {{grid_cases}} 组 | {{grid_ours}} 的情况都包含这三个城市 |
| 按样本单量，开仓比今天贵 | 上面 {{grid_cases}} 组里单量等于样本的 {{grid_small_cases}} 组 | {{grid_small_dearer}} 组都更贵 |
| 只有交货快慢会改变要开几个仓 | 每次只改一个假设，见下表 | 改费用、库存、处理能力，方案都不变 |

每次只改一个假设（`results/network.json`）。这张表也用决策日以前的订单算，所以要和第一行的基准值比，不能和检验期的 {{plan_cost}} 比：

{{sensitivity_table}}

库存按最省钱的备法算。如果要求每一种商品在每个仓都有 95% 的把握有货，每单还要再贵 {{stock_strict_extra}} 雷亚尔。

## 真实、估算、假设、模拟

| 类别 | 内容 |
|---|---|
| 真实 | 订单、运费、下单到签收的时间、承诺日期、买卖双方的邮编坐标、商品重量和售价。"今天"在检验期的数字都是真实值。 |
| 估算 | 从仓库发货时的运费和运输天数（真实值 × 公式比例）；每州每周的需求。 |
| 假设 | 下表各项；另外假设卖家手里仍留有货，仓库缺货或停用时能照今天的方式直发。 |
| 模拟 | 三种压力情形，包括其中"今天"的数字；测试用的小数据（`tests/fixture/`）完全是虚构的。 |

{{assumption_table}}

## 怎么运行

需要 Python 3.11。

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt    # Linux 和 macOS 用 .venv/bin/python
.venv/Scripts/python -m pytest                             # 离线测试，一分钟以内
.venv/Scripts/python scripts/fetch_data.py                 # 下载 6 个数据文件，约 105 MB
.venv/Scripts/python scripts/run_all.py                    # 全部重算，几分钟
```

文档里描述结果的数字由 `scripts/build_docs.py` 从 `results/` 填入，出处列在 `results/facts.json`。

## 局限

- 运费是向买家收取的金额，不一定等于付给承运商的成本。
- 距离是直线距离，没有用真实道路。没有考虑节假日。
- 入仓运输只算了州到仓的货车，没有算挨家揽收的费用。样本全国一周只有 {{tonnes_week}} 吨货，最大的一条线路一周 {{largest_lane}} 吨，装不满一辆车。
- 开了仓以后，每个州都由某个仓发货，缺货时才由卖家直发；没有比较"远处的州照旧直发"的混合做法。
- 本地运费的公式偏低约 {{local_freight_gap}} 雷亚尔，也就是省下的运费算得偏乐观。即使这样，多开仓仍不省钱。
- 东北部的真实本地订单只有 {{northeast_local_orders}} 个，那里的仓能快多少，把握较小。
- 没有计算各州之间的税、退货、货损，也没有计算"送得更快能多卖多少"。
- 数据是抽样，平台的真实单量不知道，所以单量做成了可以调的倍数。

## 数据和许可

- 数据：[olist/work-at-olist-data](https://github.com/olist/work-at-olist-data)，提交号和每个文件的 SHA-256 校验值见 `data/raw_manifest.json`。原始数据不放进仓库，由脚本下载。
- 数据许可有两种说法：官方代码仓库附 MIT 许可文件（Copyright (c) 2019 @olist）；同一份数据在 [Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) 上标注 CC BY-NC-SA 4.0（署名、非商业、相同方式共享）。本项目按更严格的后者对待：只用于学习，不作商业用途。
- 代码：MIT，见 `LICENSE`。
- 本项目在 AI 助手协助下完成，包括代码、测试和文档。

## English summary

A small, reproducible study of warehouse network design on {{all_orders}} real orders from a Brazilian online marketplace (2016-2018). Two transparent formulas for freight and transport days are fitted on early orders and checked on later ones. An integer programme (HiGHS) picks the cities and assigns the 27 states; the plan is frozen on 2 April 2018 and replayed on {{test_orders}} real later orders. Three warehouses, Sao Paulo, Rio de Janeiro and Belo Horizonte, are the cheapest way to double the learning-period share of orders delivered within seven days. On the held-out orders they cut the average delivery time from {{today_days}} to {{plan_days}} days and raise that share from {{today_in_time}} to {{plan_in_time}}, but cost {{plan_dearer}} reais more per order: at the volume of this sample, warehouses buy speed, not savings. Asking sellers to hand over on the next working day already gives {{quick_faster}} of the {{plan_faster}} days. Sao Paulo is needed in every case tried; the other two cities depend on the speed target and on how fast parcels leave the warehouse. Stock is counted in whole units, inbound trucks by how full they are. All fixed costs are assumptions and are swept over wide ranges. Data: Olist, treated as non-commercial. Built with AI assistance.

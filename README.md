# 电商仓网规划：想送得更快，先做什么

平台想让包裹到得更快。该先做什么？每一步快多少、贵多少？本项目用巴西一个线上平台 2016 到 2018 年的 99,441 个真实订单来回答。

下载后用浏览器打开 `web/index.html`，拖动"愿意付多少钱"就能看结果，不用联网。两页的建议见 [规划方案](docs/规划方案.md)，检查和试算见 [核对与敏感性](docs/核对与敏感性.md)，不熟的词见 [术语表](docs/术语表.md)。

![网页截图：每单快一天愿意付 20 雷亚尔时，只值得在里约热内卢开一个仓](docs/img/page_desktop.png)

手机上也能看，见 [手机截图](docs/img/page_mobile.png)。

## 结论

1. **第一步不用开仓：让所有卖家在付款后的下一个工作日交货。** 平均送达从 10.0 天降到 8.8 天，7 天内送达从 38% 升到 47%，运费不变。48% 的订单本来就做到了；其余的只有一半改过来，是 9.4 天、43%。
2. **还要更快，就在里约热内卢试点一个仓，只放畅销品。** 第一步以后，里约州的客户平均还要等 10.2 天；开了仓是 8.6 天，7 天内送达从 34% 升到 49%。摊到全国，每单多花 3.5 雷亚尔（巴西货币），平均只快 0.19 天，相当于每单每快一天多花 18.3 雷亚尔。样本里这个仓每月只发约 319 单，自己租场地太浪费，所以建议用按件收费的第三方仓试点，不签长约。
3. **仓开得越多，每快一天越贵。** 第二个仓每快一天要 29.2，第三个 34.5，第四个 43.0。业务愿意付这个价，才值得开。
4. **先开里约，把握很大；价格和第二个仓，把握不大。** 换畅销品的门槛、换决策的月份、逐个改假设、重新抽样，一共 134 种情况，第一个仓都是里约。但价格会变：检验期里，里约仓每快一天多花的钱从 4 月的 13.0 涨到 8 月的 30.6，因为全国的运输都变快了，仓能省的天数少了。第二个仓按决策日的数据是圣保罗，检验下来却是萨尔瓦多更划算。
5. **仓里不会总有货。** 计划让 95% 的订单有货，拿真实订单一单一单放一遍，只有 81%。上面的数字都按放一遍的结果算。

## 检验结果

方案在 2018 年 4 月 2 日定死，只用那天以前的数据。然后把后面 20 周的真实订单放一遍，下表是其中 29,490 个能算天数的订单的平均。金额单位是雷亚尔（`results/replay.json`）。

| 网络 | 平均天数 | 90% 的订单不超过 | 7 天内送达 | 每单费用 | 比第一步多花 | 每快一天多花：平均 | 每快一天多花：最后加的仓 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 今天（真实值） | 10.00 | 18.4 | 38.2% | 24.1 | – | – | – |
| 第一步：卖家在下一个工作日交货 | 8.76 | 16.1 | 46.9% | 24.1 | 0 | – | – |
| 第一步 + 1 个仓：里约热内卢 | 8.57 | 15.7 | 48.6% | 27.5 | 3.5 | 18.3 | 18.3 |
| 第一步 + 2 个仓：再加圣保罗 | 8.42 | 15.5 | 50.4% | 31.7 | 7.6 | 23.0 | 29.2 |
| 第一步 + 3 个仓：再加贝洛奥里藏特 | 8.31 | 15.3 | 51.5% | 35.6 | 11.5 | 25.9 | 34.5 |
| 第一步 + 4 个仓：再加阿雷格里港 | 8.23 | 15.2 | 52.3% | 39.2 | 15.2 | 28.6 | 43.0 |
| 做不到的上限：同样 4 个仓，每种商品都提前备好、从不缺货 | 7.25 | 13.6 | 63.0% | 算不出 | – | – | – |

- 费用和天数都摊到全国每一单，包括没有用到仓的订单。真正从里约仓发出的只占 4.7%。
- 第二个仓还有两个候选。按决策日的数据，圣保罗从 18.7 起值得，贝洛奥里藏特 19.9，萨尔瓦多 21.8。三种都定死后拿去检验，每快一天分别多花 29.2、34.5、25.3，最划算的反而是萨尔瓦多。所以第二个仓要用新的数据再定。
- 入仓运输和收货上架，按搬进仓的每一件算，不管后来有没有卖掉：里约仓 20 周搬进 4,131 件，只卖掉 1,574 件。开仓时第一次装满货架要另花约 1.4 万雷亚尔，是一次性的，没有摊进去。
- 按周重新抽样，里约仓平均快的天数有 95% 落在 0.16 到 0.22 之间，每快一天多花的钱有 95% 落在 15.7 到 21.3 之间。
- 上限做不到，因为平台不可能提前知道哪些商品会卖，所以也算不出费用。

谁会感觉到变快：

| 谁的订单 | 占全国订单 | 今天 | 第一步以后 | 再开里约仓 | 7 天内送达：今天 → 第一步 → 开仓 |
|---|---:|---:|---:|---:|---:|
| 里约热内卢州的全部订单 | 12% | 11.5 天 | 10.2 天 | 8.6 天 | 27% → 34% → 49% |
| 圣埃斯皮里图州的全部订单 | 2% | 14.3 天 | 12.9 天 | 12.5 天 | 7% → 9% → 11% |
| 其中真的从里约仓发出的订单 | 4.7% | 12.1 天 | 10.8 天 | 6.8 天 | 22% → 28% → 65% |
| 全国所有订单 | 100% | 10.0 天 | 8.8 天 | 8.6 天 | 38% → 47% → 49% |

**样本只是平台订单的一部分**，每月约 6,800 单。按这个单量，里约仓的全部费用（场地、人工和货）摊到全国每一单是 3.8 雷亚尔，其中 2.2 是不随单量变的场地和固定费。真实单量更大，每单摊到的就更少。真正决定以前，要用全部单量重算。

## 怎么做的

| 步骤 | 做法 | 代码 |
|---|---|---|
| 1. 整理数据 | 用 SQL（查询数据库的语言）清洗，一个订单一行；94.1% 的订单可用，丢掉的逐条记原因 | `sql/`，`scripts/step1_data.py` |
| 2. 两条公式 | 运费看距离、重量、件数、是否同州；运输天数看距离、是否同州、收货大区。从仓库发货的运费和天数 = 真实值 × 公式给出的比例 | `src/ecomnet/formulas.py` |
| 3. 需求 | 每州每周的订单数，四种预测方法比较，选用"最近 4 周平均" | `src/ecomnet/demand.py` |
| 4. 选仓 | 每个州要么照旧直发，要么走仓。先定一个"为快一天愿意付的钱"，再用整数规划（开不开仓只能选是或否）找出"多花的钱 − 愿意付的钱 × 快的天数"最小的方案。这个价格从 0 往上走，就看出什么价钱值得开第几个仓、开在哪 | `src/ecomnet/network.py` |
| 5. 备货 | 只放畅销品：过去 90 天卖出至少 3 件的商品，每月更新一次清单。按整件算每种商品放几件，新上清单的商品每月都要搬进仓 | `src/ecomnet/stock.py` |
| 6. 检验 | 把真实订单按时间一单一单放一遍：当时架上有货才从仓里发，否则卖家直发；卖掉一件就补一件，两周后到 | `src/ecomnet/shelf_replay.py` |
| 7. 遇到麻烦 | 需求涨三成、停一个仓、长途运输变慢，再放一遍 | `scripts/step6_stress.py` |
| 8. 诊断 | 每条线路和自己的过去比，找出异常变慢，并给出可能的原因 | `src/ecomnet/diagnose.py` |

## 真实、估算、假设

| 类别 | 内容 |
|---|---|
| 真实 | 订单、运费、下单到签收的时间、买卖双方的邮编坐标、商品重量和售价。"今天"那一行全部是真实值。 |
| 估算 | 第一步以后的天数（卖家交货时间改成下一个工作日，运输时间不变）；从仓库发货的运费和天数。 |
| 假设 | 仓库的租金和人工、入仓运输、收货上架、备货的费用；仓库付款后 1 天备好货，承运商周一到周五取货；补货要两周。每一项都换过数字再算，见 [核对与敏感性](docs/核对与敏感性.md)。 |
| 模拟 | 仓里有没有货：订单是真实的，货架和补货是按规则模拟的。测试用的小数据（`tests/fixture/`）完全是虚构的。 |

## 局限

- 选仓的规则在看过检验期的结果以后改过两次，所以检验期不再是没看过的数据。方案本身只用决策日以前的数据算。改了什么见 [设计说明](docs/设计说明.md)。
- 第一步假设所有迟交的卖家都能改，也没有算管理他们要花多少力气。
- 运费是向买家收取的金额，不一定等于付给承运商的钱。没有算各州之间的税、退货和货损，也没有算送得更快能多卖多少。
- 距离是直线距离。真实道路更长，但入仓运输摊到每单只有 0.3 雷亚尔，影响很小。没有考虑节假日。
- 没有算到卖家那里取货的费用：里约仓每月约要去 454 次，每次每花 10 雷亚尔，每快一天就多 3.5 雷亚尔。
- 掉出清单的商品没有退回卖家，20 周以后占里约仓货值的 48%。退回去的运费也没有算。

## 怎么运行

需要 Python 3.11。

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt    # Linux 和 macOS 用 .venv/bin/python
.venv/Scripts/python -m pytest                             # 281 个离线测试，约一分钟
.venv/Scripts/python scripts/fetch_data.py                 # 下载 6 个数据文件，约 105 MB
.venv/Scripts/python scripts/run_all.py                    # 全部重算，几分钟
```

文档里描述结果的数字由 `scripts/build_docs.py` 从 `results/` 填入，出处列在 `results/facts.json`。

## 数据和许可

- 数据：[olist/work-at-olist-data](https://github.com/olist/work-at-olist-data)，提交号和每个文件的 SHA-256 校验值见 `data/raw_manifest.json`。原始数据不放进仓库，由脚本下载。
- 官方代码仓库附 MIT 许可文件（Copyright (c) 2019 @olist）；同一份数据在 [Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) 上标注 CC BY-NC-SA 4.0（署名、非商业、相同方式共享）。本项目按更严格的后者对待：只用于学习，不作商业用途。
- 代码：MIT，见 `LICENSE`。
- 本项目在 AI 助手协助下完成，包括代码、测试和文档。

## English summary

How can an online marketplace deliver faster, what should it do first, and what does each step cost? A small, reproducible study on 99,441 real orders from Brazil (2016-2018). Step one needs no warehouse: if every seller hands over on the next working day, the average delivery time falls from 10.0 to 8.8 days at the same freight. Step two is a pilot warehouse in Rio de Janeiro that stocks popular goods only: customers in Rio state wait 8.6 instead of 10.2 days, and every day saved per order costs 18.3 reais. Further warehouses cost 29.2 reais per day and more. An integer programme (HiGHS) lets every state choose between direct shipping and one warehouse at a given price of speed. The plans were frozen on 2 April 2018 and judged with the real orders of the next 20 weeks, played one by one against simulated shelves; 81% of the orders for listed goods found them in stock, not the planned 95%, and every unit moved in is paid for, sold or not. Rio came first in all 134 variations tried; the price and the second city are much less certain. All warehouse costs are assumptions. Data: Olist, treated as non-commercial. Built with AI assistance.

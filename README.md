# 电商仓网规划：想送得更快，先做什么

平台想让包裹到得更快。该先做什么？每一步快多少、贵多少？本项目用巴西一个线上平台 2016 到 2018 年的 99,441 个真实订单来回答。

打开[网页版](https://luoaini1213.github.io/ecommerce-warehouse-network/)，拖动"愿意付多少钱"就能看结果；下载后直接打开 `web/index.html` 也行，不用联网。建议见 [规划方案](docs/规划方案.md)，检查和试算见 [核对与敏感性](docs/核对与敏感性.md)，不熟的词见 [术语表](docs/术语表.md)。

![网页截图：每单快一天愿意付 7 雷亚尔时，只值得在里约热内卢开一个仓](docs/img/page_desktop.png)

手机上也能看，见 [手机截图](docs/img/page_mobile.png)。

## 结论

1. **第一步不用开仓：让所有卖家在付款后的下一个工作日交货。** 平均送达从 10.0 天降到 8.8 天，7 天内送达从 38% 升到 47%，运费不变。48% 的订单本来就做到了；其余的只有一半改过来，是 9.4 天、43%。
2. **还要更快，就在里约热内卢试点一个仓。** 用按包裹收费的第三方仓，不签长约，只放最畅销的 284 种商品。按每发一个包裹收 20 雷亚尔（巴西货币）算，从仓里发出的包裹平均快 5.0 天，多花约 33 雷亚尔，也就是每快一天多花 6.6 雷亚尔。在第一步的基础上，里约州的客户平均再从 10.2 天降到 9.4 天。
3. **只有很看重速度的业务才值得开。** 包裹里的货平均是 104 雷亚尔，多花 33 雷亚尔不是小数目。而且从里约仓发出的包裹只占全国的 1.9%，摊到全国，平均只快 0.09 天。
4. **再开别的仓，或者再多放商品，每快一天都更贵。** 照样在圣保罗开第二个仓是 7.3，再往后的城市是 9.8 到 12.2；把里约的清单放宽到卖出 5 件以上的商品，多出来的每一天要 15.3。业务愿意付这个价，才继续。
5. **先开里约，把握很大；价格，把握不大。** 换清单的长短、换决策的月份、逐个改假设，共 29 种情况，再加 100 次重新抽样、100 次把所有假设一起随机改，第一个仓都是里约。但价格会变：里约仓每快一天多花的钱，从 4 月的 5.0 涨到 8 月的 11.9，因为全国的运输都变快了，仓能省的天数少了。

## 检验结果

方案在 2018 年 4 月 2 日定死，只用那天以前的数据。然后把后面 20 周的真实订单放一遍，下表是其中 29,490 个能算天数的订单的平均。仓都按第三方仓算，每发一个包裹收 20 雷亚尔。金额单位是雷亚尔（`results/replay.json`）。

| 网络 | 平均天数 | 90% 的订单不超过 | 7 天内送达 | 每单费用 | 比第一步多花 | 每快一天多花：平均 | 每快一天多花：最后加的仓 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 今天（真实值） | 10.00 | 18.4 | 38.2% | 24.08 | – | – | – |
| 第一步：卖家在下一个工作日交货 | 8.76 | 16.1 | 46.9% | 24.08 | 0 | – | – |
| 第一步 + 1 个仓：里约热内卢 | 8.66 | 15.9 | 47.8% | 24.69 | 0.61 | 6.6 | 6.6 |
| 第一步 + 2 个仓：再加圣保罗 | 8.61 | 15.9 | 48.5% | 25.09 | 1.02 | 6.9 | 7.3 |
| 第一步 + 3 个仓：再加阿雷格里港 | 8.56 | 15.8 | 48.9% | 25.54 | 1.47 | 7.6 | 10.2 |
| 第一步 + 4 个仓：再加贝洛奥里藏特 | 8.51 | 15.7 | 49.4% | 26.16 | 2.08 | 8.6 | 12.2 |
| 做不到的上限：同样 4 个仓，每种商品都提前备好、从不缺货 | 7.33 | 13.8 | 62.7% | 算不出 | – | – | – |

- 费用和天数都摊到全国每一单，包括没有用到仓的订单。
- 每快一天多花 = 每单多花的钱 ÷ 每单平均快的天数。例如里约仓：0.613 ÷ 0.0928 = 6.6。只看从仓里发出的包裹也是这个数，因为钱都花在它们身上。最后一列只看加上最后那个仓以后，多花的钱和多快的天数。
- 运输、收货上架和退货，搬动的每一件都算钱，不管后来有没有卖掉。里约仓开仓时放 677 件，20 周里又搬进 1,136 件；卖掉 640 件，退回卖家 571 件，最后架上还有 602 件。第一次装满货架另花约 3,000 雷亚尔，是一次性的，没有摊进去。
- 仓里不会总有货。计划让 95% 的订单有货，拿真实订单一单一单放一遍，里约仓是 86%。缺货的由卖家直发。上面的数字都按放一遍的结果算。
- 按周重新抽样，里约仓每快一天多花的钱有 95% 落在 5.7 到 7.8 之间。
- 上限做不到，因为平台不可能提前知道哪些商品会卖，所以也算不出费用。

谁会感觉到变快：

| 谁的订单 | 占全国订单 | 今天 | 第一步以后 | 再开里约仓 | 7 天内送达：今天 → 第一步 → 开仓 |
|---|---:|---:|---:|---:|---:|
| 里约热内卢州的全部订单 | 12% | 11.5 天 | 10.2 天 | 9.4 天 | 27% → 34% → 42% |
| 其中真的从里约仓发出的订单 | 1.9% | 12.4 天 | 11.1 天 | 6.1 天 | 20% → 25% → 73% |
| 全国所有订单 | 100% | 10.0 天 | 8.8 天 | 8.7 天 | 38% → 47% → 48% |

**样本只是平台订单的一部分**，每月约 6,800 单，里约仓每月只发约 129 个包裹。所以不建议自己租场地：按每月 15,000 雷亚尔算，每快一天要 26.4 雷亚尔，多放商品来摊薄也要 21.5。真正决定以前，要用全部单量和当地报价重算。

## 怎么做的

| 步骤 | 做法 | 代码 |
|---|---|---|
| 1. 整理数据 | 用 SQL（查询数据库的语言）清洗，一个订单一行；94.1% 的订单可用，丢掉的逐条记原因 | `sql/`，`scripts/step1_data.py` |
| 2. 两条公式 | 运费看距离、重量、件数、是否同州；运输天数看距离、是否同州、收货大区。从仓库发货的运费和天数 = 真实值 × 公式给出的比例 | `src/ecomnet/formulas.py` |
| 3. 需求 | 每州每周的订单数，四种预测方法比较，选用"最近 4 周平均" | `src/ecomnet/demand.py` |
| 4. 选仓 | 每个州要么照旧直发，要么走仓。先定一个"为快一天愿意付的钱"，再用整数规划（开不开仓只能选是或否）找出"多花的钱 − 愿意付的钱 × 快的天数"最小的方案。这个价格从 0 往上走，就看出什么价钱值得开第几个仓、开在哪 | `src/ecomnet/network.py` |
| 5. 备货 | 每个仓只放畅销品：过去 90 天全国卖出至少 10 件、卖家又不在本州的商品。每月换一次清单，提前两周定好；掉出清单的退回卖家 | `src/ecomnet/stock.py` |
| 6. 检验 | 把真实订单按时间一单一单放一遍：当时架上有货才从仓里发，否则卖家直发；卖掉一件就补一件，两周后到 | `src/ecomnet/shelf_replay.py` |
| 7. 遇到麻烦 | 需求涨三成、停一个仓、长途运输变慢，再放一遍 | `scripts/step6_stress.py` |
| 8. 诊断 | 每条线路和自己的过去比，找出异常变慢，并给出可能的原因 | `src/ecomnet/diagnose.py` |

## 真实、估算、假设

| 类别 | 内容 |
|---|---|
| 真实 | 订单、运费、下单到签收的时间、买卖双方的邮编坐标、商品重量和售价。"今天"那一行全部是真实值。 |
| 估算 | 第一步以后的天数（卖家交货时间改成下一个工作日，运输时间不变）；从仓库发货的运费和天数。 |
| 假设 | 第三方仓的收费，入仓和退回的运输，收货上架和备货的费用；仓库付款后 1 天备好货，承运商周一到周五取货；补货要两周。每一项都换过数字再算，见 [核对与敏感性](docs/核对与敏感性.md)。 |
| 模拟 | 仓里有没有货：订单是真实的，货架和补货是按规则模拟的。测试用的小数据（`tests/fixture/`）完全是虚构的。 |

## 局限

- 选仓的规则在看过检验期的结果以后改过四次，所以检验期不再是没看过的数据。方案本身只用决策日以前的数据算。改了什么见 [设计说明](docs/设计说明.md)。
- 第三方仓的收费是假设，没有查到能核实的公开报价。每发一个包裹收 10 到 40 雷亚尔，里约仓每快一天是 4.6 到 10.6；如果每月另收固定费，每 1,000 雷亚尔再多 1.6。
- 第一步假设所有迟交的卖家都能改，也没有算管理他们要花多少力气。
- 运费是向买家收取的金额，不一定等于付给承运商的钱。没有算各州之间的税、买家退货和货损，也没有算送得更快能多卖多少。
- 没有算到卖家那里取货的费用：里约仓每月约要去 124 次，假如每次 10 雷亚尔，每快一天就多 2.0 雷亚尔。
- 距离是直线距离。真实道路更长，但入仓运输摊到每单只有 0.1 雷亚尔，影响很小。没有考虑节假日。

## 怎么运行

需要 Python 3.11。

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt    # Linux 和 macOS 用 .venv/bin/python
.venv/Scripts/python -m pytest                             # 311 个离线测试，约一分钟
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

How can an online marketplace deliver faster, what should it do first, and what does each step cost? A small, reproducible study on 99,441 real orders from Brazil (2016-2018). Step one needs no warehouse: if every seller hands over on the next working day, the average delivery time falls from 10.0 to 8.8 days at the same freight. Step two is a pilot in Rio de Janeiro with a third-party warehouse that stocks the 284 best-selling products. At an assumed fee of 20 reais per parcel, the parcels that leave from there arrive 5.0 days earlier for about 33 reais more, or 6.6 reais per day saved. A second warehouse in Sao Paulo costs 7.3 reais per day, further ones 9.8 to 12.2. An integer programme (HiGHS) lets every state choose between direct shipping and one warehouse at a given price of speed. The plans were frozen on 2 April 2018 and judged with the real orders of the next 20 weeks, played one by one against simulated shelves; 86% of the orders for goods stocked in Rio found them there, not the planned 95%. Rio came first in every variation tried; the price and the second city are less certain. All warehouse costs are assumptions. Data: Olist, treated as non-commercial. Built with AI assistance.

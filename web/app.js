"use strict";
/* The page only shows numbers computed in Python (web/data.js). No library, no network request. */
const D = window.DATA;
const COLOR = { SP: 1, RJ: 2, MG: 3, RS: 4 };                        // a city keeps its colour
const color = (code) => (COLOR[code] ? `var(--s${COLOR[code]})` : "var(--rest)");
const place = Object.fromEntries(D.states.map((s) => [s.code, s]));
const $ = (id) => document.getElementById(id);
const one = (v) => v.toFixed(1);
const two = (v) => v.toFixed(2);
const percent = (v) => `${Math.round(v * 100)}%`;
const names = (codes) => codes.map((c) => place[c].city).join("、");
let price = 7;                                                       // just enough for the first warehouse

/* ---------- small helpers ---------- */
function node(kind, tag, options, children) {
  const item = kind === "svg" ? document.createElementNS("http://www.w3.org/2000/svg", tag) : document.createElement(tag);
  for (const [key, value] of Object.entries(options)) {
    if (key === "text") item.textContent = value;
    else item.setAttribute(key, value);
  }
  item.append(...children);
  return item;
}
const html = (tag, options = {}, ...children) => node("html", tag, options, children);
const svg = (tag, options = {}, ...children) => node("svg", tag, options, children);
const swatch = (fill) => html("span", { class: "swatch", style: `background:${fill}` });

/* a cell is a text or { text, class, swatch } */
function fillTable(table, head, rows) {
  const cell = (tag, c) => {
    const item = typeof c === "object" ? c : { text: c };
    const made = html(tag, item.class ? { class: item.class } : {});
    if (item.swatch) made.append(swatch(item.swatch));
    made.append(item.text);
    return made;
  };
  table.replaceChildren(
    html("thead", {}, html("tr", {}, ...head.map((c) => cell("th", c)))),
    html("tbody", {}, ...rows.map((r) => html("tr", r.now ? { class: "now" } : {}, ...r.cells.map((c) => cell("td", c))))));
}
const num = (text) => ({ text, class: "num" });
const wide = (text) => ({ text, class: "wide" });                    // gets its own line on a phone
const tile = (name, value, unit, note, better) => html("div", { class: "tile" },
  html("div", { class: "name", text: name }),
  html("div", { class: "value" }, value, html("small", { text: unit })),
  html("div", { class: better ? "note better" : "note", text: note }));

/* ---------- step one ---------- */
function drawFirst() {
  const now = D.today, then = D.step_one;
  $("first-tiles").replaceChildren(
    tile("平均送达", one(then.avg_days), "天", `▼ 今天 ${one(now.avg_days)} 天`, true),
    tile(`${D.service_days} 天内送达`, percent(then.share_in_time), "的订单", `▲ 今天 ${percent(now.share_in_time)}`, true),
    tile("每单运费", one(then.cost_per_order), "雷亚尔", "和今天一样", false));
  $("first-text").textContent = `从付款确认算起，下一个工作日就把货交给承运商，不用开仓。已有 ${percent(D.already_quick)} 的订单做到了；其余的如果只有一半改过来，平均是 ${one(D.half.avg_days)} 天，`
    + `${D.service_days} 天内送达 ${percent(D.half.share_in_time)}。管理卖家要花的力气没有数据，没有算。`;
}

/* ---------- step two: the price, the map and the tables ---------- */
const choice = () => D.by_price.filter((r) => r.from <= price).pop();
const plan = () => D.plans[choice().count];

function drawAnswer() {
  const p = plan(), next = D.by_price.find((r) => r.from > price), c = D.contract;
  $("price").value = price;
  $("price").setAttribute("aria-valuetext", `${price} 雷亚尔`);
  $("price-text").textContent = `${price} 雷亚尔`;
  $("answer").textContent = (p.count ? `值得开 ${p.count} 个仓：${names(p.warehouses)}。` : "还不值得开仓，只做第一步。")
    + (next ? `愿意付到 ${one(next.from)} 以上，才值得${p.count ? "开" : "先开"} ${next.count} 个仓。` : "再多的仓这里没有算。");
  const base = D.step_one, same = p.count === 0;
  $("tiles").replaceChildren(
    tile("平均送达", two(p.avg_days), "天", same ? "就是第一步的结果" : `▼ 比第一步快 ${two(p.days_saved)} 天`, !same),
    tile(`${D.service_days} 天内送达`, percent(p.share_in_time), "的订单", same ? "就是第一步的结果" : `▲ 第一步是 ${percent(base.share_in_time)}`, !same),
    tile("每单费用", one(p.cost_per_order), "雷亚尔", same ? "只有运费" : `▲ 比第一步贵 ${one(p.extra_cost)}`, false),
    tile("每快一天多花", same ? "–" : one(p.reais_per_day), same ? "" : "雷亚尔", same ? "没有开仓" : "多花的钱 ÷ 快的天数", false));

  fillTable($("ladder"), ["愿意付", wide("开哪些仓"), num("平均送达")], D.by_price.map((r) => ({ now: r === choice(),
    cells: [r.from ? `${one(r.from)} 起` : "不到 " + one(D.by_price[1].from), wide(r.count ? names(D.plans[r.count].warehouses) : "不开仓，只做第一步"), num(`${two(D.plans[r.count].avg_days)} 天`)] })));

  const first = D.plans[1], home = place[first.warehouses[0]].city;
  $("contract").textContent = `按第三方仓算：每发一个包裹收 ${c.fee} 雷亚尔，存放、拣货、打包都算在内。每个仓只放畅销品，也就是过去 90 天卖出至少 ${c.min_units} 件、卖家又在外州的商品。`;
  $("own-site").textContent = `自己租场地要贵得多：每月 ${c.own_site_month.toLocaleString("en-US")} 雷亚尔，而${home}仓在样本里每月只发约 ${Math.round(c.parcels_per_month)} 个包裹。这样每快一天要 ${one(c.own_site_reais_per_day)} 雷亚尔，第三方仓是 ${one(first.reais_per_day)}。`;

  $("serve-card").hidden = same;
  if (!same) {
    const states = (w) => D.states.filter((s) => p.serve[s.code] === w).map((s) => s.name).join("、");
    fillTable($("serve"), ["仓", wide("管哪些州"), num("占全国订单"), num("第一步"), num("开仓后")], p.warehouses.map((w) => {
      const g = p.customers[w];
      return { cells: [{ text: place[w].city, class: "city", swatch: color(w) }, wide(states(w)), num(percent(g.share)), num(`${one(g.step_one.avg_days)} 天`), num(`${one(g.with_warehouse.avg_days)} 天`)] };
    }));
    const orders = p.warehouses.reduce((sum, w) => sum + p.customers[w].share, 0);
    const through = p.warehouses.reduce((sum, w) => sum + p.customers[w].share * p.customers[w].through, 0) / orders;
    $("through").textContent = `天数是这些州全部订单的平均。其中只有 ${percent(through)} 真的从仓里发出：商品在仓里的清单上，而且当时架上有货。这些包裹平均快 ${one(p.days_saved_per_parcel)} 天，多花约 ${Math.round(p.extra_cost_per_parcel)} 雷亚尔。其余的照旧由卖家直发。`;
  }
  drawMap(p);
  drawStress(p);
}

const MAP = { width: 430, height: 412, x: (lng) => (lng + 74.6) * 9.7, y: (lat) => (5.9 - lat) * 10.1 };
function drawMap(p) {
  const box = $("map"), unit = MAP.width / Math.max(280, box.clientWidth);     // one screen pixel in map units
  $("legend").replaceChildren(...p.warehouses.map((w) => html("span", {}, swatch(color(w)), `${place[w].city}仓`)), html("span", {}, swatch("var(--rest)"), "卖家直发"));
  const root = svg("svg", { viewBox: `0 0 ${MAP.width} ${MAP.height}`, role: "img",
    "aria-label": p.count ? `巴西地图，开了 ${names(p.warehouses)} 的仓。每个仓管的州见旁边的表格。` : "巴西地图，所有州都由卖家直发。" });
  const dots = svg("g");
  for (const [lat, lng, s] of D.points) {
    const { code } = D.states[s];
    dots.append(svg("circle", { class: "dot", "data-s": code, cx: MAP.x(lng).toFixed(1), cy: MAP.y(lat).toFixed(1), r: 1.55, fill: color(p.serve[code]), opacity: p.serve[code] ? 0.7 : 0.45 }));
  }
  root.append(dots);
  for (const s of D.states) {                                        // a line from the warehouse to every other state it serves
    const w = place[p.serve[s.code]];
    if (!w || w === s) continue;
    root.append(svg("line", { x1: MAP.x(w.lng), y1: MAP.y(w.lat), x2: MAP.x(s.lng), y2: MAP.y(s.lat), stroke: color(w.code), "stroke-width": 1.4 * unit, opacity: 0.85 }),
      svg("circle", { cx: MAP.x(s.lng), cy: MAP.y(s.lat), r: 2.6 * unit, fill: color(w.code) }));
  }
  for (const code of p.warehouses) {
    const w = place[code], left = code === "SP" || code === "MG";    // labels of the coast stand over the sea, the others on land
    root.append(svg("circle", { cx: MAP.x(w.lng), cy: MAP.y(w.lat), r: 7 * unit, fill: color(code), stroke: "var(--surface)", "stroke-width": 2 * unit }),
      svg("text", { class: "halo", x: MAP.x(w.lng) + (left ? -11 : 11) * unit, y: MAP.y(w.lat) + 5 * unit, "text-anchor": left ? "end" : "start", "font-size": 13 * unit, "font-weight": 700, "stroke-width": 4 * unit, text: w.city }));
  }
  // hover or tap: find the nearest dot and describe its state
  const near = (event) => {
    const r = root.getBoundingClientRect();
    const x = ((event.clientX - r.left) / r.width) * MAP.width, y = ((event.clientY - r.top) / r.height) * MAP.height;
    let best = null, distance = 14 * 14;
    for (const [lat, lng, s] of D.points) {
      const d = (MAP.x(lng) - x) ** 2 + (MAP.y(lat) - y) ** 2;
      if (d < distance) { distance = d; best = D.states[s]; }
    }
    dots.querySelectorAll(".dot").forEach((n) => n.classList.toggle("on", Boolean(best) && n.dataset.s === best.code));
    if (!best) { hideTip(); return; }
    const row = D.by_state[best.code], w = p.serve[best.code];
    const lines = [["今天", `${one(row.today[0])} 天`], ["第一步", `${one(row.step_one[0])} 天`]];
    if (w) lines.push(["开仓后", `${one(row[p.count][0])} 天`]);
    lines.push([`${D.service_days} 天内送达`, w ? `${percent(row.step_one[1])} → ${percent(row[p.count][1])}` : percent(row.step_one[1])], ["谁发货", w ? `${place[w].city}仓和卖家` : "卖家直发"]);
    showTip(event, `${best.name}州`, lines);
  };
  const leave = () => { hideTip(); dots.querySelectorAll(".on").forEach((n) => n.classList.remove("on")); };
  root.addEventListener("pointermove", near);
  root.addEventListener("pointerdown", near);
  root.addEventListener("pointerleave", leave);
  box.replaceChildren(root);
}

function showTip(event, title, lines) {
  const tip = $("tip");
  tip.replaceChildren(html("b", { text: title }), ...lines.map(([name, value]) => html("div", { class: "line" }, html("span", { text: name }), html("strong", { text: value }))));
  tip.hidden = false;
  const left = Math.min(event.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
  const top = event.clientY + tip.offsetHeight + 24 > window.innerHeight ? event.clientY - tip.offsetHeight - 12 : event.clientY + 16;
  tip.style.left = `${Math.max(8, left)}px`;
  tip.style.top = `${Math.max(8, top)}px`;
}
const hideTip = () => { $("tip").hidden = true; };

/* ---------- trouble: step one against step one plus warehouses ---------- */
function drawStress(p) {
  const rows = Object.entries(D.stress[p.count || 1]);
  fillTable($("stress"), ["情形", num("只做第一步"), ...(p.count ? [num(`再开 ${p.count} 个仓`), num("快多少")] : [])],
    rows.map(([name, r]) => ({ cells: [name, num(`${one(r.step_one.avg_days)} 天`), ...(p.count ? [num(`${one(r.with_warehouses.avg_days)} 天`), num(`${two(r.days_saved)} 天`)] : [])] })));
  $("stress-note").textContent = (p.count ? "" : "把上面的价格往右拖，开了仓就能一起比较。")
    + "都是平均送达天数，用同样 20 周的真实订单。需求涨三成时，备货也按多三成计划；仓停的四周里，货由卖家直发；长途变慢按 2018 年 2 到 3 月真实的变慢程度算，补货也跟着变慢。";
}

/* ---------- start ---------- */
function start() {
  $("test-orders").textContent = D.test_orders.toLocaleString("en-US");
  $("price").max = D.highest_price;
  $("ticks").replaceChildren(...Array.from({ length: D.highest_price / 5 + 1 }, (_, i) => html("span", { text: i * 5 })));
  $("price").addEventListener("input", (e) => { price = Number(e.target.value); drawAnswer(); });
  drawFirst();
  drawAnswer();
  let timer;
  window.addEventListener("resize", () => { clearTimeout(timer); timer = setTimeout(drawAnswer, 120); });
}
start();

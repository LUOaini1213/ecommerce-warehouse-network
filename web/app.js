"use strict";
/* The page only shows numbers computed in Python (web/data.js). No library, no network request. */
const D = window.DATA;
const state = { count: D.recommended, volume: 1, fee: 6000 };
const COLOR = { SP: 1, RJ: 2, MG: 3, BA: 4, PR: 5, RS: 6, DF: 7, GO: 7, PI: 8, SC: 8 };   // a city keeps its colour
const color = (code) => `var(--s${COLOR[code] || 8})`;
const place = Object.fromEntries(D.states.map((s) => [s.code, s]));
const $ = (id) => document.getElementById(id);
const one = (v) => v.toFixed(1);
const percent = (v) => `${Math.round(v * 100)}%`;
const thousands = (v) => Math.round(v).toLocaleString("en-US");
const about = (v) => { const unit = 10 ** (Math.floor(Math.log10(v)) - 1); return thousands(Math.round(v / unit) * unit); };   // two digits
const less = (a, b) => one(Number(one(a)) - Number(one(b)));       // difference of the numbers as shown

/* ---------- small helpers ---------- */
function html(tag, options = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(options)) {
    if (key === "text") node.textContent = value;
    else if (key === "style") node.style.cssText = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
}
function svg(tag, options = {}, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(options)) {
    if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
}
function fillTable(table, head, rows) {
  const cell = (tag, c) => {
    const item = typeof c === "object" && c !== null && !(c instanceof Node) ? c : { text: c };
    if (item instanceof Node) return html(tag, {}, item);
    const node = html(tag, item.num || item.wide ? { class: item.num ? "num" : "wide" } : {});
    node.append(...(item.nodes || [document.createTextNode(item.text)]));
    return node;
  };
  table.replaceChildren(
    html("thead", {}, html("tr", {}, ...head.map((c) => cell("th", c)))),
    html("tbody", {}, ...rows.map((r) => html("tr", r.now ? { class: "now" } : {}, ...r.cells.map((c) => cell("td", c))))));
}
const num = (text) => ({ text, num: true });
const wide = (text) => ({ text, wide: true });                        // gets its own line on a phone

/* ---------- tooltip: the same content on hover, focus and tap ---------- */
function showTip(event, title, lines) {
  const tip = $("tip");
  tip.replaceChildren(html("b", { text: title }), ...lines.map((l) => {
    const name = html("span", {});
    if (l.color) name.append(html("span", { class: "stroke", style: `background:${l.color}` }));
    name.append(l.name);
    return html("div", { class: "line" }, name, html("strong", { text: l.value }));
  }));
  tip.hidden = false;
  let x = event.clientX, y = event.clientY;
  if (x === undefined || (x === 0 && y === 0)) {
    const box = event.target.getBoundingClientRect();
    x = box.left + box.width / 2; y = box.top;
  }
  const left = Math.min(x + 14, window.innerWidth - tip.offsetWidth - 8);
  const top = y + tip.offsetHeight + 24 > window.innerHeight ? y - tip.offsetHeight - 12 : y + 16;
  tip.style.left = `${Math.max(8, left)}px`;
  tip.style.top = `${Math.max(8, top)}px`;
}
const hideTip = () => { $("tip").hidden = true; };

/* ---------- first section: slider, map, tiles, table ---------- */
const bySize = (c) => [...c.warehouses].sort((a, b) => c.order_share[b] - c.order_share[a]);
function choiceName(c) {
  return c.count === 0 ? "不开仓（今天）" : `${c.count} 个仓：${bySize(c).map((w) => place[w].city).join("、")}`;
}

function drawChoice() {
  const c = D.choices[state.count];
  $("count").value = state.count;
  $("count").setAttribute("aria-valuetext", choiceName(c));
  [...$("ticks").children].forEach((t, i) => t.classList.toggle("on", i === state.count));
  let text = choiceName(c) + "。";
  const goal = `"${D.service_days} 天送达率翻倍"的目标`;
  if (state.count === D.recommended) text += `按决策日以前的订单算，这是达到${goal}的最省方案。`;
  else if (state.count === 1) text += `最省钱的开仓方案，但达不到${goal}。`;
  else if (state.count && !c.meets_target) text += `这么多仓里最快的选法，仍达不到${goal}。`;
  $("choice-text").textContent = text;

  $("map-title").textContent = state.count ? "每个仓服务的范围" : "今天的货从哪里发出";
  $("map-note").textContent = state.count ? "一个点代表一小块有邮编的地区，颜色表示由哪个仓发货" : "圆圈越大，那个州的卖家发出的订单越多";

  const today = D.choices[0];
  const tile = (name, value, unit, delta, better) => html("div", { class: "tile" },
    html("div", { class: "name", text: name }),
    html("div", { class: "value" }, value, html("small", { text: unit })),
    html("div", { class: better ? "delta better" : "delta", text: delta }));
  const same = state.count === 0;
  $("tiles").replaceChildren(
    tile("平均送达", one(c.avg_days), "天", same ? "真实值" : `▼ 比今天快 ${less(today.avg_days, c.avg_days)} 天`, !same),
    tile(`${D.service_days} 天内送达`, percent(c.share_in_time), "的订单", same ? "真实值" : `▲ 今天只有 ${percent(today.share_in_time)}`, !same),
    tile("每单费用", one(c.cost_per_order), "雷亚尔", same ? "真实运费" : `▲ 比今天贵 ${less(c.cost_per_order, today.cost_per_order)}`, false));

  $("popular").textContent = same ? "三个数字都来自检验期的真实订单。"
    : `上面是全部商品都提前入仓的最好情况。如果只有畅销品入仓（约占 ${percent(D.popular_share)} 的订单）：平均 ${one(c.popular_only.avg_days)} 天，`
      + `${D.service_days} 天内 ${percent(c.popular_only.share_in_time)}，每单 ${one(c.popular_only.cost_per_order)} 雷亚尔。`;

  const quick = D.quick_sellers;
  $("step-one").textContent = `不开仓，只要求卖家在付款后的下一个工作日交货：平均 ${one(quick.avg_days)} 天，${D.service_days} 天内 ${percent(quick.share_in_time)}，运费不变。`
    + (state.count ? `和这个做法相比，${state.count} 个仓${Number(less(quick.avg_days, c.avg_days)) > 0 ? `快 ${less(quick.avg_days, c.avg_days)} 天` : "没有更快"}，每单贵 ${less(c.cost_per_order, quick.cost_per_order)}。` : "");

  const names = (list) => list.map((s) => place[s].name).join("、");
  $("serve-title").textContent = same ? "今天的货从哪里发出" : "每个仓服务哪些州";
  if (same) {
    const top = [...D.states].sort((a, b) => b.origin_share - a.origin_share).slice(0, 6);
    fillTable($("serve"), ["发货的州", num("占全部订单")], top.map((s) => ({ cells: [`${s.name}州`, num(percent(s.origin_share))] })));
  } else {
    fillTable($("serve"), ["仓", wide("服务的州"), num("订单占比"), num("产能利用率")],
      bySize(c).map((w) => ({
        cells: [
          { nodes: [html("span", { class: "city" }, html("span", { class: "swatch", style: `background:${color(w)}` }), place[w].city)] },
          wide(names(Object.keys(c.serve).filter((s) => c.serve[s] === w))),
          num(percent(c.order_share[w])), num(percent(c.capacity_use[w]))],
      })));
  }
  fillTable($("regions"), ["大区", num("订单占比"), num("今天，天"), ...(same ? [] : [num("方案，天"), num("少几天")])],
    D.regions.map((r) => ({ cells: [r.name, num(percent(r.share)), num(one(r.days[0])),
      ...(same ? [] : [num(one(r.days[c.count])), num(less(r.days[0], r.days[c.count]))])] })));
  drawMap(c);
  drawStress();
  drawDays();
}

const MAP = { width: 430, height: 412, x: (lng) => (lng + 74.6) * 9.7, y: (lat) => (5.9 - lat) * 10.1 };
function drawMap(c) {
  const box = $("map");
  const unit = MAP.width / Math.max(280, box.clientWidth);        // one screen pixel in map units
  const root = svg("svg", { viewBox: `0 0 ${MAP.width} ${MAP.height}`, role: "img",
    "aria-label": `巴西地图。${choiceName(c)}。每个仓服务的州见旁边的表格。` });
  const dots = svg("g", {});
  for (const [lat, lng, s] of D.points) {
    const code = D.states[s].code;
    dots.append(svg("circle", { class: "dot", "data-s": code, cx: MAP.x(lng).toFixed(1), cy: MAP.y(lat).toFixed(1), r: 1.55,
      fill: c.count ? color(c.serve[code]) : "var(--rest)", opacity: 0.5 }));
  }
  root.append(dots);
  const label = (x, y, text, anchor, bold) => svg("text", { class: "halo", x, y, "text-anchor": anchor, "font-size": 13 * unit,
    "font-weight": bold ? 700 : 400, "stroke-width": 4 * unit, text });
  if (c.count) {
    for (const s of D.states) {
      const w = place[c.serve[s.code]];
      if (w.code === s.code) continue;
      root.append(svg("line", { x1: MAP.x(w.lng), y1: MAP.y(w.lat), x2: MAP.x(s.lng), y2: MAP.y(s.lat), stroke: color(w.code), "stroke-width": 1.4 * unit, opacity: 0.85 }),
        svg("circle", { cx: MAP.x(s.lng), cy: MAP.y(s.lat), r: 2.6 * unit, fill: color(w.code) }));
    }
    for (const w of c.warehouses) {
      const p = place[w];
      root.append(svg("circle", { cx: MAP.x(p.lng), cy: MAP.y(p.lat), r: 7 * unit, fill: color(w), stroke: "var(--surface)", "stroke-width": 2 * unit }));
    }
    for (const w of c.warehouses) {                                 // labels last, so nothing covers them
      const p = place[w];
      const side = w === "PR" || w === "GO" || w === "DF" || w === "PI" ? -1 : 1;
      const drop = w === "SP" ? 17 : 4;                             // Sao Paulo: below its dot, over the sea
      root.append(label(MAP.x(p.lng) + side * (w === "SP" ? 6 : 11) * unit, MAP.y(p.lat) + drop * unit, p.city, side < 0 ? "end" : "start", true));
    }
  } else {
    const top = [...D.states].filter((s) => s.origin_share > 0.001).sort((a, b) => b.origin_share - a.origin_share);
    for (const s of top) {
      root.append(svg("circle", { cx: MAP.x(s.lng), cy: MAP.y(s.lat), r: Math.sqrt(s.origin_share) * 40 * unit + 1.5 * unit, fill: "var(--s1)",
        opacity: 0.75, stroke: "var(--surface)", "stroke-width": 1.5 * unit }));
    }
    const p = top[0];
    root.append(label(MAP.x(p.lng) + 38 * unit, MAP.y(p.lat) + 26 * unit, `圣保罗州 ${percent(p.origin_share)}`, "start", true));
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
    dots.querySelectorAll(".dot").forEach((n) => n.setAttribute("opacity", best && n.dataset.s === best.code ? 1 : 0.5));
    if (!best) { hideTip(); return; }
    const now = D.by_state["0"][best.code], plan = D.by_state[String(c.count)][best.code];
    const lines = [{ name: "今天平均", value: `${one(now[0])} 天` }];
    if (c.count) lines.push({ name: "这个方案", value: `${one(plan[0])} 天` }, { name: "发货仓", value: place[c.serve[best.code]].city, color: color(c.serve[best.code]) });
    lines.push({ name: `${D.service_days} 天内送达`, value: c.count ? `${percent(now[1])} → ${percent(plan[1])}` : percent(now[1]) });
    showTip(event, `${best.name}州（${best.region}）`, lines);
  };
  const leave = () => { hideTip(); dots.querySelectorAll(".dot").forEach((n) => n.setAttribute("opacity", 0.5)); };
  root.addEventListener("pointermove", near);
  root.addEventListener("pointerdown", near);
  root.addEventListener("pointerleave", leave);
  box.replaceChildren(root);
}

/* ---------- second section: the three stress cases ---------- */
function barPath(x, y, w, h) {                                       // rounded at the data end only
  const r = Math.min(4, w, h / 2);
  return `M${x},${y}h${w - r}a${r},${r} 0 0 1 ${r},${r}v${h - 2 * r}a${r},${r} 0 0 1 ${-r},${r}h${-(w - r)}z`;
}
function drawStress() {
  const c = D.choices[state.count], cases = Object.entries(D.stress);
  const width = Math.max(300, $("stress").clientWidth), narrow = width < 560;
  const left = narrow ? 0 : 236, bar = 16, gap = 2, group = (state.count ? 3 : 2) * (bar + gap) + (narrow ? 38 : 22), height = cases.length * group + 6;
  const most = Math.max(...cases.flatMap(([, rows]) => rows.map((r) => r.avg_days.average)));
  const scale = (v) => (v / most) * (width - left - 56);
  const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": "四种情形下的平均送达天数，数字见表格" });
  const series = [{ row: (name, rows) => rows[0], name: "今天", fill: "var(--rest)" },
    { row: (name) => D.stress_quick_sellers[name], name: "不开仓，卖家下一个工作日交货", fill: "var(--quick)" }];
  if (state.count) series.push({ row: (name, rows) => rows[state.count], name: `${state.count} 个仓`, fill: "var(--s1)" });
  cases.forEach(([name, rows], i) => {
    const top = i * group + (narrow ? 22 : 8);
    root.append(svg("text", narrow ? { x: 6, y: top - 7, "font-size": 13, text: name }
      : { x: left - 12, y: top + (series.length * (bar + gap)) / 2 + 4, "font-size": 14, "text-anchor": "end", text: name }));
    series.forEach((s, k) => {
      const row = s.row(name, rows), value = row.avg_days, y = top + k * (bar + gap), w = scale(value.average);
      const info = (e) => showTip(e, name, [
        { name: s.name, value: `${one(value.average)} 天`, color: s.fill },
        { name: "95% 的模拟落在", value: `${one(value.low)}–${one(value.high)} 天` },
        { name: `${D.service_days} 天内送达`, value: percent(row.share_in_time.average) },
        { name: "每单费用", value: `${one(row.cost_per_order.average)} 雷亚尔` }]);
      root.append(svg("path", { d: barPath(left, y, w, bar), fill: s.fill }),
        svg("text", { x: left + w + 6, y: y + bar - 4, "font-size": 13, text: one(value.average) }),
        svg("rect", { x: 0, y: y - 1, width, height: bar + gap, fill: "transparent", tabindex: 0, "aria-label": `${name}，${s.name}，${one(value.average)} 天`,
          onpointermove: info, onfocus: info, onpointerleave: hideTip, onblur: hideTip }));
    });
  });
  root.append(svg("line", { class: "baseline", x1: left, x2: left, y1: 2, y2: height - 6 }));
  $("stress").replaceChildren(root);
  $("stress-legend").replaceChildren(...series.map((s) => html("span", {}, html("span", { class: "key", style: `background:${s.fill}` }), s.name)));
  $("stress-note").textContent = state.count
    ? `${choiceName(c)}。${D.futures} 次模拟的平均，这里的"今天"也是模拟的；仓里缺货、停用或忙不过来的订单，由卖家照今天的方式直发`
    : `${D.futures} 次模拟的平均，这里的"今天"也是模拟的。在上面选至少 1 个仓，就能一起比较`;
  fillTable($("stress-table"), ["情形", ...series.flatMap((s) => [num(s.name.replace("不开仓，卖家下一个工作日交货", "卖家快交货")), num(`${D.service_days} 天内`)])],
    cases.map(([name, rows]) => ({ cells: [name.replace("（只看停的四周）", ""), ...series.flatMap((s) => {
      const r = s.row(name, rows);
      return [num(one(r.avg_days.average)), num(percent(r.share_in_time.average))];
    })] })));
}

/* ---------- third section: volume, cost curve, days ---------- */
const costRows = () => D.costs[`${state.volume}|${state.fee}`].map((p, i) => {
  const transport = p[0] + p[1], building = p[2] + p[3] + p[4];
  return { count: i + 1, parts: p, transport, building, total: transport + building };
});

function niceMax(v) {
  const step = [2, 5, 10, 20, 25, 50].find((s) => v / s <= 6) || 100;
  return { step, top: Math.ceil((v * 1.04) / step) * step };
}

function drawCost() {
  const rows = costRows(), today = D.choices[0].cost_per_order;
  const width = Math.max(300, $("cost").clientWidth), height = 300, m = { left: 34, right: 70, top: 14, bottom: 40 };
  const { step, top } = niceMax(Math.max(today, ...rows.map((r) => r.total)));
  const x = (n) => m.left + ((n - 1) / 7) * (width - m.left - m.right), y = (v) => height - m.bottom - (v / top) * (height - m.top - m.bottom);
  const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": "每单费用随仓数的变化，数字见表格" });
  for (let v = 0; v <= top; v += step) {
    root.append(svg("line", { class: v ? "gridline" : "baseline", x1: m.left, x2: width - m.right, y1: y(v), y2: y(v) }),
      svg("text", { class: "soft", x: m.left - 8, y: y(v) + 4, "text-anchor": "end", "font-size": 12, text: v }));
  }
  for (const r of rows) root.append(svg("text", { class: "soft", x: x(r.count), y: height - m.bottom + 18, "text-anchor": "middle", "font-size": 12, text: r.count }));
  root.append(svg("text", { class: "soft", x: (m.left + width - m.right) / 2, y: height - 4, "text-anchor": "middle", "font-size": 12, text: "仓的数量" }));
  root.append(svg("line", { class: "reference", x1: m.left, x2: width - m.right, y1: y(today), y2: y(today) }));
  const lines = [["transport", "运输", "var(--s1)", "运输（快递 + 入仓运输）"], ["building", "建仓", "var(--s2)", "建仓（开仓费、场地、处理、备货）"], ["total", "合计", "var(--ink)", "合计"]];
  $("cost-legend").replaceChildren(...lines.map((l) => html("span", {}, html("span", { class: "key line", style: `border-color:${l[2]}` }), l[3])),
    html("span", {}, html("span", { class: "key line dash" }), "今天的运费"));
  const ends = [{ at: y(today), text: `今天 ${one(today)}`, soft: true }];
  for (const [key, name, stroke] of lines) {
    root.append(svg("polyline", { points: rows.map((r) => `${x(r.count)},${y(r[key])}`).join(" "), fill: "none", stroke, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));
    ends.push({ at: y(rows[7][key]), text: name });
  }
  ends.sort((a, b) => a.at - b.at);                                  // keep the end labels 15 px apart
  for (let i = 1; i < ends.length; i++) ends[i].at = Math.max(ends[i].at, ends[i - 1].at + 15);
  for (const e of ends) root.append(svg("text", { class: e.soft ? "soft" : "", x: width - m.right + 8, y: e.at + 4, "font-size": 12, text: e.text }));
  const best = rows.reduce((a, b) => (b.total < a.total ? b : a));
  root.append(svg("circle", { cx: x(best.count), cy: y(best.total), r: 5, fill: "var(--ink)", stroke: "var(--surface)", "stroke-width": 2 }));
  const cross = svg("line", { class: "baseline", y1: m.top, y2: height - m.bottom, visibility: "hidden" });
  root.append(cross);
  const show = (event, r) => {
    cross.setAttribute("x1", x(r.count)); cross.setAttribute("x2", x(r.count)); cross.setAttribute("visibility", "visible");
    showTip(event, `${r.count} 个仓`, [
      { name: "合计", value: `${one(r.total)} 雷亚尔`, color: "var(--ink)" },
      { name: "快递运费", value: one(r.parts[0]), color: "var(--s1)" }, { name: "入仓运输", value: one(r.parts[1]), color: "var(--s1)" },
      { name: "仓内处理", value: one(r.parts[2]), color: "var(--s2)" }, { name: "开仓费和场地", value: one(r.parts[3]), color: "var(--s2)" },
      { name: "备货", value: one(r.parts[4]), color: "var(--s2)" }]);
  };
  const hide = () => { cross.setAttribute("visibility", "hidden"); hideTip(); };
  const slot = (width - m.left - m.right) / 7;
  for (const r of rows) {
    root.append(svg("rect", { x: x(r.count) - slot / 2, y: m.top, width: slot, height: height - m.top - m.bottom, fill: "transparent", tabindex: 0,
      "aria-label": `${r.count} 个仓，每单 ${one(r.total)} 雷亚尔`, onpointermove: (e) => show(e, r), onfocus: (e) => show(e, r), onpointerleave: hide, onblur: hide }));
  }
  $("cost").replaceChildren(root);

  const orders = D.monthly_orders * state.volume, cheaper = best.total < today;
  $("scale-text").textContent = `每月约 ${about(orders)} 单时，如果一定要开仓，只看钱最便宜的是 ${best.count === 8 ? "8 个仓（再多没有算）" : `${best.count} 个仓`}，`
    + `每单 ${one(best.total)} 雷亚尔；不开仓是 ${one(today)}，开仓${cheaper ? `便宜 ${less(today, best.total)}` : `贵 ${less(best.total, today)}`}。`
    + (D.never_as_cheap_as_today ? `推荐的 ${D.recommended} 个仓在任何单量下都比今天贵：单量再大，每单也要 ${one(D.lowest_possible_cost)}。` : "");
  fillTable($("cost-table"), ["仓数", num("快递"), num("入仓运输"), num("仓内处理"), num("开仓和场地"), num("备货"), num("合计")],
    [{ cells: ["今天", num(one(today)), num("–"), num("–"), num("–"), num("–"), num(one(today))] },
      ...rows.map((r) => ({ now: r === best, cells: [r.count, ...r.parts.map((p) => num(one(p))), num(one(r.total))] }))]);
}

function drawDays() {
  const rows = D.choices.slice(1), today = D.choices[0].avg_days, quick = D.quick_sellers.avg_days;
  const width = Math.max(300, $("days").clientWidth), height = 300, m = { left: 34, right: 86, top: 14, bottom: 40 };
  const top = 12, y = (v) => height - m.bottom - (v / top) * (height - m.top - m.bottom), slot = (width - m.left - m.right) / 8;
  const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": "平均送达天数随仓数的变化，数字见表格" });
  for (let v = 0; v <= top; v += 2) {
    root.append(svg("line", { class: v ? "gridline" : "baseline", x1: m.left, x2: width - m.right, y1: y(v), y2: y(v) }),
      svg("text", { class: "soft", x: m.left - 8, y: y(v) + 4, "text-anchor": "end", "font-size": 12, text: v }));
  }
  const bar = Math.min(24, slot - 6);
  rows.forEach((r, i) => {
    const x = m.left + slot * i + (slot - bar) / 2, h = y(0) - y(r.avg_days), on = r.count === state.count;
    const info = (e) => showTip(e, choiceName(r), [{ name: "平均送达", value: `${one(r.avg_days)} 天`, color: "var(--s1)" },
      { name: "90% 的订单不超过", value: `${one(r.p90_days)} 天` }, { name: `${D.service_days} 天内送达`, value: percent(r.share_in_time) }]);
    const pick = () => { state.count = r.count; drawChoice(); };
    root.append(
      svg("path", { d: `M${x},${y(0)}v${-(h - 4)}a4,4 0 0 1 4,-4h${bar - 8}a4,4 0 0 1 4,4v${h - 4}z`, fill: "var(--s1)", opacity: on ? 1 : 0.4 }),
      svg("text", { x: x + bar / 2, y: y(r.avg_days) + 16, "text-anchor": "middle", "font-size": 12, "font-weight": on ? 700 : 400, style: on ? "fill:#fff" : "", text: one(r.avg_days) }),
      svg("text", { class: "soft", x: x + bar / 2, y: height - m.bottom + 18, "text-anchor": "middle", "font-size": 12, text: r.count }),
      svg("rect", { x: m.left + slot * i, y: m.top, width: slot, height: height - m.top - m.bottom, fill: "transparent", tabindex: 0, role: "button", style: "cursor:pointer",
        "aria-label": `${choiceName(r)}，平均 ${one(r.avg_days)} 天`, onpointermove: info, onfocus: info, onpointerleave: hideTip, onblur: hideTip, onclick: pick,
        onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } } }));
  });
  root.append(svg("text", { class: "soft", x: (m.left + width - m.right) / 2, y: height - 4, "text-anchor": "middle", "font-size": 12, text: "仓的数量" }));
  for (const [value, lines] of [[today, [`今天 ${one(today)}`]], [quick, ["卖家下一个", "工作日交货", one(quick)]]]) {
    root.append(svg("line", { class: "reference", x1: m.left, x2: width - m.right, y1: y(value), y2: y(value) }));
    lines.forEach((t, i) => root.append(svg("text", { class: "soft", x: width - m.right + 8, y: y(value) + 4 + i * 14, "font-size": 12, text: t })));
  }
  $("days").replaceChildren(root);
  const line = (name, r, now) => ({ now, cells: [name, num(one(r.avg_days)), num(one(r.p90_days)), num(percent(r.share_in_time)), num(percent(r.promise_kept)), num(Math.round(r.avg_km))] });
  fillTable($("days-table"), ["网络", num("平均天数"), num("90% 不超过"), num("7 天内"), num("按承诺日期"), num("平均公里")],
    [line("今天", D.choices[0]), line("卖家快交货", D.quick_sellers), ...rows.map((r) => line(`${r.count} 个仓`, r, r.count === state.count))]);
}

/* ---------- how firm is the choice of cities? ---------- */
function drawFirm() {
  const cities = (r) => (r.warehouses ? [...r.warehouses].sort((a, b) => COLOR[a] - COLOR[b]).map((w) => place[w].city).join("、") : "8 个仓也做不到");
  const cost = (r) => num(r.warehouses ? one(r.cost_per_order) : "–");
  const ours = (r) => r.ready_days === 1 && r.pickup_days_per_week === 5;
  fillTable($("targets"), [`${D.service_days} 天送达率目标`, "最省的达标方案", num("每单费用")],
    D.targets.map((r) => ({ now: r.is_ours, cells: [`${(r.target * 100).toFixed(1)}%${r.is_ours ? "（本方案）" : ""}`, cities(r), cost(r)] })));
  fillTable($("hand-over"), ["仓库交货", "最省的达标方案", num("每单费用")],
    D.hand_over.map((r) => ({ now: ours(r), cells: [`${r.ready_days} 天备好，${r.pickup_days_per_week === 7 ? "每天" : "工作日"}取货${ours(r) ? "（本方案）" : ""}`, cities(r), cost(r)] })));
}

/* ---------- start ---------- */
function buttons(box, values, key, text) {
  box.replaceChildren(...values.map((v) => html("button", { type: "button", "aria-pressed": String(state[key] === v), text: text(v),
    onclick: () => { state[key] = v; buttons(box, values, key, text); drawCost(); } })));
}
function start() {
  $("test-orders").textContent = thousands(D.test_orders);
  $("futures").textContent = D.futures;
  $("ticks").replaceChildren(...D.choices.map((c) => html("span", { text: c.count })));
  $("count").addEventListener("input", (e) => { state.count = Number(e.target.value); drawChoice(); });
  buttons($("volumes"), D.volumes, "volume", (v) => (v === 1 ? `${about(D.monthly_orders)}（样本）` : `${v} 倍`));
  buttons($("fees"), D.fees, "fee", (v) => thousands(v));
  drawFirm();
  drawChoice();
  drawCost();
  let timer;
  window.addEventListener("resize", () => { clearTimeout(timer); timer = setTimeout(() => { drawChoice(); drawCost(); }, 120); });
}
start();

const $ = (i) => document.getElementById(i) || document.createElement("div"), V = $("view");
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const pct = (p) => (100 * p).toFixed(1) + "%";
async function api(url, body) {
  const r = await fetch(url, body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  if (!r.ok) throw Error(typeof d.detail === "string" ? d.detail : d.detail[0].msg);
  return d;
}
let cfg, names, year = 2027, month = 1, rows = [], threshold = 0.2;
const opts = (list, sel) => list.map(([v, t]) => `<option value="${esc(v)}" ${v == sel ? "selected" : ""}>${esc(t)}</option>`).join("");
const MONTHS = "January February March April May June July August September October November December".split(" ");
const months = (all) => [...(all ? [[0, "Full year"]] : []), ...MONTHS.map((m, i) => [i + 1, m])];
const ym = () => `${year}-${String(month).padStart(2, "0")}`;
const calendar = (label, id, value = ym(), extra = "") => `<label>${label}<input type="month" id="${id}" value="${value}" min="2025-01" max="2099-12" ${extra}></label>`;
function setPeriod(value) { const [y, m] = value.split("-").map(Number); if (y >= 2025 && y <= 2099 && m) [year, month] = [y, m]; else throw Error("Pick a month from January 2025 onwards."); }
const models = () => [["Combined", "Combined (average of all six)"], ...names.map((n) => [n, n])];
const field = (label, id, value, extra = "type=number") => `<label>${label}<input id="${id}" value="${esc(value)}" ${extra}></label>`;
const pick = (label, id, list, sel) => `<label>${label}<select id="${id}">${opts(list, sel)}</select></label>`;
const bars = (items, max, fmt = pct) => items.map(([n, v]) => `<div class="bar"><span>${esc(n)}</span><i style="width:${(100 * Math.abs(v)) / max}%;background:var(--${v < 0 ? "teal" : n === "Combined" || n === "SafeBite planner" ? "gold" : "sand"})"></i><b>${fmt(v)}</b></div>`).join("");
const table = (head, body) => `<table><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr>${body}</table>`;
const csv = (name, data) => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([data.map((r) => r.map((v) => '"' + String(v).replace(/^[=+@-]/, "'$&").replaceAll('"', '""') + '"').join(",")).join("\n")])); a.download = name; a.click(); };
async function load() { const d = await api(`/queue?year=${year}&month=${month}&model=Combined`); rows = d.rows; threshold = d.threshold; }

/* A sphere you can drag. Dots keep Chicago's relative layout, magnified to wrap the globe. */
function globe(canvas) {
  const g = canvas.getContext("2d"), d = devicePixelRatio || 1, W = canvas.clientWidth, H = canvas.clientHeight, R = Math.min(W, H) * 0.44;
  canvas.width = W * d; canvas.height = H * d; g.scale(d, d);
  const range = (k) => [Math.min(...rows.map((r) => r[k])), Math.max(...rows.map((r) => r[k]))];
  const [a0, a1] = range("latitude"), [o0, o1] = range("longitude"), rad = Math.PI / 180;
  const pts = rows.map((r) => ({ r, lat: ((r.latitude - a0) / (a1 - a0) - 0.5) * 130 * rad, lon: ((r.longitude - o0) / (o1 - o0) - 0.5) * 330 * rad }));
  let yaw = 0, drag, moved, chosen;
  const at = (lat, lon) => { const x = Math.cos(lat) * Math.sin(lon + yaw), y = Math.sin(lat), z = Math.cos(lat) * Math.cos(lon + yaw), t = 0.35;
    return [W / 2 + R * x, H / 2 - R * (y * Math.cos(t) - z * Math.sin(t)), z * Math.cos(t) + y * Math.sin(t)]; };
  const line = (list) => { g.beginPath(); list.forEach(([x, y, z], i) => (z < 0 || !i ? g.moveTo(x, y) : g.lineTo(x, y))); g.stroke(); };
  const draw = () => {
    if (!canvas.isConnected) return;
    if (drag === undefined && !canvas.paused) yaw += 0.004;
    g.clearRect(0, 0, W, H);
    const shade = g.createRadialGradient(W / 2 - R / 3, H / 2 - R / 3, R / 10, W / 2, H / 2, R);
    shade.addColorStop(0, "#3f9cc4"); shade.addColorStop(1, "#14506b");
    g.fillStyle = shade; g.shadowColor = "#247ba0"; g.shadowBlur = 45; g.beginPath(); g.arc(W / 2, H / 2, R, 0, 7); g.fill(); g.shadowBlur = 0;
    g.strokeStyle = "#f7fff755";
    for (let a = -60; a <= 60; a += 30) line(Array.from({ length: 73 }, (_, i) => at(a * rad, i * 5 * rad)));
    for (let o = 0; o < 360; o += 30) line(Array.from({ length: 37 }, (_, i) => at((i * 5 - 90) * rad, o * rad)));
    pts.forEach((p) => { [p.x, p.y, p.z] = at(p.lat, p.lon); });
    pts.forEach((p) => { if (p.z < 0) return; const hot = p.r.score >= threshold;
      g.globalAlpha = 0.35 + 0.65 * p.z; g.fillStyle = hot ? "#ffe066" : "#f7fff7"; g.beginPath(); g.arc(p.x, p.y, p === chosen ? 8 : 1.6 + 1.8 * p.z, 0, 7); g.fill(); });
    g.globalAlpha = 1;
    requestAnimationFrame(draw);
  };
  draw();
  canvas.onpointerdown = (e) => { drag = e.clientX; moved = 0; canvas.setPointerCapture(e.pointerId); };
  canvas.onpointermove = (e) => { if (drag === undefined) return; yaw += (e.clientX - drag) * 0.008; moved += Math.abs(e.clientX - drag); drag = e.clientX; };
  canvas.onpointerup = (e) => { drag = undefined; if (moved > 4) return;
    let best = 100; chosen = undefined;
    pts.forEach((p) => { const q = (p.x - e.offsetX) ** 2 + (p.y - e.offsetY) ** 2; if (p.z > 0 && q < best) [best, chosen] = [q, p]; });
    const r = chosen?.r;
    $("info").innerHTML = r ? `<h2>${esc(r.restaurant)}</h2><p>ZIP ${esc(r.zip)} · ${r.prior_visits} earlier visits · estimated risk ${pct(r.score)}</p><a class="btn" href="#assess/${r.license_}">Open risk assessment</a>` : "<p>Click a dot to see its restaurant.</p>"; };
}

const pages = {
  async home() {
    V.innerHTML = `<div class="g" style="align-items:center"><div><h1>Find the risk before the visit.</h1><p>SafeBite ranks Chicago restaurants by the chance of failing inspection, explains why, and plans who to visit first.</p>
    <a class="btn" href="#explore">Find a restaurant</a><a class="btn" href="#planner">Plan visits</a><div class="p" id="info" style="margin-top:20px"><p>Drag the globe. Click a dot to see its restaurant.</p></div></div>
    <div><canvas id="globe" aria-label="Rotating view of restaurant risk"></canvas><p style="text-align:center"><button id="spin">Pause globe</button></p><p style="font-size:13px;text-align:center">Chicago restaurants magnified onto a globe; not true geographic scale. Yellow is above the review threshold.</p></div></div>`;
    globe($("globe"));
    $("spin").onclick = () => { const c = $("globe"); c.paused = !c.paused; $("spin").textContent = c.paused ? "Spin globe" : "Pause globe"; };
  },
  async explore() {
    V.innerHTML = `<h1>Restaurants</h1><div class="p"><div class="g">${calendar("Inspection month (calendar)", "p")}${field("Search name, licence or ZIP", "q", "", "type=search")}</div><div id="list"></div></div>`;
    const show = () => { const q = $("q").value.toLowerCase(); $("list").innerHTML = table(["Restaurant", "Licence", "ZIP", "Estimated risk"], rows.filter((r) => `${r.restaurant} ${r.license_} ${r.zip}`.toLowerCase().includes(q)).slice(0, 25).map((r) => `<tr data-l="${r.license_}" tabindex="0"><td>${esc(r.restaurant)}</td><td>${r.license_}</td><td>${esc(r.zip)}</td><td>${pct(r.score)}</td></tr>`).join(""));
      V.querySelectorAll("tr[data-l]").forEach((t) => (t.onclick = t.onkeydown = (e) => { if (e.type === "click" || e.key === "Enter") location.hash = "assess/" + t.dataset.l; })); };
    $("q").oninput = show; $("p").onchange = async () => { try { setPeriod($("p").value); await load(); show(); } catch (e) { $("list").textContent = e.message; } }; show();
  },
  async assess(id) {
    const r = rows.find((x) => x.license_ == id) || rows[0];
    V.innerHTML = `<h1>${esc(r.restaurant)}</h1><p>${MONTHS[month - 1]} ${year} · Licence ${r.license_} · ZIP ${esc(r.zip)} · ${[...r.sequence].map((c) => `<span class="chip ${c}">${c}</span>`).join("")}</p><div class="g"><div class="p"><h2>Try a scenario</h2>
    ${pick("Model", "model", models(), "Combined")}${pick("Agency risk class", "risk", cfg.risks.map((x) => [x, x]), r.risk)}
    ${field("Past results, oldest first (P, C, F)", "seq", r.sequence, "")}${field("Days since last visit", "ds", r.days_since)}${field("Days since last failure (3000 if never)", "df", r.days_since_fail)}<label>Review threshold: <b id="thv"></b><input id="th" type="range" min="5" max="60" value="${Math.round(threshold * 100)}"></label><button id="go">Calculate risk</button></div><div id="out"></div></div>`;
    $("seq").oninput = () => { if ($("seq").value.endsWith("F")) $("df").value = $("ds").value; else if (!$("seq").value.includes("F")) $("df").value = 3000; };
    let data, orig;
    const body = () => ({ model: names[0], year, month, license_: r.license_, risk: $("risk").value, sequence: $("seq").value.toUpperCase(), days_since: +$("ds").value, days_since_fail: +$("df").value });
    const render = async () => {
      const m = $("model").value, x = m === "Combined" ? data.combined : data.models[m];
      const flags = await api(`/api/reliability?license_=${r.license_}&year=${year}&month=${month}&model=${encodeURIComponent(names[0])}`);
      const imp = Object.entries(x.impact);
      $("thv").textContent = $("th").value + "%";
      $("out").innerHTML = `<div class="p"><p>${esc(m)} estimate · <b>${x.prob * 100 >= +$("th").value ? "Flagged for review" : "Not flagged"}</b></p><div class="big">${pct(x.prob)}</div><p>Original record ${pct((m === "Combined" ? orig.combined : orig.models[m]).prob)}; change ${((x.prob - (m === "Combined" ? orig.combined : orig.models[m]).prob) * 100).toFixed(1)} points.</p><p>Starting point ${pct(x.base)}, then each factor below moves it.</p>
      <h2>Why this score (explainable AI, SHAP)</h2>${bars(imp, Math.max(...imp.map((i) => Math.abs(i[1])), 0.01), (v) => (v > 0 ? "+" : "") + (v * 100).toFixed(1) + " pts")}
      <p>${imp.sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))[0][0]} moved this score most, ${imp[0][1] > 0 ? "raising" : "lowering"} it. This is how the model behaves, not proof of cause.</p></div>
      <div class="p"><h2>All models on this scenario</h2>${bars([...names.map((n) => [n, data.models[n].prob]), ["Combined", data.combined.prob]], 1)}
      <p>Reliability of the loaded record: ${flags.join(", ") || "no warnings"}.</p><a class="btn" target="_blank" href="/report?license_=${r.license_}&year=${year}&month=${month}&model=${encodeURIComponent($("model").value)}">Printable report</a></div>`;
    };
    const run = async () => { $("out").textContent = "Calculating…"; try { data = await api("/api/all", body()); orig ||= data; await render(); } catch (e) { $("out").textContent = e.message; } };
    $("th").oninput = () => data && render(); $("go").onclick = run; $("model").onchange = () => data && render(); await run();
  },
  async explain() {
    V.innerHTML = `<h1>Explainable AI</h1><p>Grouped SHAP shares each prediction among four groups of information by testing all 16 combinations of them. Longer bars mean the group matters more across 60 sampled 2025 visits.</p><div class="p">${pick("Model", "model", names.map((n) => [n, n]), names[0])}<div id="out"></div></div><p>For one restaurant’s explanation, open it from <a href="#explore" style="color:var(--mint)">Restaurants</a>.</p>`;
    const run = async () => { $("out").textContent = "Calculating…"; const d = Object.entries(await api("/api/global?model=" + encodeURIComponent($("model").value))).sort((a, b) => b[1] - a[1]); $("out").innerHTML = bars(d, d[0][1], (v) => (v * 100).toFixed(1) + " pts"); };
    $("model").onchange = run; await run();
  },
  async planner() {
    V.innerHTML = `<h1>Inspection planner</h1><p>Pick any month on the calendar. Months with published results are checked against them; later months are forecasts.</p><div class="p"><div class="g">${calendar("Planning month (calendar)", "p")}${pick("Plan length", "len", [[1, "That month"], [0, "The whole of that year"]], 1)}${pick("Model", "pm", models(), "Combined")}${field("Inspectors (1–8)", "i", 3)}${field("Working days per month (1–14)", "d", 4)}${field("Visits per inspector per day (1–8)", "v", 4)}${pick("Travel preference", "w", [[0.003, "Balanced"], [0.01, "Save travel"], [0, "Highest risk, ignore travel"]], 0.003)}</div><button id="go">Build plan</button></div><div id="out"></div>`;
    const run = async () => { $("out").innerHTML = '<div class="p"><div class="load"></div>Building the plan… the first forecast takes a little longer.</div>'; try {
      setPeriod($("p").value);
      const d = await api(`/api/plan?year=${year}&month=${$("len").value === "0" ? 0 : month}&model=${encodeURIComponent($("pm").value)}&inspectors=${$("i").value}&days=${$("d").value}&visits=${$("v").value}&penalty=${$("w").value}`);
      const s = d.summary, k = [...(d.forecast ? [] : [["Original order", "original"]]), ["Failure-rate ranking", "rule"], ["ML ranking", "risk_only"], ["SafeBite planner", "planned"]];
      const word = d.forecast ? "Expected failing restaurants (model estimate)" : "Failing restaurants actually found";
      const head = ["Month", "Day", "Inspector", "Visit", "Restaurant", "Licence", "ZIP", "Risk", ...(d.forecast ? [] : ["Recorded result"])], data = d.rows.map((r) => [MONTHS[r.month - 1], r.day, r.inspector, r.visit, r.restaurant, r.license_, r.zip, pct(r.score), ...(d.forecast ? [] : [r.failed ? "Fail" : "Passed"])]);
      const portal = (r) => d.forecast ? "" : `<td><a target="_blank" rel="noopener" href="https://data.cityofchicago.org/resource/4ijn-s7e5.json?inspection_id=${r.inspection_id}">Open ${r.date}</a></td>`;
      const check = d.forecast ? `<p>Forecast: the Chicago portal has no results for these dates yet.</p>` : `<button id="live">Check against live Chicago portal</button><p id="liveout">Compares every visit below with the city’s current record. Needs internet.</p>`;
      const tile = (t, v) => `<div class="p tile"><p>${t}</p><div class="big" data-n="${Math.round(v)}">0</div></div>`;
      $("out").innerHTML = `<div class="tiles">${tile("Visits", s.slots)}${tile(d.forecast ? "Expected failures" : "Failures found", s.planned)}${tile("Simulated km", s.planned_km)}${tile("Km saved vs ML ranking", s.risk_only_km - s.planned_km)}</div>
      <div class="g"><div class="p"><h2>${word}</h2>${bars(k.map(([n, f]) => [n, s[f]]), Math.max(...k.map(([, f]) => s[f])) || 1, (x) => Math.round(x))}</div><div class="p"><h2>Straight-line travel, simulated</h2>${bars(k.map(([n, f]) => [n, s[f + "_km"]]), Math.max(...k.map(([, f]) => s[f + "_km"])), (x) => Math.round(x) + " km")}</div>
      <div class="p"><h2>${d.forecast ? "Expected failures" : "Failures found"} by month</h2>${bars(d.monthly.map((m) => [MONTHS[m.month - 1], m.planned]), Math.max(...d.monthly.map((m) => m.planned)) || 1, (x) => Math.round(x))}</div><div class="p"><h2>Travel per inspector</h2>${bars(Object.entries(d.workload), Math.max(...Object.values(d.workload)), (x) => Math.round(x) + " km")}</div></div>
      <div class="p">${check}<button id="dl">Download full schedule (CSV)</button><p>Showing ${Math.min(60, data.length)} of ${data.length} visits.</p>${table([...head, ...(d.forecast ? [] : ["City record"])], data.slice(0, 60).map((r, i) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}${portal(d.rows[i])}</tr>`).join(""))}</div>`;
      $("live") && ($("live").onclick = () => liveCheck(d.rows));
      $("dl").onclick = () => csv("safebite_schedule.csv", [head, ...data]); count();
    } catch (e) { $("out").textContent = e.message; } };
    $("go").onclick = run; await run();
  },
  async models() {
    V.innerHTML = `<h1>Model lab</h1><div class="p">${pick("Measure", "k", [["AP", "Average precision"], ["ROC_AUC", "ROC AUC"], ["validation_AP", "Validation AP (used to choose)"], ["precision", "Precision"], ["recall", "Recall"], ["F1", "F1"], ["Brier", "Brier (lower is better)"]].filter(([k]) => k in cfg.metrics[0]), "AP")}<div id="out"></div></div>
    <div class="p">${pick("Risk distribution from", "model", names.map((n) => [n, n]), names[0])}<div id="hist"></div></div>`;
    V.insertAdjacentHTML("beforeend", `<div class="p"><div class="g">${pick("Analyse model", "am", models(), "Combined")}${calendar("Results from", "from", "2026-01", `max="${cfg.last_results}"`)}${calendar("Results to", "to", cfg.last_results, `max="${cfg.last_results}"`)}</div><div id="an"></div></div>`);
    const line = (pts, title, x, y) => `<figure><svg viewBox="0 0 120 120" role="img" aria-label="${title}"><path class="axis" d="M10 5V110H118"/><polyline pathLength="1" points="${pts.map(([a, b]) => `${10 + a * 105},${110 - b * 105}`).join(" ")}"/></svg><figcaption>${title}<br><small>across: ${x}, up: ${y}</small></figcaption></figure>`;
    const analyse = async () => { $("an").innerHTML = '<div class="load"></div>'; let d; try { d = await api(`/api/analytics?model=${encodeURIComponent($("am").value)}&start=${$("from").value}&end=${$("to").value}`); } catch (e) { $("an").textContent = e.message; return; }
      const [[tn, fp], [fn, tp]] = d.matrix, top = Math.max(tn, fp, fn, tp);
      const cell = (v, t, i) => `<div style="--a:${(0.15 + (0.85 * v) / top).toFixed(2)};animation-delay:${i * 0.12}s"><b data-n="${v}">0</b><span>${t}</span></div>`;
      $("an").innerHTML = `<h2>Confusion matrix at ${pct(d.threshold)} threshold</h2><div class="matrix">${cell(tn, "Passed, not flagged", 0)}${cell(fp, "Passed, but flagged", 1)}${cell(fn, "Failed, missed", 2)}${cell(tp, "Failed, caught", 3)}</div><div class="curves">${line(d.roc, `ROC curve, area ${d.AUC.toFixed(3)}`, "false alarms", "failures caught")}${line(d.pr, `Precision–recall, AP ${d.AP.toFixed(3)}`, "failures caught", "share of flags correct")}</div>`; count(); };
    $("am").onchange = $("from").onchange = $("to").onchange = analyse; analyse();
    const combined = await api("/api/ensemble");
    const chart = () => { const k = $("k").value, list = cfg.metrics.map((m) => [m.model, m[k]]); if (k in combined) list.push(["Combined", combined[k]]); $("out").innerHTML = bars(list, Math.max(...list.map((l) => l[1])), (v) => v.toFixed(3)); };
    const hist = async () => { const list = (await api(`/queue?month=${month}&model=${encodeURIComponent($("model").value)}`)).rows, n = Array(10).fill(0); list.forEach((r) => n[Math.min(9, Math.floor(r.score * 10))]++); $("hist").innerHTML = bars(n.map((v, i) => [`${i * 10}–${i * 10 + 10}%`, v]), Math.max(...n), String); };
    $("k").onchange = chart; $("model").onchange = hist; chart(); await hist();
  },
  async data() {
    V.innerHTML = '<div class="load"></div>';
    const d = await api("/api/data");
    const tile = (t, v) => `<div class="p tile"><p>${t}</p><div class="big" data-n="${v}">0</div></div>`;
    const towers = (title, obj, name = (k) => k) => { const top = Math.max(...Object.values(obj)); return `<div class="p"><h2>${title}</h2><div class="towers">${Object.entries(obj).map(([k, v], i) => `<div title="${esc(name(k))}: ${pct(v)}"><b>${Math.round(v * 100)}%</b><i style="height:${(150 * v) / top}px;animation-delay:${i * 0.07}s"></i><span>${esc(name(k))}</span></div>`).join("")}</div></div>`; };
    V.innerHTML = `<h1>Data insights</h1><p>Share of routine inspections that failed, from the records the project uses.</p><div class="tiles">${tile("Routine inspections", d.total)}${tile("Failures", d.failures)}${tile("Restaurants", d.restaurants)}</div>
    <div class="g">${towers("By year", d.year)}${towers("By month", d.month, (k) => MONTHS[k - 1].slice(0, 3))}${towers("By city risk class", d.risk, (k) => k.replace(/ ?\(.*\)/, ""))}${towers("By previous result", d.previous, (k) => k.replace("Pass w/ Conditions", "Conditions"))}</div><p>These are patterns in the data, not causes. 2018 starts in July and 2026 stops in November.</p>`;
    count();
  },
  async trust() {
    const d = await api("/api/insights");
    V.innerHTML = `<h1>Certainty and fairness</h1><p>Source: City of Chicago Food Inspections, data.cityofchicago.org (dataset 4ijn-s7e5). Models learn from 2018–2023, are tuned on 2024 tested on 2025 and then checked unchanged on 2026.</p>` + Object.entries(d).map(([k, list]) => { const h = Object.keys(list[0]); return `<div class="p"><h2>${{ year_comparison: "Unchanged models: 2025 test and 2026 check (January to November)", uncertainty: "95% ranges for 2025 results", fairness: "Errors by ZIP area, 2025" }[k]}</h2>${table(h.map((x) => x.replaceAll("_", " ")), list.map((r) => `<tr>${h.map((x) => `<td>${esc(typeof r[x] === "number" && !Number.isInteger(r[x]) ? r[x].toFixed(3) : r[x])}</td>`).join("")}</tr>`).join(""))}</div>`; }).join("");
  },
};
function count() {
  document.querySelectorAll("[data-n]").forEach((el) => { const n = +el.dataset.n, t0 = performance.now(); el.removeAttribute("data-n");
    const step = (t) => { const q = still ? 1 : Math.min(1, (t - t0) / 900); el.textContent = Math.round(n * (1 - (1 - q) ** 3)).toLocaleString(); if (q < 1) requestAnimationFrame(step); };
    requestAnimationFrame(step); });
}
/* Ask the city's live portal for the same inspections and compare pass or fail. */
async function liveCheck(rows) {
  const out = $("liveout"), ids = rows.map((r) => r.inspection_id), found = new Map();
  out.textContent = "Asking the Chicago portal…";
  try {
    for (let i = 0; i < ids.length; i += 100) {
      const ask = (quote) => fetch("https://data.cityofchicago.org/resource/4ijn-s7e5.json?" + new URLSearchParams({ $select: "inspection_id,results", $where: `inspection_id in(${ids.slice(i, i + 100).map((x) => quote + x + quote).join(",")})`, $limit: 200 }));
      let reply = await ask("");
      if (!reply.ok) reply = await ask("'");
      if (!reply.ok) throw Error("portal replied " + reply.status);
      (await reply.json()).forEach((x) => found.set(+x.inspection_id, x.results === "Fail"));
    }
    const listed = rows.filter((r) => found.has(r.inspection_id)), same = listed.filter((r) => found.get(r.inspection_id) === Boolean(r.failed)).length, failed = listed.filter((r) => found.get(r.inspection_id)).length;
    out.innerHTML = `<b>${same} of ${listed.length}</b> results match the portal today. The portal lists <b>${failed}</b> failures among these planned visits. ${rows.length - listed.length} visits were not found.`;
  } catch (e) { out.textContent = "Could not reach the Chicago portal: " + e.message + ". Check the internet, or use the Open links."; }
}
async function route() {
  const [page, arg] = (location.hash.slice(1) || "home").split("/");
  document.querySelectorAll("nav a").forEach((a) => a.classList.toggle("on", a.hash === "#" + page));
  V.classList.remove("in"); void V.offsetWidth; V.classList.add("in"); scrollTo(0, 0);
  try { await (pages[page] || pages.home)(arg); } catch (e) { V.textContent = "Something went wrong: " + e.message; }
}
(async () => {
  if (!sessionStorage.getItem("seen")) { sessionStorage.setItem("seen", "1"); intro(); }
  V.innerHTML = '<div class="p"><div class="load"></div>Preparing restaurant histories…</div>';
  cfg = await api("/config"); names = cfg.metrics.map((m) => m.model); await load();
  $("nav").innerHTML = "<b>SafeBite AI</b>" + [["home", "Home"], ["data", "Data"], ["explore", "Restaurants"], ["explain", "Explainable AI"], ["planner", "Planner"], ["models", "Models"], ["trust", "Trust"]].map(([h, t]) => `<a href="#${h}">${t}</a>`).join("") + '<a href="#" id="replay">Replay intro</a>';
  $("replay").onclick = (e) => { e.preventDefault(); intro(); };
  addEventListener("hashchange", route); route();
})();

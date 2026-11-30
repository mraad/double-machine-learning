// Wind wakes single-page app: hash routes (#/map, #/results, #/about) over one persistent map.
const GeoJSONLayer = await $arcgis.import("@arcgis/core/layers/GeoJSONLayer.js");

const FITS = { "data/wind-cv.geojson": "Selected by cross-validation", "data/wind-k100.geojson": "Forced local, k = 100" };
const mapEl = document.querySelector("arcgis-map");
const $ = (id) => document.getElementById(id);
const signed = (v, d = 2) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(d);
const pct = (v) => `${(100 * v).toFixed(1)}%`;

// --- data: both files up front; the results view compares them -------------------------------
const data = {};
try {
  await Promise.all(Object.keys(FITS).map(async (url) => {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
    data[url] = await r.json();
  }));
} catch (error) {
  $("overall").textContent = "Could not load the data";
  $("detail").textContent = error.message;
  throw error;
}

// --- renderers: sequential blue for magnitudes, red-gray-blue for the signed effect ------------
const size = { type: "size", field: "mw", minDataValue: 10, maxDataValue: 500, minSize: 5, maxSize: 18,
               legendOptions: { title: "Plant capacity (MW)" } };
const COLORS = {
  cf: { title: "Capacity factor, first full year", stops: [
    { value: 0.25, color: "#9dc8f7", label: "0.25 or less" }, { value: 0.35, color: "#519ced", label: "0.35" },
    { value: 0.45, color: "#1b64be", label: "0.45" }, { value: 0.55, color: "#0e3d7e", label: "0.55 or more" }] },
  older_mw: { title: "Older capacity within 10 km (MW)", stops: [
    { value: 0, color: "#cce3fd", label: "0" }, { value: 100, color: "#6aabf1", label: "100" },
    { value: 500, color: "#2370cd", label: "500" }, { value: 2000, color: "#0e3d7e", label: "2,000 or more" }] },
  effect_pct: { title: "Local effect on CF per 100 MW older (%)", stops: [
    { value: -3, color: "#ec4647", label: "−3% or less" }, { value: 0, color: "#efefef", label: "0%" },
    { value: 3, color: "#257de0", label: "+3% or more" }] },
};
const rendererFor = (field) => ({
  type: "simple",
  symbol: { type: "simple-marker", style: "circle", outline: { color: [90, 90, 90, 0.7], width: 0.6 } },
  visualVariables: [{ type: "color", field, legendOptions: { title: COLORS[field].title }, stops: COLORS[field].stops }, size],
});
const popupTemplate = {
  title: "{name} ({state})",
  content: `Online {year} · {mw} MW · EIA plant {plant}<br>
    Capacity factor, first full year: {cf}<br>
    Older capacity within 10 km: {older_mw} MW<br>
    Local effect: {effect_pct}% per 100 MW older (95% interval {lo_pct}% to {hi_pct}%)<br>
    Differs from the overall effect: {expression/differs}`,
  expressionInfos: [{ name: "differs", expression: "IIf($feature.differs == 1, 'yes', 'no')" }],
};

// --- map panel ----------------------------------------------------------------------------------
let layer;
function showFit(url) {
  const { meta, features } = data[url];
  const g = meta.gwr;
  const marked = features.filter((f) => f.properties.differs === 1).length;
  $("overall").textContent = `${signed(meta.effect_pct)}% CF per 100 MW`;
  $("detail").textContent = `Pooled DML, 95% interval ${signed(meta.lo_pct)}% to ${signed(meta.hi_pct)}%. ` +
    `${meta.plants} plants online ${meta.years[0]}–${meta.years[1]}, mean capacity factor ${meta.mean_cf}.`;
  $("fitnote").textContent = g.selected_by === "cv" && g.neighbours === 0
    ? "Cross-validation selected one global slope, so every plant has the same local effect."
    : `Local fit, median bandwidth ${Math.round(g.bandwidth_km_median)} km, ${g.enp} effective parameters. ` +
      `${marked} plants differ with the adjusted α (placebo: ${pct(g.placebo.adjusted)} by chance). Cross-validation did not select this fit.`;
  if (layer) mapEl.map.remove(layer);
  layer = new GeoJSONLayer({ url, title: FITS[url], outFields: ["*"], renderer: rendererFor($("variable").value), popupTemplate });
  mapEl.map.add(layer);
}
await mapEl.viewOnReady();
$("fit").addEventListener("change", (e) => showFit(e.target.value));
$("variable").addEventListener("change", (e) => { layer.renderer = rendererFor(e.target.value); });
showFit($("fit").value);

// --- results view: small SVG charts, each mark with a hover title ------------------------------
const NS = "http://www.w3.org/2000/svg";
function el(tag, attrs, parent, text) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text != null) e.textContent = text;
  parent?.appendChild(e);
  return e;
}
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function ringsChart(meta) {
  const rows = meta.rings, W = 760, LW = 90, RH = 34, H = rows.length * RH + 40, lo = -0.08, hi = 0.11;
  const s = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Effect by distance ring with 95% intervals" }, $("rings"));
  const x = (v) => LW + (v - lo) / (hi - lo) * (W - LW - 20);
  for (let t = -0.06; t <= 0.1001; t += 0.02) {
    const zero = Math.abs(t) < 1e-9;
    el("line", { x1: x(t), x2: x(t), y1: 8, y2: H - 28, stroke: css(zero ? "--axis" : "--grid"), "stroke-width": 1 }, s);
    el("text", { x: x(t), y: H - 10, "text-anchor": "middle" }, s, signed(t));
  }
  rows.forEach((r, i) => {
    const cy = 24 + i * RH, a = r.theta - 1.96 * r.se, b = r.theta + 1.96 * r.se;
    el("text", { x: 0, y: cy + 4, class: "lab" }, s, r.label);
    const g = el("g", {}, s);
    el("title", {}, g, `${r.label}: ${signed(r.theta, 4)} (95% ${signed(a, 4)} to ${signed(b, 4)})`);
    el("line", { x1: x(a), x2: x(b), y1: cy, y2: cy, stroke: css("--accent"), "stroke-width": 2, "stroke-linecap": "round" }, g);
    el("circle", { cx: x(r.theta), cy, r: 5, fill: css("--accent"), stroke: css("--surface"), "stroke-width": 2 }, g);
    el("rect", { x: x(a) - 6, y: cy - 12, width: x(b) - x(a) + 12, height: 24, fill: "transparent" }, g); // hit target
  });
}

function cvChart(meta) {
  const cv = meta.gwr.cv, W = 760, H = 240, PL = 60, PB = 36;
  const vals = cv.map((c) => c.mse), lo = Math.min(...vals) * 0.98, hi = Math.max(...vals) * 1.02;
  const s = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Cross-validation error by neighbour count" }, $("cv"));
  const x = (i) => PL + i * (W - PL - 30) / (cv.length - 1), y = (v) => 10 + (hi - v) / (hi - lo) * (H - PB - 10);
  for (const t of [lo, (lo + hi) / 2, hi]) {
    el("line", { x1: PL, x2: W - 20, y1: y(t), y2: y(t), stroke: css("--grid") }, s);
    el("text", { x: PL - 6, y: y(t) + 4, "text-anchor": "end" }, s, t.toFixed(3));
  }
  el("polyline", { points: cv.map((c, i) => `${x(i)},${y(c.mse)}`).join(" "), fill: "none", stroke: css("--accent"), "stroke-width": 2 }, s);
  const best = vals.indexOf(Math.min(...vals));
  cv.forEach((c, i) => {
    const name = c.k === 0 ? "global" : `k = ${c.k}`;
    const g = el("g", {}, s);
    el("title", {}, g, `${name}: error ${c.mse.toFixed(5)}${i === best ? " (selected)" : ""}`);
    el("circle", { cx: x(i), cy: y(c.mse), r: i === best ? 6 : 4, fill: css(i === best ? "--ink" : "--accent"), stroke: css("--surface"), "stroke-width": 2 }, g);
    el("rect", { x: x(i) - 14, y: 0, width: 28, height: H - PB, fill: "transparent" }, g);
    el("text", { x: x(i), y: H - 12, "text-anchor": "middle", class: i === best ? "lab" : "" }, s, name);
  });
}

function placeboTable() {
  const rows = Object.entries(FITS).map(([url, name]) => {
    const { meta, features } = data[url], g = meta.gwr;
    const marked = features.filter((f) => f.properties.differs === 1).length;
    return `<tr><td>${name}</td><td class="n">${g.enp}</td><td class="n">${g.t_crit}</td>` +
      `<td class="n">${pct(g.placebo.adjusted)}</td><td class="n">${pct(g.placebo.unadjusted)}</td><td class="n">${marked}</td></tr>`;
  });
  $("placebo").innerHTML = `<tr><th>GWR fit</th><th class="n">Effective parameters</th><th class="n">Critical |t|</th>` +
    `<th class="n">Placebo, adjusted α</th><th class="n">Placebo, |t| &gt; 1.96</th><th class="n">Real plants that differ</th></tr>` + rows.join("");
}

let drawn = false;
function drawResults() {
  if (drawn) return;
  drawn = true;
  const meta = data["data/wind-cv.geojson"].meta;
  $("results-lede").textContent = `Pooled DML: ${signed(meta.theta, 4)} log capacity factor per 100 MW of older capacity within ` +
    `${meta.radius_km} km (SE ${meta.se}), about ${signed(meta.effect_pct)}%. ${meta.plants} plants, online ${meta.years[0]}–${meta.years[1]}.`;
  ringsChart(meta);
  cvChart(meta);
  placeboTable();
}
$("about-data").textContent = `Data: ${data["data/wind-cv.geojson"].meta.data}.`;

// --- router -------------------------------------------------------------------------------------
function route() {
  const view = (location.hash.match(/^#\/(map|results|about)$/) || [, "map"])[1];
  $("view-results").hidden = view !== "results";
  $("view-about").hidden = view !== "about";
  if (view === "results") drawResults();
  for (const a of document.querySelectorAll("nav a")) {
    if (a.dataset.view === view) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
}
addEventListener("hashchange", route);
route();

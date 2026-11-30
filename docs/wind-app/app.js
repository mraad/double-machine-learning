// Wind wakes single-page app: hash routes (#/map, #/results, #/about) over one persistent map.
const FILES = ["data/wind-cv.geojson", "data/wind-k100.geojson"];
const mapEl = document.querySelector("arcgis-map");
const $ = (id) => document.getElementById(id);
const signed = (v, d = 2) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(d);
const pct = (v) => `${(100 * v).toFixed(1)}%`;

// --- data: the SDK module and both files load together; the results view compares the files ----
const data = {};
let GeoJSONLayer;
try {
  [GeoJSONLayer] = await Promise.all([
    $arcgis.import("@arcgis/core/layers/GeoJSONLayer.js"),
    ...FILES.map(async (url) => {
      const r = await fetch(url);
      if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
      const json = await r.json();
      data[url] = { ...json, marked: json.features.filter((f) => f.properties.differs === 1).length };
    }),
  ]);
} catch (error) {
  $("overall").textContent = "Could not load the data";
  $("detail").textContent = error.message;
  throw error;
}
// the fit names come from each file's meta, so regenerated data relabels itself
const FITS = Object.fromEntries(FILES.map((url) => {
  const g = data[url].meta.gwr;
  return [url, g.selected_by === "cv" ? "Selected by cross-validation" : `Forced ${g.neighbours ? `local, k = ${g.neighbours}` : "global"}`];
}));
$("fit").append(...Object.entries(FITS).map(([url, name]) => new Option(name, url)));
const radius = data[FILES[0]].meta.radius_km;
$("variable").querySelector('[value="older_mw"]').textContent = `Older capacity within ${radius} km`;

// --- renderers: sequential blue for magnitudes, red-gray-blue for the signed effect ------------
const size = { type: "size", field: "mw", minDataValue: 10, maxDataValue: 500, minSize: 5, maxSize: 18,
               legendOptions: { title: "Plant capacity (MW)" } };
const COLORS = {
  cf: { title: "Capacity factor, first full year", stops: [
    { value: 0.25, color: "#9dc8f7", label: "0.25 or less" }, { value: 0.35, color: "#519ced", label: "0.35" },
    { value: 0.45, color: "#1b64be", label: "0.45" }, { value: 0.55, color: "#0e3d7e", label: "0.55 or more" }] },
  older_mw: { title: `Older capacity within ${radius} km (MW)`, stops: [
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
    Older capacity within ${radius} km: {older_mw} MW<br>
    Local effect: {effect_pct}% per 100 MW older (95% interval {lo_pct}% to {hi_pct}%)<br>
    Differs from the overall effect: {expression/differs}`,
  expressionInfos: [{ name: "differs", expression: "IIf($feature.differs == 1, 'yes', 'no')" }],
};

// --- map panel: one layer per fit, built from the data already in memory; switching toggles visibility
const layers = Object.fromEntries(Object.entries(FITS).map(([url, title]) => [url, new GeoJSONLayer({
  url: URL.createObjectURL(new Blob([JSON.stringify(data[url])], { type: "application/geo+json" })),
  title, outFields: ["*"], renderer: rendererFor($("variable").value), popupTemplate, visible: false,
})]));
function showFit(url) {
  const { meta, marked } = data[url];
  const g = meta.gwr;
  $("overall").textContent = `${signed(meta.effect_pct)}% CF per 100 MW`;
  $("detail").textContent = `Pooled DML, 95% interval ${signed(meta.lo_pct)}% to ${signed(meta.hi_pct)}%. ` +
    `${meta.plants} plants online ${meta.years[0]}–${meta.years[1]}, mean capacity factor ${meta.mean_cf}.`;
  $("fitnote").textContent = g.neighbours === 0
    ? "One global slope, so every plant has the same local effect." +
      (g.selected_by === "cv" ? " Cross-validation selected it." : "")
    : `Local fit, median bandwidth ${Math.round(g.bandwidth_km_median)} km, ${g.enp} effective parameters. ` +
      `${marked} plants differ at the calibrated critical |t| > ${g.t_crit} (placebo: ${pct(g.placebo.adjusted)} by chance). ` +
      (g.selected_by === "cv" ? "Cross-validation selected this fit." : "Cross-validation did not select this fit.");
  for (const [u, l] of Object.entries(layers)) l.visible = u === url;
}
await mapEl.viewOnReady();
mapEl.map.addMany(Object.values(layers));
$("fit").addEventListener("change", (e) => showFit(e.target.value));
$("variable").addEventListener("change", (e) => {
  for (const l of Object.values(layers)) l.renderer = rendererFor(e.target.value);
});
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
  const rows = meta.rings, W = 760, LW = 90, RH = 34, H = rows.length * RH + 40, step = 0.02;
  // axis from the intervals, zero always inside, padded to whole ticks
  const lo = Math.floor(Math.min(0, ...rows.map((r) => r.theta - 1.96 * r.se)) / step) * step;
  const hi = Math.ceil(Math.max(0, ...rows.map((r) => r.theta + 1.96 * r.se)) / step) * step;
  const s = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Effect by distance ring with 95% intervals" }, $("rings"));
  const x = (v) => LW + (v - lo) / (hi - lo) * (W - LW - 20);
  for (let i = 0; lo + i * step <= hi + 1e-9; i++) {
    const t = Number((lo + i * step).toFixed(10)); // integer steps: no drift, so zero prints as +0.00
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
    const { meta, marked } = data[url], g = meta.gwr;
    return `<tr><td>${name}</td><td class="n">${g.enp}</td><td class="n">${g.t_crit}</td>` +
      `<td class="n">${pct(g.placebo.adjusted)}</td><td class="n">${pct(g.placebo.unadjusted)}</td><td class="n">${marked}</td></tr>`;
  });
  $("placebo").innerHTML = `<tr><th>GWR fit</th><th class="n">Effective parameters</th><th class="n">Critical |t|</th>` +
    `<th class="n">Placebo, calibrated t</th><th class="n">Placebo, |t| &gt; 1.96</th><th class="n">Real plants that differ</th></tr>` + rows.join("");
}

let drawn = false;
function drawResults() {
  if (drawn) return;
  drawn = true;
  const meta = data[FILES[0]].meta;
  $("results-lede").textContent = `Pooled DML: ${signed(meta.theta, 4)} log capacity factor per 100 MW of older capacity within ` +
    `${meta.radius_km} km (SE ${meta.se}), about ${signed(meta.effect_pct)}%. ${meta.plants} plants, online ${meta.years[0]}–${meta.years[1]}.`;
  ringsChart(meta);
  cvChart(meta);
  placeboTable();
}
$("about-data").textContent = `Data: ${data[FILES[0]].meta.data}.`;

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

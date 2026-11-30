# Wind farms: spatial DML + GWR on public data

A derivative of `dml.py` that runs on public data. It asks the same question as the well study, about wind plants: **how much does a new wind plant's capacity factor change per 100 MW of older turbines standing within 10 km?** Older turbines slow the wind downstream (wakes), and dense areas also share grid capacity (curtailment). This study measures both together.

The second purpose is to test the GWR additions proposed for the oil map: a bandwidth picked by cross-validation, local tests corrected for multiple testing, and local standard errors. A public dataset makes them reproducible by anyone.

A map of the plants and these results is online as a web app (`docs/wind-app/`, [live](https://mraad.github.io/double-machine-learning/wind-app/)); documentation in `docs/wind.html`.

Run it with `uv run wind.py` (about 50 s after the first download; it prints the data version from `data/wind/VERSION`). The self-test is `uv run wind.py --selftest`. Other candidate datasets are listed in `DATASETS.md`.

## 1. Result in one paragraph

Pooled over 781 US plants, DML gives **−0.0071 log capacity factor per 100 MW** of older capacity within 10 km of the plant's turbines (95% CI −0.0128 to −0.0014; naive −0.0086). That is about −0.7% capacity factor per 100 MW. **This result does not hold up.** It rests on 8 plants at Tehachapi, California, which sit beside 1,400–2,500 MW of older turbines. Without the top 1% of D the estimate is +0.0020 (SE 0.0053). Without the far West (longitude < −114.5°: California, Oregon, Washington) it is +0.0263 (SE 0.0140). Neither distance bands nor a 5 or 20 km radius show a consistent wake pattern. The GWR step, with its bandwidth chosen by cross-validation, picks a **single global slope**: these data show no detectable spatial variation. Correctly, the new safeguards flag no more plants than chance.

## 2. Data

| Source | Content | Use |
|---|---|---|
| [USGS US Wind Turbine Database](https://energy.usgs.gov/uswtdb/data/) v9.1 (Sept 2026), public domain | 77,839 turbines: location, project year, capacity, hub height, rotor diameter, manufacturer, EIA plant id, repowering year | Plants, treatment, covariates |
| [EIA-923](https://www.eia.gov/electricity/data/eia923/) 2011–2024, Page 1 | Annual net generation by plant and fuel (`WND`) | Outcome |

`fetch()` downloads about 300 MB once and keeps 15 MB in `data/wind/` (gitignored): `uswtdb.csv` and `gen.csv` (plant, year, MWh). EIA files before 2011 are `.xls`, which DuckDB cannot read. A layout assert stops the run if EIA moves its columns. Two clean builds of `gen.csv` are byte-identical. The USGS link always serves the newest release and EIA revises recent years, so `fetch()` records what it downloaded in `data/wind/VERSION` (here `uswtdb_V9_1_20260928.csv`, EIA-923 downloaded 2026-11-30). A newer release will change the numbers below.

Turbines of unknown size (2,990, with neither `t_cap` nor `p_cap`) get the average size of turbines built within 2 years. Before the audit fix they silently counted as 0 MW, which understated D for 34 study plants.

## 3. Design

| Element | Choice | Why |
|---|---|---|
| Unit | EIA plant, onshore, all turbines from one project year ("single phase"), online 2010–2023 | Generation is reported per plant. Multi-phase plants change capacity over time |
| Y | log capacity factor in the first full calendar year after the online year: MWh / (MW × 8760) | The first full year comes before most later neighbours. Kept only where 0.05 < CF < 0.70 and before any repowering |
| D | Capacity (100 MW units) of turbines with an earlier project year within 10 km of **each of the plant's own turbines** (haversine), averaged over them | Half of all plants span more than 10 km, so a circle round the centre missed neighbours of the outer rows. Wakes scale with turbine size. Counting turbines let Tehachapi's ~2,000 small 1980s turbines dominate every slope (99th percentile 2,189 turbines against a median of 0) |
| Rings | 0–5, 5–10, 10–20, 20–40 km, fitted jointly | Wakes should fade with distance |
| X | lon, lat, online year, turbine count, hub height, rotor diameter, specific power (W/m²), manufacturer, log MW, resource proxy (mean log CF of other plants within 50 km in years **before** this plant existed) and its count | The proxy is pre-treatment by construction, the same idea as the well study's rock-quality proxy |
| Folds and SE clusters | 100 km blocks (248 blocks) | Wider than the outer ring, so neighbouring plants share a block |
| Nuisance learner | `dml.plr()` unchanged: HistGradientBoosting, 5-fold GroupKFold | Reuse |

Sample: 781 plants. Mean capacity factor 0.366 (10th/50th/90th percentiles 0.238 / 0.374 / 0.479). Older capacity within 10 km: median 2 MW, 90th percentile 139 MW, 99th percentile 1,292 MW. 56% of plants have some older capacity within 10 km of a turbine.

## 4. Main results (per 100 MW of older capacity, effect on log CF)

| Estimate | θ | SE | 95% CI |
|---|---|---|---|
| Naive OLS | −0.0086 | 0.0026 | −0.0137, −0.0034 |
| **DML PLR** | **−0.0071** | 0.0029 | −0.0128, −0.0014 |
| Naive difference, any older turbine within 10 km | +0.0239 | 0.0252 | −0.0255, +0.0732 |
| DML IRM (ATE), same binary treatment | −0.0479 | 0.0945 | −0.2332, +0.1374 |

Out-of-fold R²: Y 0.44, **D −0.03**. The covariates do not predict how much older capacity stands nearby, so DML has almost nothing to partial out of D. The IRM clipped 10.1% of propensities and is uninformative.

Rings (fitted jointly; mean older MW 20 / 49 / 92 / 205):

| Ring | Naive | DML | SE (DML) |
|---|---|---|---|
| 0–5 km | +0.0030 | +0.0221 | 0.0406 |
| 5–10 km | −0.0228 | −0.0252 | 0.0223 |
| 10–20 km | +0.0116 | +0.0121 | 0.0094 |
| 20–40 km | +0.0079 | −0.0021 | 0.0055 |

The effect does not fade from near to far. Every ring includes zero.

## 5. Robustness: the result depends on the far West

| Variant | n | Naive (SE) | DML (SE) |
|---|---|---|---|
| Main, 10 km, 2010–2023 | 781 | −0.0086 (0.0026) | −0.0071 (0.0029) |
| Radius 5 km | 781 | −0.0251 (0.0057) | −0.0156 (0.0117) |
| Radius 20 km | 781 | −0.0023 (0.0045) | −0.0034 (0.0035) |
| Online 2015–2023 | 479 | −0.0113 (0.0025) | −0.0107 (0.0026) |
| Drop top 1% of D | 773 | −0.0067 (0.0089) | +0.0020 (0.0053) |
| Drop the far West (lon < −114.5) | 678 | +0.0264 (0.0244) | +0.0263 (0.0140) |
| 2015–2023, drop the far West | 441 | −0.0028 (0.0289) | +0.0372 (0.0191) |
| 2015–2023, drop top 1% of D | 474 | −0.0065 (0.0062) | +0.0070 (0.0061) |
| Texas and Plains only (−104° to −94°) | 403 | −0.0209 (0.0180) | +0.0198 (0.0184) |

103 study plants lie west of −114.5°: 54 at or south of 42° N, the California–Oregon border, and 49 north of it. An earlier version of this report called this cut "California"; that was wrong. These plants have a mean of 311 MW of older capacity within 10 km and a mean CF of 0.301. The other plants have a mean CF of 0.376. All 8 plants in the top 1% of D are at Tehachapi, California (1,433–2,542 MW). Spatial cross-fitting holds out whole 100 km blocks, so the nuisance models cannot learn the far West's lower baseline from other regions. The pooled negative slope is a contrast between the far West and everyone else. Outside it the point estimates are positive, though not reliably. One possible reason is that developers fill in the windiest corridors first, beyond what the resource proxy captures. The proxy is missing for 33% of plants and correlates only −0.18 with D.

**Conclusion:** at plant level, with annual generation and about 780 plants, these data do not identify a wake effect. That agrees with the scale of the published evidence. [Lundquist et al. (*Nature Energy*)](https://www.osti.gov/pages/servlets/purl/1484339) measured wake losses for one downwind farm using monthly data, wind direction and a control farm. That is far finer than an annual capacity factor pooled across the country.

## 6. GWR on the DML residuals

`local_gwr()` fits u = a(s) + θ(s)·v at every plant, using a Gaussian kernel.

**Bandwidth.** It is adaptive: the distance to the k-th nearest plant, with k ∈ {25, 50, 100, 200, 400, global}. It is chosen by **leave-one-block-out CV**, where each plant is predicted only from plants outside its own 100 km block. Fixed distances failed: at 50 km, plants in Maine or Wyoming had no neighbour, so their local fit was undefined.

| k | 25 | 50 | 100 | 200 | 400 | global |
|---|---|---|---|---|---|---|
| Block-CV MSE | 0.07211 | 0.05836 | 0.05585 | 0.05563 | 0.05551 | **0.05550** |

CV picks the global fit. Real data show no spatial variation in the effect.

**Multiple testing.** Following da Silva and Fotheringham, as Esri's MGWR does, each local test uses α × p / ENP. Here p = 2 and ENP is the trace of the hat matrix. At k = 100, ENP = 10.1 and the critical |t| is 2.58.

**Local standard errors.** In a shuffle placebo (u, v pairs moved to random plants, 50 times, k = 100), these are the shares of plants flagged as different from the overall effect:

| Local SE | Flagged, adjusted α | Flagged, 1.96 |
|---|---|---|
| Classic GWR, σ²CC′ (PySAL mgwr, Esri) | 7.2%* | 19.0%* |
| Sandwich HC0 (as `dml.local_effects`) | 6.2%* | 12.3%* |
| **Sandwich HC3** (used) | **4.5%** | 8.3% |

\* Measured before the audit fixes (centroid D, unknown sizes as 0 MW); not rerun. HC3 was 4.2% / 8.0% then.

The few plants with very large v have high leverage in their local fits. HC3 inflates their residuals by 1/(1 − leverage). Only HC3 combined with the adjusted α keeps chance flags under 5% at k = 100. At k = 50 the placebo gives 5.4%, slightly over.

**Forced local fits on the real data.** At k = 100 and at k = 50, no plant differs from the overall effect with the adjusted α (placebo 4.5% and 5.4%). At 1.96, 4.9% and 8.3% do, about what the placebo gives by chance (8.3% and 11.8%).

**Check against PySAL `mgwr`.** With the classic SE, `gwr()` matches `mgwr.gwr.GWR(..., fixed=False, kernel="gaussian", spherical=True)` to within 1e-8 in θ, SE and ENP (k = 50, 100, 200 → ENP 17.887, 10.100, 5.454). mgwr's `bw` equals our k + 1, because it counts the plant itself as a neighbour. The check ran in a throwaway environment (`uv run --with mgwr`), so mgwr is not a dependency. It ran before the audit fixes changed D; `gwr()` itself did not change.

## 7. Self-test: real geometry, synthetic outcomes

`--selftest` first checks `build()` on five hand-made plants, with no download: D counts only older turbines, within the radius of each of the plant's own turbines and averaged over them; rings split it by distance; the resource proxy uses only years before the plant existed. Counting same-year turbines, or measuring from the plant centre, makes it fail.

It then keeps the 781 real plant locations, covariates and D. It replaces Y with a synthetic outcome where the effect is known: θ(s) = −0.10 per 100 MW east of −100° longitude and 0 to the west. The confounding is observed but nonlinear: the squared resource proxy plus a regional sine field.

1. **DML stage, moderate confounding:** target −0.0098, naive +0.0184 (SE 0.0134), DML +0.0026 (SE 0.0078). That removes 56% of the bias. The assert requires 50%.
2. **GWR stage, synthetic residuals with the known surface:** CV picks k = 100 (median bandwidth 471 km). GWR finds east −0.088 (true −0.098) and west −0.008 (true −0.001).
3. **Constant effect, shuffled:** 0.7% flagged with the adjusted α (2.6% at 1.96). The assert requires at most 5%.
4. **Infinite bandwidth gives the global OLS slope.**

**DML at this sample size is weak under strong confounding.** The thresholds in step 1 were set *after* the scan below. The scan ran before the audit fixes changed D and was not rerun. The scan shows the percentage of naive bias removed, with a constant θ = −0.05. "k" scales how strongly D follows the confounder, and "b" how strongly Y does:

| Confounding (k, b) | Naive bias / SE | HGB default | HGB, leaf 5 | HGB, slow | Random forest, leaf 3 |
|---|---|---|---|---|---|
| 0.5, 0.15 | 1.2 | 71% | 71% | 66% | 87% |
| 2, 0.5 | 2.4 | 38% | 46% | 45% | 45% |
| 4, 0.5 | 7.2 | 18% | 23% | 22% | 24% |

Even with **only the true confounder** as input, cross-fitted HGB gives +0.035 against a truth of −0.05. An exact linear partial-out on the true basis recovers −0.0485 (SE 0.0009). This is regularization bias in the nuisance models. With about 620 training plants per fold, the trees approximate a steep confounder poorly, their errors in Y and D are correlated, and the bias scales with confounding strength. The well study (n ≈ 6,000) loses about 7% of the bias in its own self-test. Here, at n ≈ 780, it can lose most of it. **Any DML result on a sample this small needs a known-truth check at a realistic confounding strength.**

## 8. What this means for the oil map (`dml.py`)

Not applied yet. Each of these was found here first:

- `local_effects()` uses a 10 km bandwidth picked by eye, HC0 SEs and 1.96. On these wind data, before the audit fixes, that combination (HC0 at 1.96) flagged 12% of plants by chance. Recommended: CV over k neighbours with block hold-out, HC3, and the adjusted α. The code is in `wind.py` (`bandwidth`, `gwr`, `local_gwr`, `placebo`) and needs a 2-D version for `--rings`.
- Check whether the well results depend on the top 1% of D, as the wind result did.

## 9. Limits

- Wind direction is ignored. An upwind-only ring would target wakes, but it needs wind roses.
- Curtailment is part of the effect. Dense areas share transmission, and denser building causes that congestion, so it is a pathway of D, not a confounder.
- USWTDB lists only standing turbines. Older turbines removed before the outcome year are missing from D.
- Capacity factor uses the USWTDB capacity, not EIA-860 nameplate. Mismatches outside 0.05–0.70 are dropped.
- Neighbours built during the outcome year are not counted.
- Plants that came online during the year use the next calendar year. Plants with phases from different years are excluded (121 of 1,335; plants need a known size and year for every turbine).
- 2,990 turbines have no recorded size and use the ±2-year average.
- The DML confidence intervals rest on 248 block clusters. The self-test shows that bias, not variance, is the larger risk at this n.

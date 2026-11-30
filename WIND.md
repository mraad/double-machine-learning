# Wind farms: spatial DML + GWR on public data

A derivative of `dml.py` that runs on public data. It asks the same question as the well study, about wind plants: **how much does a new wind plant's capacity factor change per 100 MW of older turbines standing within 10 km?** Older turbines slow the wind downstream (wakes), and dense areas also share grid capacity (curtailment). This study measures both together.

The second purpose is to test the GWR additions proposed for the oil map: a bandwidth picked by cross-validation, local tests corrected for multiple testing, and local standard errors. A public dataset makes them reproducible by anyone.

A map of the plants and these results is online as a web app (`docs/wind-app/`, [live](https://mraad.github.io/double-machine-learning/wind-app/)); documentation in `docs/wind.html`.

Run it with `uv run wind.py` (about 25 s after the first download; it prints the data version from `data/wind/VERSION`). The self-test is `uv run wind.py --selftest`. Other candidate datasets are listed in `DATASETS.md`.

## 1. Result in one paragraph

Pooled over 781 US plants, DML gives **−0.0012 log capacity factor per 100 MW** of older capacity within 10 km of the plant's turbines (95% CI −0.0088 to +0.0064; naive −0.0086). **These data show no detectable effect.** An earlier version of this study, with boosted trees as the only nuisance learner and one fold split, gave −0.0071 (CI −0.0128 to −0.0014). That estimate rested on 8 plants at Tehachapi, California, beside 1,400–2,500 MW of older turbines, and on the far West's lower capacity factors. With the nuisance learner now chosen by out-of-fold R² (boosted trees or additive splines) and 10 repeated fold splits, that contrast is absorbed. One variant still shows a loss: plants online 2015–2023 give −0.0072 (SE 0.0031), but +0.0064 without the top 1% of D. Neither distance bands nor a 5 or 20 km radius show a wake pattern. The GWR step, with its bandwidth chosen by cross-validation, picks a **single global slope**: no detectable spatial variation.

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
| Nuisance learner | `dml.plr()`: for each prediction, HistGradientBoosting or additive splines + ridge, whichever has the higher out-of-fold R²; 10 repeated 5-fold block splits, median θ | Reuse. Splines learn smooth confounders from few rows; the repeats remove the dependence on one fold assignment |

Sample: 781 plants. Mean capacity factor 0.366 (10th/50th/90th percentiles 0.238 / 0.374 / 0.479). Older capacity within 10 km: median 2 MW, 90th percentile 139 MW, 99th percentile 1,292 MW. 56% of plants have some older capacity within 10 km of a turbine.

## 4. Main results (per 100 MW of older capacity, effect on log CF)

| Estimate | θ | SE | 95% CI |
|---|---|---|---|
| Naive OLS | −0.0086 | 0.0026 | −0.0137, −0.0034 |
| **DML PLR** | **−0.0012** | 0.0039 | −0.0088, +0.0064 |
| Naive difference, any older turbine within 10 km | +0.0239 | 0.0252 | −0.0255, +0.0732 |
| DML IRM (ATE), same binary treatment | +0.0014 | 0.0215 | −0.0408, +0.0435 |

Out-of-fold R²: Y 0.48, **D 0.04**. The covariates barely predict how much older capacity stands nearby, so DML has little to partial out of D. The IRM, now with the same repeated splits and model choice, clipped no propensities (10.1% with boosted trees only, when it gave −0.0479, SE 0.0945); its interval includes zero.

Rings (fitted jointly; mean older MW 20 / 49 / 92 / 205):

| Ring | Naive | DML | SE (DML) |
|---|---|---|---|
| 0–5 km | +0.0030 | +0.0288 | 0.0308 |
| 5–10 km | −0.0228 | −0.0217 | 0.0171 |
| 10–20 km | +0.0116 | +0.0117 | 0.0087 |
| 20–40 km | +0.0079 | −0.0031 | 0.0051 |

The effect does not fade from near to far. Every ring includes zero.

## 5. Robustness: the result depends on the far West

| Variant | n | Naive (SE) | DML (SE) |
|---|---|---|---|
| Main, 10 km, 2010–2023 | 781 | −0.0086 (0.0026) | −0.0012 (0.0039) |
| Radius 5 km | 781 | −0.0251 (0.0057) | −0.0011 (0.0120) |
| Radius 20 km | 781 | −0.0023 (0.0045) | −0.0001 (0.0031) |
| Online 2015–2023 | 479 | −0.0113 (0.0025) | −0.0072 (0.0031) |
| Drop top 1% of D | 773 | −0.0067 (0.0089) | +0.0071 (0.0072) |
| Drop the far West (lon < −114.5) | 678 | +0.0264 (0.0244) | +0.0240 (0.0154) |
| 2015–2023, drop the far West | 441 | −0.0028 (0.0289) | +0.0377 (0.0194) |
| 2015–2023, drop top 1% of D | 474 | −0.0065 (0.0062) | +0.0064 (0.0073) |
| Texas and Plains only (−104° to −94°) | 403 | −0.0209 (0.0180) | +0.0225 (0.0177) |

103 study plants lie west of −114.5°: 54 at or south of 42° N, the California–Oregon border, and 49 north of it. An earlier version of this report called this cut "California"; that was wrong. These plants have a mean of 311 MW of older capacity within 10 km and a mean CF of 0.301. The other plants have a mean CF of 0.376. All 8 plants in the top 1% of D are at Tehachapi, California (1,433–2,542 MW). Spatial cross-fitting holds out whole 100 km blocks, so the nuisance models must learn the far West's lower baseline from other regions. Boosted trees alone could not, and the earlier pooled slope (−0.0071) was a contrast between the far West and everyone else. With the spline learner available, the pooled slope is near zero. Without the far West or the top 1% of D, the point estimates are positive, though not reliably. The one negative variant, 2015–2023, turns positive without the top 1% of D. One possible reason is that developers fill in the windiest corridors first, beyond what the resource proxy captures. The proxy is missing for 33% of plants and correlates only −0.18 with D.

**Conclusion:** at plant level, with annual generation and about 780 plants, these data do not identify a wake effect. That agrees with the scale of the published evidence. [Lundquist et al. (*Nature Energy*)](https://www.osti.gov/pages/servlets/purl/1484339) measured wake losses for one downwind farm using monthly data, wind direction and a control farm. That is far finer than an annual capacity factor pooled across the country.

## 6. GWR on the DML residuals

`local_gwr()` fits u = a(s) + θ(s)·v at every plant, using a Gaussian kernel.

**Bandwidth.** It is adaptive: the distance to the k-th nearest plant, with k ∈ {25, 50, 100, 200, 400, global}. It is chosen by **leave-one-block-out CV**, where each plant is predicted only from plants outside its own 100 km block. Fixed distances failed: at 50 km, plants in Maine or Wyoming had no neighbour, so their local fit was undefined.

| k | 25 | 50 | 100 | 200 | 400 | global |
|---|---|---|---|---|---|---|
| Block-CV MSE | 0.07962 | 0.05716 | 0.05277 | 0.05226 | 0.05200 | **0.05171** |

CV picks the global fit. Real data show no spatial variation in the effect.

**Multiple testing.** Following da Silva and Fotheringham, as Esri's MGWR does, each local test uses α × p / ENP. Here p = 2 and ENP is the trace of the hat matrix. At k = 100, ENP = 10.0 and the critical |t| is 2.58.

**Local standard errors.** In a shuffle placebo (u, v pairs moved to random plants, 50 times, k = 100), these are the shares of plants flagged as different from the overall effect:

| Local SE | Flagged, adjusted α | Flagged, 1.96 |
|---|---|---|
| Classic GWR, σ²CC′ (PySAL mgwr, Esri) | 7.2%* | 19.0%* |
| Sandwich HC0 (as `dml.local_effects`) | 6.2%* | 12.3%* |
| Sandwich HC3 (used), analytic critical t | 6.1% | 9.5% |
| **Sandwich HC3 (used), critical t calibrated by the placebo** | **0.2%** (fresh shuffles) | |

\* Measured before the audit fixes (centroid D, unknown sizes as 0 MW); not rerun. HC3 was 4.2% / 8.0% then, and 4.5% / 8.3% with the earlier boosted-trees-only residuals.

The few plants with very large v have high leverage in their local fits. HC3 inflates their residuals by 1/(1 − leverage). HC3 combined with the analytic adjusted α still flags 6.1% at k = 100 and 6.5% at k = 50, where the adjusted level allows about 1% per plant: for the plants with very large v, HC3 SEs remain too small. So when the placebo runs, `calibrate()` sets the critical |t| to the quantile of the shuffled |t| at the adjusted level, if that is larger: 4.23 at k = 100 and 4.96 at k = 50. A second placebo with fresh shuffles then flags 0.2% and 0.3% of plants. The threshold is pooled over all plants, not set per plant; over 200 fresh shuffles no plant location is flagged more than 2.5% of the time (95th percentile 1.5%), and the Tehachapi locations, where v is largest, 0.1% to 0.5%.

**Forced local fits on the real data.** At k = 100 and at k = 50, no plant differs from the overall effect, with the analytic or the calibrated critical t. At 1.96, 0.3% and 8.1% do, under what the placebo gives by chance (9.5% and 12.7%).

**Check against PySAL `mgwr`.** With the classic SE, `gwr()` matches `mgwr.gwr.GWR(..., fixed=False, kernel="gaussian", spherical=True)` to within 1e-8 in θ, SE and ENP (k = 50, 100, 200 → ENP 17.887, 10.100, 5.454). mgwr's `bw` equals our k + 1, because it counts the plant itself as a neighbour. The check ran in a throwaway environment (`uv run --with mgwr`), so mgwr is not a dependency. It ran before the audit fixes changed D; `gwr()` itself did not change.

## 7. Self-test: real geometry, synthetic outcomes

`--selftest` first checks `build()` on five hand-made plants, with no download: D counts only older turbines, within the radius of each of the plant's own turbines and averaged over them; rings split it by distance; the resource proxy uses only years before the plant existed. Counting same-year turbines, or measuring from the plant centre, makes it fail.

It then keeps the 781 real plant locations, covariates and D. It replaces Y with a synthetic outcome where the effect is known: θ(s) = −0.10 per 100 MW east of −100° longitude and 0 to the west. The confounding is observed but nonlinear: the squared resource proxy plus a regional sine field.

1. **DML stage, moderate confounding:** target −0.0090, naive +0.0184 (SE 0.0134), DML +0.0003 (SE 0.0062). That removes 66% of the bias (56% with boosted trees only). The assert requires 50%.
2. **GWR stage, synthetic residuals with the known surface:** CV picks k = 100 (median bandwidth 471 km). GWR finds east −0.093 (true −0.098) and west −0.010 (true −0.001).
3. **Constant effect, shuffled:** 0.6% flagged with the adjusted α (3.4% at 1.96). The assert requires at most 5%, and that fresh shuffles at the calibrated critical t flag at most twice the adjusted level α × 2 / ENP (0.6% against a bound of 2%).
4. **Infinite bandwidth gives the global OLS slope.**

**DML at this sample size is weak under strong confounding.** The thresholds in step 1 were set *after* the scan below. The scan shows the percentage of naive bias removed, with a constant θ = −0.05. "k" scales how strongly D follows the confounder, and "b" how strongly Y does. The tree columns ran before the audit fixes changed D; the last column is the current `dml.plr()` (3 seeds):

| Confounding (k, b) | Naive bias / SE | HGB default | HGB, leaf 5 | HGB, slow | Random forest, leaf 3 | **Current `plr()`** |
|---|---|---|---|---|---|---|
| 0.5, 0.15 | 1.2 | 71% | 71% | 66% | 87% | **63%** |
| 2, 0.5 | 2.4 | 38% | 46% | 45% | 45% | **60%** |
| 4, 0.5 | 7.2 | 18% | 23% | 22% | 24% | **34%** |

Other learners scanned on the current data at (4, 0.5): additive splines + ridge alone 33%, splines with a longitude × latitude tensor 34%, a stack of trees and splines 25% (its blending step uses non-spatial folds), 10 folds instead of 5 at most 23%. A second scan of smooth kernel learners at (4, 0.5), each also tried as a third option in the out-of-fold choice: a Gaussian process with one length scale 37% (63% and 72% at the weaker designs), kernel ridge 32-48% depending on its tuning grid, an RBF support-vector regressor 28-34%, nearest neighbours 6%. None reaches the 50% that was set as the target, so none was added.

Even with **only the true confounder** as input, cross-fitted HGB gives +0.035 against a truth of −0.05. An exact linear partial-out on the true basis recovers −0.0485 (SE 0.0009). This is regularization bias in the nuisance models. With about 620 training plants per fold, the trees approximate a steep confounder poorly, their errors in Y and D are correlated, and the bias scales with confounding strength. The well study (n = 6,000) now removes nearly all of its self-test bias (DML 0.494, truth 0.5). Here, at n ≈ 780, it still loses two thirds of it under the strongest confounding. **Any DML result on a sample this small needs a known-truth check at a realistic confounding strength.**

## 8. What this means for the oil map (`dml.py`)

Applied on 2026-11-30. `dml.local_effects()` now uses a bandwidth chosen by block cross-validation (5, 10, 20, 40 km or global), HC3 local standard errors and the adjusted α, the rules first tested here. Cross-validation picks the global fit for both oil plays, so the oil map shows one slope and no cell differs. `dml.plr()` also gained the learner choice and the repeated splits described above.

Still open: check whether the well results depend on the top 1% of D, as the earlier wind result did.

## 9. Limits

- Wind direction is ignored. An upwind-only ring would target wakes, but it needs wind roses.
- Curtailment is part of the effect. Dense areas share transmission, and denser building causes that congestion, so it is a pathway of D, not a confounder.
- USWTDB lists only standing turbines. Older turbines removed before the outcome year are missing from D.
- Capacity factor uses the USWTDB capacity, not EIA-860 nameplate. Mismatches outside 0.05–0.70 are dropped.
- Neighbours built during the outcome year are not counted.
- Plants that came online during the year use the next calendar year. Plants with phases from different years are excluded (121 of 1,335; plants need a known size and year for every turbine).
- 2,990 turbines have no recorded size and use the ±2-year average.
- The DML confidence intervals rest on 248 block clusters. Under the strongest synthetic confounding, DML still removes only 34% of the naive bias: bias, not variance, is the larger risk at this n.

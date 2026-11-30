# Geospatial DML: candidate studies in Naperville, ERGIS and NorthSea

Date: 2026-11-29. Companion to `DML.md`.

## 1. DML in one paragraph (and three corrections to DML.md)

Partially linear model: `Y = θ·D + g(X) + ε`, `D = m(X) + η`. Fit `ĝ(X) ≈ E[Y|X]` and `m̂(X) ≈ E[D|X]` with any ML model, out-of-fold (cross-fitting). Regress the residual `Y − ĝ` on the residual `D − m̂`. The slope is `θ̂`. Because the score is Neyman-orthogonal, errors in `ĝ` and `m̂` enter `θ̂` only as their *product*, so `θ̂` stays root-N consistent when each nuisance model converges at only `n^-1/4`.

Corrections to `DML.md`:

1. "Unbiased" is too strong. `θ̂` is *asymptotically* unbiased and normal, under rate conditions on the nuisance models. With small N or poor nuisance fits, bias remains.
2. For a **binary** treatment, use the interactive model (IRM / AIPW, `DoubleMLIRM`, EconML `LinearDML` with `discrete_treatment=True`). The PLR slope is a variance-weighted average, not the ATE, when effects vary.
3. Satellite embeddings as confounders do not "control for unmeasured geographic context". They control for whatever the image shows. Unmeasured confounders stay unmeasured. Spatial coordinates or embeddings in `X` remove *smooth* spatial confounding only (Gilbert et al.).

## 2. What the spatial literature adds

| Topic | Source | Practical rule |
|---|---|---|
| Spatial confounding as a causal problem; DML asymptotics under spatial dependence | Gilbert, Datta, Casey, Ogburn, [arXiv 2112.14946](https://arxiv.org/abs/2112.14946) | Put coordinates (or a spatial basis) into `X`. DML stays valid under spatial dependence if the unmeasured confounder is a smooth function of location. |
| Double Spatial Regression (DSR), spatiotemporal extension, BART with spatial embeddings, polygon-level treatment | Arifin et al., [arXiv 2602.18570](https://arxiv.org/abs/2602.18570) (builds on Wiecha et al. 2025) | Panel data (before/after) is much stronger than one cross-section. Treatment assigned to polygons changes the estimand. |
| Two-stage estimators for point-referenced spatial confounding | [arXiv 2404.09358](https://arxiv.org/abs/2404.09358) | Same residual-on-residual idea, with Gaussian-process nuisance models. |
| Block cross-fitting for dependent data | [arXiv 2312.08174](https://arxiv.org/abs/2312.08174) | Folds must be blocks (space or unit), not random rows. Repeat cross-fitting with several seeds and take the median. |

Adaptations (agreeing with `DML.md` §"Critical Adjustments"): spatial block folds (`GroupKFold` on grid cells), spillover terms `W·D`, and cluster or Conley standard errors.

## 3. The three datasets, ranked for a DML study

### Rank 1: ERGIS: parent/child well spacing → production (recommended)

Data facts (queried from `ERGIS.ddb`, read-only):

- `Wells`: 4,226,137 rows; 2,071,861 have `entity_type = 'WELL'`. EPSG:4326 points.
- Shale/tight wells completed 2012–2023: Bakken 14,851; Marcellus 11,848; Eagle Ford 8,148; Wolfcamp Delaware 8,136; Bone Spring 6,317.
- Outcomes on the row: `first_month_oil_volume`, `max_oil_production_volume`, `cumulative_boe`. Plus `Production_Annual_23_25_UWI` (3.1M rows, 1.16M UWIs; joins `well_api`).
- Confounders on the row: `completion_date`, `total_depth`, `production_top_depth`/`base_depth`, `production_zone_name`, `pool_name`, `play_name`, `current_operator_name`, coordinates.

Causal question: *How much does a new well's production fall per offset well already producing within R metres?* This is a real, costly industry question ("parent–child interference"; see the causal-inference treatment in [Sakhardande 2020](https://shareok.org/bitstream/11244/326629/2/2020_Sakhardande_Rohan_Thesis.pdf) and the Midland Basin study in [JPT](https://jpt.spe.org/strategic-placement-of-infill-wells-in-the-midland-basin-addressing-stress-depletion-from-parent-well-production)).

Why DML fits: the treatment (density of earlier wells) is driven by rock quality. Operators drill sweet spots densely. Naive regression says density *raises* production. That is classic spatial confounding.

Design:

- Unit: one well (`entity_type='WELL'`), one play at a time (start with Wolfcamp Delaware or Bakken).
- `D`: count of wells within R m (e.g. 400 m, 800 m) with `completion_date` earlier than this well's. Binary variant: child (≥1 parent) vs parent → IRM.
- `Y`: log first-month oil, or log 2023 oil from the production table (fixed calendar year, mixes ages: use with completion year in `X`).
- `X`: lat/lon (or a spatial spline basis), completion year, depths, zone, operator, and pre-treatment neighbourhood quality (mean first-month oil of wells completed > 2 years earlier within 5 km).
- Folds: `GroupKFold` on ~10 km grid cells. Cluster SEs on the same cells.
- Heterogeneity: `CausalForestDML` to map where interference is strongest.

Threats (state them in any result):

- **No completion design fields.** Lateral length, proppant and fluid volume are missing. They drive production and correlate with era and operator. Completion year and operator only partly absorb them. This is the largest identification gap.
- **Point = surface location.** No bottom-hole or lateral trajectory field exists. For horizontal wells, surface distance is a noisy proxy for subsurface spacing. Pad wells share a surface point.
- Units of the volume fields are not documented in the knowledge bundle. Check before reporting magnitudes.
- Some `completion_date` values are placeholders (`1801-01-01`, `1901-01-01`). Filter them.

### Rank 2: NorthSea: pipeline access → discovery development (teaching example)

Data facts (`NorthSea.ddb`): 1,684 discoveries, 73 pipelines, 9,299 wells.

Distance from discovery centroid to the nearest in-service pipeline (EPSG:3035):

| Discovery status | n | median km | mean km |
|---|---|---|---|
| Developed (producing, ceased, post-COP, shut down) | 590 | 23.2 | 36.2 |
| Other | 1,094 | 33.7 | 46.4 |

Causal question: *Does nearby export infrastructure raise the chance that a discovery is developed?* (Tie-back economics.)

Design: `D` = in-service pipeline within X km (binary, IRM) or log distance (PLR). `Y` = developed (0/1). `X` = `discovery_hc_type`, `country`, water depth and discovery year (from the discovery wellbore in `Wells`), coordinates. Folds by quadrant or country.

Threats:

- **Reverse causality is fatal without dates.** Pipelines are built *to* developed fields. The layer has no commissioning date, so `D` is not pre-treatment. Fix: add pipeline start-up years (public on the Sodir/NPD fact pages for Norway) and measure distance to pipelines that existed *at discovery time*.
- No discovery size (recoverable resources), the main driver of development. Small N for flexible nuisance models.

### Rank 3: Naperville: pipe material → main breaks (not feasible yet)

Data facts:

- `Water_Main`: 4,224 mains, 161 miles. Material: Ductile Iron 2,455 (mean install year 1983), Cast Iron 1,166 (1957), Unknown 525, PVC 78. `BreakCount` is NULL on every row.
- `MainBreaks`: 52 points, 2023-01-25 to 2026-07-28. EPSG:3857 (mains and risk lines are EPSG:3443 ftUS; reproject before snapping).
- `Leak_Loggers`: 7 points, one survey day.
- `WaterRiskLine`: 4,316 lines with LOF/COF scores. These are model outputs, so using them as `Y` would be circular.
- The Layla knowledge pack is labelled DEMO.

Why not now: 52 events is too few for two ML nuisance models plus cross-fitting. Material and install era nearly coincide (cast iron ended in the 1970s), so overlap fails: within an era there is almost no variation in material. The question becomes viable with 10+ years of break history and soil or pressure-zone covariates.

## 4. Recommendation

Start with **ERGIS, one play (Wolfcamp Delaware or Bakken), binary child-vs-parent with IRM, then the continuous density PLR**, with grid-cell `GroupKFold` folds and cluster SEs. Report the naive OLS slope next to the DML slope. The gap between them is the spatial-confounding story. State the missing completion-design variables as the main limit.

Implementation: `dml.py` (run with `uv run dml.py`; dependencies are `duckdb`, `numpy`, `scikit-learn`). It hand-rolls the PLR and IRM estimators with scikit-learn gradient boosting, so `doubleml`, `econml` and `lightgbm` are not needed. `ERGIS.ddb` opens read-only. The per-area map is `web/index.html`.

Operator check (rerun 2026-11-30 with the current estimator): dropping `current_operator_name` moves the per-parent estimate by less than a fifth of a standard error in both plays (Wolfcamp Delaware -0.0231 vs -0.0238; Bakken -0.0099 vs -0.0096), so it stays in. The first check (2026-11-29, earlier estimator) moved it by less than half a standard error.

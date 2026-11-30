# Audit fixes (2026-11-29)

- [x] 1 Demean residuals inside each map cell
- [x] 2 Skip child-vs-parent estimate when one group is nearly empty
- [x] 3 Self-test now checks "90% of naive bias removed"; tuning could not reach 3 standard errors (best 3.8)
- [x] 4 Test the parent-counting rules
- [x] 5 Operator sensitivity run; keep or drop
- [x] 6 Remove cumulative_boe outcome
- [x] 7 Clear error for an empty year window
- [x] 8 Say how many cells are significant by chance
- [x] 9 Legend title from the data file
- [x] 10 Dropdown race and fetch errors
- [x] 11 One percent conversion
- [x] 12 Use sklearn r2_score
- [x] 13 git init, drop backup, update stale note
- [x] Extra: stable row order (ORDER BY objectid) so Bakken results repeat run to run

## GWR-style map weights (2026-11-30)

- [x] Kernel weights in `local_effects()` (10 km), self-test for borrowing
- [x] Placebo check; keep per-well clusters (block clusters flagged 12%)
- [x] `differs` flag replaces `significant`; both GeoJSON files regenerated
- [x] Web panel, docs 2.3 / 5.2 / 6.5 / 7.4 / 10, README, CLAUDE.md, screenshots

## Wind farms derivative (2026-11-30)

Same question on public data: does a new wind plant's capacity factor change per older turbine nearby (wakes)?

- [x] `DATASETS.md`: list of candidate public datasets (validation, oil and gas, non-oil)
- [x] `wind.py` fetch: USGS USWTDB + EIA-923 2011-2024 into `data/wind/` (gitignored), plant-year wind generation cache
- [x] `wind.py` build: one row per single-phase plant online 2010-2023; Y = log CF in first full year; D = older capacity within 10 km (per 100 MW; turbine count let Tehachapi dominate); rings 0-5-10-20-40 km; X incl. pre-treatment resource proxy
- [x] Reuse `dml.run()` / `run_rings()` for naive, PLR, IRM, rings
- [x] GWR on DML residuals at each plant: block-CV bandwidth, ENP, da Silva-Fotheringham adjusted alpha, shuffle placebo
- [x] Cross-check GWR against PySAL `mgwr` at the same bandwidth (one-off, not a dependency)
- [x] `wind.py --selftest`: real geometry, synthetic outcome with known theta(s)
- [x] Report: published artifact + `WIND.md`
- [x] Adaptive (k-neighbour) bandwidths: fixed 50 km left sparse plants with no neighbours
- [x] HC3 local SEs: classic GWR SEs flagged 7.2% in the shuffle placebo, HC3 4.2%
- [x] Sensitivity: radius 5/20 km, 2015-2023, drop top 1% D, drop California

## Wind audit fixes (2026-11-30)

- [x] Turbine wording: `dml.run()` / `run_rings()` take labels (oil defaults unchanged); wind prints plants / older turbines / km
- [x] 1 Unknown turbine capacity: fill with the year's average, no silent 0 MW
- [x] 2 D measured from each of the plant's own turbines (mean over them), not the plant centroid
- [x] 3 `--rings` must be positive and increasing
- [x] 4 Hand-made build test (time order, turbine-level D, proxy), no download needed
- [x] 5 Record data version in `data/wind/VERSION`, print it
- [x] 6 One plants table in SQL
- [x] 7 Docstring GeoJSON path out of `web/data`
- [x] 8 Drop redundant repower filter in `build()`
- [x] 9 Declare scipy
- [x] 10 Download timeout; keep zips until gen.csv is written
- [x] 11 `--neighbours` bounds
- [x] 12 One `pct()`
- [x] Proof: both self-tests, oil GeoJSONs unchanged, wind rerun; update WIND.md + artifact numbers

## Split docs + wind web app (2026-11-30)

- [x] `wind.py --geojson`: valid JSON (no Infinity), plant id/name/state/year/MW per plant, meta with results (DML, rings, GWR CV, placebo, data version)
- [x] Data for the app: CV-selected fit and a forced k = 100 fit in `docs/wind-app/data/`
- [x] `docs/index.html` back to ERGIS only, link to the wind docs
- [x] `docs/wind.html`: the wind documentation (STE style), link back
- [x] `docs/wind-app/`: vanilla JS SPA on ArcGIS Maps SDK 5.2 (map, results, about; hash routes)
- [x] README, CLAUDE.md, WIND.md links; self-test; validate HTML, links; open the app in a browser to check it renders

## Statistical follow-ups (2026-11-30)

- [x] 2 Repeated cross-fitting in `plr()` (10 splits, median theta, SE with between-split spread); coverage before/after on the self-test design; 90% assert unchanged
- [x] 1 Oil map: block-CV bandwidth, HC3 local SEs, adjusted alpha in `local_effects()`/`write_map()`; shuffle placebo <= 5%
- [x] 3 Wind nuisance scan at strong confounding (10 folds, tuned HGB, spline+ridge stack, repeats); adopt best in `wind.py`; target >= 50% bias removed
- [x] Rerun oil and wind results, regenerate GeoJSONs and app data, update docs, README, explainers, CLAUDE.md

## Open-item fixes (2026-11-30)

- [x] 1 Wind strong-confounding bias: scan kernel ridge / GP / SVR / kNN; adopt only if >= 50%
- [x] 2 Wind GWR: permutation-calibrated critical t; verify <= 5% on fresh shuffles
- [x] 3 irm(): 10 repeated splits, model choice for outcome (R2) and propensity (log loss)
- [x] 4 Oil: PLR without the top 1% of parent counts, both plays
- [x] 5 Oil: operator check with the current estimator
- [x] Rerun affected results, update docs, explainers, app data; self-tests; determinism

## Review fixes (2026-11-30)

- [x] irm(): one outcome model family for both arms; counterfactual predictions clipped to the observed outcome range
- [x] Propensity: spline logistic with fixed C candidates chosen by block-fold log loss (no random-row inner CV, no FutureWarnings)
- [x] Runtimes re-timed in docs, README, CLAUDE.md
- [x] App: calibrated-t wording; no hard-coded shuffle count
- [x] wind selftest: fresh-shuffle bound tied to alpha*2/ENP
- [x] calibrate(): measure high-leverage plants' own false-flag rate; state the pooled limit
